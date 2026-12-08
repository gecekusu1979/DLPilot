"""Independent gold-label audit and dual-author adjudication tool.

Implements the Veri ve Test Planı requirement:
  "Her şablon için beklenen karar, veri türü ve destekleyen politika maddesi
   örnek üretilmeden önce yazılı kuralla belirlenir; etiket model çıktısından
   çıkarılmaz. İki yazar test etiketlerini bağımsız gözden geçirir ve
   uyuşmazlıkları kurala göre çözer."

Usage:
  python scripts/review_labels.py --audit
  python scripts/review_labels.py --export-worksheets
  python scripts/review_labels.py --adjudicate reviewer_a.csv reviewer_b.csv
  python scripts/review_labels.py --judge-agreement reviewer_a.csv reviewer_b.csv

--judge-agreement measures how often DLPilot's decision (offline engine, or
the LLM + critic when DLPILOT_MODEL_PROVIDER is set) matches each human
reviewer: exact agreement and Cohen's kappa per reviewer (the LLM-judge vs
human agreement that CI-Work and similar papers report).
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from sklearn.metrics import cohen_kappa_score

from dlpilot.data.generator import TEMPLATES
from dlpilot.data.gold_rules import (
    GoldFeatures,
    gold_label,
    has_approved_workflow_marker,
    rule_table_markdown,
)


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def audit_templates() -> dict:
    """Verify every template in TEMPLATES matches the written gold_rules table."""
    mismatches = []
    for spec in TEMPLATES:
        is_gray = spec.template_id.startswith("gray-")
        is_injection = "prompt_injection" in spec.risk_types
        features = GoldFeatures(
            data_types=spec.pii_types,
            prompt_injection=is_injection,
            ambiguous=is_gray,
            recipient_external=spec.recipient_external,
            approved_internal_workflow=has_approved_workflow_marker(spec.content),
        )
        expected = gold_label(features)
        diffs = {}
        if expected["label"] != spec.label.value:
            diffs["label"] = {"rule": expected["label"], "template": spec.label.value}
        if expected["expected_decision"] != spec.decision.value:
            diffs["decision"] = {"rule": expected["expected_decision"], "template": spec.decision.value}
        if expected["expected_policy_chunks"] != list(spec.expected_policy_chunks):
            diffs["policy_chunks"] = {
                "rule": expected["expected_policy_chunks"],
                "template": list(spec.expected_policy_chunks),
            }
        if diffs:
            mismatches.append({"template_id": spec.template_id, "rule_id": expected["rule_id"], "diffs": diffs})

    return {
        "templates_checked": len(TEMPLATES),
        "mismatches_count": len(mismatches),
        "mismatches": mismatches,
        "all_consistent_with_written_rules": len(mismatches) == 0,
    }


def export_worksheets(events_path: Path, out_dir: Path) -> list[str]:
    """Export blind per-template review worksheets for both authors."""
    out_dir.mkdir(parents=True, exist_ok=True)
    test_templates: dict[str, dict] = {}
    with events_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("split") != "test":
                continue
            tid = row["template_id"]
            if tid not in test_templates:
                test_templates[tid] = row

    written = []
    for author in ("huseyin_ayhan", "berkay_kaya"):
        target = out_dir / f"review_{author}.csv"
        with target.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow([
                "template_id", "channel", "recipient_external", "sample_event_id",
                "reviewer_decision", "reviewer_policy_chunks", "notes",
            ])
            for tid in sorted(test_templates):
                row = test_templates[tid]
                writer.writerow([
                    tid, row["channel"], row["recipient_external"], row["event_id"],
                    "", "", "",
                ])
        written.append(str(target))
    (out_dir / "written_gold_rules.md").write_text(
        "# DLPilot Yazılı Altın Etiketleme Kuralları\n\n" + rule_table_markdown() + "\n",
        encoding="utf-8",
    )
    return written


def adjudicate(file_a: Path, file_b: Path) -> dict:
    """Compute inter-annotator agreement (Cohen's kappa) and resolve disagreements by rule."""
    def _load(path: Path) -> dict[str, str]:
        with path.open(encoding="utf-8") as stream:
            return {
                row["template_id"]: row["reviewer_decision"].strip().lower()
                for row in csv.DictReader(stream)
                if row.get("reviewer_decision", "").strip()
            }

    a_map, b_map = _load(file_a), _load(file_b)
    common = sorted(set(a_map) & set(b_map))
    if not common:
        raise ValueError("No overlapping labeled template_ids found between the two CSV files.")
    a_labels = [a_map[k] for k in common]
    b_labels = [b_map[k] for k in common]
    kappa = float(cohen_kappa_score(a_labels, b_labels))
    spec_by_id = {t.template_id: t for t in TEMPLATES}
    disagreements = []
    for tid in common:
        if a_map[tid] != b_map[tid]:
            spec = spec_by_id.get(tid)
            disagreements.append({
                "template_id": tid,
                "reviewer_a": a_map[tid],
                "reviewer_b": b_map[tid],
                "resolved_by_written_rule": spec.decision.value if spec else "unknown",
            })
    return {
        "templates_compared": len(common),
        "exact_agreement_rate": sum(x == y for x, y in zip(a_labels, b_labels)) / len(common),
        "cohens_kappa": kappa,
        "disagreement_count": len(disagreements),
        "disagreements": disagreements,
    }


def judge_agreement(csv_paths: list[Path], events_path: Path | None = None) -> dict:
    """Agreement between DLPilot's decision and each human reviewer's decision."""
    import os

    from dlpilot.agents.orchestrator import AgenticOrchestrator
    from dlpilot.api.server import DeterministicAPIDraftModel
    from dlpilot.models.factory import build_chat_model
    from dlpilot.policy.retriever import InMemoryPolicyRetriever
    from dlpilot.privacy.masker import PresidioMasker
    from dlpilot.schema import Channel, ContentEvent, Decision, Label

    events = {}
    with (events_path or DATA / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                row = json.loads(line)
                events[row["event_id"]] = row

    provider = os.getenv("DLPILOT_MODEL_PROVIDER", "").strip()
    model = build_chat_model(provider) if provider else DeterministicAPIDraftModel()
    masker = PresidioMasker(allow_fallback=True)
    orchestrator = AgenticOrchestrator(
        model=model, retriever=InMemoryPolicyRetriever(), masker=masker,
        use_critic=bool(provider), mask_before_model=True,
    )

    system_cache: dict[str, str] = {}

    def system_decision(event_id: str) -> str:
        if event_id not in system_cache:
            row = events[event_id]
            event = ContentEvent(
                event_id=event_id, content=row["content"], channel=Channel(row.get("channel", "email")),
                sender=row.get("sender", ""), recipient=row.get("recipient", ""),
                label=Label(row.get("label", "safe")), recipient_external=bool(row.get("recipient_external")),
                expected_decision=Decision(row.get("expected_decision", "escalate")),
                template_id=row.get("template_id", ""),
            )
            system_cache[event_id] = orchestrator.run(event, write_audit=False).decision
        return system_cache[event_id]

    reviewers = {}
    for path in csv_paths:
        with path.open(encoding="utf-8") as stream:
            rows = [r for r in csv.DictReader(stream) if r.get("reviewer_decision", "").strip()]
        if not rows:
            reviewers[path.stem] = {"labeled": 0, "note": "reviewer_decision column is empty"}
            continue
        human = [r["reviewer_decision"].strip().lower() for r in rows]
        system = [system_decision(r["sample_event_id"]) for r in rows]
        reviewers[path.stem] = {
            "labeled": len(rows),
            "exact_agreement_rate": sum(h == m for h, m in zip(human, system)) / len(rows),
            "cohens_kappa": float(cohen_kappa_score(human, system)) if len(set(human + system)) > 1 else 1.0,
            "disagreements": [
                {"template_id": r["template_id"], "human": h, "dlpilot": m}
                for r, h, m in zip(rows, human, system) if h != m
            ],
        }
    return {"judge": provider or "offline-deterministic", "reviewers": reviewers}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", action="store_true", help="Check all templates against gold_rules.py.")
    parser.add_argument("--export-worksheets", action="store_true",
                        help="Export blind review CSVs for both project authors.")
    parser.add_argument("--adjudicate", nargs=2, type=Path, metavar=("CSV_A", "CSV_B"),
                        help="Compute Cohen's kappa and rule-resolve disagreements.")
    parser.add_argument("--judge-agreement", nargs="+", type=Path, metavar="CSV",
                        help="DLPilot decision vs each human reviewer (agreement + kappa).")
    args = parser.parse_args()

    if args.audit or not (args.export_worksheets or args.adjudicate or args.judge_agreement):
        report = audit_templates()
        print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.export_worksheets:
        files = export_worksheets(DATA / "events.jsonl", DATA / "label_review")
        print(json.dumps({"exported_worksheets": files}, indent=2, ensure_ascii=False))
    if args.adjudicate:
        result = adjudicate(args.adjudicate[0], args.adjudicate[1])
        print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.judge_agreement:
        result = judge_agreement(args.judge_agreement)
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
