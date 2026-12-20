#!/usr/bin/env python3
"""Compare checked integer conversions with Python integer ranges."""
import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import subprocess
import sys

from differential import check_generated


def decode(text):
    """Validate the generator before using any of its numbers in a program."""
    values = list(map(int, text.splitlines()))
    if len(values) != 16:
        raise ValueError("expected four rows of integer limits")
    limits = {}
    for row, width in enumerate((8, 16, 32, 64)):
        bits, low, high, mask = values[row * 4:row * 4 + 4]
        half = 2 ** (width - 1)
        if (bits, low, high, mask) != (width, -half, half - 1, 2 * half - 1):
            raise ValueError(f"incorrect limits for {width} bits")
        limits[f"i{bits}"] = low, high
        limits[f"u{bits}"] = 0, mask
    return limits


@dataclass(frozen=True)
class Conversion:
    source_type: str
    target_type: str
    low: int
    high: int
    outside: int | None = None
    explicit: bool = False

    def expression(self):
        target = f"convert<{self.target_type}>" if self.explicit else self.target_type
        return f"{target}(value)"

    def source(self):
        if self.outside is not None:
            return (f"value: {self.source_type} = {self.outside}{self.source_type};\n"
                    f"print(value);\nprint({self.expression()});\nprint(0);\n")
        return (f"lo: {self.source_type} = {self.low}{self.source_type};\n"
                f"hi: {self.source_type} = {self.high}{self.source_type};\n"
                f"print({self.target_type}(lo));\nprint(convert<{self.target_type}>(hi));\n")

    def oracle(self):
        if self.outside is not None:
            return {"kind": "failure", "code": "integer-conversion-out-of-range",
                    "expression": self.expression(), "stdout": f"{self.outside}\n"}
        return {"kind": "success", "stdout": f"{self.low}\n{self.high}\n"}


def conversions(limits):
    for source, target in product(limits, repeat=2):
        left, right = limits[source]
        low, high = limits[target]
        yield Conversion(source, target, max(left, low), min(right, high))
        for value in (low - 1, high + 1):
            if left <= value <= right:
                for explicit in (False, True):
                    yield Conversion(source, target, low, high, value, explicit)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--generator", type=Path, default=Path("cerune/generate_conversions.ceru"))
    parser.add_argument("--with-ssa", action="store_true", help="compare eight routes and traces")
    parser.add_argument("--verify-images", action="store_true", help="also replay saved IR and VM")
    args = parser.parse_args()
    binary = args.binary.resolve()
    try:
        result = subprocess.run([str(binary), "run", str(args.generator.resolve())],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        if result.returncode or result.stderr:
            raise ValueError(f"limit generator failed (exit {result.returncode})")
        cases = list(conversions(decode(result.stdout.decode("ascii"))))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
    return check_generated(binary, cases, "conversion", args.with_ssa,
                           verify_images=args.verify_images)


if __name__ == "__main__":
    sys.exit(main())
