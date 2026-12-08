"""Misdirected-recipient heuristics (Tessian / Microsoft "recipient hint" style).

Advisory signals; they never change the policy decision on their own. They
feed the user-facing policy tip and the audit/SIEM record:

* ``lookalike_domain``: one or two edits away from a known domain
  (``sirketim.com`` vs ``sirketlm.com``), the classic misdirect / phishing.
* ``personal_webmail``: personal data sent to a consumer mailbox.
* ``greeting_name_mismatch``: "Merhaba Ayşe Hanım" to ``mehmet.kaya@...``.
* ``mixed_recipients``: personal data to internal and several external
  domains at once (a reply-all to the wrong thread).

Known domains: ``DLPILOT_KNOWN_DOMAINS`` (comma separated) plus the
domestic and registered domains of the KVKK transfer registry.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import re

from ..compliance import recipient_domain, registry, split_recipients
from ..privacy.turkish_names import FIRST_NAMES

WEBMAIL = frozenset({
    "gmail.com", "googlemail.com", "hotmail.com", "outlook.com", "live.com", "yahoo.com",
    "yandex.com", "yandex.com.tr", "icloud.com", "me.com", "mail.ru", "protonmail.com", "proton.me",
    "hotmail.com.tr", "msn.com", "aol.com", "gmx.com",
})
_GREETING = re.compile(
    r"(?:^|\n)\s*(?:merhaba|selam|sayın|sevgili|günaydın|iyi günler|dear|hi|hello)\s+"
    r"([A-ZÇĞİÖŞÜ][a-zçğıöşü]+)",
    re.IGNORECASE,
)


MESSAGES_TR = {
    "lookalike_domain": "Alıcı alan adı tanıdık bir alan adına çok benziyor; yazım hatası veya sahte alan adı olabilir.",
    "personal_webmail": "Kişisel veri, kişisel bir e-posta hesabına gidiyor.",
    "greeting_name_mismatch": "Hitap edilen kişi ile alıcı adresi uyuşmuyor; doğru kişiye mi gönderiyorsunuz?",
    "mixed_recipients": "Kişisel veri birden fazla kurum dışı alan adına birlikte gidiyor.",
}


@dataclass(frozen=True)
class RecipientWarning:
    code: str
    detail: str

    def as_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail, "message": MESSAGES_TR.get(self.code, "")}


def _fold(text: str) -> str:
    table = str.maketrans("çğıöşüâîû", "cgiosuaiu")
    return text.replace("İ", "i").replace("I", "ı").lower().translate(table)


def _edit_distance(a: str, b: str, limit: int = 3) -> int:
    if abs(len(a) - len(b)) >= limit:
        return limit
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) >= limit:
            return limit
        prev = cur
    return prev[-1]


def known_domains() -> set[str]:
    reg = registry()
    env = {d.strip().lower() for d in os.getenv("DLPILOT_KNOWN_DOMAINS", "").split(",") if d.strip()}
    return env | {d.lower() for d in reg.get("domestic_domains", [])} | {d.lower() for d in reg.get("domains", {})}


def check_recipients(recipient: str, content: str, pii_types=()) -> list[RecipientWarning]:
    addresses = [item for item in split_recipients(recipient) if "@" in item]
    if not addresses:
        return []
    has_personal = bool(set(pii_types) - {"vkn", "mersis"})
    known = known_domains()
    internal = {d.lower() for d in registry().get("domestic_domains", [])} | {
        d.strip().lower() for d in os.getenv("DLPILOT_INTERNAL_DOMAINS", "").split(",") if d.strip()
    }
    warnings: list[RecipientWarning] = []
    domains = []
    for address in addresses:
        domain = recipient_domain(address)
        domains.append(domain)
        if domain not in known and domain not in WEBMAIL:
            close = sorted(k for k in known | WEBMAIL if 0 < _edit_distance(domain, k) <= 2
                           and len(k) >= 6)
            if close:
                warnings.append(RecipientWarning("lookalike_domain", f"{domain} ~ {close[0]}"))
        if has_personal and domain in WEBMAIL:
            warnings.append(RecipientWarning("personal_webmail", domain))

    match = _GREETING.search(content or "")
    if match and len(addresses) == 1:
        greeted = _fold(match.group(1))
        local = _fold(addresses[0].split("@", 1)[0])
        parts = [p for p in re.split(r"[._\-+0-9]+", local) if p]
        name_like = any(p in {_fold(n) for n in FIRST_NAMES} for p in parts)
        if greeted in {_fold(n) for n in FIRST_NAMES} and name_like and greeted not in parts:
            warnings.append(RecipientWarning("greeting_name_mismatch", f"{match.group(1)} -> {local}"))

    external = {d for d in domains if d not in internal}
    if has_personal and internal & set(domains) and len(external) >= 1 and len(set(domains)) >= 3:
        warnings.append(RecipientWarning("mixed_recipients", f"{len(set(domains))} domains"))
    return warnings
