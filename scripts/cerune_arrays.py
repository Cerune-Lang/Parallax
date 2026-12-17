#!/usr/bin/env python3
"""Check copy independence, bounds and the order of indexed assignment."""
import argparse
from dataclasses import dataclass, replace
from pathlib import Path
import subprocess
import sys

from differential import check_generated

COUNT = 32


def failure(stdout, expression, code="array-index-out-of-bounds"):
    return {"kind": "failure", "stdout": stdout, "code": code, "expression": expression}


@dataclass(frozen=True)
class ArrayCase:
    kind: int
    mode: int
    values: tuple
    replacement: int
    index: int
    print_elements: bool = False

    def source(self):
        a, b, c = self.values
        ty = "[i64; 3]" if self.kind == 0 else "[i64]"
        init = f"[{a}, {b}, {c}]" if self.kind == 0 else f"array_copy([{a}, {b}, {c}])"
        if self.mode in (2, 3, 4):
            operation = f"print(original[{self.index}]);"
        else:
            target = "saved" if self.mode == 1 else "original"
            value = "1 / 0" if self.mode == 7 else str(self.replacement)
            operation = f"{target}[{self.index}] = {value};"
        output = ["print(original);", "print(saved);"]
        if self.print_elements:
            output = [f"print({name}[{i}]);" for name in ("original", "saved") for i in range(3)]
        return "\n".join([
            f"mut original: {ty} = {init};",
            f"mut saved: {ty} = original;",
            'print("begin");', operation, *output, 'print("end");', "",
        ])

    def oracle(self):
        original = list(self.values)
        saved = list(self.values)
        stdout = "begin\n"
        reading = self.mode in (2, 3, 4)
        if not 0 <= self.index < len(original):
            # Reads stop at the expression. Writes stop at the failed projection.
            expression = f"original[{self.index}]" if reading else f"[{self.index}]"
            return failure(stdout, expression)
        if reading:
            stdout += f"{original[self.index]}\n"
        elif self.mode == 7:
            return failure(stdout, "1 / 0", "division-by-zero")
        elif self.mode == 1:
            saved[self.index] = self.replacement
        else:
            original[self.index] = self.replacement
        if self.print_elements:
            stdout += "".join(f"{value}\n" for value in original + saved)
        else:
            stdout += f"{original}\n{saved}\n"
        return {"kind": "success", "stdout": stdout + "end\n"}


@dataclass(frozen=True)
class MatrixWrite:
    kind: int
    values: tuple
    row: int
    column: int

    def source(self):
        a, b, c = self.values
        if self.kind == 0:
            ty, init = "[[i64; 3]; 1]", f"[[{a}, {b}, {c}]]"
        else:
            ty, init = "[[i64]]", f"array_copy([array_copy([{a}, {b}, {c}])])"
        return "\n".join([
            f'fn row() -> i64 {{ print("row"); return {self.row}; }}',
            f'fn column() -> i64 {{ print("column"); return {self.column}; }}',
            'fn rhs() -> i64 { print("rhs"); return 1 / 0; }',
            f"mut matrix: {ty} = {init};",
            "matrix[row()][column()] = rhs();",
            'print("end");', "",
        ])

    def oracle(self):
        if self.row != 0:
            return failure("row\n", "[row()]")
        if not 0 <= self.column < len(self.values):
            return failure("row\ncolumn\n", "[column()]")
        return failure("row\ncolumn\nrhs\n", "1 / 0", "division-by-zero")


def expand(cases):
    """Preserve the original cases and reuse their inputs at competing stop sites."""
    yield from cases
    for case in cases:
        if case.mode in (5, 6):
            yield replace(case, mode=7)
            yield MatrixWrite(case.kind, case.values, case.index, case.index)
        if case.mode in (5, 6, 7):
            yield MatrixWrite(case.kind, case.values, 0, case.index)


def image_groups(cases):
    """Use both output forms on the same inputs. Nested writes still run from source."""
    whole = [case for case in cases if isinstance(case, ArrayCase)]
    nested = [case for case in cases if isinstance(case, MatrixWrite)]
    return whole, [replace(case, print_elements=True) for case in whole], nested


def decode(text):
    try:
        values = [int(line) for line in text.splitlines()]
    except ValueError as exc:
        raise ValueError("invalid integer field") from exc
    if len(values) != 2 + 7 * COUNT or values[:2] != [1, COUNT]:
        raise ValueError("invalid protocol header or length")
    cases = []
    for p in range(2, len(values), 7):
        kind, mode, a, b, c, replacement, index = values[p:p + 7]
        if kind not in (0, 1) or mode not in range(8):
            raise ValueError("invalid kind or mode")
        if any(not (-2**63 <= n < 2**63) for n in (a, b, c, replacement, index)):
            raise ValueError("invalid i64")
        if mode in (3, 5):
            valid = index == -1
        elif mode in (4, 6):
            valid = index == 3
        else:
            valid = 0 <= index < 3
        if not valid:
            raise ValueError("index does not match mode")
        cases.append(ArrayCase(kind, mode, (a, b, c), replacement, index))
    if len({(case.kind, case.mode) for case in cases}) != 16:
        raise ValueError("incomplete test coverage")
    return cases


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--generator", type=Path, default=Path("cerune/generate_arrays.ceru"))
    parser.add_argument("--with-ssa", action="store_true", help="Compare the eight routes and trace-v1 sites")
    parser.add_argument("--verify-images", action="store_true",
                        help="Also replay one-dimensional fixed and dynamic arrays with whole-array and per-element output")
    args = parser.parse_args()
    binary = args.binary.resolve()
    if not binary.is_file():
        parser.error("Cerune binary not found")
    try:
        output = subprocess.run([str(binary), "run", str(args.generator.resolve())],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15, check=False)
        if output.returncode or output.stderr:
            raise ValueError(f"generator failure: {output.stderr[:300]!r}")
        cases = list(expand(decode(output.stdout.decode("utf-8"))))
        if not args.verify_images:
            return check_generated(binary, cases, "array", args.with_ssa)
        whole, elements, nested = image_groups(cases)
        status = check_generated(binary, whole, "array", args.with_ssa, verify_images=True)
        status |= check_generated(binary, elements, "array-elements",
                                  args.with_ssa, verify_images=True)
        status |= check_generated(binary, nested, "array-nested", args.with_ssa)
        return status
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"FAIL array generator: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
