# Contributing / コントリビューション

- Pair each deterministic `.ceru` case with `.expected` for exact output or `.json` for a stop. For a stop, give the error code, the output up to that point and an expression that appears exactly once. See [reserved_samples.json](cases/reserved_samples.json).
- Document the Cerune commit and environment if behavior changes.
- Tests must be safe to run in a sandbox without secrets, network targets, or external services.
- Discuss changes to the comparison oracle and supported backends before significantly broadening scope.
- Do not publish unpatched security findings: see [SECURITY.md](SECURITY.md).
