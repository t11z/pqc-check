"""Per-repository configuration from `.pqc-check.toml`.

Unknown keys are errors: a typo must not silently change what the gate checks.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pqc_check.rules import LEVELS

CONFIG_FILENAME = ".pqc-check.toml"
DEFAULT_BASELINE = ".pqc-check/baseline.json"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ConfigError(ValueError):
    """The configuration is invalid."""


@dataclass
class Config:
    include: tuple[str, ...] = ("**",)
    exclude: tuple[str, ...] = ()
    use_default_excludes: bool = True
    max_file_size: int = 1_048_576
    fail_level: str = "warning"
    fail_on_stale_baseline: bool = True
    baseline_path: str = DEFAULT_BASELINE
    phase_deadlines: dict[int, str] = field(default_factory=dict)
    rule_packs: tuple[str, ...] = ()
    disabled_rules: dict[str, str] = field(default_factory=dict)
    source: str | None = None


def _check_keys(table: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown keys {', '.join(unknown)}")


def _strings(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where} must be a list of strings")
    return tuple(value)


def parse_config(text: str, source: str) -> Config:
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: invalid TOML: {exc}") from exc
    _check_keys(doc, {"scan", "gate", "baseline", "rules"}, source)
    cfg = Config(source=source)

    scan = doc.get("scan", {})
    _check_keys(
        scan, {"include", "exclude", "use_default_excludes", "max_file_size"}, f"{source} [scan]"
    )
    if "include" in scan:
        cfg.include = _strings(scan["include"], "[scan] include")
    if "exclude" in scan:
        cfg.exclude = _strings(scan["exclude"], "[scan] exclude")
    if "use_default_excludes" in scan:
        cfg.use_default_excludes = bool(scan["use_default_excludes"])
    if "max_file_size" in scan:
        if not isinstance(scan["max_file_size"], int) or scan["max_file_size"] <= 0:
            raise ConfigError("[scan] max_file_size must be a positive integer")
        cfg.max_file_size = scan["max_file_size"]

    gate = doc.get("gate", {})
    _check_keys(gate, {"fail_level", "fail_on_stale_baseline"}, f"{source} [gate]")
    if "fail_level" in gate:
        if gate["fail_level"] not in LEVELS:
            raise ConfigError(f"[gate] fail_level must be one of {', '.join(LEVELS)}")
        cfg.fail_level = gate["fail_level"]
    if "fail_on_stale_baseline" in gate:
        cfg.fail_on_stale_baseline = bool(gate["fail_on_stale_baseline"])

    baseline = doc.get("baseline", {})
    _check_keys(baseline, {"path", "phase_deadlines"}, f"{source} [baseline]")
    if "path" in baseline:
        if not isinstance(baseline["path"], str) or not baseline["path"]:
            raise ConfigError("[baseline] path must be a non-empty string")
        cfg.baseline_path = baseline["path"]
    for key, value in baseline.get("phase_deadlines", {}).items():
        if not (isinstance(key, str) and key.isdigit() and 0 <= int(key) <= 3):
            raise ConfigError('[baseline] phase_deadlines keys must be phases "0".."3"')
        if not (isinstance(value, str) and DATE_RE.match(value)):
            raise ConfigError(f"[baseline] phase_deadlines.{key} must be YYYY-MM-DD")
        cfg.phase_deadlines[int(key)] = value

    rules = doc.get("rules", {})
    _check_keys(rules, {"packs", "disable"}, f"{source} [rules]")
    if "packs" in rules:
        cfg.rule_packs = _strings(rules["packs"], "[rules] packs")
    for rule_id, reason in rules.get("disable", {}).items():
        if not isinstance(reason, str) or not reason.strip():
            raise ConfigError(f"[rules.disable] {rule_id}: a non-empty reason is required")
        cfg.disabled_rules[rule_id] = reason.strip()
    return cfg


def load_config(root: Path, explicit: Path | None = None) -> Config:
    path = explicit if explicit is not None else root / CONFIG_FILENAME
    if not path.is_file():
        if explicit is not None:
            raise ConfigError(f"config file not found: {explicit}")
        return Config()
    return parse_config(path.read_text(encoding="utf-8"), str(path))
