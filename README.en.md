# Parallax

[日本語](README.md) | English

Parallax checks [Cerune](https://github.com/Cerune-Lang/Cerune) programs against independent expectations. For example, [this loop](cases/stop_after_loop.ceru) contains two divisions by zero. It should print `0`, `1` and `計測` on successive lines, then stop at [the expected expression](cases/stop_after_loop.json) `12 / (limit - count)`.

In the [priority example](cases/unused_priority.ceru), the caller still needs the low two bits when verbose output is off. The [addition example](cases/unused_comparison_stop.ceru) must still stop on `255 + 1`. Include the parentheses in `expression` when the [Cerune parser](https://github.com/Cerune-Lang/Cerune/blob/507696a5099eb38dafe5d8c07a48bfb7301be9f6/src/parser.rs#L1828-L1837) includes them in the span.

In [choose](cases/choose.ceru), inputs 128 and 254 both skip `value + 128`. Input 128 returns 130 and 254 stops at `value + 2`. We use the [same function as Lean and K](https://github.com/Cerune-Lang/Cerune/blob/80eb6e72/experiments/lean/branch.ceru) to check the [stop site and prior output](cases/choose.json).

## Run the checks

Use the Cerune CLI and Python 3.10 or newer. GitHub Actions builds Cerune from `master`.

Run the commands below on Windows 10 or later or on Linux with `/usr/bin/prlimit` (including WSL 2). [Time and memory limits](docs/seeded-testing.md#execution-limits) apply each time Parallax runs a generator, executes source, saves a program or replays it.

```sh
python3 scripts/differential.py --binary /path/to/cerune --cases cases
python3 scripts/differential.py --binary /path/to/cerune --cases cases --verify-ssa --verify-images
python3 scripts/differential.py --binary /path/to/cerune --cases cases/enum_arrays --verify-ssa --verify-images
python3 scripts/differential.py --binary /path/to/cerune --cases modules --verify-ssa --verify-images
python3 scripts/utf8_slices.py --binary /path/to/cerune --verify-images
python3 scripts/line_input.py --binary /path/to/cerune
python3 scripts/arguments.py --binary /path/to/cerune
python3 scripts/project_images.py --binary /path/to/cerune
python3 scripts/project_files.py --binary /path/to/cerune
```

The [enum cases](cases/enum_arrays) distinguish a missing section from a section with zero bytes. The [copy example](cases/enum_arrays/copy.ceru) prints `7, 6, 9, 6` in order. The copy still yields 6 after each reassignment of the original variable. The [empty section](cases/enum_arrays/empty.ceru) prints 7 for `Missing`, then stops at `bytes[0]` for `Bytes`.

The [two-array example](cases/enum_arrays/sections.ceru) reads index 2 from the offsets, then finds 7 in the bytes. A copy made while the section held an error retains `no data`.

With a compiler that includes [Cerune #640](https://github.com/Cerune-Lang/Cerune/pull/640), compare eight source runs and two replays from saved IR and VM files. Parallax removes the temporary source before replay and compares output, stop reason, location and event history.

[Copy two files](cerune/copy_pair.ceru) saves `00 FF 0D 0A` before copying a UTF-8 note. Try [five cases](scripts/project_files.py) with [Cerune #636](https://github.com/Cerune-Lang/Cerune/pull/636) or later. If the second copy stops due to an existing file, denied name, size limit or invalid UTF-8, the first four bytes and `saved` output must survive. Each run uses a fresh directory. Compare eight source routes and both images with tracing on and off.

[Replay generated cases with Paletta](docs/paletta.en.md) to compare six routes and reproduce the records for 12 arithmetic and 24 short-circuit cases.

The [argument check](scripts/arguments.py) uses [Cerune #634](https://github.com/Cerune-Lang/Cerune/pull/634) or later. It reads the first and last arguments in seven cases. With no arguments it prints `Missing{}` before looking up index `-1`. A six-byte string fits the configured heap limit. Seven bytes stop at the lookup. Compare the exit status, prior output, argument index, location in `std:env` and trace across eight source runs and both saved programs.

[Compare 25 argument lists](scripts/compiled_arguments.py) by adding six list inputs and twelve seed inputs from Cerune’s `examples/arguments` to the seven first/last checks. The [list example](https://github.com/Cerune-Lang/Cerune/blob/master/examples/arguments/list.ceru) accepts the six bytes in `海海` and refuses `海海!` before execution. HIR and saved IR/VM must agree with and without tracing, including the complete event sequence. C, LLVM, ASM and Object executables must match the exit code, every stdout byte and the diagnostic.

```sh
python3 scripts/compiled_arguments.py --binary /path/to/cerune --cerune-root /path/to/Cerune --clang /path/to/clang
```

Use a Cerune checkout matching the compiler. Add `--qbe /path/to/qbe` for QBE 1.3 on Linux x86-64 or `--node C:/path/node.exe --wat2wasm-js C:/path/wabt/bin/wat2wasm` for WAT on Windows x64. Each result line lists the routes checked. The comparison accepts a final CRLF in place of LF on Windows native diagnostics. Each command has a 25-second timeout.

The [line input check](scripts/line_input.py) uses [Cerune #630](https://github.com/Cerune-Lang/Cerune/pull/630) or later and fixed test bytes. For example, `abcde` followed by CRLF consumes seven bytes and stops at a six-byte limit. Eight source runs and two saved programs must agree on prior output, stop reason, consumption, position in `std:io` and event history.

The [UTF-8 comparison](scripts/utf8_slices.py) visits 223 ranges, including empty ones, in five inputs with Japanese text, emoji, embedded NUL and malformed sequences. It compares the decoded text or the first error offset with Python’s strict decoder. With `--verify-images`, the development compiler saves each case as IR and VM images. Replay checks output and event history after removing the temporary source.

The [standard module examples](modules) run in eight source configurations and replay from saved IR and VM images. In the [range test](modules/utf8_parent.ceru), a truncated 水 returns `Invalid{offset: 1}` and execution prints `after`. The next call stops when its end index exceeds the borrowed range by one byte, even though the backing array has room. The [expected result](modules/utf8_parent.json) sets `file_id` to `1` for the entry file with imports. It defaults to `0` for a standalone source. Replay checks the same file number and stop location.

| Command | What it checks |
| --- | --- |
| Default | Exit code, stdout and stop reason on HIR, MIR and VM. With `expression`, check the file number and byte span and compare node IDs across all three routes. |
| `--verify-ssa` | Adds unmodified SSA and four individual passes for constant folding, copy elimination, conditional constant propagation and loop-invariant code motion. Checks tracing and compares events across all eight runs |
| `--verify-images` | Checks output, diagnostics, tracing and events on the three default routes and the saved IR and VM programs. Combine with `--verify-ssa` for eight source runs and two saved programs. |

Parallax checks each route against the expected result and compares node IDs or event histories with the first passing route. With `--verify-images`, it checks both saved programs even if every source run fails.

The suite saves every program in `cases` as IR and VM images, removes the temporary source copy and runs both images with `run-image`. Each image contains the full source. Use fixtures suitable for publication.

### Checking byte positions

- [Read positions](cases/read_positions.ceru) exercises [Cerune’s file read arithmetic](https://github.com/Cerune-Lang/Cerune/pull/612) with a pure function. After a five-byte read, the next byte goes to slot 5. After 8,193 bytes the next request probes for EOF. In the [expected output](cases/read_positions.expected), `0` is the last slot’s offset and `-1` means there is no byte to store.
- [The COFF example](modules/coff_field.ceru) borrows an 18-byte [Symnexa](https://github.com/Cerune-Lang/Symnexa/pull/17) record with one extra byte on each side. The four bytes following the eight-character name give `2147483649`. If the borrowed range ends one byte early, the function returns `-1` even though the parent array still contains the missing byte.

[The conditional reading](cases/conditional_reading.ceru) tests the order of `enabled && positive(Reading { value: 12 / divisor }) && visible`. The first call skips division by zero because `enabled` is false. The last call stops at `12 / divisor` before checking `visible`. The [expected output](cases/conditional_reading.json) up to that point is `4`, `6`, then `shown`.

In the [generic call example](cases/generic_quotient.ceru), `first(values)` and `first::<i64, 2>(values)` call the same specialization. The program prints `9` once and stops at `numerator / denominator` inside `quotient`. [Replaying either image](https://github.com/Cerune-Lang/Cerune/pull/591) must preserve [the order of all three calls and the stop site](cases/generic_quotient.json).

In the [array of readings](cases/record_array_index.ceru), the first entry changes from `空` (3) to `風` (9) after a copy. The copy keeps the original name, including its trailing NUL, CR and LF. A third call to `lookup` uses `COUNT` as an index. [The expected trace](cases/record_array_index.json) ends at `entries[index]` because the only valid indices are 0 and 1.

In the [append case](cases/reserved_samples.ceru), the first push returns `false` because the array is full. Reserving two entries makes the retry return `true`. Changing the first reading from 3 to 5 leaves the copy with just its original entry. After printing both arrays, the program [stops on the second entry](cases/reserved_samples.json) at `snapshot[1]`. Cerune v0.12.0 runs all eight source routes. Saved IR and VM replay requires [Cerune #621](https://github.com/Cerune-Lang/Cerune/pull/621) or later.

The [wind example](cases/station_fields.ceru) joins strings to build a station name (北浜) and a wind direction (北東), then copies the morning record. Updating just the direction to 南西 leaves 北東 in the copy. Its UTF-8 representation has six bytes. The valid indices are 0 through 5. Reading index 6 stops at the [expected expression](cases/station_fields.json). Use v0.12.0 to compare source runs and [Cerune #622](https://github.com/Cerune-Lang/Cerune/pull/622) or later to replay saved IR and VM images.

The [tide example](cases/tide_readings.ceru) copies a station name and its array of readings. After the second reading at 北浜 changes from 96 to 151, the copy still holds 96. Reading a third value stops at the [expected expression](cases/tide_readings.json). Use v0.12.0 for the source runs and [Cerune #623](https://github.com/Cerune-Lang/Cerune/pull/623) or later for saved IR and VM runs.

The [counter rollover case](cases/rollover.ceru) uses a computed array length to hold the last two `u64` values and zero. Adding one to the maximum with `wrapping_add` produces zero. After printing all three values, ordinary addition [must stop](cases/rollover.json) at `samples[1] + 1u64`. Cerune v0.12.0 supports the eight runs from source. Replaying this example with `--verify-images` requires [Cerune #620](https://github.com/Cerune-Lang/Cerune/pull/620) or later.

[Copying a reading](cases/record_copy.ceru) replaces an array inside a report and checks that the original still contains `[2, 3]`. [Updating a position](cases/record_order.ceru) declares `x, y` and supplies values in the order `y, x`. The expected output is `base` followed by `y`, then integer overflow in the addition for `y`. Evaluating `x` first would cause division by zero.

[Classifying a reading](cases/enum_match.ceru) uses `concat` to print the station name. It skips the guard for a missing sample and calls it once each for 7 and -1. [Checking a ratio](cases/enum_guard.ceru) has two divisions by zero. It must print `unknown` and `0` in order, then stop at `12 / divisor` inside the guard.

[Field evaluation order](cases/default_order.ceru) checks that explicit values 4 and 2 run before defaults 1 and 3. Updating the copy evaluates only 8. [Stopping in a default](cases/default_stop.ceru) checks short-circuiting first, then expects `false`, `explicit` and `default` followed by division by zero at `60 / divisor()`.

The [project test](scripts/project_images.py) uses [multi-file images in Cerune](https://github.com/Cerune-Lang/Cerune/pull/578). Two stations each have a `rate.ceru` with `12 / n` at the same byte offset. If both arguments are zero, evaluation stops in the east file (2) first. If only the west argument is zero, it stops in the west file (3). Both print `計測` before they stop. The test checks the file ID on all eight source runs and on saved IR and VM programs after deleting the sources.

Two cases require a build with [Cerune #714](https://github.com/Cerune-Lang/Cerune/pull/714). Adding 2,047 local functions per station gives the west calculation ID 4096. With east fixed at 3, west set to 2 gives a total of 10. Setting west to 0 stops at the west expression. Both replays must preserve the call order and output.

With a development build that includes [Cerune #716](https://github.com/Cerune-Lang/Cerune/pull/716), select two projects close to the 8 MiB limit.

```sh
python3 scripts/project_images.py --binary /path/to/cerune --near-limit
```

Each station declares 34 functions that keep a string alive across integer assignments. At 100 assignments, the VM writes the slot field names once. At 102, the IR also writes its parameter field names once. The first program prints a total of 10. The second stops at the west station’s `12 / n`. The test checks the saved `n` operands and compares call order, output and stop location after the source files are gone.

Three more cases use [bundled imports](https://github.com/Cerune-Lang/Cerune/pull/626). The east station imports `std:option`, giving the declaration file ID 3 and the west station ID 4. We check all eight recorded uses of the type against byte ranges counted in the original files. Two zeroes stop in the east. A zero only in the west stops there. When the west station receives `None`, it uses 2, giving `12 / 3 + 12 / 2` or 10.

[Five slice cases](https://github.com/Cerune-Lang/Cerune/pull/627) lend parts of `[0, 3, 2, 0]` to both stations. Passing `[1..2]` east and `[2..3]` west gives 10. An empty slice stops at the station's `ns[0]`. A west end of 5 stops in the caller. When both errors are possible, the empty east slice stops execution first. Every failure prints just `計測`.

[Five NUL-delimited cases](https://github.com/Cerune-Lang/Cerune/pull/628) share `std:bytes` and `std:option` between stations. The NUL after `ABC` is at offset 3 in the east slice. The one after `DE` is at offset 2 in the west slice. Shortening a slice by one byte gives `None`. The example then uses zero for `n` and stops at `12 / n` in file 2 (east) or 5 (west). A west end past the array stops in the caller (file 1) only if the east calculation succeeds.

The [string copy case](cases/retained_text.ceru) joins `a` and `桜`, makes a copy, then reassigns and prints `a桜!`. The copy still holds only the four bytes of `a桜`, so [reading index 4](cases/retained_text.json) stops execution.

In the [iteration example](cases/array_iteration.ceru), the first iteration changes the last price from 80 to 90 and `continue` skips 250. The loop reads a snapshot, so the total is 120 + 80 = 200. Reading the original array after the loop yields 90.

The [array case](cases/array_out_of_bounds.json) must print `before` and stop at `values[1]` on every source route and both saved programs. A different stop site, reason or prior output fails the test.

In the [last slot case](cases/last_slot.ceru), reserving one slot after two leaves the capacity at two. The inner push takes the last slot, so the outer push returns `false`. In the [full array case](cases/full_array_item.ceru), the item is evaluated even when the array is full. The program prints `false` once and stops at `12 / 0`.

Pair each `.ceru` in `cases/` with an `.expected` file for successful stdout or a `.json` result. For a stop, use `kind` set to `failure`, the expected `code` and the `stdout` produced before the stop.

Use either verification option on single-file cases without external writes or network calls. It executes each route twice to check that tracing preserves exit code, output and diagnostics. For a stop, put the failing expression in `expression`. Its exact UTF-8 bytes must occur once in the file. Both the diagnostic and final stop event must point to that span. Traces are compared in temporary directories.

CI also generates these inputs in Cerune and checks them with `--with-ssa --verify-images`. Python computes the expected value and the first expression that should stop.

| Inputs | Cases | What to check |
| --- | ---: | --- |
| [Arithmetic](docs/cerune-generator.md) | 12 | Signed integer results |
| [Nested expressions](docs/cerune-nested-generation.md) | 16 | Overflow in the inner expression and division by zero in either expression |
| [Short circuits](docs/cerune-control-flow.md) | 24 | Whether the guards skip the right operand or stop at its division by zero |
| [Integer conversions](cerune/generate_conversions.ceru) | 164 | Check both ends of the shared range for all 64 pairs of eight integer types. In 100 cases one step out of range, check the stop location and prior output. |

Run the [conversion checks](scripts/cerune_conversions.py) with `python3 scripts/cerune_conversions.py --binary /path/to/cerune --with-ssa --verify-images`. For example, converting `i64` to `u8` prints 0 and 255. For −1 and 256, both `u8(value)` and `convert<u8>(value)` must stop at the conversion. Replay requires [Cerune #624](https://github.com/Cerune-Lang/Cerune/pull/624) or later.

The [fixed string array](cases/label_update.ceru) changes the original and prints the copy’s 「火曜」 followed by the original’s 「月曜日」. The [dynamic array](cases/sky_copy.ceru) prints 「青空」 and 「雲」, then stops at the attempt to read a second element from the copy.

[Sixty array cases](docs/cerune-arrays.en.md) check which row, column and right-hand calls ran before the stop. For all 40 one-dimensional cases, we compare source execution and saved IR and VM with both whole-array and per-element output. The other 20 replay matrix writes and check whether they stop at the row, column or right-hand side. Six more cases read the same index from the updated array and its copy after appending a fourth reading.

[Seeded arithmetic, expression and branch checks](docs/seeded-testing.md) reduce operands while preserving errors in the reported stop location. [Twenty call cases](docs/cerune-calls.en.md) check which argument failed. [Thirty-six loop cases](docs/cerune-stateful-loops.en.md) check which iteration stopped. Coverage of generated backends and safety evaluation remain open.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before contributing. Reproduction research belongs in [Fracta](https://github.com/Cerune-Lang/Fracta). No license has been selected yet.
