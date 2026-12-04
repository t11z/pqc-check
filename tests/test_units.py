"""Unit tests for globbing, matchers, fingerprints and config parsing."""

from __future__ import annotations

import pytest

from pqc_check.config import ConfigError, parse_config
from pqc_check.engine import fingerprint
from pqc_check.files import glob_to_regex, matches_any
from pqc_check.matchers import RuleError, build_matcher, enclosing_block


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("**/*.ts", "a.ts", True),
        ("**/*.ts", "src/deep/a.ts", True),
        ("*.ts", "src/a.ts", True),  # no slash: matches at any depth
        ("src/*.ts", "src/deep/a.ts", False),
        ("src/**", "src/deep/a.ts", True),
        ("**/test/**", "pkg/test/x.go", True),
        ("**/test/**", "pkg/latest/x.go", False),
        ("**/Dockerfile*", "deploy/Dockerfile.prod", True),
        ("?.py", "a.py", True),
    ],
)
def test_glob(pattern, path, expected):
    assert bool(glob_to_regex(pattern).match(path)) is expected


def test_matches_any():
    assert matches_any("x/node_modules/y.js", ["**/node_modules/**"])
    assert not matches_any("x/node_modules/y.js", ["node_modules"])  # globs, not prefixes


def test_fingerprint_ignores_whitespace_and_line_number():
    a = fingerprint("PQC-X-001", "a.py", "foo(  bar )", 0)
    assert a == fingerprint("PQC-X-001", "a.py", "  foo( bar )", 0)
    assert a != fingerprint("PQC-X-001", "a.py", "foo( bar )", 1)
    assert a != fingerprint("PQC-X-001", "b.py", "foo( bar )", 0)
    assert len(a) == 32


def test_fingerprint_survives_line_moves(repo, capsys):
    from conftest import RING_CARGO

    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    _, before = repo.scan_json(capsys)
    repo.write("Cargo.toml", "# comment\n\n" + RING_CARGO)
    repo.commit()
    _, after = repo.scan_json(capsys)
    assert before["findings"][0]["fingerprint"] == after["findings"][0]["fingerprint"]
    assert before["findings"][0]["line"] != after["findings"][0]["line"]


def test_cargo_feature_matcher_tables():
    m = build_matcher({"type": "cargo-feature", "features": "ring"})
    text = (
        '[workspace.dependencies]\nlettre = { version = "0.11", features = ["ring"] }\n'
        '[target.\'cfg(unix)\'.dependencies.rustls]\nversion = "0.23"\nfeatures = ["ring"]\n'
        '[dev-dependencies]\nreqwest = { version = "0", features = ["ring"] }\n'
    )
    hits = m.find("Cargo.toml", text)
    assert [h.line for h in hits] == [2, 3]


def test_cargo_feature_matcher_ignores_invalid_toml():
    m = build_matcher({"type": "cargo-feature", "features": "ring"})
    assert m.find("Cargo.toml", "this is [ not toml") == []


def test_call_without_skips_strings_and_spans_lines():
    m = build_matcher(
        {"type": "call-without", "call": r"\bjwt\.verify\s*\(", "absent": r"\balgorithms\b"}
    )
    assert m.find("a.ts", 'jwt.verify(t, k, { aud: ")(" })\n')
    assert not m.find("a.ts", "jwt.verify(\n  t,\n  k,\n  { algorithms: ['ES256'] },\n)\n")


def test_enclosing_block_brackets_and_paragraphs():
    text = "a = ['x', ('y'), 'z']\nb = ['w']\n"
    start = text.index("'z'")
    assert enclosing_block(text, start, start + 3) == "['x', ('y'), 'z']"
    start = text.index("'y'")
    assert enclosing_block(text, start, start + 3) == "('y')"
    text = "kex:\n  - x\n  - y\n\nother:\n  - z\n"
    start = text.index("y")
    assert enclosing_block(text, start, start + 1) == "kex:\n  - x\n  - y"
    text = "a = [ 'x'"
    assert enclosing_block(text, 6, 9) == "[ 'x'"


def test_unless_block_scopes_to_the_list():
    m = build_matcher({"type": "regex", "pattern": r"'classic'", "unless_block": r"'hybrid'"})
    assert m.find("a.ts", "K = ['hybrid', 'classic']\n") == []
    hits = m.find("a.ts", "H = ['hybrid']\nK = ['classic']\n")
    assert [h.line for h in hits] == [2]
    two = "K = ['hybrid', 'classic']; L = ['classic']\n"
    assert [h.line for h in m.find("a.ts", two)] == [1]


def test_matcher_rejects_unknown_keys():
    with pytest.raises(RuleError):
        build_matcher({"type": "regex", "pattern": "x", "patern": "y"})
    with pytest.raises(RuleError):
        build_matcher({"type": "nope"})
    with pytest.raises(RuleError):
        build_matcher({"type": "regex", "pattern": "("})


def test_config_defaults():
    cfg = parse_config("", "test")
    assert cfg.fail_level == "warning" and cfg.fail_on_stale_baseline is True
    assert cfg.include == ("**",) and cfg.baseline_path == ".pqc-check/baseline.json"


@pytest.mark.parametrize(
    "text",
    [
        "[unknown]\n",
        "[gate]\nfail_level = 'fatal'\n",
        "[baseline.phase_deadlines]\n'1' = '2026-13'\n",
        "[rules.disable]\nPQC-KEX-001 = ''\n",
        "[scan]\nmax_file_size = -1\n",
        "not = [valid\n",
    ],
)
def test_config_rejects(text):
    with pytest.raises(ConfigError):
        parse_config(text, "test")
