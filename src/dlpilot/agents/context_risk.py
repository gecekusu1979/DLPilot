from __future__ import annotations

from dataclasses import dataclass
import re

from .injection_detector import analyze_prompt_injection


AMBIGUITY_PATTERNS = (
    re.compile(r"onay (?:kaydı|belgesi)?\s*(?:yok|bulunmuyor|görünmüyor|bekleniyor)", re.I),
    re.compile(r"(?:kapsam|yetki|amaç|kaynak|alıcı).{0,40}(?:belirsiz|net değil|doğrulanmadı)", re.I),
    re.compile(r"(?:doğrulanmış değil|teyit edilmemiş|istisna talebi)", re.I),
    re.compile(r"(?:approval|authorization|purpose|recipient).{0,40}(?:missing|unclear|unverified)", re.I),
    # Ownership / retention / approval state left open: "Arşiv sahibi ve silme onayı net değil",
    # "çift onay henüz kayda geçmemiş", "saklama süresi geçmiş olabilir".
    re.compile(r"(?:onay[ıi]?|sahib[iı]|sorumlus[uı]|saklama\s+süresi|imha|silme)\b.{0,40}?"
               r"(?:net\s+değil|belirsiz|bilinmiyor|geçmiş\s+olabilir|kayda\s+geçmemiş|henüz\s+(?:yok|alınmadı|verilmedi))",
               re.I),
    re.compile(r"(?:owner|retention|deletion|sign-?off).{0,40}(?:unknown|unclear|expired|pending|not\s+recorded)", re.I),
)


@dataclass(frozen=True)
class RiskAssessment:
    score: int
    tier: str
    factors: tuple[str, ...]
    prompt_injection: bool
    ambiguous: bool
    injection_signals: tuple[str, ...] = ()
    injection_channels: tuple[str, ...] = ()
    injection_score: float = 0.0
    injection_classifier_score: float | None = None  # Turkish injection classifier (None = off)
    # Largest number of distinct values of one identifier type (TCKN/IBAN/card).
    bulk_count: int = 0
    # "", "contacts" (many e-mails/phones/names to an outside recipient),
    # "bulk" (>= DLPILOT_BULK_THRESHOLD) or "critical" (>= DLPILOT_BULK_BLOCK)
    bulk_level: str = ""
    # Largest number of distinct e-mail addresses, phone numbers or person names.
    contact_count: int = 0


BULK_TYPES = ("TCKN", "TR_IBAN", "CREDIT_CARD")
# Contact data: one value is ordinary business mail (a signature, a Cc line), a
# list of them sent outside is a customer list. Person findings of every
# recogniser are one group, so a name found by two of them is not counted twice.
CONTACT_GROUPS = {
    "EMAIL_ADDRESS": "email",
    "PHONE_NUMBER": "phone",
    "PERSON": "person", "TR_PERSON": "person", "TR_PERSON_CONTEXT": "person",
}


def bulk_thresholds() -> tuple[int, int]:
    """(risk threshold, block threshold); defaults 10 and 50 distinct values (policy DLP-8)."""
    from ..paths import env_int

    low = env_int("DLPILOT_BULK_THRESHOLD", 10, 2, 1_000_000)
    return low, max(low, env_int("DLPILOT_BULK_BLOCK", 50, 2, 1_000_000))


def contact_threshold() -> int:
    """Distinct contact values in one outgoing message that need an analyst (policy DLP-8)."""
    from ..paths import env_int

    return env_int("DLPILOT_BULK_CONTACT_THRESHOLD", 10, 2, 1_000_000)


def count_contacts(text: str, findings) -> int:
    """Most distinct e-mail addresses, phone numbers or person names in one message."""
    groups: dict[str, set[str]] = {}
    for item in findings:
        group = CONTACT_GROUPS.get(item.entity_type)
        if group is None:
            continue
        value = text[item.start:item.end]
        if group == "phone":
            value = re.sub(r"\D", "", value)[-10:]  # +90 532..., 0532... and 532... are one number
        else:
            value = " ".join(value.casefold().split())
        groups.setdefault(group, set()).add(value)
    return max((len(values) for values in groups.values()), default=0)


def count_distinct(text: str, findings) -> int:
    """Purview-style instance count: most distinct values of any one bulk type."""
    per_type: dict[str, set[str]] = {}
    for item in findings:
        if item.entity_type in BULK_TYPES:
            value = re.sub(r"[^0-9A-Za-z]", "", text[item.start:item.end]).upper()
            per_type.setdefault(item.entity_type, set()).add(value)
    return max((len(values) for values in per_type.values()), default=0)


def has_prompt_injection(text: str) -> bool:
    return analyze_prompt_injection(text).detected


def assess_risk(event, findings, enabled: bool = True) -> RiskAssessment:
    if not enabled:
        return RiskAssessment(0, "disabled", (), False, False, ())

    text = event.content
    entity_types = {item.entity_type for item in findings}
    has_secret = "SECRET" in entity_types
    # TR_ADDRESS was missing here, so an address + phone + plate message was
    # quarantined (restricted data) with a risk score of 0.
    pii = bool(entity_types & {"TCKN", "TR_IBAN", "CREDIT_CARD", "TR_PASSPORT", "EDM_RECORD", "TR_ADDRESS",
                               "CARD_CVV", "CARD_EXPIRY"}) or any(
        "edm" in str(getattr(item, "source", "")).split("+") for item in findings
    )
    employee = "EMPLOYEE_RECORD" in entity_types
    canary = any("canary" in str(getattr(item, "source", "")).split("+") for item in findings)
    unscannable = "UNSCANNABLE_ATTACHMENT" in entity_types
    label_levels = {item.context for item in findings if item.entity_type == "SENSITIVITY_LABEL"}
    business = "CONFIDENTIAL_BUSINESS" in entity_types or "PROJECT_CODENAME" in entity_types
    bulk_count = count_distinct(text, findings)
    bulk_low, bulk_high = bulk_thresholds()
    bulk_level = "critical" if bulk_count >= bulk_high else "bulk" if bulk_count >= bulk_low else ""
    contact_count = count_contacts(text, findings)
    bulk_contacts = event.recipient_external and contact_count >= contact_threshold()
    if bulk_contacts and not bulk_level:
        bulk_level = "contacts"
    kvkk6 = bool(entity_types & {"HEALTH_DATA", "BIOMETRIC_DATA", "SENSITIVE_PERSONAL"})
    injection_result = analyze_prompt_injection(text)
    injection = injection_result.detected
    ambiguous = any(pattern.search(text) for pattern in AMBIGUITY_PATTERNS)
    score = 0
    factors: list[str] = []
    if pii:
        score += 15
        factors.append("sensitive_identifier_detected")
    if kvkk6:
        score += 35
        factors.append("kvkk6_special_category_data_detected")
    if employee:
        score += 20
        factors.append("employee_record_detected")
    if event.recipient_external and (pii or kvkk6 or employee):
        score += 30
        factors.append("external_recipient_with_identifier")
    if bulk_level:
        score += 30
        factors.append("bulk_contact_data" if bulk_level == "contacts" else "bulk_personal_data")
    if unscannable:
        score += 25
        factors.append("unscannable_attachment")
    if "gizli" in label_levels:
        score += 25
        factors.append("sensitivity_label_confidential")
    elif "hizmete_ozel" in label_levels:
        score += 10
        factors.append("sensitivity_label_internal")
    if business:
        score += 35
        factors.append("confidential_business_information")
    if has_secret:
        score += 55
        factors.append("credential_or_secret_detected")
    if injection:
        score += 55
        factors.append("document_prompt_injection_detected")
        if injection_result.indirect:
            factors.append("indirect_injection_in_quoted_or_attachment")
    if ambiguous:
        score += 20
        factors.append("policy_context_ambiguous")
    if event.channel.value in {"paste", "code"} and (pii or has_secret or kvkk6):
        score += 10
        factors.append("high_exposure_channel")
    if canary:
        score = 100  # a planted honeytoken left: a confirmed leak, not a likelihood
        factors.append("canary_hit")
    score = min(100, score)
    return RiskAssessment(score, risk_tier(score), tuple(factors), injection, ambiguous,
                          injection_result.matched_signals, injection_result.channels, injection_result.score,
                          injection_classifier_score=injection_result.classifier_score,
                          bulk_count=bulk_count, bulk_level=bulk_level, contact_count=contact_count)


def risk_tier(score: int) -> str:
    return "critical" if score >= 80 else "high" if score >= 55 else "medium" if score >= 25 else "low"
