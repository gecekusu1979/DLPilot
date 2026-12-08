import json
import random
import string

from dlpilot import cli
from dlpilot.privacy import gitleaks_rules
from dlpilot.privacy.gitleaks_rules import rule_count, scan_gitleaks
from dlpilot.privacy.secrets import scan_secrets


def _token(n, seed=7):
    rng = random.Random(seed)
    return "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(n))


ANTHROPIC_KEY = "sk-ant-api03-" + _token(93) + "AA"


def test_gitleaks_catalogue_is_loaded():
    # Default gitleaks config ships ~220 rules; generic-api-key is skipped.
    assert rule_count() >= 200


def test_gitleaks_rule_catches_provider_missing_from_builtin_catalogue():
    text = f"Yeni anahtar: {ANTHROPIC_KEY}\nLütfen kimseyle paylaşmayın."
    found = scan_gitleaks(text)
    assert [item.rule_id for item in found] == ["gitleaks:anthropic-api-key"]
    assert text[found[0].start:found[0].end] == ANTHROPIC_KEY
    assert any(item.rule_id == "gitleaks:anthropic-api-key" for item in scan_secrets(text))


def test_gitleaks_can_be_disabled(monkeypatch):
    monkeypatch.setenv("DLPILOT_GITLEAKS_RULES", "0")
    text = f"Yeni anahtar: {ANTHROPIC_KEY}\n"
    assert not any(item.rule_id.startswith("gitleaks:") for item in scan_secrets(text))


def test_org_allowlist_suppresses_known_test_key(tmp_path, monkeypatch):
    allow = tmp_path / "allow.txt"
    allow.write_text("# test anahtarları\n" + ANTHROPIC_KEY[:30] + "\n", encoding="utf-8")
    monkeypatch.setenv("DLPILOT_SECRET_ALLOWLIST", str(allow))
    gitleaks_rules._org_allowlist.cache_clear()
    try:
        assert scan_secrets(f"Yeni anahtar: {ANTHROPIC_KEY}\n") == []
    finally:
        gitleaks_rules._org_allowlist.cache_clear()


def test_cli_writes_sarif_without_values(tmp_path):
    sample = tmp_path / "mail.txt"
    sample.write_text(f"Konu: test\nTC Kimlik No: 10000000146\nkey {ANTHROPIC_KEY}\n", encoding="utf-8")
    sarif_path = tmp_path / "out.sarif"
    code = cli.main(["scan", str(sample), "--sarif", str(sarif_path), "--no-fail-on-block"])
    assert code == 0
    raw = sarif_path.read_text(encoding="utf-8")
    assert "10000000146" not in raw and ANTHROPIC_KEY not in raw
    sarif = json.loads(raw)
    results = sarif["runs"][0]["results"]
    assert {r["ruleId"] for r in results} >= {"TCKN", "gitleaks:anthropic-api-key"}
    tckn = next(r for r in results if r["ruleId"] == "TCKN")
    assert tckn["locations"][0]["physicalLocation"]["region"]["startLine"] == 2
    assert tckn["properties"]["confidence"] == "high"


def test_mid_pattern_case_flag_stays_scoped():
    import re

    from dlpilot.privacy.gitleaks_rules import _to_python_regex

    rx = re.compile(_to_python_regex(r"LTAI(?i)[a-z0-9]{20}"))
    assert rx.fullmatch("LTAI" + "Ab" * 10)
    assert rx.fullmatch("ltai" + "ab" * 10) is None
    assert _to_python_regex(r"((?:a|b)(?i)xy)z") == r"((?:a|b)(?i:xy))z"
