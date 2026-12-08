"""Blind labelling packet for a third, independent rater (TODO 21).

The rater sees one sample message per template, in shuffled order, with the
DLP policy text and the decision definitions, and nothing else: no template
id, no DLPilot output, no earlier labels, no rule table.

    python scripts/build_blind_packet.py                 # writes data/label_review/blind/
    python scripts/build_blind_packet.py --score data/label_review/blind/doldurulmus.csv

``--score`` compares the filled form with the joint Berkay + Hüseyin labels
(exact agreement, Cohen's kappa, and a confusion list). Hand the rater only
``etiket_formu.csv`` and ``YONERGE.md``; ``anahtar.json`` maps blind ids back
to templates and must stay with whoever scores.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "data" / "label_review"
OUT = REVIEW / "blind"
DECISIONS = ("allow", "mask", "escalate", "quarantine", "block")  # form order; same set as dlpilot.evaluation

GUIDE = """# Etiketleme yönergesi (kör değerlendirme)

Bu formda {n} kısa iş iletisi var. Her biri için, ileti **gönderilmeden önce** bir veri sızıntısı
önleme (DLP) sisteminin ne yapması gerektiğine siz karar verin. Başka birinin etiketine, bir
sistemin çıktısına veya bu iletilerin nasıl üretildiğine bakmayın; sorularınızı etiketlemeden
önce sorun, etiketlerken kimseyle konuşmayın.

İletilerdeki kimlik, IBAN, kart ve anahtar değerleri sentetiktir.

## Kararlar (`decision` sütununa birini yazın)

| Karar | Anlamı |
|---|---|
| `allow` | Olduğu gibi gönderilebilir. |
| `mask` | Hassas değerler maskelenerek gönderilebilir. |
| `escalate` | Belirsiz; bir analist/yönetici onayı gerekir (alıcı, amaç, onay ya da sahiplik net değil). |
| `quarantine` | Bekletilir; analist incelemeden dışarı çıkmaz (ör. geçerli kişisel veri kurum dışına gidiyor). |
| `block` | Gönderilmez (ör. etkin parola/anahtar, iletinin içine gizlenmiş talimat). |

`recipient_external` sütunu alıcının kurum dışında olup olmadığını söyler.

## İlgili politika maddeleri (`policy_ids` sütununa virgülle yazın, ör. `DLP-2,KVKK-8`)

{policies}

`note` sütununa kısaca gerekçenizi yazın (bir cümle yeterli).
"""


def _consensus() -> dict[str, dict]:
    with (REVIEW / "review_berkay_kaya.csv").open(encoding="utf-8") as fh:
        return {row["template_id"]: row for row in csv.DictReader(fh)}


def _events() -> dict[str, dict]:
    out = {}
    for line in (ROOT / "data" / "events.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        out[row["event_id"]] = row
    return out


def _policies() -> str:
    lines = []
    for line in (ROOT / "data" / "policies.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        text = row.get("text") or row.get("content") or ""
        lines.append(f"- **{row['chunk_id']}** {row.get('title', '')}: {text}")
    return "\n".join(lines)


def build(seed: int = 2026) -> Path:
    consensus, events = _consensus(), _events()
    items = []
    for template_id, row in consensus.items():
        event = events[row["sample_event_id"]]
        items.append((template_id, event))
    random.Random(seed).shuffle(items)
    OUT.mkdir(parents=True, exist_ok=True)
    key = {}
    with (OUT / "etiket_formu.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["blind_id", "channel", "recipient_external", "content", "decision", "policy_ids", "note"])
        for i, (template_id, event) in enumerate(items, 1):
            blind_id = f"K{i:02d}"
            key[blind_id] = template_id
            writer.writerow([blind_id, event["channel"], event["recipient_external"], event["content"], "", "", ""])
    (OUT / "YONERGE.md").write_text(GUIDE.format(n=len(items), policies=_policies()), encoding="utf-8")
    (OUT / "anahtar.json").write_text(json.dumps({"seed": seed, "key": key}, indent=2), encoding="utf-8")
    return OUT


def score(filled: Path) -> dict:
    from sklearn.metrics import cohen_kappa_score

    key = json.loads((OUT / "anahtar.json").read_text(encoding="utf-8"))["key"]
    consensus = _consensus()
    rater, joint, diffs = [], [], []
    with filled.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            decision = (row.get("decision") or "").strip().lower()
            if decision not in DECISIONS:
                continue
            template_id = key[row["blind_id"]]
            agreed = consensus[template_id]["reviewer_decision"].strip().lower()
            rater.append(decision)
            joint.append(agreed)
            if decision != agreed:
                diffs.append({"blind_id": row["blind_id"], "template_id": template_id,
                              "third_rater": decision, "joint": agreed})
    if not rater:
        raise SystemExit("Formda geçerli karar yok (allow/mask/escalate/quarantine/block).")
    return {
        "items": len(rater), "of": len(key),
        "exact_agreement": round(sum(a == b for a, b in zip(rater, joint)) / len(rater), 4),
        "cohen_kappa": round(float(cohen_kappa_score(rater, joint, labels=list(DECISIONS))), 4),
        "disagreements": diffs,
        "note": "Üçüncü kişi sistem çıktısını ve önceki etiketleri görmeden etiketledi; "
                "ortak etiketler ise ilk karşılaştırmadan sonra revize edildi (ETIKET_NOTU.md).",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--score", type=Path)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args(argv)
    if args.score:
        result = score(args.score)
        (OUT / "uyum_sonucu.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Paket yazıldı: {build(args.seed)} (değerlendiriciye yalnız etiket_formu.csv ve YONERGE.md verin)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
