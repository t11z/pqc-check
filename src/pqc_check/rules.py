"""Rule packs: TOML files of rules, each with its own positive and negative examples."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from pqc_check.matchers import Matcher, RuleError, build_matcher

LEVELS = ("note", "warning", "error")
LEVEL_RANK = {level: rank for rank, level in enumerate(LEVELS)}
CATEGORIES = ("kex", "secrets", "primitive", "iac", "agility", "hygiene", "meta")
ID_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
BUILTIN_PREFIX = "PQC-"

_RULE_KEYS = {
    "id",
    "title",
    "category",
    "level",
    "phase",
    "baselineable",
    "files",
    "exclude",
    "message",
    "remediation",
    "references",
    "once_per_file",
    "match",
    "examples",
}
_EXAMPLE_KEYS = {"path", "content", "expect"}


@dataclass(frozen=True)
class Example:
    path: str
    content: str
    expect: int


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    level: str
    phase: int
    baselineable: bool
    files: tuple[str, ...]
    exclude: tuple[str, ...]
    message: str
    remediation: str
    references: tuple[str, ...]
    once_per_file: bool
    matcher: Matcher = field(compare=False, repr=False)
    examples: tuple[Example, ...] = ()
    source: str = "builtin"


def _require(raw: dict[str, Any], key: str, kind: type, where: str) -> Any:
    if key not in raw:
        raise RuleError(f"{where}: missing '{key}'")
    value = raw[key]
    if not isinstance(value, kind):
        raise RuleError(f"{where}: '{key}' must be {kind.__name__}")
    return value


def _str_list(
    raw: dict[str, Any], key: str, where: str, default: tuple[str, ...] = ()
) -> tuple[str, ...]:
    value = raw.get(key, list(default))
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise RuleError(f"{where}: '{key}' must be a list of strings")
    return tuple(value)


def parse_rule(raw: dict[str, Any], source: str) -> Rule:
    rid = raw.get("id", "<missing id>")
    where = f"{source}: rule {rid}"
    unknown = sorted(set(raw) - _RULE_KEYS)
    if unknown:
        raise RuleError(f"{where}: unknown keys {', '.join(unknown)}")
    rid = _require(raw, "id", str, where)
    if not ID_RE.match(rid):
        raise RuleError(f"{where}: id must look like ABC-XYZ-001")
    if source != "builtin" and rid.startswith(BUILTIN_PREFIX):
        raise RuleError(f"{where}: the '{BUILTIN_PREFIX}' prefix is reserved for built-in rules")
    level = _require(raw, "level", str, where)
    if level not in LEVELS:
        raise RuleError(f"{where}: level must be one of {', '.join(LEVELS)}")
    category = _require(raw, "category", str, where)
    if category not in CATEGORIES:
        raise RuleError(f"{where}: category must be one of {', '.join(CATEGORIES)}")
    phase = _require(raw, "phase", int, where)
    if not 0 <= phase <= 3:
        raise RuleError(f"{where}: phase must be 0..3")
    files = _str_list(raw, "files", where)
    if not files:
        raise RuleError(f"{where}: 'files' must not be empty")
    match = _require(raw, "match", dict, where)
    try:
        matcher = build_matcher(match)
    except RuleError as exc:
        raise RuleError(f"{where}: {exc}") from exc
    examples = []
    for i, ex in enumerate(raw.get("examples", [])):
        ewhere = f"{where}: example {i + 1}"
        if not isinstance(ex, dict) or set(ex) - _EXAMPLE_KEYS:
            raise RuleError(f"{ewhere}: allowed keys are {', '.join(sorted(_EXAMPLE_KEYS))}")
        examples.append(
            Example(
                path=_require(ex, "path", str, ewhere),
                content=_require(ex, "content", str, ewhere),
                expect=_require(ex, "expect", int, ewhere),
            )
        )
    return Rule(
        id=rid,
        title=_require(raw, "title", str, where),
        category=category,
        level=level,
        phase=phase,
        baselineable=bool(raw.get("baselineable", True)),
        files=files,
        exclude=_str_list(raw, "exclude", where),
        message=_require(raw, "message", str, where).strip(),
        remediation=_require(raw, "remediation", str, where).strip(),
        references=_str_list(raw, "references", where),
        once_per_file=bool(raw.get("once_per_file", False)),
        matcher=matcher,
        examples=tuple(examples),
        source=source,
    )


def parse_pack(text: str, source: str) -> list[Rule]:
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RuleError(f"{source}: invalid TOML: {exc}") from exc
    unknown = sorted(set(doc) - {"rule"})
    if unknown:
        raise RuleError(f"{source}: unknown top-level keys {', '.join(unknown)}")
    raw_rules = doc.get("rule", [])
    if not isinstance(raw_rules, list):
        raise RuleError(f"{source}: 'rule' must be an array of tables")
    return [parse_rule(r, source) for r in raw_rules]


def load_builtin_rules() -> list[Rule]:
    root = resources.files("pqc_check") / "rules"
    rules: list[Rule] = []
    for entry in sorted(root.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".toml"):
            rules.extend(parse_pack(entry.read_text(encoding="utf-8"), "builtin"))
    return rules


def load_rules(extra_packs: list[Path] | None = None) -> list[Rule]:
    rules = load_builtin_rules()
    for pack in extra_packs or []:
        try:
            text = pack.read_text(encoding="utf-8")
        except OSError as exc:
            raise RuleError(f"cannot read rule pack {pack}: {exc}") from exc
        rules.extend(parse_pack(text, str(pack)))
    seen: set[str] = set()
    for rule in rules:
        if rule.id in seen:
            raise RuleError(f"duplicate rule id {rule.id}")
        seen.add(rule.id)
    return sorted(rules, key=lambda r: r.id)


def meta_suppression_rule() -> Rule:
    """Built-in rule for ignore comments without a reason; produced by the engine itself."""
    return parse_rule(
        {
            "id": "PQC-META-001",
            "title": "Inline ignore without a reason",
            "category": "meta",
            "level": "error",
            "phase": 0,
            "baselineable": False,
            "files": ["**"],
            "message": "A `pqc-check: ignore` comment names this rule but gives no reason, so it "
            "does not suppress the finding.",
            "remediation": "Add the reason after ` -- `, for example "
            "`pqc-check: ignore PQC-HYG-002 -- lab devices use certificate pinning`.",
            "match": {"type": "regex", "pattern": "(?!)"},
        },
        "builtin",
    )
