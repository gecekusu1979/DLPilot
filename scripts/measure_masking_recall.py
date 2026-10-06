"""Measure local mask coverage against synthetic gold PII offsets.

Run from the repository root with ``$env:PYTHONPATH='src'; python scripts/measure_masking_recall.py``.
The report stores aggregate counts only; it never includes message text or PII.
"""
from __future__ import annotations

import json
from pathlib import Path

from dlpilot.privacy.masker import PresidioMasker


ROOT = Path(__file__).resolve().parents[1]
EVENTS_PATH = ROOT / "data" / "events.jsonl"
OUTPUT_PATH = ROOT / "data" / "masking_quality_results.json"
ALIASES = {
    "TCKN": "TCKN", "TR_IBAN": "TR_IBAN", "CREDIT_CARD": "CREDIT_CARD",
    "SECRET": "SECRET",
}


def _overlaps(left_start: int, left_end: int, right_start: int, right_end: int) -> bool:
    return left_start < right_end and right_start < left_end


def evaluate(events: list[dict], masker: PresidioMasker) -> dict:
    gold_count = covered_count = exact_count = residual_count = 0
    total_findings = false_positive_count = 0
    missed_event_ids: list[str] = []
    evaluated_events = 0

    for event in events:
        if event.get("split") != "test":
            continue
        evaluated_events += 1
        content = event["content"]
        masked_text, findings = masker.mask(content)
        total_findings += len(findings)
        gold_spans = event.get("pii_spans", [])
        event_missed = False

        for gold in gold_spans:
            gold_count += 1
            kind = ALIASES.get(gold["entity_type"], gold["entity_type"])
            matched = [
                finding for finding in findings
                if finding.entity_type == kind
                and finding.start <= gold["start"] and finding.end >= gold["end"]
            ]
            if matched:
                covered_count += 1
                exact_count += any(
                    item.start == gold["start"] and item.end == gold["end"]
                    for item in matched
                )
            else:
                event_missed = True
            gold_value = content[gold["start"]:gold["end"]]
            if gold_value and gold_value in masked_text:
                residual_count += 1
        if event_missed:
            missed_event_ids.append(event["event_id"])

        for finding in findings:
            if not any(_overlaps(finding.start, finding.end, gold["start"], gold["end"])
                       for gold in gold_spans):
                false_positive_count += 1

    return {
        "protocol": "synthetic_gold_span_holdout",
        "split": "test",
        "evaluated_events": evaluated_events,
        "gold_pii_spans": gold_count,
        "covered_pii_spans": covered_count,
        "masking_recall": covered_count / gold_count if gold_count else 0.0,
        "exact_span_recall": exact_count / gold_count if gold_count else 0.0,
        "gold_values_still_present_after_mask": residual_count,
        "residual_value_rate": residual_count / gold_count if gold_count else 0.0,
        "finding_count": total_findings,
        "findings_outside_gold_spans": false_positive_count,
        "missed_event_ids": missed_event_ids,
        "presidio_available": masker.presidio_available,
        "person_recognition_enabled": masker.person_recognition_enabled,
        "detector_mode": (
            "regex+presidio+secret_scanner" if masker.presidio_available
            else "regex+secret_scanner (Presidio unavailable fallback)"
        ),
        "privacy_note": "Synthetic content only; result file stores aggregate metrics and event IDs.",
    }


def main() -> None:
    events = [
        json.loads(line) for line in EVENTS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    masker = PresidioMasker(allow_fallback=True)
    result = evaluate(events, masker)
    OUTPUT_PATH.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
