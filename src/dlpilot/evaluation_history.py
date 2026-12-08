"""Privacy-safe history and comparison helpers for evaluation runs."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid

from .paths import runtime_data_dir


HYBRID_SYSTEM = "DLPilot Hybrid (Local + RAG + Early-Stop)"


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def history_path() -> Path:
    return runtime_data_dir() / "evaluation_history.jsonl"


def summarize_evaluation(report: dict) -> dict:
    systems = report.get("systems") or {}
    hybrid = systems.get(HYBRID_SYSTEM) or {}
    classification = hybrid.get("classification") or {}
    policy = hybrid.get("mvp_policy_decision") or {}
    runtime = hybrid.get("runtime") or {}
    protocol = report.get("protocol") or {}
    span = report.get("span_detection") or {}
    run = report.get("run") or {}
    stable_report_id = hashlib.sha256(
        json.dumps(report, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]
    event_decisions = hybrid.get("event_decisions") or []
    return {
        "run_id": run.get("id") or stable_report_id or uuid.uuid4().hex[:12],
        "timestamp": run.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        "provider": protocol.get("provider", "unknown"),
        "model": protocol.get("model", "unknown"),
        "content_mode": protocol.get("content_mode", "unknown"),
        "policy_sha256": protocol.get("policy_sha256"),
        "metrics": {
            "span_f1": span.get("f1"),
            "residual_rate": span.get("residual_rate"),
            "hybrid_f1": classification.get("f1"),
            "hybrid_fpr": classification.get("false_positive_rate"),
            "hybrid_mvp_accuracy": policy.get("accuracy"),
            "hybrid_mvp_macro_f1": policy.get("macro_f1"),
            "hybrid_latency_ms": runtime.get("latency_ms_mean"),
        },
        "event_decisions": [
            {
                "event_id": row["event_id"],
                "expected": row["expected"],
                "predicted": row["predicted"],
            }
            for row in event_decisions
        ],
    }


def record_evaluation_run(report: dict, path: str | Path | None = None) -> dict:
    """Append aggregate metrics and synthetic event decisions; never store message content."""
    entry = summarize_evaluation(report)
    destination = Path(path) if path is not None else history_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        existing = load_evaluation_history(destination)
        match = next((row for row in existing if row["run_id"] == entry["run_id"]), None)
        if match is not None:
            return match
    with destination.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
    return entry


def load_evaluation_history(path: str | Path | None = None) -> list[dict]:
    source = Path(path) if path is not None else history_path()
    if not source.exists():
        return []
    entries = []
    with source.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{source}:{line_number}: invalid evaluation history JSON") from exc
            if not isinstance(row, dict) or not row.get("run_id"):
                raise ValueError(f"{source}:{line_number}: evaluation history entry is missing run_id")
            entries.append(row)
    return entries


def compare_evaluation_runs(baseline: dict, candidate: dict) -> dict:
    """Compare two saved runs by event-level decision and aggregate metric deltas."""
    baseline_events = _event_map(baseline)
    candidate_events = _event_map(candidate)
    if bool(baseline_events) != bool(candidate_events):
        raise ValueError("Only one run contains event-level decisions; compare two runs with the same detail.")
    if baseline_events and set(baseline_events) != set(candidate_events):
        raise ValueError("Runs use different event sets; policy regression comparison is not valid.")

    changes = []
    fixed = 0
    regressed = 0
    for event_id in sorted(baseline_events):
        before = baseline_events[event_id]
        after = candidate_events[event_id]
        if before["expected"] != after["expected"]:
            raise ValueError(f"Expected decision differs for event {event_id!r}.")
        if before["predicted"] == after["predicted"]:
            continue
        was_correct = before["predicted"] == before["expected"]
        is_correct = after["predicted"] == after["expected"]
        outcome = "fixed" if is_correct and not was_correct else (
            "regressed" if was_correct and not is_correct else "changed"
        )
        fixed += outcome == "fixed"
        regressed += outcome == "regressed"
        changes.append({
            "event_id": event_id,
            "expected": after["expected"],
            "baseline": before["predicted"],
            "candidate": after["predicted"],
            "outcome": outcome,
        })

    baseline_metrics = baseline.get("metrics") or {}
    candidate_metrics = candidate.get("metrics") or {}
    deltas = {
        key: candidate_metrics[key] - baseline_metrics[key]
        for key in baseline_metrics.keys() & candidate_metrics.keys()
        if isinstance(baseline_metrics[key], (int, float))
        and not isinstance(baseline_metrics[key], bool)
        and isinstance(candidate_metrics[key], (int, float))
        and not isinstance(candidate_metrics[key], bool)
    }
    return {
        "event_level_available": bool(baseline_events),
        "changed": len(changes) if baseline_events else None,
        "fixed": fixed,
        "regressed": regressed,
        "changes": changes,
        "metric_deltas": deltas,
    }


def _event_map(run: dict) -> dict[str, dict]:
    rows = run.get("event_decisions") or []
    if not rows:
        return {}
    result = {}
    for row in rows:
        event_id = row.get("event_id")
        if not event_id or event_id in result:
            raise ValueError("Run contains a missing or duplicate event_id.")
        if not row.get("expected") or not row.get("predicted"):
            raise ValueError(f"Run contains an incomplete decision for event {event_id!r}.")
        result[event_id] = row
    return result
