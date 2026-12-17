# Where does an indexed assignment stop?

[日本語](cerune-arrays.md)

[Cerune](https://github.com/Cerune-Lang/Cerune/blob/80eb6e72/docs/reference/language.en.md#L385) evaluates indices from left to right and checks each immediately. In this example each function prints its name on entry. After printing, `rhs()` evaluates `1 / 0`.

```ceru
matrix[row()][column()] = rhs();
```

| One row and three columns | Names printed before the stop | Reported expression |
| --- | --- | --- |
| Both indices out of range | `row` | `[row()]` |
| Row zero, column out of range | `row` → `column` | `[column()]` |
| Both indices in range | `row` → `column` → `rhs` | `1 / 0` |

Both index failures report `array-index-out-of-bounds`. Checking the site and output catches an implementation that incorrectly proceeds to the column. For a read of `original[3]`, the diagnostic points to the full expression. For a write it points to `[3]`.

## Reproduce all 60 cases

```sh
python3 scripts/cerune_arrays.py --binary /path/to/cerune --with-ssa
```

The [generator](../cerune/generate_arrays.ceru) produces 32 inputs from a fixed seed. Protocol version 1 starts with the version and count, followed by seven integers per case covering array kind, mode, three values, replacement and index. Both fixed and dynamic arrays exercise independent copies, reads and writes.

The [checker](../scripts/cerune_arrays.py) reuses the same inputs for eight writes where a bad index competes with division by zero, and 20 two-dimensional cases from the table. Python computes the expected output, reason and source expression.

By default the checker runs HIR, MIR and VM. With `--with-ssa` it also runs the original SSA and four individual optimizations. All eight variants compare results with and without tracing, event histories, reported node IDs and the UTF-8 byte range of the expected expression.

Tested on Windows with [Cerune ceab7599](https://github.com/Cerune-Lang/Cerune/commit/ceab7599b16b861fc986a7242d2c39aa31857344). Follow the [reporting instructions](../SECURITY.md) to investigate unpublished discrepancies privately.

## Replay fixed and dynamic arrays

With `--verify-images` each of the 40 one-dimensional cases (20 fixed and 20 dynamic) runs twice. Compare the selected source routes with saved IR and saved VM for each form.

| Output | Example after writing 44 to the second element of the original |
| --- | --- |
| Whole arrays | Two lines, `[1, 44, 3]` and `[1, 2, 3]` |
| Individual elements | 1, 44, 3, 1, 2, 3 on six lines |

An invalid index must stop the write before division by zero on the right-hand side, with the same stop site and prior output. For the 20 matrix writes, the test also removes the temporary source copy and replays the saved IR and VM. An invalid row prints only `row`. An invalid column prints through `column`. Two valid indices reach `rhs` and stop at division by zero. The 100 replays per format (40 cases × 2 output forms + 20 matrix writes) check stop reasons, locations, prior output and event history.
