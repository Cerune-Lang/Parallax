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

Tested on Windows with [Cerune 8ebd2d91](https://github.com/Cerune-Lang/Cerune/commit/8ebd2d91d6cf490c107ed664ff100f5791b5aaee). Follow the [reporting instructions](../SECURITY.md) to investigate unpublished discrepancies privately.

## Replay fixed and dynamic arrays

Add `--verify-images` to run the 60 cases and then reuse all 40 one-dimensional inputs, 20 fixed arrays and 20 dynamic arrays. Print the three original elements and then the three copied elements, one per line. Printing a whole array requires a helper that the image formats cannot yet save. The writes and indices stay the same. Compare these per-element programs on all selected source routes and both saved images. An invalid index must still stop the program before division by zero on the right-hand side.
