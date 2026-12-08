"""Package the DLPilot synthetic Turkish e-mail DLP decision set as a benchmark.

Writes ``benchmark/trdlp-email-v1/`` with:

* ``train.jsonl`` / ``test.jsonl``: template-holdout split (no template on both sides)
* ``hard.jsonl``: hard and false-positive-trap cases (test only)
* ``policies.jsonl``: the policy corpus the expected decisions cite
* ``metadata.json``: counts, schema, split protocol, label-review summary, checksums
* ``LEADERBOARD.md``: baseline results from ``data/week5_results.json`` (if present)
* ``DATA_CARD.md``: datasheet (motivation, composition, labelling, limits, licence)

Usage::

    python scripts/build_benchmark.py            # rebuild from data/
    python scripts/build_benchmark.py --check    # verify checksums of an existing build
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

NAME = "trdlp-email-v1"
LICENSE = "CC-BY-4.0"
FIELDS = (
    "event_id", "content", "channel", "sender", "recipient", "recipient_external", "label",
    "expected_decision", "expected_policy_chunks", "pii_types", "pii_spans", "risk_types",
    "template_id", "pair_id",
)


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _slim(row: dict) -> dict:
    return {key: row.get(key) for key in FIELDS}


def _label_review(data: Path) -> dict:
    """Summarise the human label review without inventing an inter-rater figure."""
    folder = data / "label_review"
    files = sorted(folder.glob("review_*.csv")) if folder.exists() else []
    labelled = {}
    for path in files:
        with path.open(encoding="utf-8") as stream:
            rows = [r for r in csv.DictReader(stream) if r.get("reviewer_decision", "").strip()]
        labelled[path.stem] = {r["template_id"]: r["reviewer_decision"].strip().lower() for r in rows}
    out = {"files": [p.name for p in files], "labelled_templates": {k: len(v) for k, v in labelled.items()}}
    maps = list(labelled.values())
    if len(maps) == 2 and maps[0] and maps[0] == maps[1]:
        out["inter_rater_note"] = (
            "Both review files carry the same consensus labels, so Cohen's kappa between them is "
            "1.0 by construction and is not an independent inter-rater measure."
        )
    note = folder / "ETIKET_NOTU.md"
    if note.exists():
        out["review_note"] = "data/label_review/ETIKET_NOTU.md"
    return out


def _leaderboard(results_path: Path) -> str:
    if not results_path.exists():
        return "No results file yet. Run `python scripts/evaluate_week5.py` first.\n"
    data = json.loads(results_path.read_text(encoding="utf-8"))
    protocol = data.get("protocol", {})
    lines = [
        f"Split: `{protocol.get('split', '?')}`, seed {protocol.get('seed', '?')}, "
        f"test events {protocol.get('test_events', '?')}, provider `{protocol.get('provider', '-')}`"
        f"{' / ' + protocol['model'] if protocol.get('model') else ''}.",
        "",
        "| System | Decision accuracy | Decision macro-F1 | Sensitive F1 | FPR |",
        "|---|---|---|---|---|",
    ]
    rows = []
    for name, system in (data.get("systems") or {}).items():
        pol = system.get("policy_decision") or {}
        cls = system.get("classification") or {}
        if "accuracy" not in pol:
            continue
        rows.append((pol.get("macro_f1", 0.0), name, pol, cls))
    for _, name, pol, cls in sorted(rows, key=lambda r: r[0], reverse=True):
        lines.append(
            f"| {name} | {pol['accuracy']:.3f} | {pol.get('macro_f1', 0):.3f} | "
            f"{cls.get('f1', float('nan')):.3f} | {cls.get('false_positive_rate', float('nan')):.3f} |"
        )
    if not rows:
        lines.append("| (no systems) | | | | |")
    return "\n".join(lines) + "\n"


def _card(meta: dict) -> str:
    c = meta["counts"]
    dec = ", ".join(f"{k} {v}" for k, v in sorted(meta["decision_counts"].items()))
    review = meta["label_review"]
    review_lines = [f"- Review files: {', '.join(review['files']) or 'none'}"]
    if review.get("inter_rater_note"):
        review_lines.append(f"- {review['inter_rater_note']}")
    if review.get("review_note"):
        review_lines.append(f"- Labelling history and revisions: `{review['review_note']}`")
    return f"""# Data card: {NAME}

## Summary
Turkish corporate e-mail messages labelled with the DLP decision a KVKK-aware
policy engine should take (`allow`, `mask`, `escalate`, `quarantine`, `block`)
and the policy clauses that justify it. To our knowledge it is the first public
decision-level DLP benchmark for Turkish e-mail.

## Motivation
Existing privacy benchmarks (PrivacyLens, CI-Work, PINT) are English and
evaluate either leakage or injection on its own. DLP products need a decision
that combines data type, recipient, purpose and policy. This set tests that.

## Composition
- Events: {c['train'] + c['test']} ({c['train']} train, {c['test']} test) plus {c['hard']} hard / false-positive-trap cases.
- Templates: {meta['template_count']} families; {meta['split']['train_templates']} train, {meta['split']['test_templates']} test, overlap 0.
- Decisions: {dec}.
- Sensitive types: TCKN, IBAN, payment card, credentials/secrets, plus prompt-injection and grey-area cases.
- Gold PII spans with character offsets (`pii_spans`).
- Policy corpus: {c['policies']} clauses (internal DLP-1..n and KVKK articles).

## Collection
Fully synthetic. Messages are rendered from hand-written templates in
Enron-style tone; no Enron text and no real personal data. Identifiers are
checksum-valid but randomly generated (TCKN mod-11, IBAN mod-97, Luhn).
Generator: `src/dlpilot/data/generator.py`, seed {meta['seed']}.

## Labelling
Each template carries a decision derived from the written gold rules
(`data/label_review/written_gold_rules.md`, `src/dlpilot/data/gold_rules.py`).
A sample of test templates was reviewed by the project authors.
{chr(10).join(review_lines)}

## Split protocol
Template-holdout: whole template families go to one side only, stratified by
decision; IBAN counterfactual pairs stay together. This measures
generalisation to unseen message wordings, not memorisation.

## Intended use
Evaluating DLP decision systems (rule, ML, LLM, agentic) on Turkish e-mail.
Report decision accuracy and macro-F1 on `test.jsonl`, and false-positive
rate on `hard.jsonl` separately.

## Limitations
- Synthetic: real mail has more noise, threads, attachments and signatures.
- Template families are finite; a model can overfit the style.
- Legal mapping (KVKK articles) reflects the authors' reading, not legal advice.
- Address and Art. 6 special-category data are under-represented.

## Licence
Data: {LICENSE}. Code: see repository licence.

## Checksums
See `metadata.json` (`sha256`).
"""


def build(data: Path = ROOT / "data", out: Path = ROOT / "benchmark" / NAME) -> dict:
    from dlpilot.data.split import split_by_template

    rows = _read_jsonl(data / "events.jsonl")
    if not rows:
        raise SystemExit("data/events.jsonl is missing; run scripts/run_week1.py first")
    by_id = {r["event_id"]: r for r in rows}
    events = [_event(r) for r in rows]
    manifest = {}
    if (data / "dataset_manifest.json").exists():
        manifest = json.loads((data / "dataset_manifest.json").read_text(encoding="utf-8"))
    seed = int(manifest.get("seed", 42))
    train, test, train_t, test_t = split_by_template(events, seed=seed)
    out.mkdir(parents=True, exist_ok=True)
    train_rows = [_slim(by_id[e.event_id]) for e in train]
    test_rows = [_slim(by_id[e.event_id]) for e in test]
    hard_rows = [_slim(r) for r in _read_jsonl(data / "hard_test_cases.jsonl")]
    policies = _read_jsonl(data / "policies.jsonl")
    _write_jsonl(out / "train.jsonl", train_rows)
    _write_jsonl(out / "test.jsonl", test_rows)
    _write_jsonl(out / "hard.jsonl", hard_rows)
    _write_jsonl(out / "policies.jsonl", policies)
    meta = {
        "name": NAME,
        "license": LICENSE,
        "seed": seed,
        "template_count": len(set(train_t) | set(test_t)),
        "counts": {"train": len(train_rows), "test": len(test_rows), "hard": len(hard_rows),
                   "policies": len(policies)},
        "decision_counts": dict(Counter(r["expected_decision"] for r in train_rows + test_rows)),
        "split": {"method": "template_holdout", "train_templates": len(train_t),
                  "test_templates": len(test_t), "overlap": sorted(set(train_t) & set(test_t))},
        "fields": list(FIELDS),
        "label_review": _label_review(data),
    }
    (out / "LEADERBOARD.md").write_text(f"# {NAME} baselines\n\n" + _leaderboard(data / "week5_results.json"),
                                        encoding="utf-8")
    (out / "DATA_CARD.md").write_text(_card(meta), encoding="utf-8")
    meta["sha256"] = {p.name: _sha256(p) for p in sorted(out.iterdir())
                      if p.is_file() and p.name != "metadata.json"}
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def _event(row: dict):
    from dlpilot.schema import Channel, ContentEvent, Decision, Label
    return ContentEvent(
        event_id=row["event_id"], content=row["content"], channel=Channel(row.get("channel", "email")),
        sender=row.get("sender", ""), recipient=row.get("recipient", ""), label=Label(row["label"]),
        recipient_external=bool(row.get("recipient_external")),
        expected_decision=Decision(row["expected_decision"]), template_id=row.get("template_id", ""),
        pair_id=row.get("pair_id"),
    )


def check(out: Path = ROOT / "benchmark" / NAME) -> list[str]:
    meta = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
    return [name for name, digest in meta["sha256"].items()
            if not (out / name).exists() or _sha256(out / name) != digest]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "benchmark" / NAME)
    args = parser.parse_args(argv)
    if args.check:
        bad = check(args.out)
        print("OK" if not bad else f"checksum mismatch: {bad}")
        return 1 if bad else 0
    meta = build(out=args.out)
    print(json.dumps({k: meta[k] for k in ("name", "counts", "split")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
