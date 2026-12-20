#!/usr/bin/env python3
"""Convert bounded Parallax generator output into Paletta's single-program plans."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import cerune_flow
import cerune_generator
from differential import stop_span


DECODERS = {"arithmetic": cerune_generator.decode, "flow": cerune_flow.decode}
MAX_INPUT = 8192


def program_files(case):
    source = case.source().encode("utf-8")
    expected = case.oracle()
    entry = {
        "source": "program.ceru",
        "sha256": hashlib.sha256(source).hexdigest(),
        "images": True,
        "stdout": expected["stdout"],
    }
    if stop_span(source, expected) is not None:
        entry["stop"] = {"code": expected["code"], "expression": expected["expression"]}
    plan = {"schema": "paletta-plan-v1", "cases": {"program": entry}}
    return source, (json.dumps(plan, indent=2) + "\n").encode("utf-8")


def export(family, stream, destination):
    data = stream.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise ValueError(f"generator output exceeds {MAX_INPUT} bytes")
    cases = DECODERS[family](data.decode("ascii"))
    # Validate the complete batch before creating a directory.
    programs = [program_files(case) for case in cases]
    destination.mkdir(parents=True)
    for i, (source, plan) in enumerate(programs):
        # Paletta grants access to these two names in a single case directory.
        folder = destination / f"case-{i:02d}"
        folder.mkdir()
        with (folder / "program.ceru").open("xb") as f:
            f.write(source)
        with (folder / "plan.json").open("xb") as f:
            f.write(plan)
    return len(programs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=DECODERS)
    parser.add_argument("destination", type=Path, help="new directory for all plans")
    args = parser.parse_args()
    try:
        count = export(args.family, sys.stdin.buffer, args.destination)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Wrote {count} {args.family} plans to {args.destination}")


if __name__ == "__main__":
    main()
