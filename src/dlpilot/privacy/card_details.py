"""CVV and expiry date next to a card number.

"Kart: 4111 1111 1111 1111 SKT 12/27 CVV 123" used to leave the security code
and the expiry date in clear text once the card number was masked. Both are
only looked for within ``WINDOW`` characters of a card finding and only after
their keyword, so a lone "123" or "12/27" elsewhere is never touched.

A security code sent on its own ("Kartın CVV'si 123, numarayı ayrıca yazarım")
is half of a card and is reported without a card number too, but only after
CVV / CVC: "güvenlik kodu" is also what door and SMS codes are called. An
expiry date is reported when it stands next to such a code.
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

_CVV_ALONE = re.compile(
    r"(?<![a-zA-Zçğıöşü])(?i:cvv2?|cvc2?)(?:['’]?(?i:si|sı|su|sü|m|miz|n|niz|yi|yı))?\s{0,3}(?i:kod(?:u|um|umuz|unu|unuz)|numarası|no)?\s{0,3}"
    r"(?:[:=#\-]\s{0,3})?(\d{3,4})(?!\d|[/.\-]\d|\s{0,2}(?i:hane|rakam|basamak|tl|adet|kişi))"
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
    for code in _CVV_ALONE.finditer(text):
        lo, hi = max(0, code.start() - WINDOW), min(len(text), code.end() + WINDOW)
        near = [("CARD_CVV", (code.start(1), code.end(1)), "card-cvv")]
        near += [("CARD_EXPIRY", (m.start(1), m.end(1)), "card-expiry") for m in _EXPIRY.finditer(text, lo, hi)]
        for kind, span, rule in near:
            if span not in seen:
                seen.add(span)
                out.append(Finding(entity_type=kind, start=span[0], end=span[1], score=0.8,
                                   source="regex", rule_id=rule, context="card"))
    return out
