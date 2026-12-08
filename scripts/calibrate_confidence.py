"""Fit an isotonic calibrator for the LLM's self-reported decision confidence.

Runs the agentic pipeline over labelled events (test split by default),
pairs each LLM confidence with whether the final decision matched the gold
decision, and writes:

* data/calibration.json  -> set DLPILOT_CALIBRATION to this file
* reports/calibration.md -> ECE / Brier before and after, reliability table

Needs a real model (DLPILOT_MODEL_PROVIDER=ollama|cloud) to be meaningful;
the offline engine only reports two fixed confidences.

    python scripts/calibrate_confidence.py --provider ollama --limit 300
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from evaluate_week5 import load_events  # noqa: E402

from dlpilot.agents.grounding import expected_calibration_error, fit_calibrator  # noqa: E402
from dlpilot.agents.orchestrator import AgenticOrchestrator  # noqa: E402
from dlpilot.api.server import DeterministicAPIDraftModel  # noqa: E402
from dlpilot.models.factory import build_chat_model  # noqa: E402
from dlpilot.policy.retriever import InMemoryPolicyRetriever  # noqa: E402
from dlpilot.privacy.masker import PresidioMasker  # noqa: E402


def collect(events, model, critic: bool) -> list[dict]:
    masker = PresidioMasker(allow_fallback=True)
    orchestrator = AgenticOrchestrator(
        model=model, retriever=InMemoryPolicyRetriever(), masker=masker, use_critic=critic,
        mask_before_model=True, early_stop_on_high_risk=False,
    )
    rows = []
    for event in events:
        result = orchestrator.run(event, write_audit=False)
        if result.confidence is None:
            continue
        rows.append({
            "event_id": event.event_id,
            "confidence": result.confidence,
            "correct": result.decision == event.expected_decision.value,
            "grounded": bool(result.grounding and result.grounding["grounded"]),
            "schema_retries": result.schema_retries,
        })
    return rows


def reliability_table(pairs, bins: int = 5) -> list[str]:
    lines = ["| Güven aralığı | n | Ortalama güven | Doğruluk |", "|---|---|---|---|"]
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        bucket = [(c, ok) for c, ok in pairs if lo <= c < hi or (b == bins - 1 and c == 1.0)]
        if bucket:
            conf = sum(c for c, _ in bucket) / len(bucket)
            acc = sum(ok for _, ok in bucket) / len(bucket)
            lines.append(f"| {lo:.1f}–{hi:.1f} | {len(bucket)} | {conf:.2f} | {acc:.2f} |")
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", type=Path, default=ROOT / "data" / "events.jsonl")
    parser.add_argument("--split", default="test")
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--provider", default="", help="ollama | cloud | openai_compatible (default: offline)")
    parser.add_argument("--no-critic", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "calibration.json")
    parser.add_argument("--report", type=Path, default=ROOT / "reports" / "calibration.md")
    args = parser.parse_args(argv)

    events = [e for e, split in load_events(args.events) if not args.split or split == args.split][: args.limit]
    model = build_chat_model(args.provider) if args.provider else DeterministicAPIDraftModel()
    rows = collect(events, model, critic=not args.no_critic and bool(args.provider))
    pairs = [(r["confidence"], r["correct"]) for r in rows]
    report = [f"# LLM güven kalibrasyonu\n", f"Model: `{args.provider or 'offline'}` · örnek: {len(rows)}\n"]
    try:
        calibrator = fit_calibrator(pairs)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(calibrator, indent=2), encoding="utf-8")
    grounded = sum(r["grounded"] for r in rows) / len(rows)
    retried = sum(r["schema_retries"] > 0 for r in rows) / len(rows)
    report += [
        f"- ECE: {calibrator['ece_before']} → {calibrator['ece_after']}",
        f"- Brier: {calibrator['brier_before']} → {calibrator['brier_after']}",
        f"- Dayanaklı (grounded) gerekçe oranı: {grounded:.2%}",
        f"- Şema tekrar sorma gereken yanıt oranı: {retried:.2%}",
        f"- ECE (5 kutu, ham): {expected_calibration_error(pairs, 5)}\n",
        "## Güvenilirlik tablosu (ham güven)\n",
        *reliability_table(pairs),
        f"\nKullanım: `DLPILOT_CALIBRATION={args.output}` ortam değişkenini ayarlayın.",
    ]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
