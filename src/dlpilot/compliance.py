"""KVKK compliance helpers: Art. 9 cross-border transfer register and the
72-hour personal data breach clock.

**Art. 9 (as amended by Law No. 7499, in force 1 June 2024).** Personal data
may go abroad on an adequacy decision, an appropriate safeguard (standard
contract, which must be notified to the Authority within 5 business days of
signing; binding corporate rules; a written undertaking approved by the
Board) or, occasionally, a listed exception such as explicit consent.
DLPilot cannot know contracts, so the organisation describes its recipients
in a JSON registry (``DLPILOT_TRANSFER_REGISTRY``)::

    {"domains": {
        "partner.de":  {"country": "DE", "basis": "standard_contract",
                        "scc_signed": "2026-03-02", "scc_notified": "2026-03-05"},
        "vendor.com":  {"country": "US", "basis": "none"}},
     "domestic_domains": ["sirketim.com"]}

Every message that sends personal data to a foreign (or unknown) domain is
assessed, and allowed ones are written to the audit log as
``kvkk9_transfer`` rows: that is the transfer register. With
``DLPILOT_ENFORCE_TRANSFER=1`` a transfer without a valid basis is escalated.

**Breach clock.** The Board's decision 2019/10 asks controllers to notify it
without delay and at the latest within 72 hours of learning of a breach.
``open_incident`` starts the clock from the discovery time; the incident list
shows hours left, and ``overdue`` once the deadline passes un-notified.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import uuid


VALID_BASES = {
    "adequacy", "standard_contract", "binding_corporate_rules", "written_undertaking",
    "explicit_consent", "incidental_exception",
}
# Data categories that count as personal data for the register.
PERSONAL_TYPES = {
    "tckn", "iban", "card", "passport", "address", "health", "biometric", "kvkk6", "person",
    "email", "phone", "vkn", "plate", "edm",
}
BREACH_DEADLINE_HOURS = 72


@dataclass(frozen=True)
class TransferAssessment:
    applies: bool          # personal data is leaving the country (or may be)
    domain: str
    country: str           # ISO code, "TR", or "unknown"
    basis: str             # one of VALID_BASES, "none" or "unknown"
    compliant: bool
    reason: str
    categories: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "applies": self.applies, "domain": self.domain, "country": self.country,
            "basis": self.basis, "compliant": self.compliant, "reason": self.reason,
            "categories": list(self.categories),
        }


@lru_cache(maxsize=4)
def _registry(path: str) -> dict:
    if not path or not Path(path).exists():
        return {"domains": {}, "domestic_domains": []}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    data.setdefault("domains", {})
    data.setdefault("domestic_domains", [])
    return data


def registry() -> dict:
    return _registry(os.getenv("DLPILOT_TRANSFER_REGISTRY", "").strip())


def recipient_domain(recipient: str) -> str:
    recipient = (recipient or "").strip().lower().rstrip(">")
    if "@" in recipient:
        recipient = recipient.rsplit("@", 1)[1]
    return recipient.strip(" .")


def _lookup(domain: str, entries: dict) -> tuple[str, dict] | None:
    parts = domain.split(".")
    for i in range(len(parts) - 1):  # exact domain, then parent domains
        candidate = ".".join(parts[i:])
        if candidate in entries:
            return candidate, entries[candidate]
    return None


def _business_days_between(start: date, end: date) -> int:
    days, current = 0, start
    while current < end:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days += 1
    return days


def split_recipients(recipient: str) -> list[str]:
    parts = [item.strip() for item in re.split(r"[;,\s]+", recipient or "") if item.strip()]
    return [p for p in parts if "@" in p] or ([recipient.strip()] if recipient and recipient.strip() else [])


def assess_transfer(recipient: str, recipient_external: bool, pii_types) -> TransferAssessment:
    """Assess every recipient; the message is compliant only if all of them are."""
    addresses = split_recipients(recipient) or [""]
    results = [_assess_one(addr, recipient_external, pii_types) for addr in addresses]
    applicable = [r for r in results if r.applies]
    if not applicable:
        return results[0]
    return next((r for r in applicable if not r.compliant), applicable[0])


def _assess_one(recipient: str, recipient_external: bool, pii_types) -> TransferAssessment:
    categories = tuple(sorted(set(pii_types) & PERSONAL_TYPES))
    domain = recipient_domain(recipient)
    reg = registry()
    if not recipient_external or not categories:
        return TransferAssessment(False, domain, "TR", "n/a", True, "no_personal_data_abroad", categories)
    domestic = set(reg["domestic_domains"])
    if domain.endswith(".tr") or domain in domestic or _lookup(domain, dict.fromkeys(domestic)):
        return TransferAssessment(False, domain, "TR", "n/a", True, "domestic_recipient", categories)
    found = _lookup(domain, reg["domains"]) if domain else None
    if found is None:
        return TransferAssessment(True, domain or "unknown", "unknown", "unknown", False,
                                  "recipient_not_in_transfer_registry", categories)
    _, entry = found
    country = str(entry.get("country", "unknown")).upper()
    basis = str(entry.get("basis", "none"))
    if country == "TR":
        return TransferAssessment(False, domain, "TR", "n/a", True, "domestic_recipient", categories)
    if basis not in VALID_BASES:
        return TransferAssessment(True, domain, country, basis, False, "no_art9_basis", categories)
    if basis == "standard_contract":
        signed, notified = entry.get("scc_signed"), entry.get("scc_notified")
        if not signed or not notified:
            return TransferAssessment(True, domain, country, basis, False,
                                      "standard_contract_not_notified_to_authority", categories)
        late = _business_days_between(date.fromisoformat(signed), date.fromisoformat(notified)) > 5
        if late:
            # Basis exists but the 5-business-day notification duty was missed.
            return TransferAssessment(True, domain, country, basis, False,
                                      "standard_contract_notified_late", categories)
    if basis == "explicit_consent" and set(categories) & {"health", "biometric", "kvkk6"}:
        reason = "explicit_consent_special_category_check_scope"
    else:
        reason = "valid_basis"
    return TransferAssessment(True, domain, country, basis, True, reason, categories)


def enforce_transfer() -> bool:
    return os.getenv("DLPILOT_ENFORCE_TRANSFER", "").strip().lower() in {"1", "true", "yes"}


def register_transfer(audit_logger, event_id: str, decision: str, assessment: TransferAssessment,
                      monitor: bool = False) -> dict | None:
    """Append a ``kvkk9_transfer`` row when personal data is sent abroad.

    ``decision`` is the *enforced* decision ("allow" in monitor mode). Only
    decisions that let the message out (allow / mask) are transfers; a held
    or blocked message never left the organisation.
    """
    if not assessment.applies or decision not in {"allow", "mask"}:
        return None
    row = {
        "event_id": f"{event_id}:kvkk9-{uuid.uuid4().hex[:8]}",
        "record_type": "kvkk9_transfer",
        "parent_event_id": event_id,
        "decision": decision,
        "enforced_decision": decision,
        # Monitor mode records the transfer but keeps it out of the analyst queue.
        "review_state": "monitor_only" if monitor else ("not_required" if assessment.compliant else "pending_analyst"),
        "requires_approval": not assessment.compliant and not monitor,
        **{f"transfer_{k}": v for k, v in assessment.as_dict().items() if k != "applies"},
    }
    audit_logger.append_record(row)
    return row


def transfer_register(records, since: str | None = None) -> list[dict]:
    out = []
    for row in records:
        if row.get("record_type") != "kvkk9_transfer":
            continue
        if since and str(row.get("timestamp", "")) < since:
            continue
        out.append({
            "timestamp": row.get("timestamp"),
            "event_id": row.get("parent_event_id"),
            "domain": row.get("transfer_domain"),
            "country": row.get("transfer_country"),
            "basis": row.get("transfer_basis"),
            "compliant": row.get("transfer_compliant"),
            "reason": row.get("transfer_reason"),
            "categories": ",".join(row.get("transfer_categories") or []),
            "decision": row.get("decision"),
        })
    return out


# --- 72-hour breach clock ---------------------------------------------------

def _parse_time(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def open_incident(audit_logger, description: str, event_ids=(), discovered_at: str | None = None,
                  data_subjects: int | None = None) -> dict:
    discovered = _parse_time(discovered_at)
    categories: set[str] = set()
    for event_id in event_ids:
        row = audit_logger.find(event_id)
        if row is None:
            raise ValueError(f"Event {event_id} not found in audit log")
        categories.update(row.get("pii_types") or [])
    row = {
        "event_id": f"inc-{uuid.uuid4().hex[:10]}",
        "record_type": "breach_incident",
        "related_events": list(event_ids),
        "description": audit_logger.mask_text(description)[:2_000],
        "categories": sorted(categories),
        "data_subjects": data_subjects,
        "discovered_at": discovered.isoformat(),
        "deadline": (discovered + timedelta(hours=BREACH_DEADLINE_HOURS)).isoformat(),
        "review_state": "pending_analyst",
        "requires_approval": True,
    }
    audit_logger.append_record(row)
    return row


def mark_notified(audit_logger, incident_id: str, notified_at: str | None = None, reference: str = "") -> dict:
    incident = audit_logger.find(incident_id)
    if incident is None or incident.get("record_type") != "breach_incident":
        raise LookupError(f"Incident {incident_id} not found")
    row = {
        "event_id": f"{incident_id}:notified-{uuid.uuid4().hex[:6]}",
        "record_type": "breach_notified",
        "parent_event_id": incident_id,
        "notified_at": _parse_time(notified_at).isoformat(),
        "reference": audit_logger.mask_text(reference)[:256],
        "review_state": "not_required",
    }
    audit_logger.append_record(row)
    return row


def incident_status(records, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    incidents: dict[str, dict] = {}
    notified: dict[str, str] = {}
    for row in records:
        kind = row.get("record_type")
        if kind == "breach_incident":
            incidents[row["event_id"]] = row
        elif kind == "breach_notified":
            notified[row["parent_event_id"]] = row["notified_at"]
    out = []
    for incident_id, row in incidents.items():
        deadline = _parse_time(row["deadline"])
        sent = notified.get(incident_id)
        if sent:
            status = "notified_on_time" if _parse_time(sent) <= deadline else "notified_late"
        else:
            status = "overdue" if now > deadline else "open"
        out.append({
            "incident_id": incident_id,
            "status": status,
            "discovered_at": row["discovered_at"],
            "deadline": row["deadline"],
            "hours_left": None if sent else round((deadline - now).total_seconds() / 3600, 1),
            "notified_at": sent,
            "categories": row.get("categories", []),
            "related_events": row.get("related_events", []),
        })
    return sorted(out, key=lambda item: _parse_time(item["deadline"]))
