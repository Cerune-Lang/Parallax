# Which iteration stopped?

[日本語](cerune-stateful-loops.md) · [Generator](../cerune/generate_loops.ceru) · [Runner](../scripts/cerune_loops.py)

```sh
python3 scripts/cerune_loops.py --with-ssa --verify-images --binary /path/to/cerune
```

All 36 cases run from both saved formats after the temporary source copy is removed. Compare output order and events with the source runs, including the seven cases that stop early.

The outer loop prints 1 and then 2. The inner loop continues once, evaluates `value + 1` and breaks. Inputs 254 and 255 stop at the same addition. Prior output and the decisions for `inner < 2` identify the iteration.

| Initial value | Printed values | Decisions | Result |
| --- | --- | --- | --- |
| 0 or 253 | 1 → 2 → final value | true → false → true → false | 2 or 255 |
| 254 | 1 → 2 | true → false → true → false | Overflow on the second addition |
| 255 | 1 | true → false | Overflow on the first addition |

## How the 36 cases are built

The Cerune generator emits version 1, count 30 and then five integers per case, one per line. The fields are mode, initial value and step (`i32`), rounds (0–8) and stop iteration (1–9). Modes 0 to 4 cover addition, multiplication, skipping even indices, breaking before the update and alternating addition with multiplication.

Python computes each intermediate value and line of output. The runner adds two alternating cases that overflow at different operations and the four nested cases above. The default checks exit status, output, error code and the location of the failing expression in HIR, MIR and VM. With `--with-ssa`, [eight variants](../README.en.md) compare results with tracing on and off, event order and stop sites. Follow the [security reporting process](../SECURITY.md) for sensitive findings.
