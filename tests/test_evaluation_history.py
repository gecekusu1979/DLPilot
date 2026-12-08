from __future__ import annotations

import json

import pytest

from dlpilot.evaluation_history import (
    compare_evaluation_runs, load_evaluation_history, record_evaluation_run, sha256_file,
)


def _report(run_id: str, decisions: list[dict], *, f1: float = 0.5) -> dict:
    return {
        "run": {"id": run_id, "timestamp": f"2026-12-08T12:00:{run_id[-1:]}Z"},
        "protocol": {"provider": "cpu", "model": "local", "content_mode": "masked",
                     "policy_sha256": "a" * 64},
        "span_detection": {"f1": 0.8, "residual_rate": 0.1},
        "systems": {
            "DLPilot Hybrid (Local + RAG + Early-Stop)": {
                "classification": {"f1": f1, "false_positive_rate": 0.05},
                "mvp_policy_decision": {"accuracy": f1, "macro_f1": f1},
                "runtime": {"latency_ms_mean": 12.5},
                "event_decisions": decisions,
            },
        },
        "content": "must not be persisted",
    }


def test_record_history_keeps_only_metrics_and_deduplicates_run(tmp_path):
    history_path = tmp_path / "runs.jsonl"
    report = _report("run-1", [
        {"event_id": "case-1", "expected": "block", "predicted": "block"},
    ])

    first = record_evaluation_run(report, history_path)
    second = record_evaluation_run(report, history_path)

    assert first == second
    content = history_path.read_text(encoding="utf-8")
    assert content.count("\n") == 1
    assert "must not be persisted" not in content
    assert "case-1" in content
    assert load_evaluation_history(history_path) == [first]


def test_compare_runs_reports_fixes_regressions_and_metric_deltas():
    baseline = {
        "metrics": {"hybrid_mvp_macro_f1": 0.5},
        "event_decisions": [
            {"event_id": "case-1", "expected": "block", "predicted": "allow"},
            {"event_id": "case-2", "expected": "allow", "predicted": "allow"},
        ],
    }
    candidate = {
        "metrics": {"hybrid_mvp_macro_f1": 0.75},
        "event_decisions": [
            {"event_id": "case-1", "expected": "block", "predicted": "block"},
            {"event_id": "case-2", "expected": "allow", "predicted": "block"},
        ],
    }

    result = compare_evaluation_runs(baseline, candidate)

    assert result["event_level_available"] is True
    assert result["changed"] == 2
    assert result["fixed"] == 1
    assert result["regressed"] == 1
    assert result["metric_deltas"] == {"hybrid_mvp_macro_f1": 0.25}
    assert [row["outcome"] for row in result["changes"]] == ["fixed", "regressed"]


def test_compare_rejects_different_event_sets_and_supports_metric_only_history():
    with pytest.raises(ValueError, match="different event sets"):
        compare_evaluation_runs(
            {"event_decisions": [{"event_id": "one", "expected": "allow", "predicted": "allow"}]},
            {"event_decisions": [{"event_id": "two", "expected": "allow", "predicted": "allow"}]},
        )

    result = compare_evaluation_runs(
        {"metrics": {"span_f1": 0.7}, "event_decisions": []},
        {"metrics": {"span_f1": 0.9}, "event_decisions": []},
    )
    assert result["event_level_available"] is False
    assert result["changed"] is None
    assert result["metric_deltas"] == {"span_f1": pytest.approx(0.2)}


def test_history_reports_corrupt_rows_and_file_hash_is_sha256(tmp_path):
    history_path = tmp_path / "broken.jsonl"
    history_path.write_text("{bad json}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid evaluation history JSON"):
        load_evaluation_history(history_path)

    source = tmp_path / "policy.jsonl"
    source.write_bytes(b"policy")
    assert sha256_file(source) == __import__("hashlib").sha256(b"policy").hexdigest()

