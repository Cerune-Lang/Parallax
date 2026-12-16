# 配列の代入はどこで止まるか

[English](cerune-arrays.en.md)

[Cerune の配列代入](https://github.com/Cerune-Lang/Cerune/blob/80eb6e72/docs/reference/language.ja.md#L385)は添字を左から評価し、一つずつ範囲を確認します。次の例では、各関数が呼ばれると自分の名前を出力します。`rhs()` はその後に `1 / 0` を計算します。

```ceru
matrix[row()][column()] = rhs();
```

| 1 行 3 列の配列 | 停止前に出る名前 | 診断が指す式 |
| --- | --- | --- |
| 行と列が両方とも範囲外 | `row` | `[row()]` |
| 行は 0、列が範囲外 | `row` → `column` | `[column()]` |
| 行と列が両方とも範囲内 | `row` → `column` → `rhs` | `1 / 0` |

行と列のどちらで止まっても、理由は `array-index-out-of-bounds` です。停止位置と出力を照合すると、誤って列まで評価した場合も発見できます。読み取りで `original[3]` を指す診断は、代入では `[3]` を指します。

## 60 例を再現する

```sh
python3 scripts/cerune_arrays.py --binary /path/to/cerune --with-ssa
```

[生成器](../cerune/generate_arrays.ceru)が固定シードで 32 件を作ります。先頭は版番号 1 と件数 32、各入力は配列の種類、操作番号、要素 3 個、置換値、添字の 7 整数です。固定長と動的配列の両方で、コピー後の独立性、読み取り、更新を試します。

[検査プログラム](../scripts/cerune_arrays.py)は同じ入力を使い、範囲外の添字とゼロ除算が競合する 8 例、表の二次元配列 20 例を加えます。Python が期待する出力、停止理由、ソース中の式を求めます。

通常は HIR・MIR・VM を実行します。`--with-ssa` で元の SSA と 4 種類の最適化を加えます。8 通りで記録の有無による結果の一致を確認し、記録したイベント列、診断のノード番号、期待した式の UTF-8 バイト範囲を照合します。

Windows で [Cerune 99d52ce8](https://github.com/Cerune-Lang/Cerune/commit/99d52ce84941135dfbeea070dd3ebeb955aa57e2) と照合しました。未公開の差分は [報告手順](../SECURITY.md) に沿って調査します。
