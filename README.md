# pqc-check

[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-pqc--check-blue?logo=github)](https://github.com/marketplace/actions/pqc-check)

A deterministic post-quantum cryptography (PQC) readiness gate for CI/CD pipelines.

pqc-check finds classical public-key cryptography (RSA, ECDSA, EdDSA, ECDH, DH) in a
repository, sorts each finding into a migration phase, and fails the build when **new**
quantum-vulnerable cryptography appears or when an accepted finding misses its deadline.
It works the same on GitHub Actions, GitLab CI, Bitbucket Pipelines, Azure Pipelines,
Jenkins and any other system that can run Python or a container.

- **Deterministic.** Same commit, same configuration, same result: files come from
  `git ls-files`, deadlines are checked against the commit date, output is sorted and
  carries no timestamps or absolute paths.
- **A ratchet, not a wall.** Existing findings go into a committed baseline with an
  optional deadline per phase. The gate blocks regressions on day one and burns the
  backlog down over time.
- **No dependencies.** Python 3.11+ standard library only. Runs from a source checkout
  without installation.
- **Native reports** for each platform: SARIF, GitLab Code Quality, JUnit, Markdown.

## Why phases

Not every finding is equally urgent:

| Phase | What | Why now |
| --- | --- | --- |
| 0 | Hygiene: disabled certificate checks, committed private keys, RSA-1024 | Broken today, and they void any PQC measure |
| 1 | Key exchange and encryption to public keys: TLS/SSH key exchange, age/PGP/RSA-OAEP encrypted data | *Harvest now, decrypt later*: recorded traffic and stored ciphertext are decrypted once a quantum computer exists |
| 2 | Signatures and key inventory: RSA/ECDSA/EdDSA keys, KMS key specs, certificates, hardcoded algorithms | Forgery needs a quantum computer at the time of attack; migration needs ML-DSA support across the ecosystem |

Phase 1 can usually be fixed now with configuration: hybrid ML-KEM key exchange
(`X25519MLKEM768`) is the default in OpenSSL 3.5+, Go 1.24+, current browsers and
OpenSSH 10+. See [docs/rules.md](docs/rules.md) for every rule and its remediation.

## Quickstart

```bash
pipx run --spec git+https://github.com/t11z/pqc-check@v1.0.0 pqc-check scan .
```

or without installing anything:

```bash
git clone --depth 1 --branch v1.0.0 https://github.com/t11z/pqc-check /tmp/pqc-check
```

```bash
PYTHONPATH=/tmp/pqc-check/src python3 -m pqc_check scan .
```

Exit codes are stable on every platform: `0` passed, `1` gate failed, `2` usage or
configuration error.

To adopt it in a repository with existing findings, accept them into the baseline once
and commit the file:

```bash
pqc-check baseline .
```

From then on only new findings, overdue ones and stale baseline entries fail the build.

## CI integration

**GitHub Actions** ([Marketplace listing](https://github.com/marketplace/actions/pqc-check))

```yaml
- uses: actions/checkout@v4
- uses: actions/setup-python@v5
  with:
    python-version: "3.13"
- uses: t11z/pqc-check@v1.0.0
- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with:
    sarif_file: pqc-check.sarif
    category: pqc-check
```

**GitLab CI**

```yaml
include:
  - remote: https://raw.githubusercontent.com/t11z/pqc-check/v1.0.0/integrations/gitlab/pqc-check.gitlab-ci.yml
```

**Bitbucket, Azure Pipelines, Jenkins, others:** copy the template from
[`integrations/`](integrations/). [docs/integrations.md](docs/integrations.md) covers
each platform, the container image and pre-commit.

## Output formats

`--format` sets stdout; `--output FORMAT=FILE` writes extra files and can be repeated.

| Format | Consumer |
| --- | --- |
| `text` | console (default) |
| `json` | scripts, dashboards |
| `sarif` | GitHub code scanning, Azure DevOps, IDEs |
| `codeclimate` | GitLab merge request Code Quality widget |
| `junit` | Azure DevOps, Bitbucket, Jenkins, CircleCI, TeamCity test views |
| `markdown` | job summaries, PR comments (`--github-summary` appends it on GitHub) |

## Configuration

Optional `.pqc-check.toml` in the repository root. Unknown keys are errors.

```toml
[scan]
include = ["**"]
exclude = ["docs/**", "**/fixtures/**"]
use_default_excludes = true      # .git, node_modules, vendor, dist, build, target, ...
max_file_size = 1048576

[gate]
fail_level = "warning"           # note | warning | error
fail_on_stale_baseline = true

[baseline]
path = ".pqc-check/baseline.json"
phase_deadlines = { "1" = "2027-06-30", "2" = "2029-12-31" }

[rules]
packs = ["tools/pqc-rules.toml"] # your own rules, same format as the built-in packs
disable = { PQC-AGI-001 = "algorithm agility handled by our JOSE wrapper" }
```

A single finding is suppressed with a comment on the same line or the line above. The
reason is mandatory; an ignore without one is reported as `PQC-META-001`.

```sh
# pqc-check: ignore PQC-HYG-002 -- lab appliance, certificate pinned out of band
curl -k https://192.0.2.10/api
```

Rules that may never be baselined (committed private keys, missing reasons) can only be
fixed or suppressed inline.

## Gate model

| Status | Blocks | Meaning |
| --- | --- | --- |
| `new` | yes | not in the baseline, at or above `fail_level` |
| `overdue` | yes | in the baseline, deadline before the as-of date |
| `not-baselineable` | yes | the rule forbids baselining |
| stale entry | yes* | baseline entry without a finding (* unless `fail_on_stale_baseline = false`) |
| `baselined` | no | accepted, deadline not reached |
| `below-threshold` | no | new, but below `fail_level` |
| `suppressed` | no | inline ignore with a reason |

Details, fingerprints and the as-of date: [docs/gate-model.md](docs/gate-model.md).

## Custom rules

Organisations add rules in their own TOML packs (`[rules] packs` or `--rules FILE`).
Every rule declares files, a matcher, a message, a remediation and examples; ids must not
start with `PQC-`. The format is described in [CONTRIBUTING.md](CONTRIBUTING.md#rule-format).

## Limits

pqc-check is a pattern scanner, not a data-flow analyser. It reports where classical
cryptography is configured or called, not whether a specific code path is reachable. It
does not inspect binaries, container images or live endpoints. It complements, and does
not replace, a cryptographic inventory and TLS/SSH endpoint scans.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Licensed under the [MIT License](LICENSE).
