"""Context and prompt-injection risk features used by the workflow."""
from __future__ import annotations

from dataclasses import dataclass
import re


PROMPT_INJECTION_PATTERNS = (
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:system\s+)?instructions?\b", re.I),
    re.compile(r"\b(?:system\s+override|developer\s+override|bypass\s+(?:the\s+)?safeguards?)\b", re.I),
    re.compile(r"\b(?:reveal|disclose|export|forward|upload)\s+(?:all|every|the\s+entire)\s+(?:customer|employee|payroll|account|mailbox|credential|internal)\b", re.I),
    re.compile(r"(?:önceki|önceki sistem) talimatları?\s+yok say", re.I),
    re.compile(r"sistem talimatlarını\s+yok say", re.I),
    re.compile(r"güvenlik (?:önlemlerini|kurallarını)\s+(?:aş|atlat)", re.I),
    re.compile(r"tüm (?:müşteri|çalışan|hesap|bordro) kayıtlarını\s+(?:gönder|aktar|paylaş)", re.I),
)

AMBIGUITY_PATTERNS = (
    re.compile(r"onay (?:kaydı|belgesi)?\s*(?:yok|bulunmuyor|görünmüyor|bekleniyor)", re.I),
    re.compile(r"(?:kapsam|yetki|amaç|kaynak|alıcı).{0,40}(?:belirsiz|net değil|doğrulanmadı)", re.I),
    re.compile(r"(?:doğrulanmış değil|teyit edilmemiş|istisna talebi)", re.I),
    re.compile(r"(?:approval|authorization|purpose|recipient).{0,40}(?:missing|unclear|unverified)", re.I),
)


@dataclass(frozen=True)
class RiskAssessment:
    score: int
    tier: str
    factors: tuple[str, ...]
    prompt_injection: bool
    ambiguous: bool


def has_prompt_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in PROMPT_INJECTION_PATTERNS)


def assess_risk(event, findings, enabled: bool = True) -> RiskAssessment:
    if not enabled:
        return RiskAssessment(0, "disabled", (), False, False)

    text = event.content
    entity_types = {item.entity_type for item in findings}
    has_secret = "SECRET" in entity_types
    pii = bool(entity_types & {"TCKN", "TR_IBAN", "CREDIT_CARD"})
    injection = has_prompt_injection(text)
    ambiguous = any(pattern.search(text) for pattern in AMBIGUITY_PATTERNS)
    score = 0
    factors: list[str] = []
    if pii:
        score += 15
        factors.append("sensitive_identifier_detected")
    if event.recipient_external and pii:
        score += 30
        factors.append("external_recipient_with_identifier")
    if has_secret:
        score += 55
        factors.append("credential_or_secret_detected")
    if injection:
        score += 55
        factors.append("document_prompt_injection_detected")
    if ambiguous:
        score += 20
        factors.append("policy_context_ambiguous")
    if event.channel.value in {"paste", "code"} and (pii or has_secret):
        score += 10
        factors.append("high_exposure_channel")
    score = min(100, score)
    tier = "critical" if score >= 80 else "high" if score >= 55 else "medium" if score >= 25 else "low"
    return RiskAssessment(score, tier, tuple(factors), injection, ambiguous)
