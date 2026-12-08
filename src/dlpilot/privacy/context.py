"""Keyword-proximity context and confidence tiers for local findings.

Inspired by Microsoft Purview sensitive information types: a checksum-valid
number gets a *medium* confidence on its own and a *high* confidence when a
supporting keyword ("TC Kimlik No", "IBAN", "kart") appears near it. The
matched keyword is stored on the finding so analysts can see *why* a score
was given; no PII value is stored.
"""
from __future__ import annotations

from dataclasses import replace
import re

from .finding import Finding


# Window sizes follow Purview's TC Kimlik definition (300 characters).
WINDOW_BEFORE = 300
WINDOW_AFTER = 100

HIGH_CONFIDENCE = 0.85
MEDIUM_CONFIDENCE = 0.75

CONTEXT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "TCKN": (
        "tc kimlik", "t.c. kimlik", "tc no", "t.c. no", "tckn", "kimlik no",
        "kimlik numarası", "vatandaşlık no", "vatandaşlık numarası", "national id",
    ),
    "TR_IBAN": ("iban", "hesap no", "hesap numarası", "banka hesabı", "havale", "eft"),
    "CREDIT_CARD": (
        "kart", "kredi kartı", "banka kartı", "card", "visa", "mastercard", "troy",
        "son kullanma", "cvv", "cvc", "ödeme",
    ),
    "TR_VKN": ("vkn", "vergi no", "vergi kimlik", "vergi numarası", "vergi dairesi"),
    "TR_MERSIS": ("mersis",),
    "TR_PASSPORT": ("pasaport", "passport"),
    "TR_PLATE": ("plaka", "araç plakası", "plate"),
}

# Entity types whose regex match alone is too weak: they are only reported
# when a context keyword is present (Purview calls this "keyword required").
CONTEXT_REQUIRED = frozenset({"TR_VKN", "TR_MERSIS", "TR_PASSPORT", "TR_PLATE"})

_COMPILED = {
    kind: re.compile("|".join(re.escape(word) for word in words), re.IGNORECASE)
    for kind, words in CONTEXT_KEYWORDS.items()
}


def _fold(text: str) -> str:
    # Turkish-aware lowercase so "KİMLİK" matches "kimlik".
    return text.replace("İ", "i").replace("I", "ı").lower()


def find_context_keyword(text: str, entity_type: str, start: int, end: int) -> str | None:
    pattern = _COMPILED.get(entity_type)
    if pattern is None:
        return None
    window = _fold(text[max(0, start - WINDOW_BEFORE):start] + " " + text[end:end + WINDOW_AFTER])
    match = pattern.search(window)
    return match.group(0) if match else None


def confidence_tier(score: float) -> str:
    if score >= HIGH_CONFIDENCE:
        return "high"
    if score >= MEDIUM_CONFIDENCE:
        return "medium"
    return "low"


def apply_context(text: str, findings: list[Finding]) -> list[Finding]:
    """Re-score checksum/identifier findings by keyword proximity."""
    adjusted: list[Finding] = []
    for item in findings:
        if item.entity_type not in CONTEXT_KEYWORDS:
            adjusted.append(item)
            continue
        keyword = find_context_keyword(text, item.entity_type, item.start, item.end)
        if keyword is None and item.entity_type in CONTEXT_REQUIRED:
            continue
        score = HIGH_CONFIDENCE if keyword else MEDIUM_CONFIDENCE
        if item.entity_type in CONTEXT_REQUIRED and keyword:
            score = max(score, item.score)
        adjusted.append(replace(item, score=score, context=keyword))
    return adjusted
