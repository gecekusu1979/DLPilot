"""Privacy-safe summaries and exports for DLPilot audit records."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Iterable

from .audit_explorer import audit_records_csv, filter_audit_records
from .paths import default_audit_path


def load_audit_records(path: Path) -> list[dict]:
    records = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON audit record") from exc
            if not isinstance(record, dict):
                raise ValueError(f"{path}:{line_number}: audit record must be a JSON object")
            records.append(record)
    return records


def _parse_bound(value: str | None, *, upper: bool = False) -> tuple[datetime | None, bool]:
    if not value:
        return None, False
    date_only = len(value) == 10
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid ISO date/time: {value}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    parsed = parsed.astimezone(timezone.utc)
    if upper and date_only:
        parsed += timedelta(days=1)
    return parsed, upper and date_only


def filter_records(
    records: Iterable[dict],
    *,
    decisions: Iterable[str] = (),
    risk_types: Iterable[str] = (),
    since: str | None = None,
    until: str | None = None,
) -> list[dict]:
    lower, _ = _parse_bound(since)
    upper, upper_exclusive = _parse_bound(until, upper=True)
    if lower and upper and lower >= upper:
        raise ValueError("--since must be earlier than --until")

    selected = filter_audit_records(
        records,
        decisions=decisions,
        risk_types=risk_types,
    )
    filtered = []
    for row in selected:
        if lower is None and upper is None:
            filtered.append(row)
            continue
        timestamp = row.get("timestamp")
        if not isinstance(timestamp, str):
            continue
        try:
            recorded_at = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if recorded_at.tzinfo is None:
            recorded_at = recorded_at.replace(tzinfo=timezone.utc)
        recorded_at = recorded_at.astimezone(timezone.utc)
        if lower and recorded_at < lower:
            continue
        if upper and (recorded_at >= upper if upper_exclusive else recorded_at > upper):
            continue
        filtered.append(row)
    return filtered


def build_analytics_report(records: Iterable[dict]) -> dict:
    rows = list(records)
    decisions = Counter()
    review_states = Counter()
    risk_tiers = Counter()
    record_types = Counter()
    risk_types = Counter()
    pii_types = Counter()
    citation_documents = Counter()
    daily = Counter()
    valid_citations = invalid_citations = unknown_citations = 0
    transfer_records = pending_transfer_reviews = 0
    model_latencies = []
    model_call_count = 0
    undated_records = 0

    for row in rows:
        decisions[_label(row.get("decision"))] += 1
        review_states[_label(row.get("review_state"))] += 1
        risk_tiers[_label(row.get("risk_tier"))] += 1
        record_type = _label(row.get("record_type"), default="decision")
        record_types[record_type] += 1
        risk_types.update(_labels(row.get("risk_types")))
        pii_types.update(_labels(row.get("pii_types")))
        for citation in row.get("citations") or ():
            if not isinstance(citation, dict):
                continue
            document = citation.get("document") or citation.get("chunk_id")
            if isinstance(document, str) and document:
                citation_documents[document] += 1

        if row.get("citation_valid") is True:
            valid_citations += 1
        elif row.get("citation_valid") is False:
            invalid_citations += 1
        else:
            unknown_citations += 1

        if record_type == "kvkk9_transfer":
            transfer_records += 1
            if row.get("requires_approval") and row.get("review_state") not in {
                "approved", "rejected", "not_required", "monitor_only",
            }:
                pending_transfer_reviews += 1

        timestamp = row.get("timestamp")
        parsed = _parse_record_timestamp(timestamp)
        if parsed is None:
            undated_records += 1
        else:
            daily[parsed.date().isoformat()] += 1

        for call in row.get("model_calls") or ():
            if not isinstance(call, dict):
                continue
            model_call_count += 1
            latency = call.get("latency_ms")
            if isinstance(latency, (int, float)) and not isinstance(latency, bool):
                model_latencies.append(float(latency))

    return {
        "report_type": "dlpilot_audit_analytics",
        "legal_assessment": False,
        "summary": {
            "total_records": len(rows),
            "undated_records": undated_records,
            "average_risk_score": _average_risk_score(rows),
            "model_call_count": model_call_count,
            "average_model_latency_ms": _average(model_latencies),
        },
        "decisions": _counts(decisions),
        "review_states": _counts(review_states),
        "risk_tiers": _counts(risk_tiers),
        "record_types": _counts(record_types),
        "risk_types": _counts(risk_types),
        "pii_types": _counts(pii_types),
        "citation_documents": _counts(citation_documents),
        "daily_records": _counts(daily),
        "compliance_observations": {
            "kvkk9_transfer_records": transfer_records,
            "transfer_reviews_pending": pending_transfer_reviews,
            "citation_valid_records": valid_citations,
            "citation_invalid_records": invalid_citations,
            "citation_status_unknown_records": unknown_citations,
        },
    }


def render_report(records: Iterable[dict], output_format: str) -> str:
    selected = list(records)
    if output_format == "csv":
        return audit_records_csv(selected)
    if output_format != "json":
        raise ValueError(f"unsupported report format: {output_format}")
    return json.dumps(build_analytics_report(selected), ensure_ascii=False, indent=2) + "\n"


def _parse_record_timestamp(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _label(value, *, default: str = "unknown") -> str:
    return value if isinstance(value, str) and value else default


def _labels(value) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _counts(counter: Counter) -> dict[str, int]:
    return dict(sorted(counter.items()))


def _average(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _average_risk_score(rows: list[dict]) -> float | None:
    scores = [
        row["risk_score"]
        for row in rows
        if isinstance(row.get("risk_score"), (int, float))
        and not isinstance(row.get("risk_score"), bool)
    ]
    return _average([float(score) for score in scores])


def analytics_report(
    *,
    path: Path | None = None,
    decisions: Iterable[str] = (),
    risk_types: Iterable[str] = (),
    since: str | None = None,
    until: str | None = None,
    output_format: str = "json",
) -> str:
    records = load_audit_records(path or default_audit_path())
    selected = filter_records(
        records,
        decisions=decisions,
        risk_types=risk_types,
        since=since,
        until=until,
    )
    return render_report(selected, output_format)
