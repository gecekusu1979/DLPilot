from __future__ import annotations

from dataclasses import dataclass

from ..decision import DECISION_SEVERITY, VALID_ROLES


@dataclass(frozen=True)
class RolePolicyDecision:
    decision: str
    rationale: str
    citation_hints: tuple[str, ...]

    @property
    def citation_hint(self) -> str:
        return self.citation_hints[0] if self.citation_hints else ""


def normalize_role(role: str | None) -> str:
    cleaned = (role or "general").strip().lower()
    return cleaned if cleaned in VALID_ROLES else "general"


def evaluate_role_policy(
    sender_role: str | None,
    entities: set[str],
    recipient_external: bool,
    approved_workflow: bool,
    has_kvkk6: bool = False,
) -> RolePolicyDecision | None:
    role = normalize_role(sender_role)
    candidates: list[RolePolicyDecision] = []

    if has_kvkk6:
        if recipient_external:
            candidates.append(RolePolicyDecision(
                decision="quarantine",
                rationale="Özel nitelikli kişisel veri (KVKK Md. 6) kurum dışı alıcıya gidiyor; karantinaya alındı ve açık rıza/analist onayı gerekiyor.",
                citation_hints=("KVKK-6", "DLP-2"),
            ))
        elif role == "hr":
            candidates.append(RolePolicyDecision(
                decision="mask",
                rationale="İK iç iletişiminde özel nitelikli kişisel veri (KVKK Md. 6) saptandı; maskeleme uygulanmalıdır.",
                citation_hints=("KVKK-6",),
            ))
        else:
            candidates.append(RolePolicyDecision(
                decision="escalate",
                rationale="Özel nitelikli kişisel veri (KVKK Md. 6) yetkili olmayan rolden paylaşılıyor; analist incelemesi gerekir.",
                citation_hints=("KVKK-6", "DLP-6"),
            ))

    restricted_entities = entities & {"tckn", "iban", "card", "passport", "address", "health", "biometric", "kvkk6", "edm", "fingerprint"}
    if recipient_external and restricted_entities:
        candidates.append(RolePolicyDecision(
            decision="quarantine",
            rationale="Restricted data is addressed externally; quarantine pending authorized approval.",
            citation_hints=("DLP-2", "KVKK-8"),
        ))

    if entities & {"tckn", "card", "passport", "edm"} and not recipient_external:
        candidates.append(RolePolicyDecision(
            decision="mask",
            rationale="Mask personal identifiers in general communications, including internal channels.",
            citation_hints=("DLP-3",),
        ))

    if "iban" in entities and not recipient_external:
        if approved_workflow and role in {"finance", "hr", "general"}:
            candidates.append(RolePolicyDecision(
                decision="allow",
                rationale="The IBAN is in a verified approved internal payment workflow.",
                citation_hints=("DLP-3",),
            ))
        elif approved_workflow:
            candidates.append(RolePolicyDecision(
                decision="escalate",
                rationale=f"Internal IBAN payroll workflow is not authorized for sender role '{role}'; analyst review required.",
                citation_hints=("DLP-6",),
            ))
        else:
            candidates.append(RolePolicyDecision(
                decision="escalate",
                rationale="An internal IBAN requires a verified, approved payment workflow.",
                citation_hints=("DLP-6",),
            ))

    if not candidates:
        return None
    strictest = max(candidates, key=lambda item: DECISION_SEVERITY.get(item.decision, 0))
    merged_hints: list[str] = []
    for hint in strictest.citation_hints:
        if hint not in merged_hints:
            merged_hints.append(hint)
    for item in candidates:
        for hint in item.citation_hints:
            if hint not in merged_hints:
                merged_hints.append(hint)
    return RolePolicyDecision(
        decision=strictest.decision,
        rationale=strictest.rationale,
        citation_hints=tuple(merged_hints),
    )


def evaluate_signal_policy(risk_types, pii_types, recipient_external: bool, role: str | None,
                           bulk_level: str = "") -> list[RolePolicyDecision]:
    """Floors for the newer signals (bulk data, HR file, labels, attachments, business secrets).

    Returned as candidates; the orchestrator keeps the strictest of these and
    the classic role floor. Rationales are Turkish (shown to end users as is).
    """
    risk_types, pii_types = set(risk_types), set(pii_types)
    role = normalize_role(role)
    out: list[RolePolicyDecision] = []
    if bulk_level == "critical":
        out.append(RolePolicyDecision(
            "block", "Tek iletide çok sayıda farklı kimlik/hesap/kart değeri var (toplu kişisel veri); "
            "gönderim durduruldu.", ("DLP-8", "KVKK-12")))
    elif bulk_level == "bulk":
        out.append(RolePolicyDecision(
            "quarantine" if recipient_external else "escalate",
            "İletide eşiği aşan sayıda farklı kimlik/hesap/kart değeri var (toplu kişisel veri); "
            "analist onayı gerekiyor.", ("DLP-8", "KVKK-12")))
    elif bulk_level == "contacts" and recipient_external:
        out.append(RolePolicyDecision(
            "escalate", "İletide eşiği aşan sayıda farklı e-posta adresi, telefon ya da kişi adı var ve "
            "kurum dışına gidiyor (müşteri listesi olabilir); analist incelemesi gerekiyor.",
            ("DLP-8", "KVKK-8")))
    if "employee" in pii_types:
        if recipient_external:
            out.append(RolePolicyDecision(
                "quarantine", "Bir kişiye bağlı çalışan özlük bilgisi (maaş, fesih, disiplin, performans) "
                "kurum dışına gidiyor; İK/analist onayı gerekiyor.", ("DLP-9", "KVKK-8")))
        elif role != "hr":
            out.append(RolePolicyDecision(
                "mask", "Bir kişiye bağlı çalışan özlük bilgisi İK dışı yazışmada maskelenmelidir.", ("DLP-9",)))
    if "unscannable_attachment" in risk_types and recipient_external:
        out.append(RolePolicyDecision(
            "quarantine", "Ek açılamadı (şifreli, parola korumalı ya da sınır dışı arşiv); içeriği "
            "denetlenemeyen ek kurum dışına gönderilemez, analist onayı gerekiyor.", ("DLP-11",)))
    if not recipient_external:
        return out
    if "label_gizli" in risk_types:
        out.append(RolePolicyDecision(
            "quarantine", "Belge “Gizli” gizlilik etiketi taşıyor ve kurum dışına gidiyor; "
            "etiket sahibinin/analistin onayı gerekiyor.", ("DLP-11", "DLP-1")))
    elif "label_hizmete_ozel" in risk_types:
        out.append(RolePolicyDecision(
            "escalate", "Belge “Hizmete Özel” etiketli ve kurum dışına gidiyor; analist incelemesi gerekiyor.",
            ("DLP-11", "DLP-1")))
    if "insider_information" in risk_types:
        out.append(RolePolicyDecision(
            "quarantine", "İleti kamuya açıklanmamış içsel bilgi/ticari sır işaretleri taşıyor ve kurum "
            "dışına gidiyor; hukuk/analist onayı gerekiyor.", ("DLP-10", "SPK-106", "SPK-107", "TTK-55")))
    elif "confidential_business" in risk_types or "codename" in pii_types:
        out.append(RolePolicyDecision(
            "escalate", "İleti gizli proje kod adı ya da kurumsal gizli bilgi içeriyor ve kurum dışına "
            "gidiyor; analist incelemesi gerekiyor.", ("DLP-10", "TTK-55")))
    return out
