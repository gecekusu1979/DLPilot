"""Baseline 1: regex + doğrulayıcı tabanlı klasik DLP."""
import re
from ..validators import valid_tckn, luhn_ok, valid_iban_tr

PATTERNS = {
    "tckn": re.compile(r"(?<!\d)[1-9](?:(?:[ .\-]|\r?\n)?\d){10}(?!\d)"),
    "card": re.compile(r"(?<!\d)\d(?:(?:[ .\-]|\r?\n)?\d){12,18}(?!\d)"),
    "iban": re.compile(r"(?<![A-Z0-9])TR(?:(?:[ \-]|\r?\n)?\d){24}(?![A-Z0-9])", re.I),
    "secret": re.compile(r"AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{36}|api_key\s*=\s*[\"'][A-Za-z0-9]{20,}[\"']"),
}
VALIDATORS = {"tckn": valid_tckn, "card": luhn_ok, "iban": valid_iban_tr, "secret": lambda s: True}


def find_spans(text: str, use_validators: bool = True) -> list[tuple[str, int, int, float]]:
    """Return validated PII spans as (entity_type, start, end, confidence)."""
    entity_types = {"tckn": "TCKN", "card": "CREDIT_CARD", "iban": "TR_IBAN"}
    findings = []
    for name in ("tckn", "card", "iban"):
        for match in PATTERNS[name].finditer(text):
            value = match.group(0)
            if use_validators and not VALIDATORS[name](value):
                continue
            findings.append((entity_types[name], match.start(), match.end(), 0.9))
    return findings

def detect(text: str, use_validators: bool = True) -> list[str]:
    found = set()
    for name, pat in PATTERNS.items():
        for m in pat.finditer(text):
            if not use_validators or VALIDATORS[name](m.group()):
                found.add(name)
    return sorted(found)

def predict(text: str, use_validators: bool = True) -> int:
    return int(bool(detect(text, use_validators)))
