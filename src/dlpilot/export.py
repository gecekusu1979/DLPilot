"""SIEM export and webhooks for DLPilot decisions.

Only metadata leaves DLPilot: event id, decision, risk, entity/category
names, rule ids, recipient domain. Never message content, matched values or
the rationale text.

* ``to_cef``: ArcSight Common Event Format line (Splunk, QRadar, Sentinel
  and most syslog collectors understand it).
* ``to_ecs``: Elastic Common Schema style JSON document.
* ``send_webhook``: POST of the ECS document to ``DLPILOT_WEBHOOK_URL`` for
  decisions at or above ``DLPILOT_WEBHOOK_MIN_DECISION`` (default ``mask``),
  signed with HMAC-SHA256 (``X-DLPilot-Signature: sha256=<hex>``) when
  ``DLPILOT_WEBHOOK_SECRET`` is set. Sent on a background thread with a short
  timeout so a slow SIEM never slows down the mail flow.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import urllib.request
import warnings

SEVERITY = {"allow": 1, "mask": 4, "escalate": 6, "quarantine": 7, "block": 9}
_SAFE_FIELDS = (
    "timestamp", "event_id", "record_type", "parent_event_id", "channel", "sender_role",
    "recipient_external", "classification", "pii_types", "risk_types", "risk_score", "risk_tier",
    "risk_factors", "decision", "enforced_decision", "review_state", "llm_bypassed", "citation_valid",
    "transfer_country", "transfer_basis", "transfer_compliant", "transfer_reason", "status", "deadline",
    "recipient_domain", "recipient_warnings", "fingerprints", "case_state",
)


def safe_view(row: dict) -> dict:
    """The exportable subset of an audit row (no content, no values)."""
    out = {key: row[key] for key in _SAFE_FIELDS if key in row}
    findings = row.get("findings") or []
    out["entity_types"] = sorted({f.get("entity_type") for f in findings if f.get("entity_type")})
    out["rule_ids"] = sorted({f.get("rule_id") for f in findings if f.get("rule_id")})
    out["citations"] = [c.get("chunk_id") for c in row.get("citations") or [] if c.get("chunk_id")]
    return out


def _cef_escape(value, header: bool = False) -> str:
    text = str(value)
    text = text.replace("\\", "\\\\")
    if header:
        return text.replace("|", "\\|")
    return text.replace("=", "\\=").replace("\n", "\\n").replace("\r", "")


def to_cef(row: dict) -> str:
    view = safe_view(row)
    decision = view.get("decision") or "unknown"
    kind = view.get("record_type") or "dlp_decision"
    ext = {
        "rt": view.get("timestamp", ""),
        "externalId": view.get("event_id", ""),
        "act": view.get("enforced_decision", decision),
        "cat": kind,
        "cs1Label": "entityTypes", "cs1": ",".join(view["entity_types"]),
        "cs2Label": "ruleIds", "cs2": ",".join(view["rule_ids"]),
        "cs3Label": "riskTier", "cs3": view.get("risk_tier", ""),
        "cs4Label": "channel", "cs4": view.get("channel", ""),
        "cs5Label": "piiTypes", "cs5": ",".join(view.get("pii_types") or []),
        "cn1Label": "riskScore", "cn1": view.get("risk_score", ""),
    }
    extension = " ".join(f"{k}={_cef_escape(v)}" for k, v in ext.items() if v not in ("", None))
    return "|".join([
        "CEF:0", "DLPilot", "DLPilot", "0.3",
        _cef_escape(f"{kind}:{decision}", header=True),
        _cef_escape(f"DLPilot {kind} {decision}", header=True),
        str(SEVERITY.get(decision, 3)),
        extension,
    ])


def to_ecs(row: dict) -> dict:
    view = safe_view(row)
    decision = view.get("decision") or "unknown"
    return {
        "@timestamp": view.get("timestamp"),
        "event": {
            "kind": "alert" if decision != "allow" else "event",
            "category": ["intrusion_detection"] if "prompt_injection" in (view.get("risk_types") or []) else ["file"],
            "type": ["denied"] if decision in {"block", "quarantine"} else ["info"],
            "action": view.get("enforced_decision", decision),
            "outcome": "failure" if decision in {"block", "quarantine"} else "success",
            "severity": SEVERITY.get(decision, 3),
            "id": view.get("event_id"),
            "dataset": f"dlpilot.{view.get('record_type') or 'decision'}",
            "risk_score": view.get("risk_score"),
        },
        "rule": {"id": view["rule_ids"], "ruleset": "dlpilot"},
        "observer": {"vendor": "DLPilot", "product": "DLPilot", "type": "dlp"},
        "dlpilot": view,
    }


def iter_export(records, fmt: str = "ecs", since: str | None = None):
    for row in records:
        if since and str(row.get("timestamp", "")) < since:
            continue
        yield to_cef(row) if fmt == "cef" else json.dumps(to_ecs(row), ensure_ascii=False)


def sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def should_send(decision: str) -> bool:
    if not os.getenv("DLPILOT_WEBHOOK_URL", "").strip():
        return False
    floor = os.getenv("DLPILOT_WEBHOOK_MIN_DECISION", "mask").strip().lower()
    return SEVERITY.get(decision, 0) >= SEVERITY.get(floor, 4)


def _post(url: str, body: bytes, headers: dict, timeout: float) -> None:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (admin-configured URL)
            response.read(0)
    except Exception as exc:  # never let the SIEM break inspection
        warnings.warn(f"DLPilot webhook failed: {type(exc).__name__}", RuntimeWarning, stacklevel=2)


def send_webhook(row: dict, *, blocking: bool = False, timeout: float = 3.0) -> bool:
    url = os.getenv("DLPILOT_WEBHOOK_URL", "").strip()
    if not url or not should_send(row.get("decision", "")):
        return False
    if not url.lower().startswith(("https://", "http://")):
        warnings.warn("DLPILOT_WEBHOOK_URL must be http(s)", RuntimeWarning, stacklevel=2)
        return False
    body = json.dumps(to_ecs(row), ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "DLPilot-webhook"}
    secret = os.getenv("DLPILOT_WEBHOOK_SECRET", "")
    if secret:
        headers["X-DLPilot-Signature"] = sign(body, secret)
    if blocking:
        _post(url, body, headers, timeout)
    else:
        threading.Thread(target=_post, args=(url, body, headers, timeout), daemon=True).start()
    return True
