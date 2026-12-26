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

## 同じゼロ除算が 2 か所にある場合

`(false && ((v0 / v1) == v2)) || ((v3 / v4) == v5)` で、`v1` と `v4` はどちらも 0 とします。左の `&&` は除算を飛ばすため、停止位置は `(v3 / v4)` です。飛ばした式の変数もソース内に残ります。Python 側で左から計算し、最初に失敗した式の括弧を含む範囲を実ファイルから求めます。生成した例を短くするたび、変数名と位置を計算し直します。

```sh
python3 scripts/expressions.py --binary /path/to/cerune --seed 1337 --depth 4 --with-ssa
python3 scripts/control_flow.py --binary /path/to/cerune --seed 1337 --depth 3 --with-ssa
```

Cerune が作る [入れ子の式](cerune-nested-generation.md)と[条件式](cerune-control-flow.md)も `--with-ssa` で同じ 8 通りを試せます。結果は Git の対象外の `.parallax-findings/` に保存します。共有前に [SECURITY.md](../SECURITY.md) を確認してください。

## English

The script generates one i32 operation per program. Python computes the expected value or failure independently. The default routes are HIR, MIR and VM. Add `--with-ssa` to run unmodified SSA and each of constant folding, copy elimination, SCCP and loop-invariant code motion individually.

For a failing arithmetic expression, check the exit code, prior output, one complete diagnostic, its reason and byte range, and agreement on the node ID. Compute the expected span from the actual source bytes, counting both bytes of CRLF. Shortening `12345` to `1` above moves the expression four bytes earlier. If a route marks one extra byte at the end, keep that relative error and the expected failure reason while reducing the operands. Review both programs to confirm the cause.

For `(false && ((v0 / v1) == v2)) || ((v3 / v4) == v5)`, let both divisors be zero. Short-circuit evaluation skips the first division, so the expected span is `(v3 / v4)`, including parentheses. Variables in skipped operands still count when numbering the source. Each reduction recomputes names and spans. The commands above and the Cerune generators for [nested expressions](cerune-nested-generation.md) and [conditions](cerune-control-flow.md) support the same eight routes with `--with-ssa`. Keep findings in the ignored `.parallax-findings/` directory and follow [SECURITY.md](../SECURITY.md) before sharing.

## Execution limits

[差分試験を起動する処理](../scripts/limited_run.py)は、コンパイラを起動するたびに次の上限を設定します。例えば `differential.py --timeout 10` で記録の有無を比べるとき、それぞれの実行を最大10秒待ちます。上限を設定できない場合や時間切れの場合は、検証に失敗したと報告します。

The [runner](../scripts/limited_run.py) applies the limits below to each compiler invocation. For instance, `differential.py --timeout 10` allows ten seconds each for a run with tracing and a run without it. A failed setup or timeout fails the check, even for programs expected to stop.

| OS | 512 MiB が対象とする量 | What the 512 MiB cap measures |
| --- | --- | --- |
| Windows 10+ | [Job](../scripts/windows_job.py) 内の全プロセスがコミットしたメモリの合計 | [Total committed memory](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information) across the job. Windows assigns the job [at startup](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute). |
| Linux | 各プロセスの仮想アドレス空間。親から引き継ぐ上限が小さければそちらを適用 | [Virtual address space](https://man7.org/linux/man-pages/man2/getrlimit.2.html) per process. [prlimit](https://man7.org/linux/man-pages/man1/prlimit.1.html) keeps the stricter inherited limit. |

Linux では最初に試験用の子プロセスで上限と同じ大きさの領域を追加で確保しようとして、OS が拒否することを確認します。WSL ではバージョン 2 を使います。

標準出力と標準エラーは一時ファイルに書き出し、各4 MiBを超えると比較を打ち切って失敗を報告します。ディスク使用量やアクセス権は実行環境に従います。未確認の入力には隔離した環境を用意してください。[上限の試験](../tests/test_limited_run.py)は `python -m unittest discover -s tests -p test_limited_run.py` で実行できます。

On Linux a probe first checks that the OS refuses an additional mapping as large as the cap. Use WSL 2 for Linux on Windows.

The driver reads stdout and stderr from temporary files after exit and rejects either stream above 4 MiB. Disk use and permissions depend on the host. Use an isolated environment for unreviewed inputs. Run the [limit tests](../tests/test_limited_run.py) with `python -m unittest discover -s tests -p test_limited_run.py`.
