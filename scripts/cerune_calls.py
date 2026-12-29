#!/usr/bin/env python3
"""Check Cerune-generated function calls using independent Python expectations."""
import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys

from differential import check_generated, execute

COUNT = 16
DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")

@dataclass(frozen=True)
class CallCase:
    mode: int
    a: int
    b: int

    def source(self):
        a, b = self.a, self.b
        if self.mode == 0:
            return ("fn add(left: i64, right: i64) -> i64 { return left + right; }\n"
                    f"print(add({a}, {b}));\n")
        if self.mode == 1:
            return ("fn add(left: i64, right: i64) -> i64 { return left + right; }\n"
                    "fn twice(value: i64) -> i64 { return add(value, value); }\n"
                    f"print(twice(add({a}, {b})));\n")
        if self.mode == 2:
            return ("fn seen(value: i64) -> i64 { print(value); return value; }\n"
                    "fn add(left: i64, right: i64) -> i64 { return left + right; }\n"
                    f"print(add(seen({a}), seen({b})));\n")
        if self.mode == 3:
            return ("fn decide(value: i64, flag: i64) -> i64 {\n"
                    "    print(91);\n    if flag == 0 { return value; }\n"
                    "    print(92);\n    return value + flag;\n}\n"
                    f"print(decide({a}, {b}));\n")
        if self.mode == 4:
            return ("fn changed(items: [i64; 2], delta: i64) -> [i64; 2] {\n"
                    "    mut copy: [i64; 2] = items;\n"
                    "    copy[0] = copy[0] + delta;\n    return copy;\n}\n"
                    f"original: [i64; 2] = [{a}, {b}];\n"
                    "updated: [i64; 2] = changed(original, 3);\n"
                    "print(original[0]);\nprint(updated[0]);\nprint(original[1]);\n")
        if self.mode == 5:
            return ("fn label(text: string, number: i64) -> string {\n"
                    '    print(number);\n    return concat(text, "!");\n}\n'
                    f'print(label("call", {a}));\n')
        if self.mode == 6:
            skip = "true" if b == 0 else "false"
            return ("fn display(skip: bool, value: i64) -> void {\n"
                    "    if skip { return; }\n    print(value);\n}\n"
                    f"display({skip}, {a});\nprint(88);\n")
        if self.mode == 7:
            return ("fn seen(value: i64) -> i64 { print(value); return value; }\n"
                    "fn add(left: i64, right: i64) -> i64 { return left + right; }\n"
                    f"print(add(seen({a}), seen(1 / 0)));\n")
        if self.mode in (8, 9):
            # Both stops have the same code and prior output. Their byte spans differ.
            left = 0 if self.mode == 8 else 1
            return ("// 引数は左から評価する。\n"
                    "fn first(n: i64) -> i64 { return 11 / n; }\n"
                    "fn second(n: i64) -> i64 { return 22 / n; }\n"
                    "fn add(x: i64, y: i64) -> i64 { return x + y; }\n"
                    f'print("開始");\nprint({a});\nprint(add(first({left}), second(0)));\n')
        raise ValueError("unknown mode")

    def oracle(self):
        a, b = self.a, self.b
        if self.mode == 0: output = f"{a + b}\n"
        elif self.mode == 1: output = f"{2 * (a + b)}\n"
        elif self.mode == 2: output = f"{a}\n{b}\n{a + b}\n"
        elif self.mode == 3:
            output = f"91\n{a}\n" if b == 0 else f"91\n92\n{a + b}\n"
        elif self.mode == 4: output = f"{a}\n{a + 3}\n{b}\n"
        elif self.mode == 5: output = f"{a}\ncall!\n"
        elif self.mode == 6: output = "88\n" if b == 0 else f"{a}\n88\n"
        elif self.mode == 7:
            return {"kind": "failure", "code": "division-by-zero", "stdout": f"{a}\n",
                    "expression": "1 / 0", "calls": ["seen"], "returns": ["seen"]}
        elif self.mode in (8, 9):
            return {"kind": "failure", "code": "division-by-zero", "stdout": f"開始\n{a}\n",
                    "expression": "11 / n" if self.mode == 8 else "22 / n",
                    "calls": ["first"] if self.mode == 8 else ["first", "second"],
                    "returns": [] if self.mode == 8 else ["first"]}
        else: raise ValueError("unknown mode")
        calls = (["add"], ["add", "twice", "add"], ["seen", "seen", "add"],
                 ["decide"], ["changed"], ["label"], ["display"])[self.mode]
        # The outer call to twice returns after its inner add.
        returns = ["add", "add", "twice"] if self.mode == 1 else calls
        return {"kind": "success", "stdout": output, "calls": calls, "returns": returns}

def decode(text):
    lines = text.splitlines()
    if len(lines) != 2 + COUNT * 3 or any(not DECIMAL.fullmatch(x) for x in lines):
        raise ValueError("invalid protocol length or decimal field")
    values = [int(x) for x in lines]
    if values[:2] != [1, COUNT]:
        raise ValueError("invalid protocol header")
    cases = []
    for i in range(2, len(values), 3):
        mode, a, b = values[i:i+3]
        if mode not in range(8) or not (-40 <= a <= 40 and -40 <= b <= 40):
            raise ValueError("invalid call case field")
        if mode in (3,6) and b not in (0,1):
            raise ValueError("invalid early return selector")
        cases.append(CallCase(mode,a,b))
    if any(sum(c.mode == m for c in cases) != 2 for m in range(8)):
        raise ValueError("each mode must appear twice")
    for m in (3,6):
        if {c.b for c in cases if c.mode == m} != {0,1}:
            raise ValueError("missing early return branch")
    return cases

def expand(cases):
    for case in cases:
        yield case
        if case.mode == 7:
            for mode in (8, 9):
                yield CallCase(mode, case.a, case.b)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary",type=Path,required=True)
    parser.add_argument("--generator",type=Path,default=Path("cerune/generate_calls.ceru"))
    parser.add_argument("--with-ssa", action="store_true", help="Compare eight routes, calls and stop sites")
    parser.add_argument("--verify-images", action="store_true",
                        help="check saved IR and VM programs against the same oracle")
    args = parser.parse_args(argv)
    binary = args.binary.resolve()
    if not binary.is_file():
        parser.error("Cerune executable not found")
    try:
        result = execute([str(binary), "run", str(args.generator.resolve())], 15)
        if result.returncode or result.stderr:
            raise ValueError(f"generator failed: {result.stderr[:400]!r}")
        cases = decode(result.stdout.decode("utf-8"))
        return check_generated(binary, list(expand(cases)), "call", args.with_ssa, include_ssa=True,
                               verify_images=args.verify_images)
    except (OSError,ValueError,UnicodeError,subprocess.TimeoutExpired) as exc:
        print(f"FAIL function-call generator: {exc}",file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
