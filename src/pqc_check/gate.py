"""The gate: decides pass/fail from findings, the baseline and the as-of date."""

from __future__ import annotations

from dataclasses import dataclass, field

from pqc_check.baseline import Baseline, Entry
from pqc_check.engine import Finding
from pqc_check.rules import LEVEL_RANK

# Status of a finding after gating.
NEW = "new"  # not in the baseline, at or above the fail level: blocks
OVERDUE = "overdue"  # in the baseline, deadline passed: blocks
NOT_BASELINEABLE = "not-baselineable"  # rule may never be baselined: blocks
BASELINED = "baselined"  # accepted, deadline not reached
BELOW_THRESHOLD = "below-threshold"  # new, but below the fail level: reported only
SUPPRESSED = "suppressed"  # inline ignore with a reason

BLOCKING = frozenset({NEW, OVERDUE, NOT_BASELINEABLE})


@dataclass
class GatedFinding:
    finding: Finding
    status: str
    entry: Entry | None = None

    @property
    def blocking(self) -> bool:
        return self.status in BLOCKING


@dataclass
class GateResult:
    findings: list[GatedFinding]
    stale: list[Entry]
    stale_blocking: bool
    as_of: str
    fail_level: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def blocking(self) -> list[GatedFinding]:
        return [g for g in self.findings if g.blocking]

    @property
    def passed(self) -> bool:
        return not self.blocking and not (self.stale and self.stale_blocking)


def evaluate(
    findings: list[Finding],
    baseline: Baseline,
    fail_level: str,
    as_of: str,
    fail_on_stale: bool,
) -> GateResult:
    threshold = LEVEL_RANK[fail_level]
    gated: list[GatedFinding] = []
    matched: set[str] = set()
    for f in findings:
        entry = baseline.entries.get(f.fingerprint)
        if entry is not None:
            matched.add(f.fingerprint)
        if f.suppressed is not None:
            status = SUPPRESSED
        elif not f.rule.baselineable:
            status = NOT_BASELINEABLE
        elif entry is not None:
            status = OVERDUE if entry.deadline and entry.deadline < as_of else BASELINED
        elif LEVEL_RANK[f.rule.level] >= threshold:
            status = NEW
        else:
            status = BELOW_THRESHOLD
        gated.append(GatedFinding(finding=f, status=status, entry=entry))
    stale = sorted(
        (e for fp, e in baseline.entries.items() if fp not in matched),
        key=lambda e: (e.path, e.rule, e.fingerprint),
    )
    counts: dict[str, int] = {}
    for g in gated:
        counts[g.status] = counts.get(g.status, 0) + 1
    counts["stale"] = len(stale)
    return GateResult(
        findings=gated,
        stale=stale,
        stale_blocking=fail_on_stale,
        as_of=as_of,
        fail_level=fail_level,
        counts=dict(sorted(counts.items())),
    )
