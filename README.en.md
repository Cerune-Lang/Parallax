# Parallax

[日本語](README.md) | English

Parallax checks [Cerune](https://github.com/Cerune-Lang/Cerune) programs against independent expectations. For example, [this loop](cases/stop_after_loop.ceru) contains two divisions by zero. It should print `0`, `1` and `計測` on successive lines, then stop at [the expected expression](cases/stop_after_loop.json) `12 / (limit - count)`.

In the [priority example](cases/unused_priority.ceru), the caller still needs the low two bits when verbose output is off. The [addition example](cases/unused_comparison_stop.ceru) must still stop on `255 + 1`. Include the parentheses in `expression` when the [Cerune parser](https://github.com/Cerune-Lang/Cerune/blob/507696a5099eb38dafe5d8c07a48bfb7301be9f6/src/parser.rs#L1828-L1837) includes them in the span.

In [choose](cases/choose.ceru), inputs 128 and 254 both skip `value + 128`. Input 128 returns 130 and 254 stops at `value + 2`. We use the [same function as Lean and K](https://github.com/Cerune-Lang/Cerune/blob/80eb6e72/experiments/lean/branch.ceru) to check the [stop site and prior output](cases/choose.json).

## Run the checks

Use the Cerune CLI and Python 3.10 or newer. GitHub Actions builds Cerune from `master`.

```sh
python3 scripts/differential.py --binary /path/to/cerune --cases cases
python3 scripts/differential.py --binary /path/to/cerune --cases cases --verify-ssa --verify-images
```

| Command | What it checks |
| --- | --- |
| Default | Exit code, stdout and stop reason on HIR, MIR and VM |
| `--verify-ssa` | Adds unmodified SSA and four individual passes for constant folding, copy elimination, conditional constant propagation and loop-invariant code motion. Checks tracing and compares events across all eight runs |
| `--verify-images` | Checks output, diagnostics, tracing and events on the three default routes and the saved IR and VM programs. Combine with `--verify-ssa` for eight source runs and two saved programs. |

[Cerune development build](https://github.com/Cerune-Lang/Cerune/commit/6ab3146ba9cb7d7e7f99824d94b8f981b8e24169) can save nine of the ten cases as IR and VM images. The test deletes its temporary source copy before running `run-image`. Each image contains the full source. Use fixtures suitable for publication.

The [array case](cases/array_out_of_bounds.json) prints `before` and stops at `values[1]` on source runs. Both builders currently reject the array type. The test requires exit code 1, the exact reason recorded in `image_error`, empty stdout and no output file. When images support arrays, remove that field to verify the stop site on replay too.

Pair each `.ceru` in `cases/` with an `.expected` file for successful stdout or a `.json` result. For a stop, use `kind` set to `failure`, the expected `code` and the `stdout` produced before the stop.

Use either verification option on single-file cases without external writes or network calls. It executes each route twice to check that tracing preserves exit code, output and diagnostics. For a stop, put the failing expression in `expression`. Its exact UTF-8 bytes must occur once in the file. Both the diagnostic and final stop event must point to that span. Traces are compared in temporary directories.

[Sixty array cases](docs/cerune-arrays.en.md) check which row, column and right-hand calls ran before the stop.

[Seeded arithmetic, expression and branch checks](docs/seeded-testing.md) reduce operands while preserving errors in the reported stop location. [Twenty call cases](docs/cerune-calls.en.md) check which argument failed. [Thirty-six loop cases](docs/cerune-stateful-loops.en.md) check which iteration stopped. Coverage of generated backends and safety evaluation remain open.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before contributing. Reproduction research belongs in [Fracta](https://github.com/Cerune-Lang/Fracta). No license has been selected yet.
