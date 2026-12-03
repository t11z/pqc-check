"""The baseline: accepted existing findings, each with an optional deadline.

Written with sorted keys and entries so that regenerating it from the same commit yields
the same bytes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pqc_check.config import DATE_RE
from pqc_check.engine import Finding

BASELINE_VERSION = 1


class BaselineError(ValueError):
    """The baseline file is invalid."""


@dataclass
class Entry:
    fingerprint: str
    rule: str
    path: str
    snippet: str
    deadline: str | None = None
    note: str = ""

    def to_json(self) -> dict[str, str]:
        data = {
            "fingerprint": self.fingerprint,
            "rule": self.rule,
            "path": self.path,
            "snippet": self.snippet,
        }
        if self.deadline:
            data["deadline"] = self.deadline
        if self.note:
            data["note"] = self.note
        return data


@dataclass
class Baseline:
    entries: dict[str, Entry] = field(default_factory=dict)

    def sorted_entries(self) -> list[Entry]:
        return sorted(self.entries.values(), key=lambda e: (e.path, e.rule, e.fingerprint))


def load_baseline(path: Path) -> Baseline:
    if not path.is_file():
        return Baseline()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BaselineError(f"{path}: cannot read baseline: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("version") != BASELINE_VERSION:
        raise BaselineError(f'{path}: expected an object with "version": {BASELINE_VERSION}')
    baseline = Baseline()
    for i, raw in enumerate(doc.get("entries", [])):
        where = f"{path}: entry {i + 1}"
        if not isinstance(raw, dict):
            raise BaselineError(f"{where}: must be an object")
        unknown = sorted(set(raw) - {"fingerprint", "rule", "path", "snippet", "deadline", "note"})
        if unknown:
            raise BaselineError(f"{where}: unknown keys {', '.join(unknown)}")
        for key in ("fingerprint", "rule", "path"):
            if not isinstance(raw.get(key), str) or not raw[key]:
                raise BaselineError(f"{where}: '{key}' must be a non-empty string")
        deadline = raw.get("deadline")
        if deadline is not None and not (isinstance(deadline, str) and DATE_RE.match(deadline)):
            raise BaselineError(f"{where}: 'deadline' must be YYYY-MM-DD")
        entry = Entry(
            fingerprint=raw["fingerprint"],
            rule=raw["rule"],
            path=raw["path"],
            snippet=str(raw.get("snippet", "")),
            deadline=deadline,
            note=str(raw.get("note", "")),
        )
        if entry.fingerprint in baseline.entries:
            raise BaselineError(f"{where}: duplicate fingerprint {entry.fingerprint}")
        baseline.entries[entry.fingerprint] = entry
    return baseline


def dump_baseline(baseline: Baseline) -> str:
    doc = {"version": BASELINE_VERSION, "entries": [e.to_json() for e in baseline.sorted_entries()]}
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


@dataclass
class UpdateSummary:
    added: int = 0
    kept: int = 0
    pruned: int = 0
    stale_kept: int = 0
    refused: list[Finding] = field(default_factory=list)


def update_baseline(
    baseline: Baseline,
    findings: list[Finding],
    phase_deadlines: dict[int, str],
    prune: bool,
) -> tuple[Baseline, UpdateSummary]:
    """Add every current, unsuppressed, baselineable finding; keep metadata of known ones."""
    summary = UpdateSummary()
    result = Baseline()
    current = {f.fingerprint: f for f in findings if f.suppressed is None}
    for fp, finding in current.items():
        if not finding.rule.baselineable:
            summary.refused.append(finding)
            continue
        if fp in baseline.entries:
            result.entries[fp] = baseline.entries[fp]
            summary.kept += 1
        else:
            result.entries[fp] = Entry(
                fingerprint=fp,
                rule=finding.rule.id,
                path=finding.path,
                snippet=finding.snippet,
                deadline=phase_deadlines.get(finding.rule.phase),
            )
            summary.added += 1
    for fp, entry in baseline.entries.items():
        if fp in result.entries or (fp in current and not current[fp].rule.baselineable):
            continue
        if prune:
            summary.pruned += 1
        else:
            result.entries[fp] = entry
            summary.stale_kept += 1
    summary.refused.sort(key=lambda f: (f.path, f.line, f.rule.id))
    return result, summary
