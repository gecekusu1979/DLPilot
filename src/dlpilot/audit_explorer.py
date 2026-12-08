"""Filtering and privacy-safe export helpers for audit-log exploration."""
from __future__ import annotations

import csv
import io
from collections.abc import Iterable


CSV_FIELDS = (
    "timestamp", "event_id", "record_type", "decision", "review_state",
    "risk_score", "risk_tier", "risk_types", "pii_types", "citation_ids",
    "llm_bypassed", "model_latency_ms",
)


def filter_audit_records(
    records: Iterable[dict],
    *,
    decisions: Iterable[str] = (),
    review_states: Iterable[str] = (),
    risk_types: Iterable[str] = (),
    event_query: str = "",
) -> list[dict]:
    decision_filter = set(decisions)
    state_filter = set(review_states)
    risk_filter = set(risk_types)
    query = event_query.strip().casefold()
    matched = []
    for row in records:
        if decision_filter and row.get("decision", "") not in decision_filter:
            continue
        if state_filter and row.get("review_state", "") not in state_filter:
            continue
        row_risks = set(row.get("risk_types") or ())
        if risk_filter and not row_risks.intersection(risk_filter):
            continue
        if query and query not in str(row.get("event_id", "")).casefold():
            continue
        matched.append(row)
    return sorted(matched, key=lambda row: str(row.get("timestamp", "")), reverse=True)


def audit_records_csv(records: Iterable[dict]) -> str:
    """Export audit metadata only; message bodies, rationales and analyst notes are excluded."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in records:
        model_calls = row.get("model_calls") or []
        latency = sum(
            call.get("latency_ms", 0) for call in model_calls
            if isinstance(call.get("latency_ms", 0), (int, float))
        )
        values = {
            **row,
            "risk_types": ";".join(row.get("risk_types") or ()),
            "pii_types": ";".join(row.get("pii_types") or ()),
            "citation_ids": ";".join(
                item.get("chunk_id", "") for item in row.get("citations") or ()
            ),
            "model_latency_ms": latency,
        }
        writer.writerow({key: _csv_safe(values.get(key, "")) for key in CSV_FIELDS})
    return output.getvalue()


def audit_table_rows(records: Iterable[dict]) -> list[dict]:
    rows = []
    for row in records:
        model_calls = row.get("model_calls") or []
        rows.append({
            "timestamp": str(row.get("timestamp", "")).replace("T", " ")[:19],
            "event_id": row.get("event_id", ""),
            "record_type": row.get("record_type", "decision"),
            "decision": row.get("decision", ""),
            "review_state": row.get("review_state", ""),
            "risk_score": row.get("risk_score"),
            "risk_tier": row.get("risk_tier", ""),
            "risk_types": ", ".join(row.get("risk_types") or ()),
            "pii_types": ", ".join(row.get("pii_types") or ()),
            "citations": ", ".join(
                item.get("chunk_id", "") for item in row.get("citations") or ()
            ),
            "model_calls": len(model_calls),
        })
    return rows


def _csv_safe(value) -> str | int | float | bool | None:
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
