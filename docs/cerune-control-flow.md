# Cerune-authored control-flow generation / Ceruneでの条件式生成

The `cerune/generate_flow.ceru` program emits a deterministic, versioned 24-case corpus. Each record contains a nested `&&` / `||` expression, with two boolean guards and an integer comparison. Some comparisons contain an intentionally invalid division, which must **not** execute when either guard short-circuits.

```sh
python3 scripts/cerune_flow.py --binary /path/to/cerune --with-ssa --verify-images --generator cerune/generate_flow.ceru
```

Protocol v1: line 1 is version `1`, line 2 is count `24`; each case has nine integer fields: outer logical operator, outer guard, inner logical operator, inner guard, comparison operator, arithmetic operator, left operand, right operand, comparison target. Logical operator IDs: 0 = `&&`, 1 = `||`; comparison IDs: 0 = `==`, 1 = `!=`, 2 = `<`, 3 = `<=`, 4 = `>`, 5 = `>=`; arithmetic IDs: 0 = `+`, 1 = `-`, 2 = `*`, 3 = `/`.

Python validates all protocol fields and constructs a typed `FlowCase`. Its independent evaluator computes the expected branch, prior output, or exact runtime failure category before comparing HIR, MIR and VM. Python manages the temporary files and subprocesses. Review unexpected discrepancies privately using [the reporting instructions](../SECURITY.md).

[The first failing expression](seeded-testing.md) determines the expected byte range. `--with-ssa` runs all eight source variants. Add `--verify-images` to compare output, diagnostics and event order after loading IR and VM images.

[最初に停止する式](seeded-testing.md)のバイト範囲を検査します。`--with-ssa` でソースから 8 通りを試せます。`--verify-images` を加えると保存した IR・VM でも出力、診断、イベントの順序を照合します。

Ceruneで短絡評価用データを生成し、Pythonの独立した期待値計算器で分岐・停止理由・先行出力を検証します。予想外の差があれば[報告手順](../SECURITY.md)に沿って非公開で調査してください。
