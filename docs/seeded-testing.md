# 固定シードで整数演算を検査する / Checking arithmetic with fixed seeds

`scripts/seeded.py` は i32 の加減乗除を1回行うプログラムを生成します。Python が値と停止理由を計算し、HIR・MIR・VM で実行した結果と比べます。`--with-ssa` を付けると変換前の SSA と、定数畳み込み、コピー除去、SCCP、ループ不変式の移動を1つずつ適用した結果も検査します。

```sh
python3 scripts/seeded.py --binary /path/to/cerune --corpus corpus/seeds.json --count 24 --with-ssa
python3 scripts/seeded.py --binary /path/to/cerune --seed 1337 --count 5 --budget 20
```

| オプション / Option | 意味 | Meaning |
| --- | --- | --- |
| `--count` | シードごとのプログラム数 | Programs per seed |
| `--timeout` | 1回の実行を待つ秒数 | Seconds per invocation |
| `--budget` | 不一致を再現する小さな例を探すときの試行回数の上限 | Maximum reduction probes per finding |

## 停止位置を保ったまま例を短くする

たとえば `left / right` でゼロ除算が起きるとき、終了コード、停止までの出力、診断1行の理由と位置、各経路が指す NodeId の一致を確かめます。位置は実行したファイルから式を探してバイト単位で求めます。CRLF の行末は2バイトです。

```text
left: i32 = 12345;   →   left: i32 = 1;
right: i32 = 0;          right: i32 = 0;
print(left / right);     print(left / right);
      ^^^^^^^^^^^^             ^^^^^^^^^^^^
```

左辺を短くすると式は4バイト前に移ります。診断の末尾が式の末尾より1バイト後ろにずれる不具合なら、短くした後も同じ経路で同じずれが残る候補を採用します。ゼロ除算が桁あふれに変わる候補は除きます。同じ原因で起きたかは、保存した両方のソースを読んで確認します。

この位置検査は停止する式が1つに決まる四則演算用です。式木や制御フローの生成試験には、それぞれの期待値を使います。結果は Git の対象外の `.parallax-findings/` に保存します。共有前に [SECURITY.md](../SECURITY.md) を確認してください。

## English

The script generates one i32 operation per program. Python computes the expected value or failure independently. The default routes are HIR, MIR and VM. Add `--with-ssa` to run unmodified SSA and each of constant folding, copy elimination, SCCP and loop-invariant code motion individually.

For a failing arithmetic expression, check the exit code, prior output, one complete diagnostic, its reason and byte range, and agreement on the node ID. Compute the expected span from the actual source bytes, counting both bytes of CRLF. Shortening `12345` to `1` above moves the expression four bytes earlier. If a route marks one extra byte at the end, keep that relative error and the expected failure reason while reducing the operands. Review both programs to confirm the cause.

This span check applies to single-operation arithmetic. Expression trees and control flow use their own oracles. Keep findings in the ignored `.parallax-findings/` directory and follow [SECURITY.md](../SECURITY.md) before sharing.
