#!/usr/bin/env python3
"""Distinguish stops at identical offsets in two files, including after replay."""
import argparse
import json
import re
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


OPTION_RATE = """import "std:option" as o;
pub fn rate(input: o::Option<i64>) -> i64 {
    n: i64 = match input {
        o::Option::<i64>::Some { value: k } => k,
        o::Option::<i64>::None {} => 2,
    };
    return 12 / n;
}
"""


BYTE_RATE = """import "std:bytes" as scan;
import "std:option" as opt;
pub fn rate(borrow record: [u8]) -> i64 {
    nul: [u8; 1] = [0];
    n: i64 = match scan::find(borrow record, borrow nul) {
        opt::Option::<i64>::Some { value: at } => at,
        opt::Option::<i64>::None {} => 0,
    };
    return 12 / n;
}
"""


def option(value):
    if value is None:
        return "opt::Option::<i64>::None {}"
    return f"opt::Option::<i64>::Some {{ value: {value} }}"


def write_sources(root, east, west, mode):
    (root / "Cerune.toml").write_bytes(MANIFEST.encode())
    rate = "pub fn rate(n: i64) -> i64 { return 12 / n; }\n"
    extra = setup = ""
    if mode == "large":
        # main + two stations with 2,047 local functions and one rate each.
        # Keep both source spans identical and call the last function (ID 4096).
        rate = "".join(f"fn sample{i}() -> void {{}}\n" for i in range(2047)) + rate
    elif mode in ("packed-vm", "packed-both"):
        # The string stays live across each assignment, so the compiler
        # emits cleanup helpers. All 34 functions fit in a 32 KiB module.
        repeats = 100 if mode == "packed-vm" else 102
        updates = "x=x+0+0;" * repeats
        rate = "".join(f'fn sub{i}()->void{{t:=concat("p","q");mut x:=1;{updates}}}'
                       for i in range(34)) + rate
    elif mode == "option":
        rate = OPTION_RATE
        east, west = option(east), option(west)
        extra = 'import "std:option" as opt;\n'
    elif mode == "slices":
        rate = "pub fn rate(borrow ns: [i64]) -> i64 { return 12 / ns[0]; }\n"
        # Each station sees just its own reading. A missing range check can
        # select a valid element from the backing array even on an empty slice.
        setup = "samples: [i64; 4] = [0, 3, 2, 0];\n    "
        east = f"borrow samples[1..{east}]"
        west = f"borrow samples[2..{west}]"
    elif mode == "bytes":
        rate = BYTE_RATE
        # The terminator immediately after a truncated record is outside the loan.
        setup = "samples: [u8; 8] = [0, 65, 66, 67, 0, 68, 69, 0];\n    "
        east = f"borrow samples[1..{east}]"
        west = f"borrow samples[5..{west}]"
    for station, label in (("east", "東"), ("west", "西")):
        module = root / "src" / station / "rate.ceru"
        module.parent.mkdir(parents=True)
        module.write_bytes((f"// {label}\n" + rate).replace("\n", "\r\n").encode())
    main = f"""import "east/rate.ceru" as east;
import "west/rate.ceru" as west;
{extra}
fn main() -> void {{
    print("計測");
    {setup}print(east::rate({east}) + west::rate({west}));
}}
"""
    (root / "src/main.ceru").write_bytes(main.encode())


def check_last_station(path, route):
    functions = json.loads(path.read_bytes())["functions"]
    if len(functions) != 4097:
        raise ValueError("expected 4,097 functions including main")
    west = functions[-1]
    if route == "ir":
        if west["signature"]["id"] != 4096:
            raise ValueError("unexpected function ID for the west station")
        west = west["signature"]
    if west["name"] != "module_3_rate":
        raise ValueError("function 4096 must be the west station's rate")


def check_station_rows(path, route, mode):
    image = json.loads(path.read_bytes())
    packed = route == "vm" or mode == "packed-both"
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError(f"{mode}: saved {route} exceeds 8 MiB")
    if route == "ir":
        expected = "borrow,id,name,ty,span" if packed else None
        if image.get("parameter_fields") != expected:
            raise ValueError(f"{mode}: unexpected IR parameter fields")
    elif image.get("slot_fields") != "name,ty,borrowed,mutable":
        raise ValueError(f"{mode}: unexpected VM slot fields")
    # Check the actual parameters used by the two divisions, including
    # the west operand that makes one run stop.
    stations = {"module_2_rate", "module_3_rate"}
    for function in image["functions"]:
        signature = function["signature"] if route == "ir" else function
        if signature["name"] not in stations:
            continue
        stations.remove(signature["name"])
        if route == "vm":
            good = function["body"]["slots"][0] == ["n", "i64", False, False]
        elif packed:
            param = signature["parameters"][0]
            good = param[0] is None and param[2:4] == ["n", "i64"]
        else:
            binding = signature["parameters"][0]["binding"]
            good = binding["name"] == "n" and binding["ty"] == "i64"
        if not good:
            raise ValueError(f"{mode}: unexpected {route} operand in {signature['name']}")
    if stations:
        raise ValueError(f"{mode}: missing station in {route}")


def check_bundled_image(path, root):
    image = json.loads(path.read_bytes())
    files = [(f["id"], f["name"], f.get("standard_version")) for f in image["imports"]]
    if files != [(2, "src/east/rate.ceru", None), (3, "std:option", 1),
                 (4, "src/west/rate.ceru", None)]:
        raise ValueError("expected a single bundled source between the two stations")
    origin, = image["generic_origins"]
    definition = origin["definition"]
    text = image["imports"][1]["text"].encode()
    declaration = text[definition["start"]:definition["end"]]
    expected_declaration = b"enum Option<T> { None, Some { value: T } }"
    if definition["file"] != 3 or declaration != expected_declaration:
        raise ValueError("wrong bundled Option declaration")

    # Compute byte ranges independently in the original files, including CRLF and 東/西.
    expected = []
    for file_id, name in [(1, "src/main.ceru"), (2, "src/east/rate.ceru"), (4, "src/west/rate.ceru")]:
        source = (root / name).read_bytes()
        for match in re.finditer(rb"(?:opt|o)::Option(?:<i64>|::<i64>::(?:Some|None))", source):
            expected.append((file_id, *match.span()))
    sites = [call["span"] for call in origin["calls"]]
    actual = [(s["file"], s["start"], s["end"]) for s in sites]
    if len(expected) != 8 or sorted(actual) != expected:
        raise ValueError("wrong uses of the shared Option type")


def expected_result(root, mode, expected_file, west):
    if not expected_file:
        return dict(kind="success", stdout="計測\n10\n"), None
    spec = dict(kind="failure", stdout="計測\n")
    if expected_file == 1:
        start = 5 if mode == "bytes" else 2
        spec.update(code="array-range-out-of-bounds", expression=f"borrow samples[{start}..{west}]")
        return spec, stop_span((root / "src/main.ceru").read_bytes(), spec)
    if mode == "slices":
        spec.update(code="array-index-out-of-bounds", expression="ns[0]")
    else:
        spec.update(code="division-by-zero", expression="12 / n")
    span = stop_span((root / "src/east/rate.ceru").read_bytes(), spec)
    if stop_span((root / "src/west/rate.ceru").read_bytes(), spec) != span:
        raise ValueError("the two stop expressions must have identical byte ranges")
    return spec, span


def check_project(binary, east, west, expected_file, *, mode="scalar"):
    with tempfile.TemporaryDirectory(prefix="parallax-images-") as output:
        images = {route: Path(output) / f"{route}.json" for route in ("ir", "vm")}
        with tempfile.TemporaryDirectory(prefix="parallax-sources-") as folder:
            root = Path(folder)
            write_sources(root, east, west, mode)
            args = ["read", "--manifest", root / "Cerune.toml", "--allow-read", root]
            spec, span = expected_result(root, mode, expected_file, west)
            if mode in ("large", "packed-vm", "packed-both"):
                spec["calls"] = ["main", "module_2_rate", "module_3_rate"]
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
                if mode == "option":
                    check_bundled_image(path, root)
                elif mode == "large":
                    check_last_station(path, route)
                elif mode in ("packed-vm", "packed-both"):
                    check_station_rows(path, route, mode)
        # Only the saved programs remain. The two source directories are gone.
        for route, path in images.items():
            events = checked_run([binary, "run-image", route, path], spec, 10, span,
                                 trace=True, file_id=expected_file)
            if events != reference:
                raise ValueError(f"saved {route} events differ from HIR")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--near-limit", action="store_true",
                        help="run only the two 8 MiB image comparisons")
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    if args.near_limit:
        for mode, west, file_id in [("packed-vm", 2, 0), ("packed-both", 0, 3)]:
            check_project(binary, 3, west, file_id, mode=mode)
            print(f"PASS {mode} across {len(ROUTES)} routes and two saved programs")
        return
    # Both divisors are zero in the first case. Left-to-right evaluation stops in east.
    for east, west, expected_file in [(0, 0, 2), (3, 0, 3), (3, 2, 0)]:
        check_project(binary, east, west, expected_file)
        print(f"PASS east={east} west={west} across {len(ROUTES)} routes and two saved programs")
    for west, expected_file in [(0, 3), (2, 0)]:
        check_project(binary, 3, west, expected_file, mode="large")
        print(f"PASS west function 4096, n={west} across {len(ROUTES)} routes and two saved programs")
    # The first station now loads std:option (file 3). The west file moves to 4.
    for east, west, expected_file in [(0, 0, 2), (3, 0, 4), (3, None, 0)]:
        check_project(binary, east, west, expected_file, mode="option")
        print(f"PASS std:option east={east} west={west} across {len(ROUTES)} routes and two saved programs")
    # Empty windows reach the station. An invalid end stops in the caller.
    for east, west, expected_file in [(1, 2, 2), (2, 2, 3), (2, 5, 1), (1, 5, 2), (2, 3, 0)]:
        check_project(binary, east, west, expected_file, mode="slices")
        print(f"PASS samples[1..{east}], [2..{west}] across {len(ROUTES)} routes and two saved programs")
    # East imports std:bytes (3), which imports std:option (4). Both are shared.
    for east, west, expected_file in [(4, 7, 2), (5, 7, 5), (5, 9, 1), (4, 9, 2), (5, 8, 0)]:
        check_project(binary, east, west, expected_file, mode="bytes")
        print(f"PASS bytes[1..{east}], [5..{west}] across {len(ROUTES)} routes and two saved programs")


if __name__ == "__main__":
    main()
