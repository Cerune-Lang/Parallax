#!/usr/bin/env python3
"""Distinguish stops at identical offsets in two files, including after replay."""
import argparse
from pathlib import Path
import tempfile

from differential import PASSES, checked_run, execute, stop_span

MANIFEST = """schema = 1
[project]
name = "stations"
[sources]
roots = ["src"]
[targets.read]
kind = "application"
entry = "src/main.ceru"
"""
ROUTES = ("hir", "mir", "ssa", "vm", *PASSES)


def write_sources(root, east, west):
    (root / "Cerune.toml").write_bytes(MANIFEST.encode())
    for station, label in (("east", "東"), ("west", "西")):
        module = root / "src" / station / "rate.ceru"
        module.parent.mkdir(parents=True)
        module.write_bytes((f"// {label}\r\n"
                            "pub fn rate(n: i64) -> i64 { return 12 / n; }\r\n").encode())
    main = f"""import "east/rate.ceru" as east;
import "west/rate.ceru" as west;

fn main() -> void {{
    print("計測");
    print(east::rate({east}) + west::rate({west}));
}}
"""
    (root / "src/main.ceru").write_bytes(main.encode())


def check_project(binary, east, west, expected_file):
    with tempfile.TemporaryDirectory(prefix="parallax-images-") as output:
        images = {route: Path(output) / f"{route}.json" for route in ("ir", "vm")}
        with tempfile.TemporaryDirectory(prefix="parallax-sources-") as folder:
            root = Path(folder)
            write_sources(root, east, west)
            args = ["read", "--manifest", root / "Cerune.toml", "--allow-read", root]
            if expected_file:
                spec = dict(kind="failure", code="division-by-zero", stdout="計測\n",
                            expression="12 / n")
                span = stop_span((root / "src/east/rate.ceru").read_bytes(), spec)
                if stop_span((root / "src/west/rate.ceru").read_bytes(), spec) != span:
                    raise ValueError("the two stop expressions must have identical byte ranges")
            else:
                spec, span = dict(kind="success", stdout="計測\n10\n"), None
            reference = None
            for route in ROUTES:
                events = checked_run([binary, "project", "run", *args, "--route", route],
                                     spec, 10, span, trace=True, file_id=expected_file)
                if reference is None:
                    reference = events
                elif events != reference:
                    raise ValueError(f"{route} events differ from HIR")
            for route, path in images.items():
                result = execute([binary, "project", "build", route, *args,
                                  "--include-sources", "-o", path], 10)
                if result.returncode or result.stdout or result.stderr or not path.is_file():
                    raise ValueError(f"project build {route} failed (exit {result.returncode})")
        # Only the saved programs remain. The two source directories are gone.
        for route, path in images.items():
            events = checked_run([binary, "run-image", route, path], spec, 10, span,
                                 trace=True, file_id=expected_file)
            if events != reference:
                raise ValueError(f"saved {route} events differ from HIR")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    # Both divisors are zero in the first case. Left-to-right evaluation stops in east.
    for east, west, expected_file in [(0, 0, 2), (3, 0, 3), (3, 2, 0)]:
        check_project(binary, east, west, expected_file)
        print(f"PASS east={east} west={west} across {len(ROUTES)} routes and two saved programs")


if __name__ == "__main__":
    main()
