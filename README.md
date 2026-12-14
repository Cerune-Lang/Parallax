# Parallax

日本語 | [English](README.en.md)

Parallax は [Cerune](https://github.com/Cerune-Lang/Cerune) の実行結果を、あらかじめ書いた期待値と照合します。たとえば [ループ後に停止する例](cases/stop_after_loop.ceru) にはゼロ除算が2か所あります。正しい実行では `0`、`1`、`計測` を順に表示し、[期待した式](cases/stop_after_loop.json) `12 / (limit - count)` で止まります。

## 試す

Cerune CLI と Python 3.10 以降を用意します。GitHub Actions は Cerune の `master` をビルドします。

```sh
python3 scripts/differential.py --binary /path/to/cerune --cases cases
python3 scripts/differential.py --binary /path/to/cerune --cases cases --verify-ssa
```

| コマンド | 比較するもの |
| --- | --- |
| 通常 | HIR・MIR・VM の終了コード、標準出力、停止理由 |
| `--verify-ssa` | 上記に元の SSA と、定数畳み込み・コピー除去・定数伝播と分岐の簡約・ループ外への移動を1種類ずつ適用した SSA を追加。8通りで記録の有無とイベント列を照合 |

`cases/` の各 `.ceru` に、正常終了時の出力を記した `.expected` または結果を指定した `.json` を置きます。停止例では `kind` を `failure` とし、`code` と停止前の `stdout` を書きます。

`--verify-ssa` は、外部への書込みや通信がない単一ファイルの例に使います。各経路で2回実行して終了コード・出力・診断の一致を確認します。停止する式を `expression` に書くと、ソース内で1回だけ現れるその文字列を UTF-8 バイト列で探し、診断と最終停止イベントの位置を確かめます。履歴は一時フォルダで比較します。

[固定シードの四則演算](docs/seeded-testing.md)では、停止位置のずれを保ったまま数値を小さくして再現例を探せます。[Cerune で関数呼出しを生成する試験](docs/cerune-calls.md)もあります。生成先の網羅と安全性の評価は今後の課題です。

投稿は [CONTRIBUTING.md](CONTRIBUTING.md) と [SECURITY.md](SECURITY.md) に従ってください。再現例の研究は [Fracta](https://github.com/Cerune-Lang/Fracta) と分担します。ライセンスは未決定です。
