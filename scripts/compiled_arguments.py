#!/usr/bin/env python3
"""Replay the argument examples across Cerune images and generated programs."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from arguments import CASES, SOURCE
from differential import check_history, compare_result, execute, stop_span


def success(output):
    return {"kind": "success", "stdout": output}


def capture(code):
    return {"kind": "capture", "code": code, "stdout": ""}


# These limits apply to the whole argument list, before the first instruction.
LIST_LIMITS = ("--argument-count-limit", "2", "--argument-byte-limit", "6")
LIST = (
    ("none", (), success("0\nend\n")),
    ("empty", ("",), success('1\n[""]\n0\nend\n')),
    ("flags", ("--x", "--"), success('2\n["--x"]\n3\n["--"]\n2\nend\n')),
    ("six-bytes", ("海海",), success('1\n["海海"]\n6\nend\n')),
    ("seven-bytes", ("海海!",), capture("byte-limit-exceeded index=0")),
    ("three-empty", ("", "", ""), capture("count-limit-exceeded")),
)

# Cerune tests/program_arguments/integer_parsing.rs plus a shorter replay of 1337.
SEED = (
    ("usage", (), success("usage: seed <0..2147483646> <0..100>\n")),
    ("three", ("1337", "3"), success("64538327\n1478294467\n18110394\n")),
    ("one", ("1337", "1"), success("64538327\n")),
    ("zero", ("0", "0"), success("")),
    ("empty-seed", ("", "1"), success("seed: invalid integer\n")),
    ("overflow-seed", ("9223372036854775808", "1"), success("seed: outside i64\n")),
    ("negative-seed", ("-1", "1"), success("seed: outside 0..2147483646\n")),
    ("outside-seed", ("2147483647", "1"), success("seed: outside 0..2147483646\n")),
    ("negative-count", ("1", "-1"), success("count: outside 0..100\n")),
    ("outside-count", ("1", "101"), success("count: outside 0..100\n")),
    ("bad-count", ("1", "x"), success("count: invalid integer\n")),
    ("overflow-count", ("1", "9223372036854775808"), success("count: outside i64\n")),
)


def observed(command, spec, span, trace):
    result = execute(command, 25)
    if spec["kind"] == "capture":
        diagnostic = f"cerune: arguments-v1 phase=capture code={spec['code']}\n".encode()
        if (result.returncode, result.stdout, result.stderr) != (1, b"", diagnostic) or trace.exists():
            raise ValueError("expected refusal before output and tracing")
        return result, []
    if not compare_result(result, spec):
        raise ValueError("unexpected result")
    records = [json.loads(line) for line in trace.read_bytes().splitlines()]
    check_history(result, records, spec, span, file_id=2)
    return result, records


def compare(actual, expected, *, windows=False):
    # Windows CRT diagnostics may end with CRLF. Preserve every stdout byte.
    error = actual.stderr
    if windows and error.endswith(b"\r\n"):
        error = error[:-2] + b"\n"
    if (actual.returncode != expected.returncode
            or actual.stdout != expected.stdout or error != expected.stderr):
        raise ValueError(f"exit, stdout or diagnostic mismatch (status {actual.returncode})")


def build(command, artifact):
    result = execute(command, 25)
    if result.returncode or not artifact.is_file() or not artifact.stat().st_size:
        raise ValueError(f"cannot build {artifact.name} (status {result.returncode})")
    if result.stderr:
        kind = "DT_TEXTREL" if b"DT_TEXTREL" in result.stderr else "build diagnostic"
        print(f"  {artifact.name}: {kind} ({len(result.stderr)} bytes)")


# The trusted Cerune test host receives only these synthetic arguments. Do not
# pick up trace paths, file fixtures or input configuration from another test.
WAT_HOST = """
for (const key of Object.keys(process.env))
  if (key.startsWith("CERUNE_TEST_WAT_")) delete process.env[key];
process.env.CERUNE_TEST_WAT_ARGUMENTS = process.argv.pop();
require(process.argv[1]);
"""


def compile_routes(opts, source, heap, limits):
    windows = sys.platform == "win32"
    target = "x86_64-pc-windows-msvc" if windows else "x86_64-unknown-linux-gnu"
    routes = {"c": ".c", "llvm": ".ll", "asm": ".s", "obj": ".o"}
    if opts.qbe:
        routes["qbe"] = ".ssa"
    if opts.node:
        routes["wat"] = ".wat"
    commands = {}
    for route, suffix in routes.items():
        path = source.with_suffix(suffix)
        flags = [] if route == "wat" else ["--target", target]
        if route != "c":
            flags.extend(limits)
        build([opts.binary, "emit-" + route, source, *heap, *flags, "-o", path], path)
        if route == "wat":
            wasm = source.with_suffix(".wasm")
            build([opts.node, opts.wat2wasm_js, path, "-o", wasm], wasm)
            host = opts.cerune_root / "tests/support/run_wasm_input.cjs"
            commands[route] = [opts.node, "-e", WAT_HOST, host, wasm]
            continue
        if route == "qbe":
            assembly = path.with_suffix(".qbe.s")
            build([opts.qbe, "-t", "amd64_sysv", "-o", assembly, path], assembly)
            path = assembly
        exe = source.parent / (route + (".exe" if windows else ".bin"))
        flags = [] if windows else ["-lm"]
        if route == "c" and limits:
            flags.extend(["-DCERUNE_ARGUMENT_COUNT_LIMIT=" + limits[1],
                          "-DCERUNE_ARGUMENT_BYTE_LIMIT=" + limits[3]])
        build([opts.clang, "--target=" + target, path, *flags, "-o", exe], exe)
        commands[route] = [exe]
    return commands


def check(opts, name, data, cases, heap=(), limits=()):
    with tempfile.TemporaryDirectory(prefix="parallax-arguments-") as folder:
        base = Path(folder)
        source = base / (name + ".ceru")
        source.write_bytes(data)
        programs = {"hir": [opts.binary, "run", source, *heap]}
        for route in ("ir", "vm"):
            image = source.with_suffix("." + route)
            build([opts.binary, "build", route, source, *heap, "--include-sources", "-o", image], image)
            programs[route] = [opts.binary, "run-image", route, image]
        location = None
        if name == "env":
            env = json.loads(image.read_bytes())["imports"][0]
            if env["name"] != "std:env" or env["id"] != 2:
                raise ValueError("unexpected std:env origin")
            location = stop_span(env["text"].encode(), {"kind": "failure", "expression": "__cerune_arg_get(index)"})
        compiled = compile_routes(opts, source, heap, limits)
        expected = {}
        for route, command in programs.items():
            if route == "ir":  # Both images and all generated programs must be usable without the source.
                source.unlink()
            for case, argv, spec in cases:
                trace = base / f"{route}-{case}.jsonl"
                flags = [*command, *limits, "--diagnostic-format", "runtime-v1"]
                span = location if spec["kind"] == "argument_failure" else None
                try:
                    result, history = observed([*flags, "--trace", trace, "--", *argv], spec, span, trace)
                    plain = execute([*flags, "--", *argv], 25)
                    if (plain.stdout, plain.stderr, plain.returncode) != (result.stdout, result.stderr, result.returncode):
                        raise ValueError("tracing changed the result")
                    if route == "hir":
                        expected[case] = result, history
                    else:
                        original, records = expected[case]
                        compare(result, original)
                        if records != history:
                            raise ValueError("trace changed after saving")
                except ValueError as error:
                    raise ValueError(f"{name}/{case}/{route}: {error}") from error

        for route, command in compiled.items():
            for case, argv, _ in cases:
                tail = [json.dumps({"values": argv})] if route == "wat" else argv
                result = execute([*command, *tail], 25)
                try:
                    compare(result, expected[case][0], windows=sys.platform == "win32" and route != "wat")
                except ValueError as error:
                    raise ValueError(f"{name}/{case}/{route}: {error}") from error
        print(f"{name}: {len(cases)} inputs match on HIR, saved IR/VM and {', '.join(compiled)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("binary", "cerune-root", "clang"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--qbe", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--wat2wasm-js", type=Path)
    opts = parser.parse_args()
    if sys.platform not in ("win32", "linux") or platform.machine().lower() not in ("amd64", "x86_64"):
        parser.error("use Linux x86-64 or Windows x64")
    if opts.qbe and sys.platform != "linux":
        parser.error("the QBE comparison uses Linux amd64_sysv")
    if bool(opts.node) != bool(opts.wat2wasm_js) or (opts.node and sys.platform != "win32"):
        parser.error("supply both --node and --wat2wasm-js on Windows x64")
    for key, path in vars(opts).items():
        if path:
            setattr(opts, key, path.resolve())
    try:
        inputs = opts.cerune_root / "examples/arguments"
        check(opts, "env", SOURCE, CASES, heap=("--string-heap-limit", "6"))
        check(opts, "list", (inputs / "list.ceru").read_bytes(), LIST, limits=LIST_LIMITS)
        check(opts, "seed", (inputs / "seed.ceru").read_bytes(), SEED)
    except (OSError, KeyError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"FAIL compiled arguments: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
