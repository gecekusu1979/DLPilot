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


# "0555 265 40 79" on one line and "0555 466 22 29" on the next: digits of two phone
# numbers joined over the line break pass the Luhn check one time in ten.
_TR_PHONE = re.compile(r"(?<!\d)(?:\+?90[ ]?|0)[2-5]\d{2}[ .\-]?\d{3}[ .\-]?\d{2}[ .\-]?\d{2}(?!\d)")


def joins_phone_numbers(text: str, start: int, end: int) -> bool:
    """True when a multi-line digit run is only the tail or head of phone numbers."""
    if "\n" not in text[start:end]:
        return False
    return any(phone.start() < end and start < phone.end()
               for phone in _TR_PHONE.finditer(text, max(0, start - 20), min(len(text), end + 20)))


def find_spans(text: str, use_validators: bool = True) -> list[tuple[str, int, int, float]]:
    """Return validated PII spans as (entity_type, start, end, confidence)."""
    entity_types = {"tckn": "TCKN", "card": "CREDIT_CARD", "iban": "TR_IBAN"}
    findings = []
    for name in ("tckn", "card", "iban"):
        for match in PATTERNS[name].finditer(text):
            value = match.group(0)
            if use_validators and not VALIDATORS[name](value):
                continue
            if use_validators and name != "iban" and joins_phone_numbers(text, match.start(), match.end()):
                continue
            findings.append((entity_types[name], match.start(), match.end(), 0.9))
    return findings

def detect(text: str, use_validators: bool = True) -> list[str]:
    found = set()
    for name, pat in PATTERNS.items():
        for m in pat.finditer(text):
            if use_validators and name in ("tckn", "card") and joins_phone_numbers(text, m.start(), m.end()):
                continue
            if not use_validators or VALIDATORS[name](m.group()):
                found.add(name)
    return sorted(found)

def predict(text: str, use_validators: bool = True) -> int:
    return int(bool(detect(text, use_validators)))
