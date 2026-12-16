# Arithmetic inputs generated in Cerune / Cerune で作る四則演算の入力

```sh
cerune run cerune/generate.ceru
python3 scripts/cerune_generator.py --binary /path/to/cerune --with-ssa --verify-images
```

[The generator](../cerune/generate.ceru) produces 12 cases from a fixed seed. Each case occupies three decimal lines for the left operand, operation ID and right operand. IDs 0 through 3 select addition, subtraction, multiplication and division in that order.

[The checker](../scripts/cerune_generator.py) validates all 36 lines and computes the expected i32 result in Python. The second command compares eight source runs and the two saved programs, with tracing both off and on.

[生成器](../cerune/generate.ceru)は固定シードから 12 例を作ります。1 例につき左の数、演算番号、右の数を 1 行ずつ 10 進数で出力します。番号は 0 から順に加算、減算、乗算、除算です。

[検査プログラム](../scripts/cerune_generator.py)は 36 行を読み、Python で i32 の期待値を計算します。2 番目のコマンドで、ソースからの 8 通りと保存した IR・VM をそれぞれ記録の有無を変えて照合します。
