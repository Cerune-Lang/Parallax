# Replay generated programs with Paletta

[日本語](paletta.md) · [Parallax](../README.en.md)

Compare a short circuit that skips division by zero with one that reaches the division. The [exporter](../scripts/paletta_plans.py) turns the numbers from Cerune into programs and adds predictions from Parallax. [Paletta](https://github.com/Cerune-Lang/Paletta/blob/f02785688b4432341f70dec03b933f2fb1fefeb4/README.en.md) compares HIR, MIR, SSA, VM and the two saved IR and VM programs.

## 1. Generate the cases

Run these commands in Parallax. Each generator emits up to 8 KiB of numeric input for the exporter. Choose a new output directory for each batch.

```sh
# Parallax
cerune run cerune/generate.ceru | python3 scripts/paletta_plans.py arithmetic .parallax-findings/plans/arithmetic
cerune run cerune/generate_flow.ceru | python3 scripts/paletta_plans.py flow .parallax-findings/plans/flow
```

[Arithmetic](../cerune/generate.ceru) yields 12 cases and [short circuits](../cerune/generate_flow.ceru) yield 24. Each directory, starting at `case-00`, contains `program.ceru` with LF line endings and a `plan.json` with its SHA-256, expected output and, for failures, the reason and expression.

## 2. Run one case and replay its record

These examples assume sibling Parallax and Paletta directories. Follow the [Paletta setup instructions](https://github.com/Cerune-Lang/Paletta/blob/f02785688b4432341f70dec03b933f2fb1fefeb4/README.en.md) to register the compiler, review permissions and prepare `pin` and `target/process.json`. Run the following shell commands from Paletta.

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

`case-04` prints `entered` and a newline, then stops at `(v0 / v1)`. Both commands should exit with code 0, report `passed` as `true` and produce identical records. Use `replay` with an existing record.

## 3. Check results

On x86-64 Windows and Linux, [v0.12.0](https://github.com/Cerune-Lang/Cerune/releases/tag/v0.12.0) and the [development build](https://github.com/Cerune-Lang/Cerune/commit/72a05618a8e394855f106c49e179299aad5946cf) each completed 30 cases normally and stopped at the expected division by zero in six short-circuit cases. Each build reproduced all 36 of its own records.

[Paletta's configuration](https://github.com/Cerune-Lang/Paletta/blob/f02785688b4432341f70dec03b933f2fb1fefeb4/src/configure.ceru) gives each child five seconds. The 512 MiB limit covers committed memory for the entire Windows job or address space per Linux process. These limits apply to children started by Paletta. The generators in step 1 and the usual Parallax tests run under the limits of their own environment.
