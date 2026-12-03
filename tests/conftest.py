from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from pqc_check.cli import main

COMMIT_DATE = "2026-01-15T12:00:00+00:00"


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, rel: str, content: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def git(self, *args: str) -> str:
        env = {
            **os.environ,
            "GIT_AUTHOR_DATE": COMMIT_DATE,
            "GIT_COMMITTER_DATE": COMMIT_DATE,
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
        return subprocess.run(
            ["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false", *args],
            cwd=self.root,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "test", "--allow-empty")

    def run(self, *args: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
        code = main([*args])
        return code, capsys.readouterr().out

    def scan_json(self, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, dict]:
        code, out = self.run("scan", str(self.root), "--format", "json", *extra, capsys=capsys)
        return code, json.loads(out)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    monkeypatch.delenv("PQC_CHECK_AS_OF", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    r = Repo(tmp_path / "repo")
    r.root.mkdir()
    r.git("init", "-q")
    return r


RING_CARGO = '[dependencies]\nrustls = { version = "0.23", features = ["ring"] }\n'
CURL_INSECURE = "curl -k https://203.0.113.7/health\n"
