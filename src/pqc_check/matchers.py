"""Matchers turn a rule's `match` table into (line, snippet) hits for one file.

Every matcher is a pure function of the file path and text: no I/O, no clock, no
environment. That is what makes a scan reproducible.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from typing import Any, NamedTuple, Protocol


class Hit(NamedTuple):
    line: int
    snippet: str


class Matcher(Protocol):
    def find(self, path: str, text: str) -> list[Hit]: ...


class RuleError(ValueError):
    """A rule definition is invalid."""


_FLAG_MAP = {"i": re.IGNORECASE}


def _flags(spec: dict[str, Any]) -> int:
    value = 0
    for flag in spec.get("flags", []):
        if flag not in _FLAG_MAP:
            raise RuleError(f"unknown regex flag {flag!r}")
        value |= _FLAG_MAP[flag]
    return value


def _compile(
    spec: dict[str, Any], key: str, flags: int, required: bool = False
) -> re.Pattern[str] | None:
    pattern = spec.get(key)
    if pattern is None:
        if required:
            raise RuleError(f"match.{key} is required")
        return None
    if not isinstance(pattern, str):
        raise RuleError(f"match.{key} must be a string")
    try:
        return re.compile(pattern, flags)
    except re.error as exc:
        raise RuleError(f"match.{key} is not a valid regex: {exc}") from exc


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _line_text(lines: list[str], line: int) -> str:
    return lines[line - 1].strip() if 0 < line <= len(lines) else ""


_OPEN = {"(": ")", "[": "]", "{": "}"}
_CLOSE = {v: k for k, v in _OPEN.items()}
_BLOCK_SCAN = 20000


def enclosing_block(text: str, start: int, end: int) -> str:
    """The text of the innermost bracket group (`()`, `[]`, `{}`) around `start:end`.

    Without an enclosing bracket within reach, the block is the paragraph around the
    match: the run of non-blank lines that contains it. Brackets inside string literals
    are not special-cased; the scan is bounded so it stays linear on adversarial input.
    """
    depth: dict[str, int] = {c: 0 for c in _OPEN}
    open_at = -1
    i = start - 1
    floor = max(0, start - _BLOCK_SCAN)
    while i >= floor:
        c = text[i]
        if c in _CLOSE:
            depth[_CLOSE[c]] += 1
        elif c in _OPEN:
            if depth[c] == 0:
                open_at = i
                break
            depth[c] -= 1
        i -= 1
    if open_at >= 0:
        opener, closer = text[open_at], _OPEN[text[open_at]]
        level = 0
        ceiling = min(len(text), end + _BLOCK_SCAN)
        j = end
        while j < ceiling:
            c = text[j]
            if c == opener:
                level += 1
            elif c == closer:
                if level == 0:
                    return text[open_at : j + 1]
                level -= 1
            j += 1
        return text[open_at:ceiling]
    para_start = text.rfind("\n\n", 0, start)
    para_end = text.find("\n\n", end)
    return text[para_start + 1 if para_start >= 0 else 0 : para_end if para_end >= 0 else len(text)]


@dataclass(frozen=True)
class RegexMatcher:
    """Reports lines (or, with `multiline`, match starts) where `pattern` matches.

    `if_file` / `unless_file` gate the whole file; `unless_line` drops single hits;
    `unless_block` drops a hit whose enclosing bracket group (or paragraph) matches it.
    """

    pattern: re.Pattern[str]
    multiline: bool
    if_file: re.Pattern[str] | None
    unless_file: re.Pattern[str] | None
    unless_line: re.Pattern[str] | None
    unless_block: re.Pattern[str] | None = None

    def _block_allows(self, text: str, m: re.Match[str]) -> bool:
        if self.unless_block is None:
            return True
        return not self.unless_block.search(enclosing_block(text, m.start(), m.end()))

    def find(self, path: str, text: str) -> list[Hit]:
        if self.if_file and not self.if_file.search(text):
            return []
        if self.unless_file and self.unless_file.search(text):
            return []
        lines = text.split("\n")
        hits: list[Hit] = []
        if self.multiline:
            for m in self.pattern.finditer(text):
                line = _line_of(text, m.start())
                snippet = _line_text(lines, line)
                if self.unless_line and self.unless_line.search(snippet):
                    continue
                if not self._block_allows(text, m):
                    continue
                hits.append(Hit(line, snippet))
        else:
            offset = 0
            for number, content in enumerate(lines, start=1):
                line_start = offset
                offset += len(content) + 1
                if not self.pattern.search(content):
                    continue
                if self.unless_line and self.unless_line.search(content):
                    continue
                if self.unless_block is not None:
                    ms = list(self.pattern.finditer(text, line_start, line_start + len(content)))
                    if not any(self._block_allows(text, m) for m in ms):
                        continue
                hits.append(Hit(number, content.strip()))
        return hits


_DEPENDENCY_TABLES = ("dependencies", "build-dependencies")


@dataclass(frozen=True)
class CargoFeatureMatcher:
    """Reports Cargo dependencies that enable a feature matching `features`.

    Looks at [dependencies], [build-dependencies], [workspace.dependencies] and
    [target.*.dependencies]; dev-dependencies only with `include_dev = true`.
    """

    features: re.Pattern[str]
    crates: re.Pattern[str] | None
    include_dev: bool

    def _tables(self, doc: dict[str, Any]) -> list[dict[str, Any]]:
        names = (
            (*_DEPENDENCY_TABLES, "dev-dependencies") if self.include_dev else _DEPENDENCY_TABLES
        )
        tables = [doc.get(n) for n in names]
        workspace = doc.get("workspace")
        if isinstance(workspace, dict):
            tables.append(workspace.get("dependencies"))
        target = doc.get("target")
        if isinstance(target, dict):
            for cfg in target.values():
                if isinstance(cfg, dict):
                    tables.extend(cfg.get(n) for n in names)
        return [t for t in tables if isinstance(t, dict)]

    def find(self, path: str, text: str) -> list[Hit]:
        try:
            doc = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            return []
        lines = text.split("\n")
        hits: list[Hit] = []
        seen: set[int] = set()
        for table in self._tables(doc):
            for name in sorted(table):
                spec = table[name]
                if not isinstance(spec, dict):
                    continue
                package = spec.get("package", name)
                if self.crates and not self.crates.search(str(package)):
                    continue
                features = spec.get("features", [])
                if not isinstance(features, list):
                    continue
                if not any(isinstance(f, str) and self.features.fullmatch(f) for f in features):
                    continue
                line = self._locate(lines, name)
                if line not in seen:
                    seen.add(line)
                    hits.append(Hit(line, _line_text(lines, line)))
        return sorted(hits)

    @staticmethod
    def _locate(lines: list[str], name: str) -> int:
        key = re.escape(name)
        inline = re.compile(rf'^\s*["\']?{key}["\']?\s*=')
        header = re.compile(rf"^\s*\[(?:[^\]]*\.)?dependencies\.{key}\]")
        for number, content in enumerate(lines, start=1):
            if inline.search(content) or header.search(content):
                return number
        return 1


@dataclass(frozen=True)
class CallWithoutMatcher:
    """Reports calls matching `call` whose argument list does not match `absent`.

    `call` must end at the opening parenthesis. The argument list is the text up to the
    matching closing parenthesis, skipping parentheses inside string literals.
    """

    call: re.Pattern[str]
    absent: re.Pattern[str]
    max_chars: int = 4000

    def find(self, path: str, text: str) -> list[Hit]:
        lines = text.split("\n")
        hits: list[Hit] = []
        for m in self.call.finditer(text):
            args = self._arguments(text, m.end())
            if args is None or self.absent.search(args):
                continue
            line = _line_of(text, m.start())
            hits.append(Hit(line, _line_text(lines, line)))
        return hits

    def _arguments(self, text: str, start: int) -> str | None:
        depth = 1
        quote: str | None = None
        i = start
        end = min(len(text), start + self.max_chars)
        while i < end:
            c = text[i]
            if quote:
                if c == "\\":
                    i += 2
                    continue
                if c == quote:
                    quote = None
            elif c in "\"'`":
                quote = c
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return text[start:i]
            i += 1
        return None


MATCH_TYPES = ("regex", "cargo-feature", "call-without")


def build_matcher(spec: dict[str, Any]) -> Matcher:
    kind = spec.get("type")
    flags = _flags(spec)
    if kind == "regex":
        allowed = {
            "type",
            "pattern",
            "flags",
            "multiline",
            "if_file",
            "unless_file",
            "unless_line",
            "unless_block",
        }
        _reject_unknown(spec, allowed)
        return RegexMatcher(
            pattern=_compile(spec, "pattern", flags, required=True),  # type: ignore[arg-type]
            multiline=bool(spec.get("multiline", False)),
            if_file=_compile(spec, "if_file", flags),
            unless_file=_compile(spec, "unless_file", flags),
            unless_line=_compile(spec, "unless_line", flags),
            unless_block=_compile(spec, "unless_block", flags),
        )
    if kind == "cargo-feature":
        _reject_unknown(spec, {"type", "features", "crates", "include_dev", "flags"})
        return CargoFeatureMatcher(
            features=_compile(spec, "features", flags, required=True),  # type: ignore[arg-type]
            crates=_compile(spec, "crates", flags),
            include_dev=bool(spec.get("include_dev", False)),
        )
    if kind == "call-without":
        _reject_unknown(spec, {"type", "call", "absent", "flags"})
        return CallWithoutMatcher(
            call=_compile(spec, "call", flags, required=True),  # type: ignore[arg-type]
            absent=_compile(spec, "absent", flags, required=True),  # type: ignore[arg-type]
        )
    raise RuleError(f"unknown match type {kind!r}; expected one of {', '.join(MATCH_TYPES)}")


def _reject_unknown(spec: dict[str, Any], allowed: set[str]) -> None:
    unknown = sorted(set(spec) - allowed)
    if unknown:
        raise RuleError(f"unknown match keys: {', '.join(unknown)}")
