from __future__ import annotations

from dataclasses import dataclass

from ..privacy.finding import Finding
from ..privacy.masker import MaskResult, PresidioMasker


RESTRICTED_PII_TYPES = frozenset({"tckn", "iban", "card", "passport", "address", "health", "biometric", "kvkk6", "edm",
                                  "fingerprint", "employee"})


@dataclass(frozen=True)
class ContentClassification:
    label: str
    pii_types: tuple[str, ...]
    risk_types: tuple[str, ...]
    findings: tuple[Finding, ...]
    masked_content: str
    # Company templates this text was derived from (privacy/fingerprint.py).
    fingerprints: tuple[dict, ...] = ()


class ContentClassificationAgent:
    def __init__(self, masker: PresidioMasker | None = None):
        self.masker = masker or PresidioMasker()

    def classify(self, content: str) -> ContentClassification:
        masked: MaskResult = self.masker.mask(content)
        pii_map = {
            "TCKN": "tckn", "TR_IBAN": "iban", "CREDIT_CARD": "card",
            "PHONE_NUMBER": "phone", "EMAIL_ADDRESS": "email", "PERSON": "person",
            "TR_PERSON_CONTEXT": "person", "TR_PERSON": "person", "TR_ADDRESS": "address",
            "TR_VKN": "vkn", "TR_MERSIS": "mersis", "TR_PASSPORT": "passport", "TR_PLATE": "plate",
            "EDM_RECORD": "edm",
            "HEALTH_DATA": "health", "BIOMETRIC_DATA": "biometric",
            "SENSITIVE_PERSONAL": "kvkk6",
            "CARD_CVV": "card", "CARD_EXPIRY": "card",
            "EMPLOYEE_RECORD": "employee", "PROJECT_CODENAME": "codename",
        }
        pii_set = {pii_map[item.entity_type] for item in masked.findings if item.entity_type in pii_map}
        if any("edm" in item.source.split("+") for item in masked.findings):
            pii_set.add("edm")  # value matched the organisation's own records
        from ..privacy.fingerprint import match_fingerprints
        fingerprints = tuple(hit.as_dict() for hit in match_fingerprints(content))
        if fingerprints:
            pii_set.add("fingerprint")
        pii_types = tuple(sorted(pii_set))
        risk_types = []
        if any(item.entity_type == "SECRET" for item in masked.findings):
            risk_types.append("secret")
        if any(item.entity_type in {"HEALTH_DATA", "BIOMETRIC_DATA", "SENSITIVE_PERSONAL"} for item in masked.findings):
            risk_types.append("kvkk6")
        from .context_risk import has_prompt_injection
        if has_prompt_injection(content):
            risk_types.append("prompt_injection")
        if any("canary" in item.source.split("+") for item in masked.findings):
            risk_types.append("canary")
        # Signals about the message (not values in it): never masked.
        from ..io.extractor import document_signal_findings
        from ..privacy.business_secrets import scan_business_signals
        signals = document_signal_findings(content) + scan_business_signals(
            content, has_codename=any(item.entity_type == "PROJECT_CODENAME" for item in masked.findings))
        if any(item.entity_type == "UNSCANNABLE_ATTACHMENT" for item in signals):
            risk_types.append("unscannable_attachment")
        levels = {item.context for item in signals if item.entity_type == "SENSITIVITY_LABEL"}
        if "gizli" in levels:
            risk_types.append("label_gizli")
        elif "hizmete_ozel" in levels:
            risk_types.append("label_hizmete_ozel")
        if any(item.entity_type == "CONFIDENTIAL_BUSINESS" for item in signals):
            risk_types.append("confidential_business")
        if any(item.rule_id == "bs-insider" for item in signals):
            risk_types.append("insider_information")
        is_sensitive = bool(set(pii_types) & RESTRICTED_PII_TYPES) or bool(risk_types)
        return ContentClassification(
            label="sensitive" if is_sensitive else "safe",
            pii_types=pii_types,
            risk_types=tuple(risk_types),
            findings=tuple(sorted(masked.findings + tuple(signals), key=lambda f: (f.start, f.end))),
            masked_content=masked.masked_text,
            fingerprints=fingerprints,
        )
