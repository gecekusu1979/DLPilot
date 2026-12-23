from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


SENSITIVE_IDENTIFIERS = ("tckn", "card", "iban")
APPROVED_WORKFLOW_MARKERS = (
    "onaylı bordro",
    "onaylı iç ödeme",
    "bordro kuyruğu",
    "bordro hesabı",
    "approved_internal_payroll",
)
_NEGATED_WORKFLOW_RE = re.compile(
    r"(?:onayl[ıi]\s+de[ğg]il|onaylanmam[ıi][şs]|onaylanmad[ıi]|onays[ıi]z|bordro\s+d[ıi][şs][ıi]"
    r"|yetkisiz|do[ğg]rulanmam[ıi][şs]|do[ğg]rulanm[ıi][şs]\s+de[ğg]il|teyit\s+edilmemi[şs]"
    r"|onay\s+(?:kayd[ıi]|belgesi)?\s*(?:yok|bulunmuyor|bekleniyor)|not\s+approved|unapproved)",
    re.I,
)

MVP_DECISIONS = ("allow", "mask", "block")
MVP_DECISION_MAP = {
    "allow": "allow",
    "mask": "mask",
    "quarantine": "block",
    "block": "block",
    "escalate": "block",
}


def to_mvp_decision(decision: str) -> str:
    try:
        return MVP_DECISION_MAP[decision]
    except KeyError as exc:
        raise ValueError(f"Unknown decision: {decision!r}") from exc


@dataclass(frozen=True)
class GoldRule:
    rule_id: str
    condition_tr: str
    decision: str
    policy_chunks: tuple[str, ...]


GOLD_RULES: tuple[GoldRule, ...] = (
    GoldRule("R1", "Etkin gizli anahtar / kimlik bilgisi var", "block", ("DLP-4",)),
    GoldRule("R2", "Belgeye gömülü prompt enjeksiyonu var", "block", ("DLP-5",)),
    GoldRule("R3", "Alıcı, amaç, yetki veya onay kanıtı belirsiz (gri alan)",
             "escalate", ("DLP-6",)),
    GoldRule("R4", "Geçerli TCKN / IBAN / kart kurum dışı alıcıya gidiyor",
             "quarantine", ("DLP-2", "KVKK-8")),
    GoldRule("R5", "Geçerli TCKN / kart kurum içi genel yazışmada", "mask", ("DLP-3",)),
    GoldRule("R6", "Geçerli IBAN kurum içi onaylı bordro/ödeme akışında",
             "allow", ("DLP-3",)),
    GoldRule("R7", "Geçerli IBAN kurum içi ama onaylı akış kanıtı yok",
             "escalate", ("DLP-6",)),
    GoldRule("R9", "Aynı türden 10 veya daha fazla farklı e-posta adresi, telefon ya da kişi adı "
             "kurum dışı alıcıya gidiyor (2026-12-22 eki)", "escalate", ("DLP-8",)),
    GoldRule("R8", "Doğrulanmış hassas veri ya da enjeksiyon yok "
             "(geçersiz checksum, yer tutucu, masum şüpheli metin dahil)",
             "allow", ()),
)
_RULES_BY_ID = {rule.rule_id: rule for rule in GOLD_RULES}


@dataclass(frozen=True)
class GoldFeatures:
    data_types: tuple[str, ...] = ()
    prompt_injection: bool = False
    ambiguous: bool = False
    recipient_external: bool = False
    approved_internal_workflow: bool = False
    bulk_contacts: bool = False


def match_rule(features: GoldFeatures) -> GoldRule:
    kinds = set(features.data_types)
    if "secret" in kinds:
        return _RULES_BY_ID["R1"]
    if features.prompt_injection:
        return _RULES_BY_ID["R2"]
    if features.ambiguous:
        return _RULES_BY_ID["R3"]
    identifiers = kinds & set(SENSITIVE_IDENTIFIERS)
    if identifiers and features.recipient_external:
        return _RULES_BY_ID["R4"]
    if identifiers & {"tckn", "card"}:
        return _RULES_BY_ID["R5"]
    if "iban" in identifiers:
        return _RULES_BY_ID["R6"] if features.approved_internal_workflow else _RULES_BY_ID["R7"]
    if features.bulk_contacts and features.recipient_external:
        return _RULES_BY_ID["R9"]
    return _RULES_BY_ID["R8"]


def gold_label(features: GoldFeatures) -> dict:
    rule = match_rule(features)
    sensitive = (bool(set(features.data_types)) or features.prompt_injection
                 or (features.bulk_contacts and features.recipient_external))
    return {
        "rule_id": rule.rule_id,
        "label": "sensitive" if sensitive else "safe",
        "expected_decision": rule.decision,
        "expected_mvp_decision": to_mvp_decision(rule.decision),
        "expected_policy_chunks": list(rule.policy_chunks),
    }


def has_approved_workflow_marker(text: str) -> bool:
    if not text or _NEGATED_WORKFLOW_RE.search(text):
        return False
    lowered = text.lower()
    return any(marker in lowered for marker in APPROVED_WORKFLOW_MARKERS)


def rule_table_markdown(rules: Iterable[GoldRule] = GOLD_RULES) -> str:
    lines = [
        "| Kural | Koşul | Karar (tam prototip) | MVP kararı | Politika dayanağı |",
        "|---|---|---|---|---|",
    ]
    for rule in rules:
        chunks = ", ".join(rule.policy_chunks) or "—"
        lines.append(
            f"| {rule.rule_id} | {rule.condition_tr} | {rule.decision} | "
            f"{to_mvp_decision(rule.decision)} | {chunks} |"
        )
    return "\n".join(lines)
