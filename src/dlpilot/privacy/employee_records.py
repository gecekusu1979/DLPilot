"""Employee (HR file) data tied to a named person: salary, dismissal, discipline ...

Same idea as ``special_categories``: "Maaş zammı politikası duyurusu" is a
topic, "maaşı 85.000 TL olan Zeynep Kara işten çıkarılacak" is a record about
someone. A term is reported only when the same sentence names a person (a
first name from the Turkish lexicon, or "X Bey/Hanım").
"""
from __future__ import annotations

import re

from .finding import Finding
from .special_categories import _has_name

_W = r"[a-zçğıöşü]*"
_AMOUNT = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d{4,7}(?:[.,]\d{1,2})?"
_CURRENCY = r"(?:TL|₺|TRY|lira|bin\s+TL|USD|EUR|\$|€)"

_TERMS = (
    # salary with an amount, either order: "maaşı 85.000 TL", "45.000 TL maaş", "net ücreti: 30000 TL"
    # (bounded whitespace, not \s*: "maaşı" + 50 000 spaces was quadratic)
    rf"(?:brüt\s+|net\s+)?(?:maaş|ücret|aylık\s+ücret|prim|ikramiye){_W}\s{{0,3}}(?:(?:[:=]|olarak|olan)\s{{0,3}})?(?:{_AMOUNT})\s{{0,3}}{_CURRENCY}",
    rf"(?:{_AMOUNT})\s{{0,3}}{_CURRENCY}\s{{1,3}}(?:brüt\s+|net\s+)?(?:maaş|ücret|prim|ikramiye){_W}",
    r"bordro" + _W,
    r"ihtar(?:name)?" + _W,
    r"disiplin\s+(?:cezası|kurulu|soruşturması|işlemi|süreci)" + _W,
    r"(?:uyarı|kınama)\s+cezası" + _W,
    r"savunma(?:sı)?\s+(?:istendi|istenecek|isteme|istem)" + _W,
    r"işten\s+(?:çıkar|çıkış|el\s+çektir)" + _W,
    r"iş\s+(?:akdi|sözleşmesi)\w*\s+fes(?:h|ih)" + _W,
    r"fesih\s+(?:bildirimi|kararı)" + _W,
    r"performans\s+(?:notu|puanı|değerlendirme|skoru|karnesi)" + _W,
    r"sgk\s+sicil(?:\s+(?:no|numarası))?" + _W,
    r"(?:sigorta|personel)\s+sicil\s+(?:no|numarası)" + _W,
    r"(?:yıllık\s+izin|ücretsiz\s+izin|doğum\s+izni|mazeret\s+izni)" + _W,
    r"izin\s+bakiyesi" + _W,
    r"devamsızlı" + _W,
    r"kıdem\s+tazminatı" + _W,
)
_TERM_RE = re.compile(r"(?<![\wçğıöşü])(?:" + "|".join(_TERMS) + r")", re.I)
# A period inside "85.000" or "A.Ş." does not end the sentence.
_SENTENCE = re.compile(r"(?:[^.!?\n]|[.!?](?=\S))+[.!?]?")
_HONORIFIC = re.compile(r"[A-ZÇĞİÖŞÜ][a-zçğıöşü]+\s+(?:Bey|Hanım)\b|(?:Sayın|Bay|Bayan)\s+[A-ZÇĞİÖŞÜ]")


def scan_employee_records(text: str) -> list[Finding]:
    if not text or not _TERM_RE.search(text[:200_000]):
        return []  # most messages: one regex pass, no sentence splitting
    out: list[Finding] = []
    for sentence in _SENTENCE.finditer(text[:200_000]):
        body = sentence.group(0)
        hits = list(_TERM_RE.finditer(body))
        if not hits or not (_has_name(body) or _HONORIFIC.search(body)):
            continue
        for m in hits:
            out.append(Finding(entity_type="EMPLOYEE_RECORD", start=sentence.start() + m.start(),
                               end=sentence.start() + m.end(), score=0.8,
                               source="employee_lexicon", rule_id="employee-record"))
    return out
