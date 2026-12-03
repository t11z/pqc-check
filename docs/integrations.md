# Integrations

pqc-check is one command with stable exit codes (`0` pass, `1` gate failed, `2` error).
Every integration runs `pqc-check scan` and hands one of the report formats to the
platform. Pin a release tag in every template; the rules change between releases.

## Distribution channels

| Channel | Use |
| --- | --- |
| Container `ghcr.io/t11z/pqc-check:<version>` | GitLab, Bitbucket, Jenkins, any Docker runner. No `ENTRYPOINT`; run `pqc-check scan <path>`. |
| Release tarball + Python 3.11+ | runners without Docker: `PYTHONPATH=<checkout>/src python3 -m pqc_check scan .` |
| `pip install "pqc-check @ https://github.com/t11z/pqc-check/archive/refs/tags/v<version>.tar.gz"` | Azure Pipelines, local use |
| GitHub Action `t11z/pqc-check@v<version>` | GitHub Actions (composite, needs Python 3.11+ on the runner) |
| pre-commit hook `pqc-check` | developer machines |

## GitHub Actions

```yaml
name: pqc-check
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  pqc-check:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      security-events: write   # only for the SARIF upload
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - uses: t11z/pqc-check@v0.1.0
        with:
          fail-level: warning
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: pqc-check.sarif
          category: pqc-check
```

Inputs: `path`, `config`, `baseline`, `fail-level`, `sarif` (empty disables the file),
`summary` (`true` appends a Markdown summary to the job summary). Code scanning needs
GitHub Advanced Security on private repositories; without it, drop the upload step and
rely on the exit code and job summary.

## GitLab CI

```yaml
include:
  - remote: https://raw.githubusercontent.com/t11z/pqc-check/v0.1.0/integrations/gitlab/pqc-check.gitlab-ci.yml
```

The job writes a Code Quality report (merge request widget), a JUnit report and a SARIF
artifact. Set `PQC_CHECK_ARGS` for extra flags, for example `--fail-level error`. Self-
managed instances without internet access can mirror the image and set
`PQC_CHECK_IMAGE`.

## Bitbucket Pipelines

Copy the step from [`integrations/bitbucket/bitbucket-pipelines.yml`](../integrations/bitbucket/bitbucket-pipelines.yml).
JUnit files under `test-results/` show up in the pipeline's test view.

## Azure Pipelines

Reference [`integrations/azure-devops/pqc-check.yml`](../integrations/azure-devops/pqc-check.yml)
as a step template from a repository resource pinned to a tag, or copy its steps. It
publishes JUnit test results and a `CodeAnalysisLogs` artifact with the SARIF file, which
the SARIF SAST Scans Tab extension and GitHub Advanced Security for Azure DevOps display.

## Jenkins

[`integrations/jenkins/Jenkinsfile`](../integrations/jenkins/Jenkinsfile) runs the
container on the agent, publishes JUnit results and, with the Warnings Next Generation
plugin, the SARIF findings.

## Other systems

[`integrations/generic/pqc-check.sh`](../integrations/generic/pqc-check.sh) uses Docker
when available and otherwise downloads the pinned release and runs it with Python:

```bash
sh integrations/generic/pqc-check.sh scan . --output junit=pqc-check.xml
```

## pre-commit

```yaml
repos:
  - repo: https://github.com/t11z/pqc-check
    rev: v0.1.0
    hooks:
      - id: pqc-check
```

The hook scans the whole repository; with a baseline in place only new findings fail.

## Determinism in CI

- Use a Git checkout. A shallow clone (`fetch-depth: 1`, `GIT_DEPTH: 1`) is enough:
  pqc-check needs the tracked file list and the HEAD commit date, not history.
- The container image and the Action run Git with `safe.directory=*`, so checkouts owned
  by another user (Docker volume mounts) work.
- To evaluate deadlines against another date, set `PQC_CHECK_AS_OF=YYYY-MM-DD` or pass
  `--as-of`. Without Git, pqc-check falls back to today's date and walks the directory;
  the report then says it is not commit-deterministic.
