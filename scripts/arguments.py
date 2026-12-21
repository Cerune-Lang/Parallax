#!/usr/bin/env python3
"""Compare program arguments at run time across source routes and saved images."""
import argparse
from pathlib import Path
import subprocess
import sys

from differential import check_standard_inputs

SOURCE = b'''import "std:env" as env;
print(env::arg_count());
print(env::arg(0));
print(env::arg(env::arg_count() - 1));
print("done");
'''


def success(count, first, last):
    return {"kind": "success",
            "stdout": f'{count}\nValue{{text: "{first}"}}\nValue{{text: "{last}"}}\ndone\n'}


# Six bytes fit exactly. With zero arguments the first lookup is Missing,
# then the computed last index is negative. Each failure keeps prior output.
CASES = (
    ("empty-list", (), {"kind": "argument_failure", "code": "invalid-index",
                        "index": -1, "stdout": "0\nMissing{}\n"}),
    ("empty-value", ("",), success(1, "", "")),
    ("flag-like", ("--ssa", "--"), success(2, "--ssa", "--")),
    ("order", ("first", "a", "last"), success(3, "first", "last")),
    ("unicode", ("海", "e\u0301"), success(2, "海", "e\u0301")),
    ("exact", ("海海",), success(1, "海海", "海海")),
    ("too-long", ("ok", "海海!"), {"kind": "argument_failure", "code": "budget-exceeded",
                                 "index": 1, "stdout": '2\nValue{text: "ok"}\n'}),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    args = parser.parse_args()
    try:
        cases = [(name, {"program_args": argv}, spec) for name, argv, spec in CASES]
        check_standard_inputs(args.binary.resolve(), SOURCE, "std:env", "__cerune_arg_get(index)",
                              cases, limits=("--string-heap-limit", "6"))
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"FAIL program arguments: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
