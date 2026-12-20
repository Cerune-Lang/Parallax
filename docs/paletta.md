# 生成した例を Paletta で再現する

[English](paletta.en.md) · [Parallax](../README.md)

短絡評価でゼロ除算を飛ばす場合と、割り算まで進んで止まる場合を比べてみましょう。[変換スクリプト](../scripts/paletta_plans.py)は Cerune が生成した整数列からプログラムを組み立て、Parallax が計算した期待値を添えます。[Paletta](https://github.com/Cerune-Lang/Paletta/blob/f02785688b4432341f70dec03b933f2fb1fefeb4/README.md) はこれを読み、HIR・MIR・SSA・VM と保存した IR・VM の6経路を照合します。

## 1. 検証する例を作る

Parallax で実行します。入力は各生成器の数値列（最大8 KiB）です。出力先には新しいフォルダ名を選びます。

```sh
# Parallax
cerune run cerune/generate.ceru | python3 scripts/paletta_plans.py arithmetic .parallax-findings/plans/arithmetic
cerune run cerune/generate_flow.ceru | python3 scripts/paletta_plans.py flow .parallax-findings/plans/flow
```

[四則演算](../cerune/generate.ceru)は12件、[短絡評価](../cerune/generate_flow.ceru)は24件です。`case-00` から順に番号を付けた各フォルダに LF で書いた `program.ceru` と、その SHA-256、期待する出力、失敗時の理由と式を含む `plan.json` が入ります。

## 2. 1件を実行して記録を読み返す

ここでは Parallax と Paletta を同じ親フォルダに置きます。[Paletta の準備手順](https://github.com/Cerune-Lang/Paletta/blob/f02785688b4432341f70dec03b933f2fb1fefeb4/README.md)でコンパイラを登録し、権限を確認して `pin` と `target/process.json` を用意します。以下は Paletta から実行するシェルの例です。

```sh
# Paletta
root=../Parallax/.parallax-findings/plans/flow/case-04
cerune project run paletta --manifest Cerune.toml --allow-read . --route vm \
  --permissions-sha256 "$pin" --file-root "$root" --process-config target/process.json \
  -- verify plan.json program program.record.json
cerune project run paletta --manifest Cerune.toml --allow-read . --route vm \
  --permissions-sha256 "$pin" --file-root "$root" --process-config target/process.json \
  -- replay plan.json program program.record.json
```

`case-04` は `entered` と改行を出力し、`(v0 / v1)` で停止します。両コマンドの終了コードが 0、`passed` が `true`、記録が一致すれば合格です。作成済みの記録には `replay` を使います。

## 3. 結果を確認する

Windows と Linux の x86-64 で [v0.12.0](https://github.com/Cerune-Lang/Cerune/releases/tag/v0.12.0) と [開発版](https://github.com/Cerune-Lang/Cerune/commit/72a05618a8e394855f106c49e179299aad5946cf) を試しました。どちらも30件が正常終了し、短絡評価の6件が期待したゼロ除算で止まりました。36件すべてで各版の記録を再現できました。

[Paletta の設定](https://github.com/Cerune-Lang/Paletta/blob/f02785688b4432341f70dec03b933f2fb1fefeb4/src/configure.ceru)では子プロセス1回あたり5秒、メモリは Windows の Job 全体のコミット量、Linux の各プロセスのアドレス空間で512 MiBです。この上限は Paletta が起動する子に適用されます。手順1の生成器や通常の Parallax の試験は、実行した環境の制限に従います。
