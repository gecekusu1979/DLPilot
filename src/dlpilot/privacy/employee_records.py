"""Employee (HR file) data tied to a named person: salary, dismissal, discipline ...

Same idea as ``special_categories``: "Maaş zammı politikası duyurusu" is a
topic, "maaşı 85.000 TL olan Zeynep Kara işten çıkarılacak" is a record about
someone. A term is reported when the same sentence names a person (a first
name from the Turkish lexicon, or "X Bey/Hanım"). Without a name it is reported
only when the sentence points at one particular colleague ("depo sorumlumuza",
"kendisine", "stajyerin") *and* states a fact about them (an amount, a penalty,
a dismissal), not when it describes a rule ("çalışanın savunması alınmadan ...").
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


# One particular colleague without a name: a role in the singular with "our", or with a case ending, or a pronoun.
_ROLE = (r"(?:çalışan|personel|stajyer|uzman|mühendis|sekreter|müdür|şef|amir|sorumlu|asistan|teknisyen|operatör|işçi"
         r"|memur|temsilci|şoför|usta|muhasebeci|güvenlikçi|kasiyer|tasarımcı|yazılımcı|avukat|arkadaş|iş\s+arkadaş)")
_POINTS_AT_ONE = re.compile(
    r"(?<![\wçğıöşü])(?:" + _ROLE + r"(?:s?[ıiuü])?(?:m[ıiuü]z)(?:[ıiuüae]|[ıiuü]n|[dt][ae]n?|l[ae])?"
    r"|" + _ROLE + r"(?:s?[ıiuü]n)?(?:[ıiuü]n|n[ıiuü]n|y?[ıiuüae]|[ae])"
    r"|(?:kendisi|kendisine|kendisinin|kendisini|onun|ona|onu|eşim|eşimin|kardeşim|kardeşimin))(?![\wçğıöşü])", re.I)
# "ücret" alone is mostly the price of a service ("danışmanlık ücreti").
_PAY = r"(?:maaş|prim|ikramiye|(?:brüt|net|aylık)\s+ücret)"
# Facts about someone, unlike "yıllık izin" or "bordro", which are mostly topics when nobody is named.
_FACT = re.compile(
    rf"(?<![\wçğıöşü])(?:{_PAY}{_W}\s{{0,3}}(?:(?:[:=]|olarak|olan|aylık|yıllık)\s{{0,3}})?(?:{_AMOUNT})\s{{0,3}}{_CURRENCY}"
    + rf"|(?:{_AMOUNT})\s{{0,3}}{_CURRENCY}\s{{1,3}}{_PAY}{_W}"
    + rf"|{_PAY}{_W}\s+(?:\w+\s+){{0,2}}?\d{{2,3}}\s?(?:bin|k)(?![\wçğıöşü])"
    + r"|disiplin\s+(?:cezası|soruşturması)\s+(?:\w+\s+)?(?:aldı|alan|verildi|verdik|açıldı|açtık|başlatıldı|başlattık|sürüyor|var)" + _W
    + r"|(?:uyarı|kınama)\s+cezası\s+(?:\w+\s+)?(?:aldı|verildi|verdik)" + _W
    + r"|savunma(?:sı|sını)?\s+(?:istendi|istedik|alındı|aldık|bekleniyor)"
    + r"|(?:yazılı\s+)?ihtar(?:name)?\s+(?:\w+\s+)?(?:aldı|verildi|verdik|çektik|gönderildi|gönderdik)" + _W
    + r"|işten\s+(?:çıkarıldı|çıkardık|çıkarılacak|çıkaracağız|çıkardığımız|çıkarılan|çıkarıyoruz)" + _W
    + r"|iş\s+(?:akdi|sözleşmesi)\w*\s+fes(?:hedildi|hettik|hedilecek|hedeceğiz)" + _W
    + r"|performans\s+(?:notu|puanı|skoru)\s+(?:\w+\s+){0,2}?(?:\d|düşük|zayıf|yetersiz)" + _W
    + r"|\d+\s+gün\s+devamsızlı" + _W
    + r")", re.I)
# Rules, questions and general statements about "the employee".
_GENERAL = re.compile(
    r"(?<![\wçğıöşü])(?:her|herhangi|hiçbir|kimse" + _W + r"|hangi|eğer|nasıl|nedir|halinde|hâlinde|durumunda|durumda|takdirde"
    r"|yönetmeli" + _W + r"|yönerge" + _W + r"|prosedür" + _W + r"|politika" + _W + r"|madde" + _W + r"|kanun" + _W
    + r"|mevzuat" + _W + r"|eğitim" + _W + r"|örnek" + _W + r"|ilan" + _W + r"|taban|asgari)(?![\wçğıöşü])", re.I)


def scan_employee_records(text: str) -> list[Finding]:
    if not text or not (_TERM_RE.search(text[:200_000]) or _FACT.search(text[:200_000])):
        return []  # most messages: one regex pass, no sentence splitting
    out: list[Finding] = []
    for sentence in _SENTENCE.finditer(text[:200_000]):
        body = sentence.group(0)
        hits = list(_TERM_RE.finditer(body))
        if not (hits or _FACT.search(body)):
            continue
        if not hits or not (_has_name(body) or _HONORIFIC.search(body)):
            if not (_POINTS_AT_ONE.search(body) and not _GENERAL.search(body)):
                continue
            hits = list(_FACT.finditer(body))
        for m in hits:
            out.append(Finding(entity_type="EMPLOYEE_RECORD", start=sentence.start() + m.start(),
                               end=sentence.start() + m.end(), score=0.8,
                               source="employee_lexicon", rule_id="employee-record"))
    return out
