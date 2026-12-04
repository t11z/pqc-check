"""Every built-in rule carries its own positive and negative examples; all must hold."""

from __future__ import annotations

import pytest

from pqc_check.engine import applicable
from pqc_check.rules import CATEGORIES, load_builtin_rules

RULES = load_builtin_rules()


def _hits(rule, path: str, content: str) -> int:
    hits = rule.matcher.find(path, content.replace("\r\n", "\n"))
    if rule.once_per_file:
        hits = hits[:1]
    return len(hits)


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.id)
def test_rule_has_positive_and_negative_examples(rule):
    assert any(e.expect > 0 for e in rule.examples), f"{rule.id} has no positive example"
    assert any(e.expect == 0 for e in rule.examples), f"{rule.id} has no negative example"


@pytest.mark.parametrize(
    ("rule", "index"),
    [(r, i) for r in RULES for i in range(len(r.examples))],
    ids=lambda v: v.id if hasattr(v, "id") else str(v),
)
def test_rule_example(rule, index):
    example = rule.examples[index]
    if example.expect > 0:
        assert applicable(rule, example.path), (
            f"{rule.id}: example path {example.path} not covered by files"
        )
    got = _hits(rule, example.path, example.content) if applicable(rule, example.path) else 0
    assert got == example.expect, (
        f"{rule.id} example {index + 1}: expected {example.expect}, got {got}"
    )


def test_rule_ids_unique_and_builtin_prefixed():
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    assert all(i.startswith("PQC-") for i in ids)


def test_every_category_except_meta_has_rules():
    used = {r.category for r in RULES}
    assert used == set(CATEGORIES) - {"meta"}
