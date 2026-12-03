# CLAUDE.md

Overview: `README.md`. Design and stable interfaces: `ARCHITECTURE.md`. Rule format and
contribution rules: `CONTRIBUTING.md`.

- Standard library only, Python 3.11+. No runtime dependencies.
- Rule examples are synthetic. Never copy code or configuration from other repositories.
- After changing rules: `pqc-check rules --format markdown > docs/rules.md`.
- Before finishing: `pytest` and `ruff check . && ruff format --check .`.
- Do not change fingerprint inputs or reported lines of existing rules without a
  changelog entry under **Changed**: users' baselines depend on them.
- English for code, docs, commits and pull requests. Conventional Commits.
