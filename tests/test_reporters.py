"""Reporters are pure and deterministic, and produce documents each CI system accepts."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import pytest

from conftest import CURL_INSECURE, RING_CARGO
from pqc_check.reporters import RENDERERS


@pytest.fixture
def populated(repo, capsys):
    repo.write("Cargo.toml", RING_CARGO)
    repo.write("internal/sign.go", 'import "crypto/ecdsa"\n')
    repo.write("scripts/a.sh", "# pqc-check: ignore PQC-HYG-002 -- lab only\n" + CURL_INSECURE)
    repo.commit()
    return repo


@pytest.mark.parametrize("fmt", sorted(RENDERERS))
def test_output_is_byte_identical_across_runs(populated, capsys, fmt):
    _, first = populated.run("scan", str(populated.root), "--format", fmt, capsys=capsys)
    _, second = populated.run("scan", str(populated.root), "--format", fmt, capsys=capsys)
    assert first == second
    assert str(populated.root) not in first, "absolute paths leak into the report"


def test_sarif_structure(populated, capsys):
    _, out = populated.run("scan", str(populated.root), "--format", "sarif", capsys=capsys)
    doc = json.loads(out)
    assert doc["version"] == "2.1.0"
    run = doc["runs"][0]
    rule_ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
    assert rule_ids == sorted(rule_ids)
    for result in run["results"]:
        assert rule_ids[result["ruleIndex"]] == result["ruleId"]
        assert result["partialFingerprints"]["pqcCheck/v1"]
        assert result["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1
    suppressed = [r for r in run["results"] if "suppressions" in r]
    assert suppressed and suppressed[0]["suppressions"][0]["justification"] == "lab only"


def test_codeclimate_omits_suppressed(populated, capsys):
    _, out = populated.run("scan", str(populated.root), "--format", "codeclimate", capsys=capsys)
    issues = json.loads(out)
    assert {i["check_name"] for i in issues} == {"PQC-KEX-001", "PQC-PRIM-003"}
    for issue in issues:
        assert issue["fingerprint"] and issue["location"]["lines"]["begin"] >= 1


def test_junit_is_valid_and_counts_failures(populated, capsys):
    _, out = populated.run("scan", str(populated.root), "--format", "junit", capsys=capsys)
    root = ET.fromstring(out)
    suite = root.find("testsuite")
    assert suite is not None
    assert int(suite.get("failures")) == len(suite.findall("testcase/failure")) == 2
    assert int(suite.get("tests")) == len(suite.findall("testcase"))


def test_junit_escapes_markup(repo, capsys):
    repo.write("scripts/x.sh", 'curl -k "https://203.0.113.7/?a=<b>&c=1"\n')
    repo.commit()
    _, out = repo.run("scan", str(repo.root), "--format", "junit", capsys=capsys)
    ET.fromstring(out)


def test_output_files_written(populated, capsys, tmp_path):
    sarif = tmp_path / "out" / "pqc.sarif"
    junit = tmp_path / "out" / "pqc.xml"
    populated.run(
        "scan",
        str(populated.root),
        "--output",
        f"sarif={sarif}",
        "--output",
        f"junit={junit}",
        capsys=capsys,
    )
    json.loads(sarif.read_text())
    ET.fromstring(junit.read_text())


def test_bad_output_spec_is_rejected(populated, capsys):
    code, _ = populated.run("scan", str(populated.root), "--output", "pdf=x.pdf", capsys=capsys)
    assert code == 2


def test_non_git_scan_is_flagged_non_deterministic(tmp_path, capsys, monkeypatch):
    from pqc_check.cli import main

    monkeypatch.delenv("PQC_CHECK_AS_OF", raising=False)
    (tmp_path / "Cargo.toml").write_text(RING_CARGO)
    main(["scan", str(tmp_path), "--format", "json"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["file_source"] == "walk" and doc["deterministic"] is False
