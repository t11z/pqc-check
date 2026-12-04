"""Output formats. Every reporter is a pure function of the report; no timestamps, no
absolute paths, stable ordering. One format per CI ecosystem:

- text      human-readable console output (default)
- json      complete machine-readable result
- sarif     SARIF 2.1.0: GitHub code scanning, Azure DevOps, many IDEs and platforms
- codeclimate  GitLab Code Quality report (merge request widget)
- junit     JUnit XML: Azure DevOps, Bitbucket, Jenkins, CircleCI, TeamCity test views
- markdown  job summaries and pull request comments
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr

from pqc_check import __version__
from pqc_check.engine import ScanResult
from pqc_check.gate import BLOCKING, GatedFinding, GateResult
from pqc_check.rules import Rule

INFORMATION_URI = "https://github.com/t11z/pqc-check"
RULE_DOCS = INFORMATION_URI + "/blob/main/docs/rules.md#"


@dataclass(frozen=True)
class Report:
    scan: ScanResult
    gate: GateResult
    as_of_source: str  # commit-date | explicit | today

    @property
    def deterministic(self) -> bool:
        return self.scan.file_source == "git" and self.as_of_source != "today"


def _anchor(rule_id: str) -> str:
    return RULE_DOCS + rule_id.lower()


def _reason(g: GatedFinding) -> str:
    if g.status == "overdue" and g.entry is not None:
        return f"baseline deadline {g.entry.deadline} passed"
    return {
        "new": "new finding",
        "not-baselineable": "may not be baselined",
        "baselined": "baselined"
        + (f" until {g.entry.deadline}" if g.entry and g.entry.deadline else ""),
        "below-threshold": "below fail level",
        "suppressed": f"suppressed: {g.finding.suppressed}",
    }.get(g.status, g.status)


def _summary_line(report: Report) -> str:
    gate = report.gate
    verdict = "PASS" if gate.passed else "FAIL"
    blocking = len(gate.blocking) + (len(gate.stale) if gate.stale_blocking else 0)
    c = gate.counts
    return (
        f"{verdict}: {blocking} blocking, {c.get('baselined', 0)} baselined, "
        f"{c.get('suppressed', 0)} suppressed, {c.get('below-threshold', 0)} below fail level, "
        f"{len(gate.stale)} stale baseline entries"
    )


def render_text(report: Report) -> str:
    gate = report.gate
    out = [
        f"pqc-check {__version__} | as-of {gate.as_of} ({report.as_of_source}) | "
        f"{report.scan.files_scanned} files via {report.scan.file_source} | "
        f"fail level {gate.fail_level}",
    ]
    if not report.deterministic:
        out.append(
            "note: result is not commit-deterministic (no Git checkout or as-of from today's date)"
        )
    sections = [
        ("Blocking", [g for g in gate.findings if g.blocking]),
        ("Reported, not blocking", [g for g in gate.findings if g.status == "below-threshold"]),
    ]
    for title, items in sections:
        if not items:
            continue
        out.append("")
        out.append(f"{title}:")
        for g in items:
            f = g.finding
            out.append(
                f"  {f.path}:{f.line}  {f.rule.id}  [{f.rule.level}]  {f.rule.title} ({_reason(g)})"
            )
            out.append(f"      {f.snippet[:160]}")
            if g.blocking:
                out.append(f"      fix: {f.rule.remediation}")
    if gate.stale:
        out.append("")
        out.append(
            "Stale baseline entries (finding no longer present; run `pqc-check baseline --prune`):"
        )
        for e in gate.stale:
            out.append(f"  {e.path}  {e.rule}  {e.fingerprint}")
    if report.scan.disabled:
        out.append("")
        out.append("Disabled rules:")
        for rid, reason in report.scan.disabled.items():
            out.append(f"  {rid}: {reason}")
    out.append("")
    out.append(_summary_line(report))
    return "\n".join(out) + "\n"


def _finding_json(g: GatedFinding) -> dict[str, object]:
    f = g.finding
    data: dict[str, object] = {
        "rule": f.rule.id,
        "title": f.rule.title,
        "category": f.rule.category,
        "level": f.rule.level,
        "phase": f.rule.phase,
        "path": f.path,
        "line": f.line,
        "snippet": f.snippet,
        "fingerprint": f.fingerprint,
        "status": g.status,
        "blocking": g.blocking,
    }
    if f.suppressed is not None:
        data["suppression_reason"] = f.suppressed
    if g.entry is not None and g.entry.deadline:
        data["deadline"] = g.entry.deadline
    return data


def render_json(report: Report) -> str:
    gate = report.gate
    doc = {
        "tool": {"name": "pqc-check", "version": __version__},
        "as_of": gate.as_of,
        "as_of_source": report.as_of_source,
        "deterministic": report.deterministic,
        "file_source": report.scan.file_source,
        "files_scanned": report.scan.files_scanned,
        "fail_level": gate.fail_level,
        "passed": gate.passed,
        "counts": gate.counts,
        "findings": [_finding_json(g) for g in gate.findings],
        "stale_baseline_entries": [e.to_json() for e in gate.stale],
        "disabled_rules": report.scan.disabled,
    }
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


_SARIF_LEVEL = {"error": "error", "warning": "warning", "note": "note"}


def _sarif_rule(rule: Rule) -> dict[str, object]:
    return {
        "id": rule.id,
        "name": rule.id.replace("-", ""),
        "shortDescription": {"text": rule.title},
        "fullDescription": {"text": rule.message},
        "help": {"text": rule.remediation, "markdown": rule.remediation},
        "helpUri": _anchor(rule.id),
        "defaultConfiguration": {"level": _SARIF_LEVEL[rule.level]},
        "properties": {
            "tags": ["security", "cryptography", "post-quantum", rule.category],
            "pqc-phase": rule.phase,
        },
    }


def render_sarif(report: Report) -> str:
    gate = report.gate
    used = {g.finding.rule.id: g.finding.rule for g in gate.findings}
    rules = [_sarif_rule(r) for _, r in sorted(used.items())]
    index = {rid: i for i, (rid, _) in enumerate(sorted(used.items()))}
    results = []
    for g in gate.findings:
        f = g.finding
        result: dict[str, object] = {
            "ruleId": f.rule.id,
            "ruleIndex": index[f.rule.id],
            "level": _SARIF_LEVEL[f.rule.level],
            "message": {"text": f"{f.rule.message} ({_reason(g)})"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": f.path, "uriBaseId": "%SRCROOT%"},
                        "region": {"startLine": f.line},
                    }
                }
            ],
            "partialFingerprints": {"pqcCheck/v1": f.fingerprint},
            "baselineState": "new"
            if g.status in BLOCKING and g.status != "overdue"
            else "unchanged",
            "properties": {"pqc-status": g.status, "blocking": g.blocking},
        }
        if f.suppressed is not None:
            result["suppressions"] = [{"kind": "inSource", "justification": f.suppressed}]
        results.append(result)
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "pqc-check",
                        "version": __version__,
                        "semanticVersion": __version__,
                        "informationUri": INFORMATION_URI,
                        "rules": rules,
                    }
                },
                "originalUriBaseIds": {"%SRCROOT%": {"uri": "./"}},
                "results": results,
                "properties": {"as_of": gate.as_of, "passed": gate.passed},
            }
        ],
    }
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


_CODECLIMATE_SEVERITY = {"error": "critical", "warning": "major", "note": "info"}


def render_codeclimate(report: Report) -> str:
    """GitLab Code Quality: suppressed findings are omitted, the rest carry their status."""
    issues = []
    for g in report.gate.findings:
        if g.status == "suppressed":
            continue
        f = g.finding
        issues.append(
            {
                "type": "issue",
                "check_name": f.rule.id,
                "description": f"{f.rule.id} {f.rule.title} ({_reason(g)})",
                "categories": ["Security"],
                "severity": _CODECLIMATE_SEVERITY[f.rule.level] if g.blocking else "info",
                "fingerprint": f.fingerprint,
                "location": {"path": f.path, "lines": {"begin": f.line}},
            }
        )
    return json.dumps(issues, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render_junit(report: Report) -> str:
    """One test case per rule that produced findings, plus one for the baseline state."""
    gate = report.gate
    by_rule: dict[str, list[GatedFinding]] = {}
    for g in gate.findings:
        by_rule.setdefault(g.finding.rule.id, []).append(g)
    cases: list[str] = []
    failures = 0
    for rid in sorted(by_rule):
        items = by_rule[rid]
        rule = items[0].finding.rule
        blocking = [g for g in items if g.blocking]
        name = quoteattr(f"{rid} {rule.title}")
        classname = quoteattr(f"pqc-check.{rule.category}")
        listing = "\n".join(
            f"{g.finding.path}:{g.finding.line} [{g.status}] {g.finding.snippet[:160]}"
            for g in items
        )
        if blocking:
            failures += 1
            message = quoteattr(f"{len(blocking)} blocking finding(s)")
            body = escape(listing + "\n\nfix: " + rule.remediation)
            cases.append(
                f"    <testcase name={name} classname={classname}>\n"
                f'      <failure message={message} type="{rule.level}">{body}</failure>\n'
                f"    </testcase>"
            )
        else:
            cases.append(
                f"    <testcase name={name} classname={classname}>\n"
                f"      <system-out>{escape(listing)}</system-out>\n"
                f"    </testcase>"
            )
    stale_name = quoteattr("baseline is current")
    if gate.stale and gate.stale_blocking:
        failures += 1
        listing = escape("\n".join(f"{e.path} {e.rule} {e.fingerprint}" for e in gate.stale))
        cases.append(
            f'    <testcase name={stale_name} classname="pqc-check.baseline">\n'
            f'      <failure message="stale baseline entries" type="baseline">{listing}</failure>\n'
            f"    </testcase>"
        )
    else:
        cases.append(f'    <testcase name={stale_name} classname="pqc-check.baseline"/>')
    tests = len(cases)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuites name="pqc-check" tests="{tests}" failures="{failures}">\n'
        f'  <testsuite name="pqc-check" tests="{tests}" failures="{failures}" '
        'errors="0" skipped="0">\n' + "\n".join(cases) + "\n  </testsuite>\n</testsuites>\n"
    )


def _md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def render_markdown(report: Report) -> str:
    gate = report.gate
    out = [f"### pqc-check: {'passed' if gate.passed else 'failed'}", "", _summary_line(report), ""]
    shown = [g for g in gate.findings if g.blocking or g.status == "below-threshold"]
    if shown:
        out += ["| Status | Rule | Location | Finding |", "| --- | --- | --- | --- |"]
        for g in shown:
            f = g.finding
            out.append(
                f"| {g.status} | [{f.rule.id}]({_anchor(f.rule.id)}) | "
                f"`{_md_cell(f.path)}:{f.line}` | "
                f"{_md_cell(f.rule.title)} |"
            )
        out.append("")
    if gate.stale:
        out.append(f"{len(gate.stale)} stale baseline entries: run `pqc-check baseline --prune`.")
        out.append("")
    out.append(f"<sub>pqc-check {__version__}, as-of {gate.as_of} ({report.as_of_source})</sub>")
    return "\n".join(out) + "\n"


RENDERERS: dict[str, Callable[[Report], str]] = {
    "text": render_text,
    "json": render_json,
    "sarif": render_sarif,
    "codeclimate": render_codeclimate,
    "junit": render_junit,
    "markdown": render_markdown,
}
