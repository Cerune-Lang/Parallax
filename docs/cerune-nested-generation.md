# Cerune-authored nested test generation / Cerune製の入れ子式生成

`cerune/generate_nested.ceru` uses a fixed seed and bounded arithmetic to emit **16 nested i32 arithmetic expressions** as a versioned line protocol. Each group of four starts with an inner overflow, an inner division by zero and an outer division by zero. The fourth case uses the generated values.

The Python adapter `scripts/cerune_nested.py` validates the protocol, constructs the nested expression using the existing `ExpressionCase`, and checks IR/MIR/VM against its **independent Python oracle**.

```sh
python3 scripts/cerune_nested.py --binary /path/to/cerune --with-ssa --verify-images --generator cerune/generate_nested.ceru
```

Protocol v1: first line `1`, second line `16`, then five decimal lines per case: left operand, right operand, tail operand, inner operation ID and outer operation ID. IDs are 0:+, 1:-, 2:*, 3:/, representing `((left op right) op tail)`.

Python manages temporary files and subprocesses. Review unexpected discrepancies privately using [the reporting instructions](../SECURITY.md).

[The first failing expression](seeded-testing.md) determines the expected byte range. `--with-ssa` runs all eight source variants. Add `--verify-images` to compare output, diagnostics and event order after loading IR and VM images.

[最初に停止する式](seeded-testing.md)のバイト範囲を検査します。`--with-ssa` でソースから 8 通りを試せます。`--verify-images` を加えると保存した IR・VM でも出力、診断、イベントの順序を照合します。

Cerune で入れ子の式を 16 例作り、Python で期待値を計算します。4 例ごとに、内側の桁あふれ、内側のゼロ除算、外側のゼロ除算、生成した値をそのまま使う式を順に試します。ファイル操作やプロセス起動は引き続きPythonが担当します。意図しない差分が出た場合は公開前に非公開で調査してください。
