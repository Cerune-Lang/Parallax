#!/usr/bin/env python3
"""Keep the first file intact when the second operation stops."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from differential import check_history, compare_result, execute, stop_span
from project_images import ROUTES

MANIFEST = b"""schema = 1
[project]
name = "copy-pair"
run-permissions = true
[sources]
roots = ["src"]
[targets.copy]
kind = "application"
entry = "src/copy.ceru"
"""
POLICY = b"""schema = 1
[run.copy]
file-read = ["input.bin", "note.txt"]
file-create = ["saved.bin", "saved.txt"]
"""
PAYLOAD = bytes.fromhex("00 ff 0d 0a")
NOTE = "桜\0\r\n".encode()
CASES = ("success", "already-exists", "permission-denied", "limit-exceeded", "invalid-utf8")


def locations(image):
    modules = json.loads(image.read_bytes())["imports"]
    module = next(m for m in modules if m["name"] == "std:fs")
    if module["id"] != 3 or module["standard_version"] != 1:
        raise ValueError("expected std:fs v1 as the third source")
    text = module["text"].encode()
    return {op: stop_span(text, {"kind": "failure", "expression": expression})
            for op, expression in [
                ("read-text", "__cerune_file_read_text(name, max_bytes)"),
                ("write-new", "__cerune_file_write_new(name, text, max_bytes);"),
            ]}


def expectation(case):
    if case == "success":
        return {"kind": "success", "stdout": "saved\ndone\n"}
    spec = dict(kind="file_failure", stdout="saved\n", code=case, limit=6)
    if case in ("already-exists", "permission-denied"):
        return dict(spec, operation="write-new", phase="open", requested=6,
                    transferred=0, cleanup="not-attempted")
    if case == "invalid-utf8":
        return dict(spec, operation="read-text", phase="decode", requested=1,
                    transferred=1, cleanup="closed")
    if case == "limit-exceeded":
        return dict(spec, operation="read-text", phase="read", requested="unknown",
                    transferred=7, cleanup="closed")
    raise ValueError("unknown file case")


def compare(command, case, policy, spans):
    spec = expectation(case)
    span = None if case == "success" else spans[spec["operation"]]
    note = {"limit-exceeded": NOTE + b"!", "invalid-utf8": b"\xff"}.get(case, NOTE)
    initial = {"input.bin": PAYLOAD, "note.txt": note}
    if case == "already-exists":
        initial["saved.txt"] = b"keep"
    expected = {**initial, "saved.bin": PAYLOAD}
    if case == "success":
        expected["saved.txt"] = NOTE
    results = []
    for traced in (False, True):
        with TemporaryDirectory(prefix="parallax-files-") as folder:
            root = Path(folder)
            data = root / "data"
            data.mkdir()
            for name, content in initial.items():
                (data / name).write_bytes(content)
            trace = root / "trace.jsonl"
            args = [*command, "--permissions-sha256", hashlib.sha256(policy).hexdigest(),
                    "--file-root", data, "--diagnostic-format", "runtime-v1"]
            result = execute(args + (["--trace", trace] if traced else []), 10)
            if not compare_result(result, spec):
                raise ValueError(f"{case} returned unexpected exit, output or file diagnostic")
            if {p.name: p.read_bytes() for p in data.iterdir()} != expected:
                raise ValueError(f"{case} changed the wrong file or bytes")
            results.append((result.returncode, result.stdout, result.stderr))
            if traced:
                records = [json.loads(line) for line in trace.read_bytes().splitlines()]
                check_history(result, records, spec, span, file_id=3)
    if results[0] != results[1]:
        raise ValueError(f"tracing changed the result of {case}")
    return records


def check(binary):
    with TemporaryDirectory(prefix="parallax-pair-") as folder:
        root = Path(folder)
        manifest = root / "Cerune.toml"
        manifest.write_bytes(MANIFEST)
        permissions = root / "Cerune.permissions.toml"
        permissions.write_bytes(POLICY)
        policy = {case: POLICY for case in CASES}
        policy["permission-denied"] = POLICY.replace(b', "saved.txt"', b"")
        args = ["copy", "--manifest", manifest, "--allow-read", root]
        source = root / "src" / "copy.ceru"
        source.parent.mkdir()
        source.write_bytes(Path(__file__).resolve().parents[1].joinpath("cerune/copy_pair.ceru").read_bytes())
        for route in ("ir", "vm"):
            saved = execute([binary, "project", "build", route, *args,
                             "--include-sources", "-o", root / route], 10)
            if saved.returncode or saved.stdout or saved.stderr:
                raise ValueError(f"cannot save {route}, use Cerune with file images")
        spans = locations(root / "ir")
        if locations(root / "vm") != spans:
            raise ValueError("saved file operations disagree on the bundled source")
        reference = {}
        for route in ROUTES:
            for case in CASES:
                permissions.write_bytes(policy[case])
                cmd = [binary, "project", "run", *args, "--route", route]
                records = compare(cmd, case, policy[case], spans)
                if reference.setdefault(case, records) != records:
                    raise ValueError(f"{route} trace differs from HIR on {case}")
        source.unlink()
        for route in ("ir", "vm"):
            for case in CASES:
                permissions.write_bytes(policy[case])
                cmd = [binary, "run-image", route, root / route, "--manifest", manifest, "--target", "copy"]
                if compare(cmd, case, policy[case], spans) != reference[case]:
                    raise ValueError(f"saved {route} trace differs from HIR on {case}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    check(parser.parse_args().binary.resolve())
    print(f"{len(CASES)} file cases match on {len(ROUTES)} source routes and both images, with and without tracing")
