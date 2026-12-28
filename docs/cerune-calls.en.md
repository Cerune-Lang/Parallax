# Which argument failed?

[日本語](cerune-calls.md) · [Generator](../cerune/generate_calls.ceru) · [Runner](../scripts/cerune_calls.py)

```sh
python3 scripts/cerune_calls.py --with-ssa --verify-images --binary /path/to/cerune
```

Both saved images must preserve argument order and stop sites for all 20 call cases, including array copies and string concatenation. For instance, `label("call", 3)` prints `3` inside the function and the caller prints the result `call!`.

Both versions of `add(first(x), second(0))` print the same text and number before division by zero. The call order and byte range identify the last expression evaluated.

| x | Calls | Failing expression |
| --- | --- | --- |
| 0 | first | `11 / n` |
| 1 | first → second | `22 / n` |

Both stop before entering `add`. Python predicts the calls and the failing expression independently. The runner counts UTF-8 bytes from the start of the file, including line endings.

## How the 20 cases are built

The Cerune generator writes version 1, count 16 and then `mode`, `a` and `b` for each case, one integer per line. Each mode occurs twice with operands in −40 to 40. Modes 3 and 6 use each of 0 and 1 for `b`.

| Mode | What to check |
| --- | --- |
| 0, 1 | Direct and nested calls |
| 2, 3 | Left-to-right argument evaluation and early value return |
| 4, 5 | Original array after copying and updating, string arguments and returns |
| 6, 7 | Early void return and failure after printing the first argument |

Each mode 7 input also runs the two variants above. The default checks exit status, output, error code and the location of the failing expression in HIR, MIR, SSA and VM. With `--with-ssa`, four individual SSA passes bring the total to [eight variants](../README.en.md). The runner compares results with tracing on and off, event order and stop sites. These tests cover nonrecursive calls. Follow the [security reporting process](../SECURITY.md) for sensitive findings.
