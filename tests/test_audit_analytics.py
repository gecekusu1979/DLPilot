import json

import pytest

from dlpilot.audit_analytics import (
    build_analytics_report,
    filter_records,
    load_audit_records,
    render_report,
)
from dlpilot.cli import main


def test_analytics_report_contains_aggregates_not_message_content():
    rows = [
        {
            "timestamp": "2026-12-01T10:00:00Z",
            "event_id": "evt-1",
            "decision": "quarantine",
            "review_state": "pending_analyst",
            "risk_tier": "medium",
            "risk_types": ["external_recipient_with_identifier"],
            "pii_types": ["card"],
            "citations": [{"document": "KVKK"}, {"document": "DLPilot Policy"}],
            "citation_valid": True,
            "record_type": "kvkk9_transfer",
            "requires_approval": True,
            "model_calls": [{"latency_ms": 12}],
            "risk_score": 45,
            "masked_content": "private body must not appear",
        },
        {
            "timestamp": "2026-12-01T11:00:00Z",
            "decision": "allow",
            "risk_tier": "low",
            "risk_types": [],
            "pii_types": [],
            "citation_valid": False,
            "risk_score": 5,
        },
    ]

    report_text = render_report(rows, "json")
    report = json.loads(report_text)

    assert report["summary"] == {
        "total_records": 2,
        "undated_records": 0,
        "average_risk_score": 25.0,
        "model_call_count": 1,
        "average_model_latency_ms": 12.0,
    }
    assert report["decisions"] == {"allow": 1, "quarantine": 1}
    assert report["citation_documents"] == {"DLPilot Policy": 1, "KVKK": 1}
    assert report["daily_records"] == {"2026-12-01": 2}
    assert report["compliance_observations"]["transfer_reviews_pending"] == 1
    assert report["compliance_observations"]["citation_invalid_records"] == 1
    assert "private body must not appear" not in report_text
    assert report["legal_assessment"] is False


def test_filters_by_decision_risk_and_inclusive_date_bounds():
    rows = [
        {
            "timestamp": "2026-12-01T00:00:00Z",
            "decision": "quarantine",
            "risk_types": ["external"],
        },
        {
            "timestamp": "2026-12-02T23:59:59Z",
            "decision": "quarantine",
            "risk_types": ["external"],
        },
        {
            "timestamp": "2026-12-03T00:00:00Z",
            "decision": "allow",
            "risk_types": ["internal"],
        },
    ]

    selected = filter_records(
        rows,
        decisions=["quarantine"],
        risk_types=["external"],
        since="2026-12-01",
        until="2026-12-02",
    )

    assert [row["timestamp"] for row in selected] == [
        "2026-12-02T23:59:59Z",
        "2026-12-01T00:00:00Z",
    ]


def test_filter_rejects_reversed_or_invalid_bounds():
    with pytest.raises(ValueError, match="earlier"):
        filter_records([], since="2026-12-02", until="2026-12-01")
    with pytest.raises(ValueError, match="ISO"):
        filter_records([], since="not-a-date")


def test_load_audit_records_reports_invalid_json_line(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    audit_path.write_text('{"event_id":"valid"}\nnot-json\n', encoding="utf-8")

    with pytest.raises(ValueError, match=r"audit.jsonl:2"):
        load_audit_records(audit_path)


def test_csv_report_uses_existing_metadata_only_export():
    rows = [{"event_id": "evt", "masked_content": "secret", "decision": "allow"}]

    csv_report = render_report(rows, "csv")

    assert "event_id" in csv_report
    assert "evt" in csv_report
    assert "secret" not in csv_report


def test_analytics_report_handles_empty_records():
    report = build_analytics_report([])

    assert report["summary"]["total_records"] == 0
    assert report["summary"]["average_risk_score"] is None
    assert report["summary"]["average_model_latency_ms"] is None
    assert report["daily_records"] == {}


def test_analytics_cli_writes_filtered_report_to_file(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    audit_path.write_text(
        json.dumps({
            "timestamp": "2026-12-01T10:00:00Z",
            "decision": "quarantine",
            "risk_tier": "high",
            "risk_types": ["external"],
        }) + "\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "reports" / "analytics.json"

    result = main([
        "analytics",
        "--path", str(audit_path),
        "--decision", "quarantine",
        "--format", "json",
        "--output", str(output_path),
    ])

    assert result == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["summary"]["total_records"] == 1
    assert report["decisions"] == {"quarantine": 1}


def test_analytics_cli_refuses_to_overwrite_audit_log(tmp_path, capsys):
    audit_path = tmp_path / "audit.jsonl"
    original = '{"event_id":"evt","decision":"allow"}\n'
    audit_path.write_text(original, encoding="utf-8")

    result = main([
        "analytics",
        "--path", str(audit_path),
        "--output", str(audit_path),
    ])

    assert result == 2
    assert audit_path.read_text(encoding="utf-8") == original
    assert "refusing to overwrite" in capsys.readouterr().err
