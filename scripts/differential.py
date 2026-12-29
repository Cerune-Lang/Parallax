#!/usr/bin/env python3
"""Compare success and diagnosed runtime failure across Cerune execution routes."""
import argparse
from functools import partial
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from .limited_run import execute
else:
    from limited_run import execute

ROUTES = ("run", "run-mir", "run-vm")
PASSES = ("ssa-const-fold-v1", "ssa-copy-elim-v1", "ssa-sccp-v1", "ssa-licm-v1")
DIAGNOSTIC = re.compile(rb"(?m)^cerune: runtime-v1 code=([a-z0-9-]+)(?=\s|$)")


def compare_result(result, spec):
    if spec["kind"] == "success":
        return result.returncode == 0 and result.stdout == spec["stdout"].encode() and not result.stderr
    if result.returncode != 1 or result.stdout != spec["stdout"].encode():
        return False
    if spec["kind"] in ("read_failure", "argument_failure", "file_failure"):
        return re.fullmatch(re.escape(input_diagnostic(spec).encode())
                            + rb" node=\d+ file=\d+ bytes=\d+\.\.\d+\n", result.stderr) is not None
    return DIAGNOSTIC.findall(result.stderr) == [spec["code"].encode("ascii")]


def input_diagnostic(spec):
    if spec["kind"] == "file_failure":
        return (f"cerune: file-v1 operation={spec['operation']} phase={spec['phase']} "
                f"code={spec['code']} limit={spec['limit']} requested={spec['requested']} "
                f"transferred={spec['transferred']} progress=known created=no cleanup={spec['cleanup']}")
    if spec["kind"] == "argument_failure":
        return (f"cerune: arguments-v1 phase=execute operation=get code={spec['code']} "
                f"index={spec['index']}")
    return (f"cerune: io-v1 operation=read-line code={spec['code']} limit={spec['limit']} "
            f"consumed={spec['consumed']} consumption=known")


def stop_span(source, spec):
    if spec["kind"] == "success":
        return None
    if spec["kind"] != "failure" or not isinstance(spec.get("expression"), str):
        raise ValueError("expected success or a failure with a source expression")
    return source_span(source, spec["expression"])


def source_span(source, text):
    if not isinstance(text, str):
        raise ValueError("expected source text")
    expression = text.encode()
    start = source.find(expression)
    if not expression or start < 0 or source.find(expression, start + 1) >= 0:
        raise ValueError("expected source text that occurs exactly once")
    return start, start + len(expression)


def check_call_sites(records, sites):
    # These fixtures refer to a single source. Imported files need their own source IDs.
    actual = []
    for event in records:
        if event["event"] == "call":
            site = tuple(event.get(k) for k in ("file", "start", "end"))
            if any(type(n) is not int for n in site):
                raise ValueError("invalid call site")
            actual.append(site)
    if actual != sites:
        raise ValueError(f"unexpected call sites: expected {sites}, got {actual}")


def stop_node(result, spec, span, file_id):
    """Only the node number can vary with the program. Compare its digits across routes."""
    if spec["kind"] == "failure":
        prefix = f"cerune: runtime-v1 code={spec['code']}"
    else:
        prefix = input_diagnostic(spec)
    location = f" file={file_id}" if file_id else ""
    suffix = f"{location} bytes={span[0]}..{span[1]}\n"
    match = re.fullmatch(re.escape(prefix.encode()) + rb" node=(0|[1-9][0-9]*)"
                         + re.escape(suffix.encode()), result.stderr)
    if not match:
        raise ValueError("diagnostic differs from expected stop location or reason")
    return match[1]


def check_history(result, records, spec, span, *, file_id=0):
    """Match the final event to the expected source file, expression and CLI."""
    if any(not isinstance(event, dict) for event in records):
        raise ValueError("invalid trace event")
    if not records or records[-1] != {"schema": "trace-v1", "event": "end", "status": "complete"}:
        raise ValueError("missing complete trace")
    stops = []
    for index, event in enumerate(records[:-1], 1):
        if (event.get("schema") != "trace-v1"
                or type(event.get("seq")) is not int or event["seq"] != index
                or event.get("event") in (None, "end")):
            raise ValueError("invalid trace sequence")
        if event["event"] == "stop":
            stops.append(event)
    if "calls" in spec:
        calls = [e.get("function") for e in records if e.get("event") == "call"]
        if calls != spec["calls"]:
            raise ValueError("unexpected call order before the stop")
    # A stop can interrupt a call. Successful execution must return from every call.
    active = []
    depths = []
    returned = []
    for event in records:
        if event["event"] not in ("call", "return"):
            continue
        name = event.get("function")
        if not isinstance(name, str) or not name:
            raise ValueError("missing function name in call or return")
        if event["event"] == "call":
            active.append(name)
            depths.append(len(active))
        else:
            if not active or active.pop() != name:
                raise ValueError("return does not match the active call")
            returned.append(name)
    if span is None and active:
        raise ValueError("missing return on success")
    if "returns" in spec and returned != spec["returns"]:
        raise ValueError("unexpected return order")
    if "call_depths" in spec:
        expected = spec["call_depths"]
        if depths != expected or any(type(n) is not int for n in expected):
            raise ValueError("unexpected call nesting")
    if "branches" in spec:
        taken = [e.get("taken") for e in records if e.get("event") == "branch"]
        if any(type(flag) is not bool for flag in taken) or taken != spec["branches"]:
            raise ValueError("unexpected branch decisions")
    if span is None:
        if stops:
            raise ValueError("unexpected stop on success")
        return
    if len(stops) != 1 or stops[0] != records[-2]:
        raise ValueError("expected one final stop")
    stop = stops[0]
    node = stop.get("node")
    if (type(node) is not int or node < 0
            or type(stop.get("file")) is not int or stop["file"] != file_id
            or type(stop.get("start")) is not int or type(stop.get("end")) is not int
            or stop.get("code") != spec["code"] or (stop["start"], stop["end"]) != span):
        raise ValueError("stop differs from expected expression or reason")
    if spec["kind"] in ("read_failure", "argument_failure", "file_failure"):
        if spec["kind"] == "file_failure":
            operation = spec["operation"]
        else:
            operation = "get" if spec["kind"] == "argument_failure" else "read-line"
        if stop.get("operation") != operation:
            raise ValueError(f"expected a {operation} stop")
    if stop_node(result, spec, span, file_id) != str(node).encode("ascii"):
        raise ValueError("diagnostic and trace-v1 disagree")


def execution_routes(verify_ssa, *, include_ssa=False):
    routes = [(name, ()) for name in ROUTES]
    if verify_ssa or include_ssa:
        routes.insert(2, ("run-mir", ("--ssa",)))
    if verify_ssa:
        routes.extend(("run-mir", ("--ssa", "--pass", name)) for name in PASSES)
    return routes


def checked_run(args, spec, timeout, span, *, trace, file_id=0, input_bytes=None, program_args=None):
    args = [*args, "--diagnostic-format", "runtime-v1"]
    tail = [] if program_args is None else ["--", *program_args]
    run = execute if input_bytes is None else partial(execute, input_bytes=input_bytes)
    result = run([*args, *tail], timeout)
    if not compare_result(result, spec):
        raise ValueError(f"unexpected exit, stdout or diagnostic (exit {result.returncode})")
    if not trace:
        return stop_node(result, spec, span, file_id) if span is not None else None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "events.jsonl"
        observed = run([*args, "--trace", str(path), *tail], timeout)
        if (result.returncode, result.stdout, result.stderr) != (
                observed.returncode, observed.stdout, observed.stderr):
            raise ValueError("tracing changed the result")
        records = [json.loads(line) for line in path.read_bytes().splitlines()]
    check_history(result, records, spec, span, file_id=file_id)
    return records


def build_standard_image(binary, source, route, module_name, limits):
    path = source.with_suffix("." + route)
    result = execute([binary, "build", route, source, *limits, "--include-sources", "-o", path], 10)
    if result.returncode or result.stderr or result.stdout:
        raise ValueError(f"cannot save {route}, use a compiler with {module_name} images")
    image = json.loads(path.read_bytes())
    modules = image["imports"]
    if (len(modules) != 1 or modules[0]["name"] != module_name
            or modules[0]["id"] != 2 or modules[0]["standard_version"] != 1):
        raise ValueError(f"unexpected standard source in {route}")
    return path, modules[0]["text"].encode()


def check_standard_inputs(binary, source_bytes, module_name, expression, cases, *, limits=(), saved_flags=()):
    """Compare input and trace for one bundled module, then replay without the source."""
    routes = execution_routes(True)
    expected = {}

    def compare(label, args):
        for name, inputs, spec in cases:
            span = None if spec["kind"] == "success" else location
            try:
                records = checked_run(args, spec, 10, span, trace=True, file_id=2, **inputs)
                if label == "run":
                    expected[name] = records
                elif records != expected[name]:
                    raise ValueError("history differs from run")
            except ValueError as exc:
                raise ValueError(f"{name} [{label}]: {exc}") from exc

    with tempfile.TemporaryDirectory(prefix="parallax-input-") as folder:
        source = Path(folder) / "input.ceru"
        source.write_bytes(source_bytes)
        ir, module = build_standard_image(binary, source, "ir", module_name, limits)
        vm, other = build_standard_image(binary, source, "vm", module_name, limits)
        if module != other:
            raise ValueError(f"saved programs have different {module_name} sources")
        location = stop_span(module, {"kind": "failure", "expression": expression})
        for command, flags in routes:
            compare(" ".join([command, *flags]), [binary, command, source, *flags, *limits])
        source.unlink()
        for route, path in (("ir", ir), ("vm", vm)):
            compare("saved " + route, [binary, "run-image", route, path, *saved_flags])
    print(f"Checked {len(cases)} {module_name} inputs across {len(routes)} source routes and both images")


def check_image(binary, route, case, spec, timeout, span):
    with tempfile.TemporaryDirectory(prefix="parallax-image-") as folder:
        source = Path(folder) / case.name
        source.write_bytes(case.read_bytes())
        image = Path(folder) / f"{route}.json"
        build = execute([str(binary), "build", route, str(source),
                         "--include-sources", "-o", str(image)], timeout)
        if "image_error" in spec:
            message = f"cerune: cannot build {route} image: {spec['image_error']}\n".encode()
            if (build.returncode != 1 or build.stdout or build.stderr != message
                    or image.exists()):
                raise ValueError("expected a clean refusal with the recorded reason")
            return
        if build.returncode or build.stdout or build.stderr or not image.is_file():
            raise ValueError(f"unexpected build result (exit {build.returncode})")
        source.unlink()
        return checked_run([str(binary), "run-image", route, str(image)],
                           spec, timeout, span, trace=True, file_id=spec.get("file_id", 0))


def check_case(binary, case, spec, timeout, verify_ssa, *, quiet=False, include_ssa=False,
               verify_images=False):
    routes = execution_routes(verify_ssa, include_ssa=include_ssa)
    trace = verify_ssa or verify_images
    source = case.read_bytes() if trace or "expression" in spec else None
    span = stop_span(source, spec) if source is not None else None
    sites = None
    if trace and "call_sites" in spec:
        if not isinstance(spec["call_sites"], list):
            raise ValueError("call_sites must be a list of source snippets")
        sites = [(0, *source_span(source, text)) for text in spec["call_sites"]]
    file_id = spec.get("file_id", 0)
    if type(file_id) is not int or file_id < 0:
        raise ValueError("file_id must be a non-negative integer")
    reference = None

    def compare(label, observation, kind):
        # Use the first result that passed the fixture, even when every source run failed.
        nonlocal reference
        if observation is None:
            return
        if sites is not None:
            check_call_sites(observation, sites)
        if reference is None:
            reference = (label, observation)
        elif observation != reference[1]:
            raise ValueError(f"{kind} differs from {reference[0]}")

    failures = 0
    for command, flags in routes:
        args = [str(binary), command, str(case.resolve()), *flags]
        label = " ".join([command, *flags])
        try:
            observation = checked_run(args, spec, timeout, span, trace=trace, file_id=file_id)
            compare(label, observation, "event history" if trace else "stop node")
            if not quiet:
                print(f"PASS {case.name} [{label}]")
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            failures += 1
            print(f"FAIL {case.name} [{label}]: {exc}", file=sys.stderr)
    if verify_images:
        for route in ("ir", "vm"):
            label = "build refusal" if "image_error" in spec else "run-image"
            try:
                records = check_image(binary, route, case, spec, timeout, span)
                compare(f"{label} {route}", records, "saved event history")
                if not quiet:
                    print(f"PASS {case.name} [{label} {route}]")
            except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
                failures += 1
                print(f"FAIL {case.name} [{label} {route}]: {exc}", file=sys.stderr)
    return failures


def check_generated(binary, cases, name, verify_ssa, *, include_ssa=False, verify_images=False):
    failures = 0
    refusals = 0
    with tempfile.TemporaryDirectory(prefix=f"parallax-{name}-") as tmp:
        for i, case in enumerate(cases):
            path = Path(tmp) / f"{name}-{i}.ceru"
            path.write_text(case.source(), encoding="utf-8")
            spec = case.oracle()
            refusals += int("image_error" in spec)
            if check_case(binary, path, spec, 3, verify_ssa, quiet=True,
                          include_ssa=include_ssa, verify_images=verify_images):
                failures += 1
    routes = execution_routes(verify_ssa, include_ssa=include_ssa)
    print(f"Checked {len(cases)} {name} cases across {len(routes)} routes; discrepancies: {failures}")
    if verify_images:
        print(f"Expected per image format: {len(cases) - refusals} replays, {refusals} build refusals")
    return int(failures != 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--cases", default="cases", type=Path)
    parser.add_argument("--timeout", default=10, type=int)
    parser.add_argument("--verify-ssa", action="store_true",
                        help="compare the SSA passes and trace events across all eight source runs")
    parser.add_argument("--verify-images", action="store_true",
                        help="save and replay IR and VM images for single-file cases, checking traces")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    cases = sorted(args.cases.glob("*.ceru"))
    if not cases:
        parser.error("no cases found")
    failures = 0
    for case in cases:
        expected = case.with_suffix(".expected")
        specification = case.with_suffix(".json")
        if specification.exists():
            spec = json.loads(specification.read_text(encoding="utf-8"))
        elif expected.exists():
            spec = {"kind": "success", "stdout": expected.read_text(encoding="utf-8")}
        else:
            print(f"FAIL {case.name}: missing oracle", file=sys.stderr)
            failures += 1
            continue
        try:
            failures += check_case(args.binary.resolve(), case, spec, args.timeout, args.verify_ssa,
                                   verify_images=args.verify_images)
        except ValueError as exc:
            failures += 1
            print(f"FAIL {case.name}: {exc}", file=sys.stderr)
    print(f"Checked {len(cases)} cases; failures: {failures}")
    return int(failures != 0)

if __name__ == "__main__":
    sys.exit(main())
