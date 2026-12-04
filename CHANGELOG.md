# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Changes to rules that alter fingerprints are
listed under **Changed** because they invalidate baseline entries.

## [Unreleased]

## [0.1.1]

### Fixed

- The baseline, the config file and configured rule packs are no longer scanned. The
  baseline quotes matched lines, so a committed baseline reported its own entries as
  new findings.

## [0.1.0]

### Fixed

- The baseline, the config file and configured rule packs are never scanned; the
  baseline quotes matched lines and would otherwise report its own entries.

### Added

- Deterministic scan engine: tracked files via `git ls-files`, as-of date from the HEAD
  commit, stable fingerprints, sorted output.
- Gate with committed baseline, per-phase deadlines, stale-entry detection and inline
  suppressions with mandatory reasons.
- Built-in rule packs: key exchange (`kex`), data encrypted to public keys (`secrets`),
  classical primitives in 11 languages and dependency manifests (`primitive`), KMS and
  certificate key specs (`iac`), crypto agility (`agility`), hygiene (`hygiene`).
- Custom rule packs in TOML with built-in examples as tests.
- Reports: text, JSON, SARIF 2.1.0, GitLab Code Quality, JUnit, Markdown.
- Integrations: GitHub Action, GitLab CI template, Bitbucket Pipelines, Azure Pipelines,
  Jenkins, generic shell script, container image, pre-commit hook.
