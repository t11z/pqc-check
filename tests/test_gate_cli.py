"""End-to-end behaviour through the CLI: gate statuses, baseline ratchet, suppressions."""

from __future__ import annotations

import json

from conftest import CURL_INSECURE, RING_CARGO
from pqc_check.cli import EXIT_ERROR, EXIT_FAIL, EXIT_PASS


def test_clean_repo_passes(repo, capsys):
    repo.write("README.md", "hello\n")
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_PASS
    assert doc["passed"] and doc["findings"] == []
    assert doc["as_of"] == "2026-01-15" and doc["as_of_source"] == "commit-date"
    assert doc["deterministic"] is True


def test_new_error_finding_fails(repo, capsys):
    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL
    [finding] = doc["findings"]
    assert finding["rule"] == "PQC-KEX-001" and finding["status"] == "new"
    assert finding["path"] == "Cargo.toml" and finding["line"] == 2


def test_untracked_files_are_ignored_in_git_mode(repo, capsys):
    repo.write("README.md", "x\n")
    repo.commit()
    repo.write("Cargo.toml", RING_CARGO)
    code, _ = repo.scan_json(capsys)
    assert code == EXIT_PASS
    code, _ = repo.scan_json(capsys, "--no-git")
    assert code == EXIT_FAIL


def test_baseline_accepts_then_ratchets(repo, capsys):
    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    code, out = repo.run("baseline", str(repo.root), capsys=capsys)
    assert code == EXIT_PASS and "1 added" in out
    baseline = json.loads((repo.root / ".pqc-check/baseline.json").read_text())
    assert baseline["version"] == 1 and len(baseline["entries"]) == 1
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_PASS
    assert doc["findings"][0]["status"] == "baselined"

    # A new finding still fails even with a baseline.
    repo.write("scripts/health.sh", CURL_INSECURE)
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL
    assert {f["status"] for f in doc["findings"]} == {"baselined", "new"}


def test_fixed_finding_leaves_stale_entry_that_blocks(repo, capsys):
    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    repo.run("baseline", str(repo.root), capsys=capsys)
    repo.write("Cargo.toml", '[dependencies]\nrustls = "0.23"\n')
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL and len(doc["stale_baseline_entries"]) == 1
    code, out = repo.run("baseline", str(repo.root), "--prune", capsys=capsys)
    assert "1 pruned" in out
    repo.commit()
    code, _ = repo.scan_json(capsys)
    assert code == EXIT_PASS


def test_stale_entries_do_not_block_when_disabled(repo, capsys):
    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    repo.run("baseline", str(repo.root), capsys=capsys)
    repo.write("Cargo.toml", "[dependencies]\n")
    repo.write(".pqc-check.toml", "[gate]\nfail_on_stale_baseline = false\n")
    repo.commit()
    code, _ = repo.scan_json(capsys)
    assert code == EXIT_PASS


def test_deadline_turns_baselined_into_overdue(repo, capsys):
    repo.write(".pqc-check.toml", '[baseline.phase_deadlines]\n"1" = "2026-06-30"\n')
    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    repo.run("baseline", str(repo.root), capsys=capsys)
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_PASS and doc["findings"][0]["deadline"] == "2026-06-30"
    code, doc = repo.scan_json(capsys, "--as-of", "2026-07-01")
    assert code == EXIT_FAIL and doc["findings"][0]["status"] == "overdue"
    assert doc["as_of_source"] == "explicit"


def test_as_of_from_environment(repo, capsys, monkeypatch):
    repo.write("README.md", "x\n")
    repo.commit()
    monkeypatch.setenv("PQC_CHECK_AS_OF", "2030-01-01")
    _, doc = repo.scan_json(capsys)
    assert doc["as_of"] == "2030-01-01"


def test_not_baselineable_rule_is_refused_and_blocks(repo, capsys):
    key = "-----BEGIN PRIVATE KEY-----\n" + "A" * 64 + "\n-----END PRIVATE KEY-----\n"
    repo.write("certs/server.key", key)
    repo.commit()
    code, out = repo.run("baseline", str(repo.root), capsys=capsys)
    assert "not baselined" in out and "0 added" in out
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL and doc["findings"][0]["status"] == "not-baselineable"


def test_inline_suppression_with_reason(repo, capsys):
    repo.write(
        "scripts/health.sh",
        "# pqc-check: ignore PQC-HYG-002 -- lab appliance with self-signed cert\n" + CURL_INSECURE,
    )
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_PASS
    [finding] = doc["findings"]
    assert finding["status"] == "suppressed"
    assert finding["suppression_reason"] == "lab appliance with self-signed cert"


def test_inline_suppression_without_reason_is_a_finding(repo, capsys):
    repo.write(
        "scripts/health.sh", "curl -k https://203.0.113.7/  # pqc-check: ignore PQC-HYG-002\n"
    )
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL
    assert sorted(f["rule"] for f in doc["findings"]) == ["PQC-HYG-002", "PQC-META-001"]


def test_suppression_for_other_rule_does_not_apply(repo, capsys):
    repo.write(
        "scripts/health.sh",
        "curl -k https://203.0.113.7/  # pqc-check: ignore PQC-KEX-001 -- n/a\n",
    )
    repo.commit()
    code, _ = repo.scan_json(capsys)
    assert code == EXIT_FAIL


def test_fail_level_controls_warnings(repo, capsys):
    repo.write("internal/sign.go", 'import "crypto/ecdsa"\n')
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL
    code, doc = repo.scan_json(capsys, "--fail-level", "error")
    assert code == EXIT_PASS and doc["findings"][0]["status"] == "below-threshold"


def test_disabled_rule_requires_known_id_and_reason(repo, capsys):
    repo.write("internal/sign.go", 'import "crypto/ecdsa"\n')
    repo.write(".pqc-check.toml", '[rules.disable]\nPQC-PRIM-003 = "inventory tracked elsewhere"\n')
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_PASS and doc["disabled_rules"] == {
        "PQC-PRIM-003": "inventory tracked elsewhere"
    }
    repo.write(".pqc-check.toml", '[rules.disable]\nPQC-NOPE-001 = "x"\n')
    assert repo.run("scan", str(repo.root), capsys=capsys)[0] == EXIT_ERROR


def test_custom_rule_pack(repo, capsys):
    repo.write(
        "rules/org.toml",
        """
[[rule]]
id = "ORG-CRYPTO-001"
title = "Legacy crypto helper"
category = "primitive"
level = "error"
phase = 2
files = ["**/*.py"]
message = "Use the central crypto service."
remediation = "Call crypto_service instead."
[rule.match]
type = "regex"
pattern = "legacy_crypto\\\\."
""",
    )
    repo.write("app/x.py", "legacy_crypto.sign(data)\n")
    repo.write(".pqc-check.toml", '[rules]\npacks = ["rules/org.toml"]\n')
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == EXIT_FAIL and doc["findings"][0]["rule"] == "ORG-CRYPTO-001"


def test_custom_pack_may_not_use_builtin_prefix(repo, capsys, tmp_path):
    pack = tmp_path / "bad.toml"
    pack.write_text("""
[[rule]]
id = "PQC-X-001"
title = "t"
category = "kex"
level = "error"
phase = 1
files = ["**"]
message = "m"
remediation = "r"
[rule.match]
type = "regex"
pattern = "x"
""")
    repo.commit()
    code, _ = repo.run("scan", str(repo.root), "--rules", str(pack), capsys=capsys)
    assert code == EXIT_ERROR


def test_invalid_config_is_a_usage_error(repo, capsys):
    repo.write(".pqc-check.toml", "[gate]\nfail_levle = 'error'\n")
    repo.commit()
    assert repo.run("scan", str(repo.root), capsys=capsys)[0] == EXIT_ERROR


def test_invalid_as_of_is_a_usage_error(repo, capsys):
    repo.commit()
    assert repo.run("scan", str(repo.root), "--as-of", "01.01.2026", capsys=capsys)[0] == EXIT_ERROR


def test_default_excludes_skip_vendored_code(repo, capsys):
    repo.write("node_modules/lib/Cargo.toml", RING_CARGO)
    repo.write("vendor/x/Cargo.toml", RING_CARGO)
    repo.commit()
    code, _ = repo.scan_json(capsys)
    assert code == EXIT_PASS


def test_github_summary_is_appended(repo, capsys, monkeypatch, tmp_path):
    summary = tmp_path / "summary.md"
    summary.write_text("existing\n")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    repo.write("Cargo.toml", RING_CARGO)
    repo.commit()
    repo.run("scan", str(repo.root), "--github-summary", capsys=capsys)
    text = summary.read_text()
    assert text.startswith("existing\n") and "PQC-KEX-001" in text


def test_own_inputs_are_not_scanned(repo, capsys):
    """The baseline quotes matched lines and rule packs carry examples; neither is a finding."""
    age = "age1qpzry9x8gf2tvdw0s3jn54khce6mua7lqpzry9x8gf2tvdw0s3jn54khce"
    repo.write(".sops.yaml", f"creation_rules:\n  - age: {age}\n")
    repo.write(
        "rules/org.toml",
        f"""
[[rule]]
id = "ORG-X-001"
title = "t"
category = "secrets"
level = "error"
phase = 1
files = ["**/*.never"]
message = "m"
remediation = "r"
[rule.match]
type = "regex"
pattern = "never"
[[rule.examples]]
path = "a.yaml"
content = "age: {age}"
expect = 0
""",
    )
    repo.write(".pqc-check.toml", '[rules]\npacks = ["rules/org.toml"]\n')
    repo.commit()
    repo.run("baseline", str(repo.root), capsys=capsys)
    repo.commit()
    code, doc = repo.scan_json(capsys)
    assert code == 0, doc
    assert [f["path"] for f in doc["findings"]] == [".sops.yaml"]
