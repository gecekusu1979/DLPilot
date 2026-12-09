from __future__ import annotations

import re

from ..validators import valid_vkn
from .context import apply_context
from .finding import Finding
from .special_categories import _STRONG_CUE, _TOPIC, _has_name
from .turkish_names import ALL_NAMES, fold_name


KVKK6_ENTITY_TYPES = frozenset({"HEALTH_DATA", "BIOMETRIC_DATA", "SENSITIVE_PERSONAL"})

_A_WORD = r"(?:[A-ZÇĞİÖŞÜ][\wçğıöşüÇĞİÖŞÜ'’\-]*\.?|\d{1,5}\.?)"
_A_NAMES = _A_WORD + r"(?:\s+" + _A_WORD + r"){0,3}"
_A_MAH = _A_NAMES + r"\s+(?:Mahallesi|Mah\.|Mh\.)"
_A_STREET = (_A_NAMES + r"\s+(?:Sokak|Sokağı|Sok\.|Sk\.|Caddesi|Cadde|Cad\.|Cd\.|Bulvarı|Bulvar|Blv\.|Bulv\."
             r"|Apartmanı|Apt\.|Sitesi)")
# "Test Sitesi, B Blok No: 44": a block between the street part and the number
_A_BLOCK = r"(?:[,\s]+(?:[A-Z0-9]{1,3}\s+Blok|Blok\s*[A-Z0-9]{1,3}))?"
_A_NO = r"(?:(?:No|Numara|numara|Nr)\s*[:.]?\s*\d{1,5}[A-Za-z]?(?:\s*/\s*\d{1,4})?|\d{1,5}\s*/\s*\d{1,4})"
_A_EXTRA = r"(?:(?:Kat|Daire|D\.|Blok|Bina)\s*[:.]?\s*\w{1,4}|[A-Z0-9]{1,3}\s+Blok)"
_A_SITE = _A_NAMES + r"\s+(?:Sitesi|Apartmanı|Apt\.)[,\s]+"  # "Huzur Sitesi, Yamaç Mah. ..."
_A_PLACE = r"(?:[A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,20})"
_A_TAIL = r"(?:[,\s]+(?:" + _A_NO + "|" + _A_EXTRA + "|" + _A_MAH + "|" + _A_PLACE + r")){0,7}"
_ADDRESS_FLEX = (
    r"(?<![\w])(?:" + _A_SITE + r")?(?:" + _A_MAH + r"[,\s]+)?" + _A_STREET +
    r"(?:" + _A_BLOCK + r"[,\s]+" + _A_NO + _A_TAIL + r"|(?<=\.)" + _A_TAIL + r"(?=[,\s]+" + _A_NO + r"))"
    r"|(?<![\w])" + _A_MAH + r"[,\s]+" + _A_STREET + _A_TAIL
)

# One character of a free-text value tail that never runs into an e-mail address
# ("Sağlık raporu teslimi ad@x.com adresinden": the address stays its own finding).
_NO_EMAIL = r"(?:(?![\w.+\-]{0,64}@)[^\n.;])"

_PATTERNS: tuple[tuple[str, str, float, re.Pattern[str]], ...] = (
    (
        "HEALTH_DATA",
        "kvkk6-health",
        0.85,
        re.compile(
            r"\b(?:"
            r"(?:tanı|teşhis|hastalık|reçete)\s*[:=-]\s*" + _NO_EMAIL + r"{2,60}"
            r"|(?:onkoloji|psikiyatri|epikriz|engellilik\s+oranı|kan\s+grubu|ameliyat\s+raporu|sağlık\s+raporu|heyet\s+raporu)"
            r"(?:\s*(?::|=|-|\b(?:bilgisi|kaydı|sonucu|raporu|bulgusu)\b)?\s*" + _NO_EMAIL + r"{0,60})?"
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
    (
        # "müşteri adı alanında Orkun Şen", "başvuru sahibi Cem olarak": a form field
        # named in running text, then the capitalised value. Only the value is reported.
        "TR_PERSON_CONTEXT",
        "tr-field-person",
        0.75,
        re.compile(
            r"(?<![\wçğıöşü])(?i:ad[ıi]\s+soyad[ıi]|ad\s+soyad|(?:m[üu][şs]teri|hasta|[öo][ğg]renci|veli|[çc]al[ıi][şs]an"
            r"|personel|sigortal[ıi]|al[ıi]c[ıi]|kullan[ıi]c[ıi])\s+ad[ıi]|yetkili\s+ismi|ba[şs]vuru\s+sahibi)"
            r"(?:\s+(?i:alan[ıi]n?da|alan[ıi]na|hanesinde|sat[ıi]r[ıi]nda|k[ıi]sm[ıi]nda|b[öo]l[üu]m[üu]nde|i[çc]in|olarak))?"
            r"(?:\s+(?i:de[ğg]eri|bilgisi))?\s*[:=]?\s+"
            r"([A-ZÇĞİÖŞÜ][a-zçğıöşü]{1,20}(?:\s+[A-ZÇĞİÖŞÜ][a-zçğıöşü]{1,25}){0,2})(?![\wçğıöşü])",
        ),
    ),
    (
        # "Halef Bey", "Suna Hanım": a capitalised word before an honorific is a name
        # even when it is not in the first-name list.
        "TR_PERSON_CONTEXT",
        "tr-honorific-person",
        0.7,
        # Only the word right before the honorific (not "Sayın" or a sentence-initial word);
        # a surname before it is found by the name lexicon.
        re.compile(r"(?<![\wçğıöşüÇĞİÖŞÜ])(?!(?:Sayın|Bay|Bayan|Sevgili|Değerli)\s)([A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,20})"
                   r"\s+(?:Bey|Hanım)(?![a-zçğıöşü])"),
    ),
)


# A labelled value ("Tanı: ...") or a report keyword is health data whatever the sentence says.
_HEALTH_LABELLED = re.compile(r"(?:tanı|teşhis|hastalık|reçete)\s*[:=-]|onkoloji|psikiyatri|epikriz|engellilik"
                              r"|kan\s+grubu|ameliyat\s+raporu|sağlık\s+raporu|heyet\s+raporu", re.I)


def _health_topic_only(text: str, match: re.Match) -> bool:
    """A condition named in a campaign/event/research sentence with no person in it
    ("Diyabet farkındalık haftası") is a topic, not someone's health data."""
    if _HEALTH_LABELLED.match(match.group(0)):
        return False
    at = match.start()
    lo, hi = max(0, at - 300), min(len(text), at + 300)  # the sentence, at most 300 characters each way
    start = max(text.rfind(".", lo, at), text.rfind("\n", lo, at), lo - 1) + 1
    ends = [i for i in (text.find(".", at, hi), text.find("\n", at, hi)) if i != -1]
    sentence = text[start:min(ends) if ends else hi]
    return bool(_TOPIC.search(sentence)) and not _has_name(sentence) and not _STRONG_CUE.search(sentence)


def _no_known_name(text: str, match: re.Match) -> bool:
    """"Başvuru sahibi olarak Ankara şubesi": the field label alone is not enough."""
    return not any(fold_name(word) in ALL_NAMES for word in match.group(1).split())


# rule id -> reject(text, match): matches a rule's regex cannot rule out on its own
_REJECT = {"kvkk6-health": _health_topic_only, "tr-field-person": _no_known_name}


def scan_turkish_kvkk(text: str) -> list[Finding]:
    if not text:
        return []
    findings: list[Finding] = []
    for entity_type, rule_id, score, pattern in _PATTERNS:
        group = 1 if pattern.groups else 0  # rules with a group report only the value
        reject = _REJECT.get(rule_id)
        for match in pattern.finditer(text):
            if reject and reject(text, match):
                continue
            end = match.end(group)
            while end > match.start(group) and text[end - 1].isspace():
                end -= 1  # a free-text tail may stop before an e-mail address, after a space
            findings.append(Finding(
                entity_type=entity_type,
                start=match.start(group),
                end=end,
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
