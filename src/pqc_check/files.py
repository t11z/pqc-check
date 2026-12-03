"""File enumeration and glob matching.

The set of files a scan sees must depend only on the commit, so a Git checkout is
enumerated with `git ls-files` (tracked files only). Outside Git the tree is walked in
sorted order; that result depends on the working directory and is reported as such.
"""

from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

DEFAULT_EXCLUDES: tuple[str, ...] = (
    "**/.git/**",
    "**/node_modules/**",
    "**/.venv/**",
    "**/venv/**",
    "**/vendor/**",
    "**/dist/**",
    "**/build/**",
    "**/target/**",
    "**/*.min.js",
    "**/*.map",
)

BINARY_SNIFF_BYTES = 8192


@lru_cache(maxsize=4096)
def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a glob into a regex over POSIX paths.

    `**/` matches zero or more directories, `**` anything, `*` anything except `/`,
    `?` one character except `/`. A pattern without `/` matches the basename anywhere.
    """
    if "/" not in pattern:
        pattern = "**/" + pattern
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def matches_any(path: str, patterns: tuple[str, ...] | list[str]) -> bool:
    return any(glob_to_regex(p).match(path) for p in patterns)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    # safe.directory: CI containers often mount the checkout under another uid; these
    # calls only read, so trusting the directory carries no risk.
    return subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(root), *args],
        capture_output=True,
        check=False,
    )


def is_git_worktree(root: Path) -> bool:
    try:
        proc = _git(root, "rev-parse", "--is-inside-work-tree")
    except OSError:
        return False
    return proc.returncode == 0 and proc.stdout.strip() == b"true"


def head_commit_date(root: Path) -> str | None:
    """Committer date of HEAD as YYYY-MM-DD, or None outside Git or without commits."""
    try:
        proc = _git(root, "log", "-1", "--format=%cs")
    except OSError:
        return None
    value = proc.stdout.decode("utf-8", "replace").strip()
    return value if proc.returncode == 0 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else None


def list_files(root: Path, use_git: bool = True) -> tuple[list[str], str]:
    """Return (sorted repo-relative POSIX paths, source) where source is 'git' or 'walk'."""
    if use_git and is_git_worktree(root):
        proc = _git(root, "ls-files", "-z", "--cached")
        if proc.returncode == 0:
            paths = {p.decode("utf-8", "surrogateescape") for p in proc.stdout.split(b"\0") if p}
            return sorted(p for p in paths if (root / p).is_file()), "git"
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in sorted(filenames):
            rel = Path(dirpath, name).relative_to(root).as_posix()
            found.append(rel)
    return sorted(found), "walk"


def read_text(root: Path, rel: str, max_bytes: int) -> str | None:
    """Read a file as text with normalised newlines; None for binary or oversized files."""
    path = root / rel
    try:
        if path.stat().st_size > max_bytes:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:BINARY_SNIFF_BYTES]:
        return None
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
