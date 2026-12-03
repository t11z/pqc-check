"""Ties generated docs and integration templates to the code."""

from __future__ import annotations

import re
from pathlib import Path

from pqc_check import __version__
from pqc_check.cli import _rules_markdown, build_parser
from pqc_check.rules import load_rules, meta_suppression_rule

ROOT = Path(__file__).resolve().parent.parent


def test_docs_rules_md_is_current():
    rules = sorted([*load_rules(), meta_suppression_rule()], key=lambda r: r.id)
    expected = _rules_markdown(rules)
    actual = (ROOT / "docs" / "rules.md").read_text(encoding="utf-8")
    assert actual == expected, "run: pqc-check rules --format markdown > docs/rules.md"


def _cli_flags() -> set[str]:
    flags: set[str] = set()
    parser = build_parser()
    for action in parser._subparsers._group_actions:
        for sub in action.choices.values():
            for a in sub._actions:
                flags.update(o for o in a.option_strings if o.startswith("--"))
    return flags


TEMPLATES = [
    "action.yml",
    "Dockerfile",
    ".pre-commit-hooks.yaml",
    *[str(p.relative_to(ROOT)) for p in sorted((ROOT / "integrations").rglob("*")) if p.is_file()],
    "docs/integrations.md",
    "README.md",
]


INVOCATION = re.compile(r"(pqc-check|pqc_check)\s+(scan|baseline|rules)\b")


def test_templates_use_only_existing_flags():
    known = _cli_flags() | {"--version", "--help"}
    for rel in TEMPLATES:
        text = (ROOT / rel).read_text(encoding="utf-8")
        for line in text.splitlines():
            m = INVOCATION.search(line)
            if not m:
                continue
            for flag in re.findall(r"(?<![\w-])--[a-z][a-z-]+", line[m.start() :]):
                assert flag in known, f"{rel}: unknown flag {flag} in: {line.strip()}"


def test_changelog_mentions_current_version():
    assert f"## [{__version__}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_integration_templates_exist_for_each_ci():
    for rel in [
        "action.yml",
        "integrations/gitlab/pqc-check.gitlab-ci.yml",
        "integrations/bitbucket/bitbucket-pipelines.yml",
        "integrations/azure-devops/pqc-check.yml",
        "integrations/jenkins/Jenkinsfile",
        "integrations/generic/pqc-check.sh",
    ]:
        assert (ROOT / rel).is_file(), rel
