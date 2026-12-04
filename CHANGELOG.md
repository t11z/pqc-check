# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Changes to rules that alter fingerprints are
listed under **Changed** because they invalidate baseline entries.

## [Unreleased]

## [1.0.0]

First stable release, published on GitHub Marketplace. No functional change since 0.2.0:
same rules, same findings, same fingerprints, so existing baselines stay valid.

### Changed

- The stable interfaces listed in `ARCHITECTURE.md` now follow semantic versioning: CLI
  flags, exit codes, the configuration schema, the baseline format, fingerprint version
  `v1`, rule ids, and the inputs and outputs of the GitHub Action. A breaking change to
  any of them needs a new major version.
- Integration templates and documentation reference `v1.0.0`.

## [0.2.0]

### Added

- `PQC-HYG-006`: curl `-k` / `--insecure` passed as a quoted list element in a file that runs
  curl (PowerShell splatting, shell arrays, subprocess argument lists). `PQC-HYG-002` only
  sees the flag when it follows `curl` on the same line.
- Regex matcher option `unless_block`: drops a hit when its enclosing `()`, `[]` or `{}`
  group (outside brackets: its paragraph) matches the pattern.

### Changed

- `PQC-KEX-010` judges each SSH key-exchange list on its own: a hybrid post-quantum name
  must be in the same list as the classical names. Before, any hybrid name anywhere in the
  file silenced the rule, so a separate, unused or library-unsupported hybrid constant hid
  a classical-only list. Files that list a hybrid name only outside the classical list now
  report a new finding; fingerprints of existing findings are unchanged.

## [0.1.0]

### Added

- Deterministic scan engine: tracked files via `git ls-files`, as-of date from the HEAD
  commit, stable fingerprints, sorted output.
- Gate with committed baseline, per-phase deadlines, stale-entry detection and inline
  suppressions with mandatory reasons. The baseline, the config file and configured rule
  packs are never scanned, since they quote the patterns the rules look for.
- Built-in rule packs: key exchange (`kex`), data encrypted to public keys (`secrets`),
  classical primitives in 11 languages and dependency manifests (`primitive`), KMS and
  certificate key specs (`iac`), crypto agility (`agility`), hygiene (`hygiene`).
- Custom rule packs in TOML with built-in examples as tests.
- Reports: text, JSON, SARIF 2.1.0, GitLab Code Quality, JUnit, Markdown.
- Integrations: GitHub Action, GitLab CI template, Bitbucket Pipelines, Azure Pipelines,
  Jenkins, generic shell script, container image, pre-commit hook.
