from __future__ import annotations

import re

from ..validators import valid_vkn
from .context import apply_context
from .finding import Finding


KVKK6_ENTITY_TYPES = frozenset({"HEALTH_DATA", "BIOMETRIC_DATA", "SENSITIVE_PERSONAL"})

_A_WORD = r"(?:[A-ZÇĞİÖŞÜ][\wçğıöşüÇĞİÖŞÜ'’\-]*\.?|\d{1,5}\.?)"
_A_NAMES = _A_WORD + r"(?:\s+" + _A_WORD + r"){0,3}"
_A_MAH = _A_NAMES + r"\s+(?:Mahallesi|Mah\.|Mh\.)"
_A_STREET = _A_NAMES + r"\s+(?:Sokak|Sokağı|Sok\.|Sk\.|Caddesi|Cadde|Cad\.|Cd\.|Bulvarı|Bulvar|Blv\.)"
_A_NO = r"(?:(?:No|Numara|numara|Nr)\s*[:.]?\s*\d{1,5}[A-Za-z]?(?:\s*/\s*\d{1,4})?|\d{1,5}\s*/\s*\d{1,4})"
_A_EXTRA = r"(?:(?:Kat|Daire|D\.|Blok|Bina)\s*[:.]?\s*\w{1,4})"
_A_PLACE = r"(?:[A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,20})"
_A_TAIL = r"(?:[,\s]+(?:" + _A_NO + "|" + _A_EXTRA + "|" + _A_MAH + "|" + _A_PLACE + r")){0,7}"
_ADDRESS_FLEX = (
    r"(?<![\w])(?:" + _A_MAH + r"[,\s]+)?" + _A_STREET +
    r"(?:[,\s]+" + _A_NO + _A_TAIL + r"|(?<=\.)" + _A_TAIL + r"(?=[,\s]+" + _A_NO + r"))"
    r"|(?<![\w])" + _A_MAH + r"[,\s]+" + _A_STREET + _A_TAIL
)

_PATTERNS: tuple[tuple[str, str, float, re.Pattern[str]], ...] = (
    (
        "HEALTH_DATA",
        "kvkk6-health",
        0.85,
        re.compile(
            r"\b(?:"
            r"(?:tanı|teşhis|hastalık|reçete)\s*[:=-]\s*[^\n.;]{2,60}"
            r"|(?:onkoloji|psikiyatri|epikriz|engellilik\s+oranı|kan\s+grubu|ameliyat\s+raporu|sağlık\s+raporu|heyet\s+raporu)"
            r"(?:\s*(?::|=|-|\b(?:bilgisi|kaydı|sonucu|raporu|bulgusu)\b)?\s*[^\n.;]{0,60})?"
            # Named conditions / treatments, with an optional clinical noun after them
            # ("diyabet teşhisi", "insülin tedavisi", "kemoterapi").
            r"|(?:diyabet|şeker\s+hastalığı|kanser|tümör|lösemi|hipertansiyon|epilepsi|depresyon"
            r"|anksiyete\s+bozukluğu|bipolar|şizofreni|hiv|aids|hepatit|astım|koah|alzheimer|parkinson"
            r"|kemoterapi|radyoterapi|diyaliz|insülin|antidepresan|psikoterapi)\w*"
            r"(?:\s+(?:teşhisi|tanısı|tedavisi|hastası|hastalığı|ilacı|raporu|kullanımı))?"
            r")",
            re.I,
        ),
    ),
    (
        "BIOMETRIC_DATA",
        "kvkk6-biometric",
        0.88,
        re.compile(
            r"\b(?:parmak\s+izi|yüz\s+tanıma\s+şablonu|retina\s+taraması|iris\s+kaydı|biyometrik\s+şablon|dna\s+profili|genetik\s+test\s+sonucu)\b"
            r"(?:\s*[:=-]\s*[^\n.;]{2,50})?",
            re.I,
        ),
    ),
    (
        "SENSITIVE_PERSONAL",
        "kvkk6-sensitive-personal",
        0.85,
        re.compile(
            r"\b(?:adli\s+sicil\s+kaydı|sabıka\s+kaydı|sendika\s+üyeliği|siyasi\s+parti\s+üyeliği|dini\s+inanç|mezhep\s+bilgisi)\b"
            r"(?:\s*[:=-]\s*[^\n.;]{2,50})?",
            re.I,
        ),
    ),
    (
        "TR_ADDRESS",
        "tr-open-address",
        0.82,
        re.compile(
            r"[A-ZÇĞİÖŞÜ][a-zçğıöşüA-ZÇĞİÖŞÜ0-9\s]{1,30}\b(?:Mah\.|Mahallesi)\s+"
            r"[A-ZÇĞİÖŞÜa-zçğıöşü0-9\s]{1,35}\b(?:Sok\.|Sokağı|Cad\.|Caddesi|Bulvarı|Blv\.)"
            r"(?:\s+No\s*[:.]?\s*\d+(?:/\d+)?)?",
        ),
    ),
    (
        # Street first or neighbourhood first, "Sk."/"Cd."/"Bulvarı", "No: 12" or "45/7",
        # then Kat/Daire and district + city: "Atatürk Sokak No: 62 Talas Mah. Mamak Ankara".
        # Needs a street with a door number, or a neighbourhood with a street.
        "TR_ADDRESS",
        "tr-open-address-flex",
        0.82,
        re.compile(_ADDRESS_FLEX, re.X),
    ),
    (
        "TR_PERSON_CONTEXT",
        "tr-labeled-person",
        0.80,
        re.compile(
            r"(?<=Ad\sSoyad:\s)[A-ZÇĞİÖŞÜ][a-zçğıöşü]{1,20}(?:\s+[A-ZÇĞİÖŞÜ][a-zçğıöşüA-ZÇĞİÖŞÜ]{1,25}){1,3}"
            r"|(?<=Başvuru\sSahibi:\s)[A-ZÇĞİÖŞÜ][a-zçğıöşü]{1,20}(?:\s+[A-ZÇĞİÖŞÜ][a-zçğıöşüA-ZÇĞİÖŞÜ]{1,25}){1,3}"
            r"|(?<=Hasta\sAdı:\s)[A-ZÇĞİÖŞÜ][a-zçğıöşü]{1,20}(?:\s+[A-ZÇĞİÖŞÜ][a-zçğıöşüA-ZÇĞİÖŞÜ]{1,25}){1,3}",
        ),
    ),
)


def scan_turkish_kvkk(text: str) -> list[Finding]:
    if not text:
        return []
    findings: list[Finding] = []
    for entity_type, rule_id, score, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            findings.append(Finding(
                entity_type=entity_type,
                start=match.start(),
                end=match.end(),
                score=score,
                source="turkish_kvkk",
                rule_id=rule_id,
            ))
    return findings


# Turkish identifiers that are only reported next to a keyword (see context.py):
# VKN (tax number, checksum), MERSİS (16 digits, starts with 0), passport, plate.
_IDENTIFIER_PATTERNS: tuple[tuple[str, str, float, re.Pattern[str], object], ...] = (
    ("TR_VKN", "tr-vkn", 0.6,
     re.compile(r"(?<![\d\w])(?:\d{5}[ .\-]?\d{5}|\d{3}[ .\-]?\d{3}[ .\-]?\d{4}|"
                r"\d{3}[ .\-]\d{4}[ .\-]\d{3})(?![\d\w])"), valid_vkn),
    ("TR_MERSIS", "tr-mersis", 0.6,
     re.compile(r"(?<![\d\w])0\d{3}(?:[ .\-]?\d{4}){3}(?![\d\w])"), None),
    ("TR_PASSPORT", "tr-passport", 0.6,
     re.compile(r"(?<![A-Za-z0-9])[USZ]\d{8}(?![A-Za-z0-9])"), None),
    ("TR_PLATE", "tr-plate", 0.55,
     re.compile(r"(?<![\w])(?:0[1-9]|[1-7]\d|8[01]) ?[A-PR-VYZ]{1,3} ?\d{2,4}(?![\w])"), None),
)


def scan_turkish_identifiers(text: str) -> list[Finding]:
    """VKN/MERSİS/passport/plate findings, kept only with a nearby keyword."""
    if not text:
        return []
    findings: list[Finding] = []
    for entity_type, rule_id, score, pattern, validator in _IDENTIFIER_PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(0)
            if validator is not None and not validator(value):
                continue
            findings.append(Finding(
                entity_type=entity_type, start=match.start(), end=match.end(),
                score=score, source="turkish_kvkk", rule_id=rule_id,
            ))
    return apply_context(text, findings)
