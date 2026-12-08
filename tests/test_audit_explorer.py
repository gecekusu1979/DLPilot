from __future__ import annotations

import csv
import io

from dlpilot.audit_explorer import audit_records_csv, audit_table_rows, filter_audit_records


def test_audit_filters_intersect_selected_facets_and_sort_newest_first():
    records = [
        {"timestamp": "2026-12-08T09:00:00Z", "event_id": "event-1", "decision": "block",
         "review_state": "pending_analyst", "risk_types": ["secret"]},
        {"timestamp": "2026-12-08T10:00:00Z", "event_id": "event-2", "decision": "allow",
         "review_state": "approved", "risk_types": ["pii"]},
        {"timestamp": "2026-12-08T11:00:00Z", "event_id": "event-3", "decision": "block",
         "review_state": "rejected", "risk_types": ["secret", "pii"]},
    ]

    result = filter_audit_records(
        records, decisions=["block"], risk_types=["secret"], event_query="EVENT-",
    )

    assert [row["event_id"] for row in result] == ["event-3", "event-1"]
    assert [row["event_id"] for row in filter_audit_records(records, review_states=["approved"])] == ["event-2"]


def test_audit_csv_exports_metadata_only_and_escapes_spreadsheet_formulas():
    record = {
        "timestamp": "2026-12-08T10:00:00Z",
        "event_id": "=HYPERLINK(\"https://example.test\")",
        "record_type": "decision",
        "decision": "block",
        "review_state": "pending_analyst",
        "risk_score": 90,
        "risk_tier": "critical",
        "risk_types": ["secret"],
        "pii_types": ["TCKN"],
        "citations": [{"chunk_id": "DLP-4"}],
        "llm_bypassed": True,
        "model_calls": [{"latency_ms": 12.5}],
        "masked_content": "masked text",
        "rationale": "private rationale",
        "analyst_note": "private note",
    }

    output = audit_records_csv([record])
    rows = list(csv.DictReader(io.StringIO(output)))

    assert rows[0]["event_id"].startswith("'=")
    assert rows[0]["citation_ids"] == "DLP-4"
    assert rows[0]["model_latency_ms"] == "12.5"
    assert "masked text" not in output
    assert "private rationale" not in output
    assert "private note" not in output
    assert audit_table_rows([record])[0]["model_calls"] == 1

