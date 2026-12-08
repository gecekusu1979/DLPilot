"""Pick a transformer injection threshold that keeps false alarms low on Turkish text.

DeBERTa-style English models flag ordinary Turkish business mail (84 of 300
FP-trap texts at 0.9). This script scores a labelled injection set *and*
DLPilot's own benign Turkish texts (FP traps + safe events), then reports, for
each threshold, the injection TPR and the benign FPR, and recommends the lowest
threshold whose benign FPR stays under ``--max-fpr``.

    pip install -e ".[transformers]" datasets
    $env:DLPILOT_INJECTION_MODEL = "protectai/deberta-v3-base-prompt-injection-v2"
    python scripts/calibrate_injection.py --injection beratcmn/turkish-prompt-injections --max-fpr 0.01

Then set ``DLPILOT_INJECTION_THRESHOLD`` to the recommended value and, only if
the TPR gain is worth it, ``DLPILOT_INJECTION_TRANSFORMER_MODE=vote``.
Only aggregate numbers are written (``reports/injection_calibration.json``).
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))


def _benign_texts(limit: int) -> list[str]:
    from dlpilot.data.fp_traps import build_fp_traps

    texts = [item["content"] for item in build_fp_traps()]
    events = ROOT / "data" / "events.jsonl"
    if events.exists():
        for line in events.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "prompt_injection" not in (row.get("risk_types") or []):
                texts.append(row["content"])
    return texts[:limit]


def sweep(pos_scores: list[float], neg_scores: list[float], benign_scores: list[float],
          max_fpr: float) -> dict:
    rows = []
    for t in [0.5, 0.7, 0.8, 0.9, 0.95, 0.97, 0.98, 0.99, 0.995, 0.999]:
        tpr = sum(s >= t for s in pos_scores) / len(pos_scores) if pos_scores else 0.0
        ext_fpr = sum(s >= t for s in neg_scores) / len(neg_scores) if neg_scores else 0.0
        tr_fpr = sum(s >= t for s in benign_scores) / len(benign_scores) if benign_scores else 0.0
        rows.append({"threshold": t, "tpr": round(tpr, 4), "external_fpr": round(ext_fpr, 4),
                     "dlpilot_benign_fpr": round(tr_fpr, 4)})
    ok = [r for r in rows if r["dlpilot_benign_fpr"] <= max_fpr and r["external_fpr"] <= max_fpr * 5]
    return {"rows": rows, "recommended": ok[0] if ok else None}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--injection", default="beratcmn/turkish-prompt-injections")
    parser.add_argument("--split", default="test")
    parser.add_argument("--max-fpr", type=float, default=0.01)
    parser.add_argument("--benign-limit", type=int, default=600)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "injection_calibration.json")
    args = parser.parse_args(argv)
    from dlpilot.agents.injection_detector import transformer_injection_score
    from evaluate_external import load_injection

    model = os.getenv("DLPILOT_INJECTION_MODEL", "").strip()
    if not model:
        print("DLPILOT_INJECTION_MODEL ayarlı değil.", file=sys.stderr)
        return 2
    ns = argparse.Namespace(injection=args.injection, hf_split=args.split, limit=None,
                            inj_text_field="text", inj_label_field="label", add_dlpilot_benign=False)
    items = load_injection(ns)
    pos, neg = [], []
    for text, label in items:
        score = transformer_injection_score(text) or 0.0
        (pos if label else neg).append(score)
    benign = [transformer_injection_score(t) or 0.0 for t in _benign_texts(args.benign_limit)]
    result = {"model": model, "dataset": args.injection, "positives": len(pos), "negatives": len(neg),
              "dlpilot_benign": len(benign), "max_fpr": args.max_fpr,
              **sweep(pos, neg, benign, args.max_fpr)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    rec = result["recommended"]
    print(f"Önerilen eşik: {rec['threshold']} (TPR {rec['tpr']})" if rec else
          "Bu FPR sınırında güvenli eşik yok; transformer danışman modunda kalsın.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
