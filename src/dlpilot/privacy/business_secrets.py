"""Company-confidential business information: project code names, M&A, inside information.

Two kinds of findings:

* ``PROJECT_CODENAME`` (masked like PII): a name from the organisation's code
  name list. The list is ``data/project_codenames.txt`` (one per line, ``#``
  comments) or ``DLPILOT_CODENAMES_FILE``, plus ``DLPILOT_CODENAMES``
  (comma-separated). Matched case-sensitively as written or in capitals, so
  the code name "Atlas" does not fire on "atlas" (the map book).
* ``CONFIDENTIAL_BUSINESS`` (a signal, never masked): wording that marks
  inside information or a business secret. "İçeriden bilgi" / "kamuya
  açıklanmamış" are enough alone (rule ``bs-insider``). Topic words such as
  "birleşme", "M&A", "ihale", "fiyat teklifi", "kaynak kodu" count only with
  a confidentiality cue ("gizli", "paylaşmayın", "dışarıya") or a code name
  in the same message (rule ``bs-topic``), so an ordinary price quote to a
  customer stays clean.
"""
from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import re

from ..paths import DATA_DIR
from .finding import Finding

_W = r"[a-zçğıöşü]*"
_INSIDER = re.compile(
    r"(?<![\wçğıöşü])(?i:"
    r"i[çc]sel\s+bilgi" + _W + r"|i[çc]eriden\s+(?:bilgi|öğren)" + _W
    + r"|(?:kamuya|halka|piyasaya)\s+(?:henüz\s+)?açıklan(?:ma(?:mış|dı)|mamış)" + _W
    + r"|henüz\s+açıklanmayan|kamuya\s+açık\s+olmayan|insider\s+information|material\s+non-?public)"
)
_TOPIC = re.compile(
    r"(?<![\wçğıöşü])(?:M&A|M&amp;A|(?i:"
    r"birleşme" + _W + r"|devralma" + _W + r"|şirket\s+satın\s+alma" + _W + r"|satın\s+alma\s+hedef" + _W
    + r"|hedef\s+şirket" + _W + r"|hisse\s+devri" + _W + r"|fiyat\s+teklif" + _W + r"|ihale" + _W
    + r"|ar-?ge\s+yol\s+harita" + _W + r"|ürün\s+yol\s+harita" + _W + r"|kaynak\s+kod" + _W
    + r"|bilanço\s+(?:taslağı|öncesi)" + _W + r"|finansal\s+sonuçlar\s+açıklanmadan" + _W
    + r"|acquisition|merger|source\s+code))"
)
_CUE = re.compile(
    r"(?<![\wçğıöşü])(?i:gizli" + _W + r"|çok\s+gizli|ticari\s+sır" + _W + r"|paylaşma(?:yın|yınız|yalım)"
    r"|dışarıya\s+(?:vermeyin|sızdırmayın|çıkmasın)|sızdırma" + _W + r"|aramızda\s+kalsın"
    r"|kimseyle\s+paylaş" + _W + r"|confidential|do\s+not\s+share)"
)


def _parse_codenames(text: str) -> list[str]:
    """Names in a code-name list (``#`` comments and names under 3 characters dropped)."""
    names = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return [name for name in names if len(name) >= 3]


def _codename_file() -> Path:
    return Path(os.getenv("DLPILOT_CODENAMES_FILE", "").strip() or DATA_DIR / "project_codenames.txt")


@lru_cache(maxsize=4)
def _load_codenames(path: str, mtime: float, extra: str) -> re.Pattern[str] | None:
    file = Path(path)
    names = set(_parse_codenames(file.read_text(encoding="utf-8"))) if file.exists() else set()
    names.update(n.strip() for n in extra.split(",") if len(n.strip()) >= 3)
    if not names:
        return None
    variants = sorted({v for n in names for v in (n, n.upper())}, key=len, reverse=True)
    return re.compile(r"(?<![\wÇĞİÖŞÜçğıöşü])(?:" + "|".join(map(re.escape, variants)) + r")(?![\wÇĞİÖŞÜçğıöşü])")


def codename_pattern() -> re.Pattern[str] | None:
    file = _codename_file()
    mtime = file.stat().st_mtime if file.exists() else 0.0
    return _load_codenames(str(file), mtime, os.getenv("DLPILOT_CODENAMES", ""))


def scan_codenames(text: str) -> list[Finding]:
    pattern = codename_pattern()
    if pattern is None or not text:
        return []
    return [Finding(entity_type="PROJECT_CODENAME", start=m.start(), end=m.end(), score=0.85,
                    source="codename_list", rule_id="bs-codename")
            for m in pattern.finditer(text[:200_000])]


def scan_business_signals(text: str, has_codename: bool = False) -> list[Finding]:
    """CONFIDENTIAL_BUSINESS signal findings (not masked)."""
    if not text:
        return []
    body = text[:200_000]
    out = [Finding(entity_type="CONFIDENTIAL_BUSINESS", start=m.start(), end=m.end(), score=0.85,
                   source="business_lexicon", rule_id="bs-insider")
           for m in _INSIDER.finditer(body)]
    if out or has_codename or _CUE.search(body):
        out.extend(Finding(entity_type="CONFIDENTIAL_BUSINESS", start=m.start(), end=m.end(), score=0.75,
                           source="business_lexicon", rule_id="bs-topic")
                   for m in _TOPIC.finditer(body))
    return sorted(out, key=lambda f: f.start)


def read_codenames() -> list[str]:
    """Code names in the list file (comments and blank lines left out)."""
    file = _codename_file()
    return _parse_codenames(file.read_text(encoding="utf-8")) if file.exists() else []


def write_codenames(names) -> list[str]:
    """Replace the names in the list file, keeping its comment header. Returns what was saved."""
    file = _codename_file()
    header = []
    if file.exists():
        header = [line for line in file.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("#")]
    clean = list(dict.fromkeys(n.strip() for n in names if len(n.strip()) >= 3 and "#" not in n))
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("\n".join(header + clean) + "\n", encoding="utf-8")
    return clean
