"""CVV and expiry date next to a card number.

"Kart: 4111 1111 1111 1111 SKT 12/27 CVV 123" used to leave the security code
and the expiry date in clear text once the card number was masked. Both are
only looked for within ``WINDOW`` characters of a card finding and only after
their keyword, so a lone "123" or "12/27" elsewhere is never touched.
"""
from __future__ import annotations

import re

from .finding import Finding

WINDOW = 40

_CVV = re.compile(
    r"(?<![a-zA-Zçğıöşü])(?i:cvv2?|cvc2?|cid|güvenlik\s+kodu|guvenlik\s+kodu|security\s+code)\s{0,3}(?:[:=#\-]\s{0,3})?(\d{3,4})(?!\d)"
)
_EXPIRY = re.compile(
    r"(?<![a-zA-Zçğıöşü])(?i:skt|s\.k\.t\.?|son\s+kullanma(?:\s+tarihi)?|son\s+kul\.?|exp(?:iry|iration)?(?:\s+date)?"
    r"|valid\s+thru|geçerlilik(?:\s+tarihi)?)\s{0,3}(?:[:=\-]\s{0,3})?"
    r"((?:0[1-9]|1[0-2])\s?[/.\-]\s?(?:20)?\d{2})(?!\d)"
)


def scan_card_details(text: str, findings: list[Finding]) -> list[Finding]:
    """CARD_CVV / CARD_EXPIRY findings near the CREDIT_CARD findings given."""
    out: list[Finding] = []
    seen: set[tuple[int, int]] = set()
    for card in findings:
        if card.entity_type != "CREDIT_CARD":
            continue
        lo, hi = max(0, card.start - WINDOW), min(len(text), card.end + WINDOW)
        for kind, pattern, rule in (("CARD_CVV", _CVV, "card-cvv"), ("CARD_EXPIRY", _EXPIRY, "card-expiry")):
            for m in pattern.finditer(text, lo, hi):
                span = (m.start(1), m.end(1))
                if span in seen or card.start <= span[0] < card.end:
                    continue
                seen.add(span)
                out.append(Finding(entity_type=kind, start=span[0], end=span[1], score=0.85,
                                   source="regex", rule_id=rule, context="card"))
    return out
