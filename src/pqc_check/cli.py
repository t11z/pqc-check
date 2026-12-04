"""Command line interface.

Exit codes: 0 gate passed (or command succeeded), 1 gate failed, 2 usage or configuration
error. These are stable and the same on every CI system.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

from pqc_check import __version__
from pqc_check.baseline import BaselineError, dump_baseline, load_baseline, update_baseline
from pqc_check.config import DATE_RE, Config, ConfigError, load_config
from pqc_check.engine import ScanResult, scan
from pqc_check.files import head_commit_date
from pqc_check.gate import evaluate
from pqc_check.matchers import RuleError
from pqc_check.reporters import RENDERERS, Report, render_markdown
from pqc_check.rules import LEVELS, Rule, load_rules, meta_suppression_rule

EXIT_PASS, EXIT_FAIL, EXIT_ERROR = 0, 1, 2
AS_OF_ENV = "PQC_CHECK_AS_OF"


class UsageError(Exception):
    pass


def _resolve_as_of(root: Path, explicit: str | None, use_git: bool) -> tuple[str, str]:
    value = explicit or os.environ.get(AS_OF_ENV)
    if value:
        if not DATE_RE.match(value):
            raise UsageError(f"as-of date must be YYYY-MM-DD, got {value!r}")
        return value, "explicit"
    if use_git:
        committed = head_commit_date(root)
        if committed:
            return committed, "commit-date"
    return dt.datetime.now(dt.UTC).date().isoformat(), "today"


def _parse_outputs(values: list[str]) -> list[tuple[str, Path]]:
    outputs = []
    for value in values:
        fmt, sep, target = value.partition("=")
        if not sep or not target or fmt not in RENDERERS:
            raise UsageError(
                f"--output expects FORMAT=FILE with FORMAT in {', '.join(RENDERERS)}; got {value!r}"
            )
        outputs.append((fmt, Path(target)))
    return outputs


def _setup(args: argparse.Namespace) -> tuple[Path, Config, list[Rule]]:
    root = Path(args.path).resolve()
    if not root.is_dir():
        raise UsageError(f"not a directory: {args.path}")
    config = load_config(root, Path(args.config) if args.config else None)
    packs = [root / p for p in config.rule_packs] + [Path(p) for p in args.rules]
    rules = load_rules(packs)
    known = {r.id for r in rules}
    unknown = sorted(set(config.disabled_rules) - known)
    if unknown:
        raise ConfigError(f"[rules.disable] names unknown rules: {', '.join(unknown)}")
    return root, config, rules


def _baseline_path(root: Path, config: Config, override: str | None) -> Path:
    return Path(override) if override else root / config.baseline_path


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def _own_inputs(root: Path, config: Config, args: argparse.Namespace) -> frozenset[str]:
    """Repo-relative paths of the baseline, config and rule packs, which are never scanned."""
    candidates = [_baseline_path(root, config, args.baseline)]
    candidates.append(Path(args.config) if args.config else root / ".pqc-check.toml")
    candidates += [root / p for p in config.rule_packs] + [Path(p) for p in args.rules]
    own = set()
    for candidate in candidates:
        try:
            own.add(candidate.resolve().relative_to(root).as_posix())
        except ValueError:
            continue  # outside the repository
    return frozenset(own)


def cmd_scan(args: argparse.Namespace) -> int:
    root, config, rules = _setup(args)
    outputs = _parse_outputs(args.output)
    use_git = not args.no_git
    skip = _own_inputs(root, config, args)
    result: ScanResult = scan(
        root, config, rules, meta_suppression_rule(), use_git=use_git, skip=skip
    )
    baseline = load_baseline(_baseline_path(root, config, args.baseline))
    as_of, as_of_source = _resolve_as_of(root, args.as_of, use_git)
    fail_level = args.fail_level or config.fail_level
    gate = evaluate(result.findings, baseline, fail_level, as_of, config.fail_on_stale_baseline)
    report = Report(scan=result, gate=gate, as_of_source=as_of_source)
    sys.stdout.write(RENDERERS[args.format](report))
    for fmt, target in outputs:
        _write(target, RENDERERS[fmt](report))
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY") if args.github_summary else None
    if summary_file:
        with open(summary_file, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(render_markdown(report))
    return EXIT_PASS if gate.passed else EXIT_FAIL


def cmd_baseline(args: argparse.Namespace) -> int:
    root, config, rules = _setup(args)
    skip = _own_inputs(root, config, args)
    result = scan(root, config, rules, meta_suppression_rule(), use_git=not args.no_git, skip=skip)
    path = _baseline_path(root, config, args.baseline)
    previous = load_baseline(path)
    updated, summary = update_baseline(
        previous, result.findings, config.phase_deadlines, args.prune
    )
    _write(path, dump_baseline(updated))
    print(
        f"baseline written to {path}: {summary.added} added, {summary.kept} kept, "
        f"{summary.pruned} pruned, {summary.stale_kept} stale kept"
    )
    for f in summary.refused:
        print(f"not baselined ({f.rule.id} may not be baselined): {f.path}:{f.line}")
    return EXIT_PASS


def _rules_markdown(rules: list[Rule]) -> str:
    out = [
        "# Rules",
        "",
        "Generated by `pqc-check rules --format markdown`. Do not edit by hand.",
        "",
        "| Rule | Level | Category | Phase | Title |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in rules:
        out.append(
            f"| [{r.id}](#{r.id.lower()}) | {r.level} | {r.category} | {r.phase} | {r.title} |"
        )
    for r in rules:
        out += ["", f"## {r.id}", "", f"**{r.title}**", ""]
        out.append(
            f"Level `{r.level}` · category `{r.category}` · phase {r.phase} · "
            f"{'baselineable' if r.baselineable else 'not baselineable'}"
        )
        out += ["", r.message, "", f"**Remediation:** {r.remediation}", ""]
        out.append("Files: " + ", ".join(f"`{p}`" for p in r.files))
        if r.exclude:
            out.append("")
            out.append("Excluded: " + ", ".join(f"`{p}`" for p in r.exclude))
        if r.references:
            out += ["", "References:", ""]
            out += [f"- <{ref}>" for ref in r.references]
    return "\n".join(out) + "\n"


def cmd_rules(args: argparse.Namespace) -> int:
    rules = sorted(
        [*load_rules([Path(p) for p in args.rules]), meta_suppression_rule()], key=lambda r: r.id
    )
    if args.format == "markdown":
        sys.stdout.write(_rules_markdown(rules))
    elif args.format == "json":
        doc = [
            {
                "id": r.id,
                "title": r.title,
                "category": r.category,
                "level": r.level,
                "phase": r.phase,
                "baselineable": r.baselineable,
                "files": list(r.files),
                "message": r.message,
                "remediation": r.remediation,
                "references": list(r.references),
            }
            for r in rules
        ]
        sys.stdout.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    else:
        for r in rules:
            print(f"{r.id:<14} {r.level:<8} phase {r.phase}  {r.title}")
    return EXIT_PASS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pqc-check",
        description="Deterministic post-quantum cryptography readiness gate.",
    )
    parser.add_argument("--version", action="version", version=f"pqc-check {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("path", nargs="?", default=".", help="repository root (default: .)")
        p.add_argument("--config", help="config file (default: <path>/.pqc-check.toml)")
        p.add_argument("--baseline", help="baseline file (default from config)")
        p.add_argument(
            "--rules",
            action="append",
            default=[],
            metavar="FILE",
            help="additional rule pack (repeatable)",
        )
        p.add_argument(
            "--no-git", action="store_true", help="walk the directory instead of using git ls-files"
        )

    p_scan = sub.add_parser("scan", help="scan and evaluate the gate")
    common(p_scan)
    p_scan.add_argument("--format", choices=sorted(RENDERERS), default="text", help="stdout format")
    p_scan.add_argument(
        "--output",
        action="append",
        default=[],
        metavar="FORMAT=FILE",
        help="also write FORMAT to FILE (repeatable)",
    )
    p_scan.add_argument(
        "--as-of", help=f"date for deadline checks (default: ${AS_OF_ENV}, else HEAD commit date)"
    )
    p_scan.add_argument(
        "--fail-level", choices=LEVELS, help="minimum level of new findings that fails"
    )
    p_scan.add_argument(
        "--github-summary",
        action="store_true",
        help="append a Markdown summary to $GITHUB_STEP_SUMMARY if set",
    )
    p_scan.set_defaults(func=cmd_scan)

    p_base = sub.add_parser("baseline", help="write or update the baseline")
    common(p_base)
    p_base.add_argument("--prune", action="store_true", help="drop entries whose finding is gone")
    p_base.set_defaults(func=cmd_baseline)

    p_rules = sub.add_parser("rules", help="list the rules")
    p_rules.add_argument("--format", choices=("text", "markdown", "json"), default="text")
    p_rules.add_argument("--rules", action="append", default=[], metavar="FILE")
    p_rules.set_defaults(func=cmd_rules)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (UsageError, ConfigError, RuleError, BaselineError) as exc:
        print(f"pqc-check: error: {exc}", file=sys.stderr)
        return EXIT_ERROR
