# どの引数で止まったか

[English](cerune-calls.en.md) · [生成器](../cerune/generate_calls.ceru) · [検査プログラム](../scripts/cerune_calls.py)

```sh
python3 scripts/cerune_calls.py --with-ssa --verify-images --binary /path/to/cerune
```

文字列連結と配列のコピーを含む関数呼出し20例すべてで、保存した IR・VM にも同じ引数の評価順と停止位置を求めます。たとえば `label("call", 3)` は関数内で `3` を表示し、呼出し元が戻り値の `call!` を表示します。

`add(first(x), second(0))` の二つの例は、同じ文字列と数値を出力した後、どちらもゼロ除算で止まります。呼出し順と停止位置から、最後に計算した式が分かります。

| x | 呼出し順 | 停止までに戻った関数 | 停止式 |
| --- | --- | --- | --- |
| 0 | first | なし | `11 / n` |
| 1 | first → second | first | `22 / n` |

両方とも `add` に入る前に止まります。Python で期待した順と位置を求め、各経路の記録と照合します。位置は改行も含めてソース先頭から UTF-8 のバイト数で数えます。

## 戻り順を調べる理由

`twice(add(a, b))` では、引数の `add` が戻ってから `twice` が入り、その中で再び `add` が呼ばれます。呼出し順は `add → twice → add`、戻り順は `add → add → twice` です。

履歴を調べるときは、最後に入った関数から順に戻ることを確認します。正常終了ならすべての関数が戻ります。途中で止まった例では、[期待値の例](../cases/rollover.json)のように `"returns": []` と書くと、どの関数も戻る前に停止したことを確認できます。`returns` を省いた例でも呼出しと戻りの対応を検査します。

[同じ関数を3回呼ぶ例](../cases/record_array_index.json)では、呼び出した直後に実行中の関数がいくつあるかを `call_depths` で指定します。順番に呼ぶと `[1, 1, 1]`、最初の呼出しの中で再び呼ぶと2個目は `2` になります。

[終了処理の例](../cases/scope_exit/release.json)の `call_sites` には、実際に呼び出す順で入口ファイルの該当箇所を書きます。まず `read(true)`、次に内側の `defer finish(9);`、最後に外側の `defer finish(8);` です。各文字列はファイル内で一意に特定できるものを選びます。記録を検査するときは改行を含む UTF-8 のバイト位置を照合するため、すべての経路が同じ位置を誤って報告した場合も検出できます。

## 関数を抜けるときに何が起こるか

`defer` が使える Cerune 開発版で、[2例](../cases/scope_exit)を実行できます。

```sh
python3 scripts/differential.py --binary /path/to/cerune --cases cases/scope_exit --verify-ssa --verify-images
```

[早期リターン](../cases/scope_exit/release.ceru)では、内側の `finish(9)`、外側の `finish(8)` が順に戻り、最後に呼出し元が `5` を表示します。[保存中の失敗](../cases/scope_exit/release_failure.ceru)では、`save` が `7` を表示してゼロ除算で止まります。その時点で `read` と `save` は実行中で、`finish` は呼出し前です。

## 20 例の作り方

Cerune の生成器は版番号 1、件数 16、続いて各例の `mode`、`a`、`b` を整数で 1 行ずつ出力します。各モード 2 件、数値は −40〜40 です。モード 3 と 6 は `b` に 0 と 1 を一度ずつ使います。

| mode | 調べる動き |
| --- | --- |
| 0・1 | 直接呼出し、入れ子の呼出し |
| 2・3 | 引数の左からの評価、途中で値を返す関数 |
| 4・5 | 配列をコピーして変更した後の元の値、文字列の引数と戻り値 |
| 6・7 | 値を返さずに終了する関数、最初の引数を表示してから次の引数で停止 |

モード 7 の各例に表の 2 通りを加えます。通常は HIR・MIR・SSA・VM で終了コード、出力、停止理由、停止した式の位置を検査します。`--with-ssa` では最適化を 1 種類ずつ適用した SSA も加え、[計 8 通り](../README.md)で記録の有無、イベント列、停止式を検査します。対象は再帰を含まない呼出しです。安全性に関わる差異は [報告手順](../SECURITY.md) に沿って扱います。
