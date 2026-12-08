"""User feedback on DLP decisions: justified overrides and false-positive reports.

Inspired by Purview "policy tips" (override with business justification,
report a false positive) and Nightfall/Netskope end-user coaching. Both are
written as *new* rows on the hash-chained audit log, so the original decision
is never rewritten and every override stays attributable.

* **Override**: only for decisions listed in ``DLPILOT_OVERRIDABLE_DECISIONS``
  (default ``mask``). Secrets, prompt injection and KVKK Art. 6 special
  category data are never overridable. The justification is masked before
  it is stored.
* **False-positive report**: allowed for any non-``allow`` decision and goes
  to the analyst queue (``review_state = pending_analyst``). Reports per
  rule feed ``dlpilot feedback`` so noisy rules can be tuned.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import hmac
import os
import uuid


MIN_JUSTIFICATION_CHARS = 15
NEVER_OVERRIDABLE_RISKS = frozenset({"secret", "prompt_injection", "kvkk6"})
FEEDBACK_KINDS = ("user_override", "false_positive_report")


def overridable_decisions() -> frozenset[str]:
    raw = os.getenv("DLPILOT_OVERRIDABLE_DECISIONS", "mask")
    return frozenset(item.strip().lower() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class FeedbackOptions:
    can_override: bool
    can_report_false_positive: bool
    reason: str
    notice: str

    def as_dict(self) -> dict:
        return {
            "can_override": self.can_override,
            "can_report_false_positive": self.can_report_false_positive,
            "reason": self.reason,
            "notice": self.notice,
        }


_NOTICES = {
    "allow": "",
    "mask": "Mesajınızdaki kişisel veriler maskelendi. İş gereği zorunluysa gerekçe yazarak orijinali gönderebilirsiniz.",
    "quarantine": "Mesaj karantinaya alındı ve güvenlik ekibinin onayını bekliyor.",
    "block": "Mesaj kurum politikası gereği engellendi.",
    "escalate": "Mesaj güvenlik ekibinin incelemesine gönderildi.",
}


def feedback_options(decision: str, risk_types=(), monitor: bool = False) -> FeedbackOptions:
    """What the end user may do about a decision (shown as a policy tip)."""
    if decision == "allow":
        return FeedbackOptions(False, False, "allowed", "")
    if monitor:  # nothing enforced; reports still help tune rules before go-live
        return FeedbackOptions(False, True, "not_enforced", "")
    blocked_by = sorted(set(risk_types) & NEVER_OVERRIDABLE_RISKS)
    notice = _NOTICES.get(decision, "")
    if blocked_by:
        reason = "non_overridable_risk:" + ",".join(blocked_by)
        can_override = False
    elif decision in overridable_decisions():
        reason, can_override = "overridable_decision", True
    else:
        reason, can_override = "decision_not_overridable", False
    if not can_override and decision == "mask":
        notice = "Mesajınızdaki kişisel veriler maskelendi."
    notice += " Bunun hatalı olduğunu düşünüyorsanız yanlış alarm olarak bildirebilirsiniz."
    return FeedbackOptions(can_override, True, reason, notice.strip())


class FeedbackError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def user_reference(user: str) -> str:
    if not user:
        return "unspecified"
    salt = os.getenv("DLPILOT_AUDIT_SALT", "dlpilot")
    return "u-" + hmac.new(salt.encode(), user.strip().lower().encode(), hashlib.sha256).hexdigest()[:16]


def _base_row(kind: str, original: dict, user: str) -> dict:
    return {
        "event_id": f"{original['event_id']}:{kind[:4]}-{uuid.uuid4().hex[:8]}",
        "record_type": kind,
        "parent_event_id": original["event_id"],
        "channel": original.get("channel"),
        "sender_role": original.get("sender_role"),
        "recipient_external": original.get("recipient_external"),
        "decision": original.get("decision"),
        "pii_types": list(original.get("pii_types") or []),
        "risk_types": list(original.get("risk_types") or []),
        # Pseudonymous but attributable: same user -> same reference.
        "user_ref": user_reference(user),
    }


def record_override(audit_logger, event_id: str, justification: str, user: str = "") -> dict:
    original = audit_logger.find(event_id)
    if original is None or original.get("record_type") in FEEDBACK_KINDS:
        raise FeedbackError(404, f"Event {event_id} not found in audit log")
    if original.get("review_state") == "monitor_only":
        raise FeedbackError(409, "Monitor-mode events are not enforced; nothing to override")
    options = feedback_options(original.get("decision", ""), original.get("risk_types") or ())
    if not options.can_override:
        raise FeedbackError(403, f"Decision cannot be overridden ({options.reason})")
    text = (justification or "").strip()
    if len(text) < MIN_JUSTIFICATION_CHARS:
        raise FeedbackError(422, f"Justification must be at least {MIN_JUSTIFICATION_CHARS} characters")
    row = _base_row("user_override", original, user)
    row.update({
        "justification": audit_logger.mask_text(text)[:2_000],
        "enforced_decision": "allow",
        # Overrides are allowed immediately but always sampled by analysts.
        "review_state": "pending_analyst",
        "requires_approval": False,
    })
    audit_logger.append_record(row)
    return row


def record_false_positive(audit_logger, event_id: str, comment: str = "", user: str = "",
                          entity_types=(), rule_ids=()) -> dict:
    original = audit_logger.find(event_id)
    if original is None or original.get("record_type") in FEEDBACK_KINDS:
        raise FeedbackError(404, f"Event {event_id} not found in audit log")
    if original.get("decision") == "allow":
        raise FeedbackError(409, "Allowed events cannot be reported as false positives")
    findings = original.get("findings") or []
    wanted_types, wanted_rules = set(entity_types), set(rule_ids)
    reported = [
        {"entity_type": f.get("entity_type"), "rule_id": f.get("rule_id"), "source": f.get("source")}
        for f in findings
        if (not wanted_types and not wanted_rules)
        or f.get("entity_type") in wanted_types or f.get("rule_id") in wanted_rules
    ]
    if (wanted_types or wanted_rules) and not reported:
        raise FeedbackError(422, "None of the reported entity types / rules were found on this event")
    row = _base_row("false_positive_report", original, user)
    row.update({
        "comment": audit_logger.mask_text((comment or "").strip())[:2_000],
        "reported_findings": reported,
        "review_state": "pending_analyst",
        "requires_approval": True,
    })
    audit_logger.append_record(row)
    return row


def feedback_stats(records) -> dict:
    """Aggregate overrides and false-positive reports for rule tuning."""
    decisions = Counter()
    overrides = Counter()
    fp_rules = Counter()
    fp_types = Counter()
    fp_confirmed = Counter()
    fp_rows: dict[str, list[str]] = {}
    total_events = 0
    monitor_events = 0
    for row in records:
        kind = row.get("record_type")
        if kind == "user_override":
            overrides[row.get("decision") or "unknown"] += 1
        elif kind == "false_positive_report":
            keys = []
            for item in row.get("reported_findings") or []:
                rule = item.get("rule_id") or item.get("entity_type") or "unknown"
                keys.append(rule)
                fp_rules[rule] += 1
                fp_types[item.get("entity_type") or "unknown"] += 1
            fp_rows[row["event_id"]] = keys
            if row.get("review_state") == "approved":  # analyst agreed it was a false positive
                for rule in keys:
                    fp_confirmed[rule] += 1
        elif kind is None and row.get("review_state") == "monitor_only":
            monitor_events += 1  # shadow decisions were never enforced
        elif kind is None:
            total_events += 1
            decisions[row.get("decision") or "unknown"] += 1
    enforced = sum(n for d, n in decisions.items() if d != "allow")
    return {
        "events": total_events,
        "monitor_events": monitor_events,
        "decisions": dict(decisions),
        "overrides": sum(overrides.values()),
        "overrides_by_decision": dict(overrides),
        "override_rate": round(sum(overrides.values()) / enforced, 4) if enforced else 0.0,
        "false_positive_reports": len(fp_rows),
        "false_positive_rate": round(len(fp_rows) / enforced, 4) if enforced else 0.0,
        "noisy_rules": [
            {"rule": rule, "reports": n, "confirmed": fp_confirmed.get(rule, 0)}
            for rule, n in fp_rules.most_common(20)
        ],
        "reported_entity_types": dict(fp_types),
    }
