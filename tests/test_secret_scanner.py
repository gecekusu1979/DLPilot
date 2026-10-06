import base64

from dlpilot.privacy.secrets import scan_secrets


def test_scanner_finds_known_secret_families_without_returning_values():
    aws = "AKIA1234567890ABCDEF"
    github = "ghp_" + "AbCd1234" * 4 + "AbCd"
    text = f"Access key {aws}; token {github}"
    findings = scan_secrets(text)
    assert {item.rule_id for item in findings} >= {"aws-access-key", "github-pat"}
    assert all(not hasattr(item, "value") for item in findings)
    assert all(text[item.start:item.end] for item in findings)


def test_scanner_ignores_documentation_placeholders():
    text = 'api_key = "EXAMPLE_NOT_A_REAL_KEY"'
    assert scan_secrets(text) == []


def _synthetic_github_token():
    return "ghp_" + "A1b2C3d4" * 4 + "A1b2"


def test_scanner_decodes_unicode_escapes_and_preserves_source_span():
    token = _synthetic_github_token()
    escaped = "".join(f"\\u{ord(char):04x}" for char in token)
    text = f"token={escaped}"
    findings = scan_secrets(text)
    finding = next(item for item in findings if item.rule_id == "github-pat")
    assert text[finding.start:finding.end] == escaped
    assert not hasattr(finding, "value")


def test_scanner_finds_tokens_split_across_lines():
    token = _synthetic_github_token()
    split = len(token) // 2
    text = f"credential: {token[:split]}\n{token[split:]}"
    findings = scan_secrets(text)
    assert any(item.rule_id == "github-pat" for item in findings)


def test_scanner_detects_marked_base64_and_base85_payloads():
    token = _synthetic_github_token()
    payload = f'api_key="{token}"'
    encoded_values = (
        ("base64", base64.b64encode(payload.encode()).decode()),
        ("base85", base64.b85encode(payload.encode()).decode()),
    )
    for encoding, value in encoded_values:
        text = f"{encoding}:{value}"
        findings = scan_secrets(text)
        assert any(item.rule_id == "github-pat" for item in findings)


def test_scanner_uses_entropy_for_unlabeled_secret_like_values():
    token = "R4nd0mA7b9Q2x5K8m1P3v6C0z4N7s2W5"
    findings = scan_secrets(f"opaque value: {token}")
    assert any(item.rule_id == "high-entropy-string" for item in findings)
    assert all(not hasattr(item, "value") for item in findings)


def test_scanner_rejects_low_entropy_generic_api_key():
    assert scan_secrets('api_key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"') == []


def test_scanner_ignores_all_zero_documentation_credential():
    text = "The string AKIA0000000000000000 is a synthetic documentation placeholder."
    assert scan_secrets(text) == []
