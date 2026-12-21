#!/usr/bin/env python3
"""Read identical bytes through source routes and both saved programs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from differential import checked_run, execute, execution_routes, stop_span

SOURCE = b'''import "std:io" as io;
print("ready");
print(io::read_line(6));
print(io::read_line(6));
print(io::read_line(6));
'''
INTRINSIC = "__cerune_read_line_utf8(max_bytes)"


def success(*lines):
    return {"kind": "success", "stdout": "ready\n" + "".join(line + "\n" for line in lines)}


def failure(code, consumed, prior=""):
    return {"kind": "read_failure", "stdout": "ready\n" + prior, "code": code,
            "consumed": consumed, "limit": 6}


# The limit counts the newline. The probe at exactly six bytes can return EOF.
END = "End{}"
CASES = (
    ("eof", b"", success(END, END, END)),
    ("blank", b"\n", success(r'Line{text: "\n"}', END, END)),
    ("crlf", "海\0\r\nX".encode(), success(r'Line{text: "海\0\r\n"}', 'Line{text: "X"}', END)),
    ("exact-lf", b"abcde\n", success(r'Line{text: "abcde\n"}', END, END)),
    ("exact-eof", b"abcdef", success('Line{text: "abcdef"}', END, END)),
    ("extra-lf", b"abcde\r\n", failure("limit-exceeded", 7)),
    ("extra-byte", b"abcdefg", failure("limit-exceeded", 7)),
    ("invalid", b"\xff", failure("invalid-utf8", 1)),
    ("after-line", b"ok\nhide\xff", failure("invalid-utf8", 5, 'Line{text: "ok\\n"}\n')),
    ("truncated", b"ok\n\xe6\xb5", failure("invalid-utf8", 2, 'Line{text: "ok\\n"}\n')),
)


def build(binary, source, route):
    path = source.with_suffix("." + route)
    result = execute([binary, "build", route, source, "--include-sources", "-o", path], 10)
    if result.returncode or result.stderr or result.stdout:
        raise ValueError(f"cannot save {route}, use a compiler with line input images")
    image = json.loads(path.read_bytes())
    modules = image["imports"]
    if (len(modules) != 1 or modules[0]["name"] != "std:io"
            or modules[0]["id"] != 2 or modules[0]["standard_version"] != 1):
        raise ValueError(f"unexpected standard source in {route}")
    return path, modules[0]["text"].encode()


def check(binary, folder):
    source = folder / "lines.ceru"
    source.write_bytes(SOURCE)
    ir, module = build(binary, source, "ir")
    vm, other = build(binary, source, "vm")
    if module != other:
        raise ValueError("saved programs have different std:io sources")
    location = stop_span(module, {"kind": "failure", "expression": INTRINSIC})
    routes = execution_routes(True)
    expected = {}

    def compare(label, args):
        for name, data, spec in CASES:
            span = None if spec["kind"] == "success" else location
            try:
                records = checked_run(args, spec, 10, span, trace=True, file_id=2, input_bytes=data)
                if label == "run":
                    expected[name] = records
                elif records != expected[name]:
                    raise ValueError("history differs from run")
            except ValueError as exc:
                raise ValueError(f"{name} [{label}]: {exc}") from exc

    for command, flags in routes:
        compare(" ".join([command, *flags]), [binary, command, source, *flags])
    source.unlink()
    for route, path in (("ir", ir), ("vm", vm)):
        compare("saved " + route, [binary, "run-image", route, path, "--allow-stdin"])
    print(f"Checked {len(CASES)} line inputs across {len(routes)} source routes and both images")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="parallax-lines-") as folder:
            check(args.binary.resolve(), Path(folder))
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"FAIL line input: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
