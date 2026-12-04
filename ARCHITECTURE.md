# Architecture

## Pipeline

```mermaid
flowchart LR
  A[git ls-files] --> B[include / exclude globs]
  B --> C[rules applicable by path]
  C --> D[matchers]
  D --> E[inline suppressions]
  E --> F[fingerprints]
  F --> G[gate: baseline, deadlines, fail level]
  G --> H[reporters]
```

| Module | Responsibility |
| --- | --- |
| `files.py` | file enumeration (Git or directory walk), glob matching, text reading |
| `matchers.py` | `regex`, `cargo-feature`, `call-without` matchers |
| `rules.py` | rule pack parsing and validation, built-in pack loading |
| `config.py` | `.pqc-check.toml` parsing and validation |
| `engine.py` | scan, suppressions, fingerprints |
| `baseline.py` | baseline file format and update |
| `gate.py` | finding statuses and the pass/fail decision |
| `reporters.py` | output formats; pure functions of the report |
| `cli.py` | argument parsing, exit codes |

## Decisions

**Standard library only.** The tool has to run unchanged on every CI system, including
runners without Docker and air-gapped mirrors. Python 3.11 ships `tomllib`, which covers
configuration, rule packs and Cargo manifests. A dependency-free source tree can be run
with `PYTHONPATH=src`, which is how the GitHub Action and the generic script work.

**Own pattern engine instead of Semgrep/Opengrep.** A general static-analysis engine
would give data-flow and AST matching, but adds a large binary dependency, a separate
release cadence that changes results, and a rule language contributors must learn. The
findings pqc-check targets are mostly configuration values, dependency features and API
names, where line patterns with file context are precise enough. Rules that need
structure get a dedicated matcher (`cargo-feature`, `call-without`). Projects that run
Semgrep can keep doing so; pqc-check's value is the gate model and the curated PQC rules.

**Determinism over convenience.** Files come from the Git index, the as-of date from the
commit, output is sorted, and reports contain no timestamps or absolute paths. A result
that changes without a commit would make a required check flaky, and deadlines would
fail builds on branches nobody touched.

**Ratchet instead of a zero-findings policy.** Few repositories can remove all classical
cryptography today. The baseline makes the gate adoptable on day one, stale-entry
detection keeps it honest, and phase deadlines turn the migration plan into a check.

**Examples are the tests.** Every built-in rule carries positive and negative examples
that the test suite runs, so a rule cannot be added or changed without demonstrating
what it matches and what the fixed form looks like.

## Stable interfaces

- CLI flags, exit codes, the configuration schema, the baseline file format (`version`
  field) and the GitHub Action's inputs and outputs follow semantic versioning. A
  breaking change to any of them needs a new major version.
- The fingerprint algorithm is versioned (`v1`); a change requires a new version and a
  migration note, because baselines depend on it.
- Rule ids are never reused. A removed rule's id stays retired.
