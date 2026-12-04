"""The scan: files x rules -> findings with stable fingerprints and inline suppressions."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from pqc_check.config import Config
from pqc_check.files import DEFAULT_EXCLUDES, list_files, matches_any, read_text
from pqc_check.matchers import Hit
from pqc_check.rules import Rule

FINGERPRINT_VERSION = "v1"

# `pqc-check: ignore PQC-KEX-001 -- reason` on the finding's line or the line above.
SUPPRESS_RE = re.compile(
    r"pqc-check:\s*ignore\s+(?P<ids>[A-Z][A-Z0-9-]*(?:\s*,\s*[A-Z][A-Z0-9-]*)*)"
    r"(?:\s+--\s*(?P<reason>.*?))?\s*(?:\*/|-->|#\}|%\})?\s*$"
)

META_SUPPRESSION_RULE_ID = "PQC-META-001"


@dataclass
class Finding:
    rule: Rule
    path: str
    line: int
    snippet: str
    fingerprint: str = ""
    suppressed: str | None = None


@dataclass
class ScanResult:
    findings: list[Finding]
    files_scanned: int
    file_source: str
    rules: list[Rule]
    disabled: dict[str, str] = field(default_factory=dict)


def normalize(snippet: str) -> str:
    return " ".join(snippet.split())


def fingerprint(rule_id: str, path: str, snippet: str, occurrence: int) -> str:
    """Stable across line moves: rule, path, normalised line text and occurrence index."""
    material = "\0".join((FINGERPRINT_VERSION, rule_id, path, normalize(snippet), str(occurrence)))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def _suppressions(lines: list[str], line: int) -> list[tuple[set[str], str]]:
    found = []
    for candidate in (line, line - 1):
        if 0 < candidate <= len(lines):
            m = SUPPRESS_RE.search(lines[candidate - 1])
            if m:
                ids = {i.strip() for i in m.group("ids").split(",")}
                found.append((ids, (m.group("reason") or "").strip()))
    return found


def applicable(rule: Rule, path: str) -> bool:
    return matches_any(path, rule.files) and not matches_any(path, rule.exclude)


def scan(
    root: Path,
    config: Config,
    rules: list[Rule],
    meta_rule: Rule,
    use_git: bool = True,
    skip: frozenset[str] = frozenset(),
) -> ScanResult:
    """Scan the repository. `skip` holds repo-relative paths of pqc-check's own inputs
    (baseline, config, rule packs): they quote the very patterns the rules look for."""
    active = [r for r in rules if r.id not in config.disabled_rules]
    paths, source = list_files(root, use_git=use_git)
    excludes = (
        (*DEFAULT_EXCLUDES, *config.exclude) if config.use_default_excludes else config.exclude
    )
    selected = [
        p
        for p in paths
        if p not in skip and matches_any(p, config.include) and not matches_any(p, excludes)
    ]

    findings: list[Finding] = []
    scanned = 0
    for path in selected:
        relevant = [r for r in active if applicable(r, path)]
        if not relevant:
            continue
        text = read_text(root, path, config.max_file_size)
        if text is None:
            continue
        scanned += 1
        lines = text.split("\n")
        unreasoned: dict[int, str] = {}
        for rule in relevant:
            hits = sorted(set(rule.matcher.find(path, text)))
            if rule.once_per_file:
                hits = hits[:1]
            for hit in hits:
                finding, missing_reason = _finding(rule, path, hit, lines)
                findings.append(finding)
                if missing_reason:
                    unreasoned.setdefault(hit.line, hit.snippet)
        # An ignore comment without a reason does not suppress and is itself a finding.
        findings.extend(
            Finding(rule=meta_rule, path=path, line=line, snippet=snippet)
            for line, snippet in sorted(unreasoned.items())
        )
    _assign_fingerprints(findings)
    findings.sort(key=lambda f: (f.path, f.line, f.rule.id, f.fingerprint))
    return ScanResult(
        findings=findings,
        files_scanned=scanned,
        file_source=source,
        rules=active,
        disabled=dict(sorted(config.disabled_rules.items())),
    )


def _finding(rule: Rule, path: str, hit: Hit, lines: list[str]) -> tuple[Finding, bool]:
    """Build a finding; the flag is True when an ignore comment names it without a reason."""
    finding = Finding(rule=rule, path=path, line=hit.line, snippet=hit.snippet)
    for ids, reason in _suppressions(lines, hit.line):
        if rule.id in ids:
            if not reason:
                return finding, True
            finding.suppressed = reason
            break
    return finding, False


def _assign_fingerprints(findings: list[Finding]) -> None:
    counts: dict[tuple[str, str, str], int] = {}
    for f in sorted(findings, key=lambda f: (f.path, f.line, f.rule.id)):
        key = (f.rule.id, f.path, normalize(f.snippet))
        occurrence = counts.get(key, 0)
        counts[key] = occurrence + 1
        f.fingerprint = fingerprint(f.rule.id, f.path, f.snippet, occurrence)
