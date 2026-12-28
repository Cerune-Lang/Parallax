# Parallax

日本語 | [English](README.en.md)

Parallax は [Cerune](https://github.com/Cerune-Lang/Cerune) の実行結果を、あらかじめ書いた期待値と照合します。たとえば [ループ後に停止する例](cases/stop_after_loop.ceru) にはゼロ除算が2か所あります。正しい実行では `0`、`1`、`計測` を順に表示し、[期待した式](cases/stop_after_loop.json) `12 / (limit - count)` で止まります。

[優先度の例](cases/unused_priority.ceru) では詳細表示を無効にしても、呼出し元が読む下位 2 ビットを残します。[加算の例](cases/unused_comparison_stop.ceru) では同じ条件で `255 + 1` が桁あふれを起こします。`expression` には [Cerune のパーサー](https://github.com/Cerune-Lang/Cerune/blob/507696a5099eb38dafe5d8c07a48bfb7301be9f6/src/parser.rs#L1828-L1837) が式に含めた括弧も書きます。

[短絡評価の例](cases/choose.ceru)では、入力 128 と 254 はどちらも `value + 128` を飛ばします。128 は 130 を返し、254 は `value + 2` で停止します。[Lean と K で検証する関数](https://github.com/Cerune-Lang/Cerune/blob/80eb6e72/experiments/lean/branch.ceru)を使い、[停止位置とそれまでの出力](cases/choose.json)を比較します。

## 試す

Cerune CLI と Python 3.10 以降を用意します。GitHub Actions は Cerune の `master` をビルドします。

下のコマンドは Windows 10 以降、または `/usr/bin/prlimit` がある Linux（WSL 2 を含む）で実行できます。生成器・ソース実行・保存・再生の各回に、[時間とメモリの上限](docs/seeded-testing.md#execution-limits)を適用します。

```sh
python3 scripts/differential.py --binary /path/to/cerune --cases cases
python3 scripts/differential.py --binary /path/to/cerune --cases cases --verify-ssa --verify-images
python3 scripts/differential.py --binary /path/to/cerune --cases cases/enum_arrays --verify-ssa --verify-images
python3 scripts/differential.py --binary /path/to/cerune --cases modules --verify-ssa --verify-images
python3 scripts/utf8_slices.py --binary /path/to/cerune --verify-images
python3 scripts/line_input.py --binary /path/to/cerune
python3 scripts/arguments.py --binary /path/to/cerune
python3 scripts/project_images.py --binary /path/to/cerune
python3 scripts/project_files.py --binary /path/to/cerune
```

[配列を持つ列挙型](cases/enum_arrays)では、セクションが見つからない場合と、見つかっても長さが0の場合を試します。[コピーの例](cases/enum_arrays/copy.ceru)は `7, 6, 9, 6` を順に表示します。元の変数に再代入した後も、コピーから読める値は6です。[空配列の例](cases/enum_arrays/empty.ceru)では、`Missing` のときに7を表示し、次の `Bytes` で `bytes[0]` を読んだ位置で停止します。

[複数の配列を持つ例](cases/enum_arrays/sections.ceru)では、位置の配列から添字 2 を読み、バイト列から 7 を取り出します。途中でエラーに差し替えた値のコピーには `no data` が残ります。

[Cerune #640](https://github.com/Cerune-Lang/Cerune/pull/640) を含む版で、ソースから8通り、保存した IR と VM から2通りを実行します。保存後に一時コピーのソースを取り除き、出力、停止理由、位置、実行記録を照合します。

[2件のコピー](cerune/copy_pair.ceru)は、先に `00 FF 0D 0A` を保存し、次に UTF-8 のメモをコピーします。[Cerune #636](https://github.com/Cerune-Lang/Cerune/pull/636) 以降で[5例](scripts/project_files.py)を試せます。2件目が既存ファイル、許可外の名前、容量超過、不正な UTF-8 で止まっても、1件目の4バイトと出力 `saved` が残ります。実行ごとに新しいディレクトリを使い、記録の有無とソース8通り、保存済み IR・VM で結果を照合します。

[Paletta で生成例を再現する](docs/paletta.md)手順では、四則演算12件と短絡評価24件を6経路で実行し、保存した記録と照合します。

[引数の照合](scripts/arguments.py)は [Cerune #634](https://github.com/Cerune-Lang/Cerune/pull/634) 以降を使い、7通りの入力で先頭と末尾の値を読みます。引数が0個のときは `Missing{}` を表示した後、末尾の添字が `-1` になって停止します。文字列の確保に使える容量を6バイトに設定し、6バイトの成功と7バイトでの停止を試します。ソースからの実行8通りと保存済みの IR・VM で、終了状態、直前までの出力、引数の番号、`std:env` の停止位置と実行記録を照合します。

[引数25例の比較](scripts/compiled_arguments.py)では、左端と右端の値を読む7例に、Cerune の `examples/arguments` の一覧表示6例と数列12例を加えます。[一覧](https://github.com/Cerune-Lang/Cerune/blob/master/examples/arguments/list.ceru)に「海海」を渡すと6バイトで成功し、「海海!」では実行前に停止します。ソースと保存 IR・VM では記録の有無を比べ、記録を末尾まで照合します。C・LLVM・ASM・Object では終了コード、出力の全バイト、診断の内容を比べます。

```sh
python3 scripts/compiled_arguments.py --binary /path/to/cerune --cerune-root /path/to/Cerune --clang /path/to/clang
```

コンパイラと同じ版の Cerune のソースを用意します。Linux x86-64 で QBE 1.3 を加える場合は `--qbe /path/to/qbe`、Windows x64 で WAT を加える場合は `--node C:/path/node.exe --wat2wasm-js C:/path/wabt/bin/wat2wasm` を付けます。出力の各行に実際に照合した経路が並びます。Windows では生成した実行ファイルの診断末尾の CRLF と LF を同じ改行として扱います。各コマンドの上限は25秒です。

[行入力の照合](scripts/line_input.py)は [Cerune #630](https://github.com/Cerune-Lang/Cerune/pull/630) 以降で実行できます。入力は試験用のバイト列です。例えば上限6バイトで `abcde` に CRLF を足すと、7バイト消費して停止します。8通りのソース実行と保存した IR・VM で、直前までの出力、停止理由、消費量、`std:io` の停止位置と実行記録を比べます。

[UTF-8 の照合](scripts/utf8_slices.py)は、日本語や絵文字、途中の NUL、不正な符号列を含む5つの入力から、空の範囲を含めて223通りを切り出します。Python の復号結果と照合し、不正なときは最初の誤りの位置を比べます。 `--verify-images` では開発版の Cerune で各入力を IR・VM に保存し、元のソースを取り除いてから出力と実行記録を照合します。

[標準モジュールの例](modules)はソースから8通り、保存した IR・VM から2通りで実行します。[範囲の試験](modules/utf8_parent.ceru)では、途中で切れた「水」を検出すると `Invalid{offset: 1}` を返し、`after` を表示します。次の呼出しでは、元の配列に収まっていても借りた範囲を1バイト越えた位置で停止します。[期待値](modules/utf8_parent.json)の `file_id` は `import` がある入口ファイルの `1` です。省略すると単一ソースの `0` を使います。再生時にもこの番号と停止位置を確かめます。

| コマンド | 比較するもの |
| --- | --- |
| 通常 | HIR・MIR・VM の終了コード、標準出力、停止理由。`expression` があればファイル番号と式のバイト範囲を確認し、3経路のノード番号も照合 |
| `--verify-ssa` | 上記に元の SSA と、定数畳み込み・コピー除去・定数伝播と分岐の簡約・ループ外への移動を1種類ずつ適用した SSA を追加。8通りで記録の有無とイベント列を照合 |
| `--verify-images` | 通常の3通りと保存した IR・VM で、出力、診断、記録の有無、イベント列を照合。`--verify-ssa` を併用すると8通りと保存した2通りを比較 |

各経路を期待値と照合し、最初に合格した経路と後続の経路でノード番号や実行記録を比べます。ソースからの実行がすべて失敗しても、`--verify-images` では保存した IR と VM の検査を続けます。

`cases` の全例を IR と VM に保存し、一時フォルダに置いたソースのコピーを削除してから `run-image` で再生します。保存先にはソース全文が入るため、公開できる試験データを使ってください。

### バイト列を読む位置の比較

- [読取り位置](cases/read_positions.ceru)ではファイルを開かず、[Cerune の読取り計算](https://github.com/Cerune-Lang/Cerune/pull/612)を小さな関数で試します。最初の5バイトの次は添字5に対応する位置から再開します。8,193バイトを受け取った後の1バイトは EOF の確認用です。[期待値](cases/read_positions.expected)の `0` は最後の格納位置、`-1` は格納するバイトがない場合です。
- [COFF の行](modules/coff_field.ceru)では、[Symnexa](https://github.com/Cerune-Lang/Symnexa/pull/17) が使う18バイトの行を前後に1バイトずつある配列から借ります。8文字の名前の直後にある4バイトを読むと `2147483649` です。借りた範囲が1バイト短いと、元の配列に続きがあっても `-1` を返します。

[測定値を条件式の中で作る例](cases/conditional_reading.ceru)では `enabled && positive(Reading { value: 12 / divisor }) && visible` を左から調べます。最初は `enabled` が偽なので割り算を飛ばします。最後は `visible` を調べる前に `12 / divisor` で停止します。[停止までの出力](cases/conditional_reading.json)は `4`、`6`、`shown` の順です。

[型引数の例](cases/generic_quotient.ceru)では `first(values)` と `first::<i64, 2>(values)` が同じ関数を呼びます。`9` を一度表示し、`quotient` の `numerator / denominator` で止まります。[保存後の実行](https://github.com/Cerune-Lang/Cerune/pull/591)でも[3回の呼出し順と停止位置](cases/generic_quotient.json)を照合します。

[観測値を並べた例](cases/record_array_index.ceru)では、配列のコピーを取ってから先頭を「空」(3) から「風」(9) に変えます。コピーには「空」に続く NUL・CR・LF も残ります。添字は 0 と 1 だけが有効です。3回目の `lookup` に配列の長さ `COUNT` を渡すと、[期待どおりの位置](cases/record_array_index.json) `entries[index]` で止まります。

[計測値を追加する例](cases/reserved_samples.ceru)では、満杯の配列に追加すると `false`、2件分を予約して再試行すると `true` が返ります。先頭の値を 3 から 5 に変えても、コピーには元の 1 件だけが残ります。両方の配列を表示してから [コピーの2件目](cases/reserved_samples.json) `snapshot[1]` で停止します。v0.12.0 でソースから8通りを試せます。保存した IR・VM の照合には [Cerune #621](https://github.com/Cerune-Lang/Cerune/pull/621) 以降が必要です。

[風向を更新する例](cases/station_fields.ceru)は、観測地点「北浜」と風向「北東」を文字列の連結で作り、朝の記録をコピーします。風向だけを「南西」に変えた後も、朝の記録には「北東」が残ります。「北東」の UTF-8 表現は6バイトです。最後に添字6を読むと、[指定した式](cases/station_fields.json)で停止します。ソースの比較は v0.12.0、保存した IR・VM の比較は [Cerune #622](https://github.com/Cerune-Lang/Cerune/pull/622) 以降で試せます。

[潮位の例](cases/tide_readings.ceru)では、観測地点と潮位の配列をまとめて保存します。「北浜」の2回目の値を96から151に更新し、元の記録を読み返すと96です。3回目の値を読もうとすると、[指定した式](cases/tide_readings.json)で停止します。ソースの比較には v0.12.0、IR・VM の保存と再実行には [Cerune #623](https://github.com/Cerune-Lang/Cerune/pull/623) 以降を使います。

[カウンタが一周する例](cases/rollover.ceru)では、定数式で長さを決めた配列に `u64` の最大値の直前、最大値、`0` を入れます。`wrapping_add` で最大値に 1 を足すと `0` になります。3個の値を表示してから通常の加算で 1 を足すと、[期待どおり](cases/rollover.json) `samples[1] + 1u64` で停止します。v0.12.0 ではソースから8通りを試せます。保存後の照合には [Cerune #620](https://github.com/Cerune-Lang/Cerune/pull/620) 以降が必要です。

[観測値のコピー](cases/record_copy.ceru)では、記録の中の配列を更新し、コピー元には `[2, 3]` が残ることを確認します。[座標の更新](cases/record_order.ceru)では `x, y` の順で宣言したフィールドに `y, x` の順で値を指定します。出力が `base`、`y` の順で、`y` の加算で桁あふれになると合格です。`x` を先に計算するとゼロ除算になります。

[計測値の判定](cases/enum_match.ceru)では測定地点を `concat` で表示します。欠測のときは条件の関数を飛ばし、7 と -1 のときだけ一度ずつ呼びます。[比率の判定](cases/enum_guard.ceru)ではゼロ除算が2か所にあります。`unknown`、`0` の順に表示して、条件の中の `12 / divisor` で停止すると合格です。

[既定値の計算順](cases/default_order.ceru)では、明示した `4`、`2` の後に、省略した項目の `1`、`3` を計算します。コピーの更新では `8` だけを計算します。[既定値で停止する例](cases/default_stop.ceru)は最初の短絡評価を通過し、`false`、`explicit`、`default` の順に表示して `60 / divisor()` で止まります。

[登録アプリの試験](scripts/project_images.py)は [Cerune の複数ファイル対応](https://github.com/Cerune-Lang/Cerune/pull/578)を使います。東西の観測所の `rate.ceru` に、同じバイト位置で `12 / n` を計算する関数を置きます。両方の引数が 0 なら先に呼ぶ東側（ファイル2）、西だけ 0 なら西側（ファイル3）で停止します。どちらも直前の表示は `計測` です。ソース8通りと、元ファイルを削除してから実行する IR・VM で、停止したファイルまで照合します。

同じ試験で、[Cerune #714](https://github.com/Cerune-Lang/Cerune/pull/714) を含む開発版を使い、東西に各2,047個の関数を追加します。西の計算は関数番号4,096です。東の値を3に固定し、西が2なら合計10、西が0なら西の式で停止することを確認します。保存して読み戻した後も、呼出し順と出力を照合します。

[Cerune #716](https://github.com/Cerune-Lang/Cerune/pull/716) を含む開発版では、8 MiB に近いプロジェクト2例を選んで調べられます。

```sh
python3 scripts/project_images.py --binary /path/to/cerune --near-limit
```

各観測所に文字列を保持したまま整数を更新する関数を34個置きます。更新を100回にすると VM のスロット、102回にすると IR の引数と VM のスロットが列名を一度だけ記録する形式になります。前者は合計10を表示し、後者は西の `12 / n` で停止します。ソースを削除してからも、引数 `n`、呼出し順、出力、停止した式を確認します。

[同梱モジュールを使う3例](https://github.com/Cerune-Lang/Cerune/pull/626)では、東側が `std:option` を読み込むため、宣言がファイル3、西側がファイル4になります。保存した型の使用箇所8件を元のソースから数えたバイト位置と比べます。両方に 0 を渡すと東側、西だけ 0 なら西側で停止します。西が `None` なら代わりに 2 を使い、東の 3 と合わせて `12 / 3 + 12 / 2` の結果は 10 です。

[借りた範囲を読む5例](https://github.com/Cerune-Lang/Cerune/pull/627)では、東西に同じ配列 `[0, 3, 2, 0]` の一部を渡します。東に `[1..2]`、西に `[2..3]` を渡すと合計は 10 です。空の範囲なら観測所の `ns[0]` で停止し、西の終了位置が 5 なら呼出し側で停止します。東が空で西の終了位置も 5 の場合は、東の読取りが先に止まります。どの失敗でも出力は `計測` の1行です。

[NUL 区切りの5例](https://github.com/Cerune-Lang/Cerune/pull/628)では、東西の観測所が `std:bytes` と `std:option` を共有します。`ABC` と `DE` の後ろにある NUL を各範囲の先頭から探すと、位置は 3 と 2 です。終端を 1 バイト手前にすると検索は `None` を返し、例では 0 を使って `12 / n` で止まります。東ならファイル2、西ならファイル5です。西に配列の長さを超える終了位置を渡すと、東の計算が成功した場合に限り、呼出し側のファイル1で止まります。

[文字列をコピーする例](cases/retained_text.ceru)では、`a` と `桜` を連結してコピーを取り、元の変数に `a桜!` を再代入して表示します。コピーには `a桜` の4バイトだけが残るため、[添字4の読取り](cases/retained_text.json)で停止します。

[配列を反復する例](cases/array_iteration.ceru)では、最初の反復で末尾の 80 を 90 に書き換え、250 は `continue` で飛ばします。ループは開始時の値を使うので合計は 120 + 80 = 200 です。ループの後で元の配列を読むと 90 が出ます。

[配列の例](cases/array_out_of_bounds.json)では、通常実行と保存した IR・VM のすべてで、`before` の直後に `values[1]` で停止することを確かめます。添字の位置、停止理由、それまでの出力のどれかが違うと失敗です。

[最後の空き枠](cases/last_slot.ceru)では、2枠を予約してから1枠を指定しても容量は2のままです。内側の追加が空きを使うので、外側は `false` を返します。[満杯の例](cases/full_array_item.ceru)では、満杯でも追加する値を先に計算します。最初の `false` を表示した後、`12 / 0` で停止します。

`cases/` の各 `.ceru` に、正常終了時の出力を記した `.expected` または結果を指定した `.json` を置きます。停止例では `kind` を `failure` とし、`code` と停止前の `stdout` を書きます。

どちらの検証オプションも、外部への書込みや通信がない単一ファイルの例に使います。各経路で2回実行して終了コード・出力・診断の一致を確認します。停止する式を `expression` に書くと、ソース内で1回だけ現れるその文字列を UTF-8 バイト列で探し、診断と最終停止イベントの位置を確かめます。履歴は一時フォルダで比較します。

CI では次の入力も Cerune で作り、`--with-ssa --verify-images` で照合します。期待する値と最初に止まる式は Python で計算します。

| 入力 | 例数 | 確かめること |
| --- | ---: | --- |
| [四則演算](docs/cerune-generator.md) | 12 | 符号付き整数の計算結果 |
| [入れ子の式](docs/cerune-nested-generation.md) | 16 | 内側での桁あふれ、内側と外側のゼロ除算 |
| [短絡評価](docs/cerune-control-flow.md) | 24 | 条件に応じてゼロ除算を含む右辺を読み飛ばすか、そこで停止するか |
| [整数変換](cerune/generate_conversions.ceru) | 164 | 8種類の整数型の全64組で両方の型が表せる最小値と最大値を確認。範囲を1だけ外れる100例で停止位置と直前の出力を照合 |

[整数変換の検査](scripts/cerune_conversions.py)は `python3 scripts/cerune_conversions.py --binary /path/to/cerune --with-ssa --verify-images` で実行できます。例えば `i64` から `u8` への変換では 0 と 255 を表示し、−1 と 256 では `u8(value)` と `convert<u8>(value)` の両方で停止を確認します。保存と再実行には [Cerune #624](https://github.com/Cerune-Lang/Cerune/pull/624) 以降を使います。

[固定長の文字列配列](cases/label_update.ceru)ではコピー元だけを書き換え、コピー先の「火曜」と元の「月曜日」を順に表示します。[動的配列](cases/sky_copy.ceru)でも「青空」「雲」を表示後、コピー先の2個目を読もうとした位置で停止します。

[配列代入の60例](docs/cerune-arrays.md)では、行・列・右辺のうち、停止前にどの関数が呼ばれたかを確かめます。一次元の40例は、配列を丸ごと表示する場合と要素を1行ずつ表示する場合の両方で照合します。二次元の20例は、ソース実行と保存した IR・VM で同じ行・列・右辺の位置に停止するか調べます。さらに、3件の計測値に1件追加した後、コピーと元の配列を同じ添字で読む6例を試します。

[固定シードの四則演算・入れ子の式・条件分岐](docs/seeded-testing.md)では、停止位置のずれを保ったまま数値を小さくして再現例を探せます。[関数20例](docs/cerune-calls.md)ではどの引数で止まったか、[ループ36例](docs/cerune-stateful-loops.md)では何回目の反復で止まったかを確かめます。生成先の網羅と安全性の評価は今後の課題です。

投稿は [CONTRIBUTING.md](CONTRIBUTING.md) と [SECURITY.md](SECURITY.md) に従ってください。再現例の研究は [Fracta](https://github.com/Cerune-Lang/Fracta) と分担します。ライセンスは未決定です。
