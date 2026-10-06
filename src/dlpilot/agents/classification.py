"""Local content classification agent backed by Presidio and secret rules."""
from __future__ import annotations

from dataclasses import dataclass

from ..privacy.finding import Finding
from ..privacy.masker import MaskResult, PresidioMasker


@dataclass(frozen=True)
class ContentClassification:
    label: str
    pii_types: tuple[str, ...]
    risk_types: tuple[str, ...]
    findings: tuple[Finding, ...]
    masked_content: str


class ContentClassificationAgent:
    def __init__(self, masker: PresidioMasker | None = None):
        self.masker = masker or PresidioMasker()

    def classify(self, content: str) -> ContentClassification:
        masked: MaskResult = self.masker.mask(content)
        pii_map = {
            "TCKN": "tckn", "TR_IBAN": "iban", "CREDIT_CARD": "card",
            "PHONE_NUMBER": "phone", "EMAIL_ADDRESS": "email", "PERSON": "person",
        }
        pii_types = tuple(sorted({pii_map[item.entity_type] for item in masked.findings
                                  if item.entity_type in pii_map}))
        risk_types = []
        if any(item.entity_type == "SECRET" for item in masked.findings):
            risk_types.append("secret")
        from .context_risk import has_prompt_injection
        if has_prompt_injection(content):
            risk_types.append("prompt_injection")
        return ContentClassification(
            label="sensitive" if pii_types or risk_types else "safe",
            pii_types=pii_types,
            risk_types=tuple(risk_types),
            findings=masked.findings,
            masked_content=masked.masked_text,
        )
