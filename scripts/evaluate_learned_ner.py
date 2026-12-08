"""Does a learned NER model add recall on addresses and KVKK Art. 6 data?

Compares the rule-based detector alone with rules + ``DLPILOT_PII_NER_MODEL``
on a small hand-written Turkish set (synthetic people and places), reporting
span recall per type and false positives on clean sentences.

    python scripts/evaluate_learned_ner.py --labels --model ytu-ce-cosmos/modernbert-tr-pii-ner
    python scripts/evaluate_learned_ner.py --model ytu-ce-cosmos/modernbert-tr-pii-ner
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# (text, [(entity_type, exact substring)]) - all synthetic.
CASES = [
    ("Kargo Bağlarbaşı Mahallesi Gül Sokak No 12 Daire 3 Üsküdar İstanbul adresine gidecek.",
     [("TR_ADDRESS", "Bağlarbaşı Mahallesi Gül Sokak No 12 Daire 3 Üsküdar İstanbul")]),
    ("Yeni adresim: Kızılay Mah. Atatürk Bulvarı 45/7 Çankaya Ankara.",
     [("TR_ADDRESS", "Kızılay Mah. Atatürk Bulvarı 45/7 Çankaya Ankara")]),
    ("Evrak Alsancak'ta 1453 Sokak numara 8'e teslim edilsin.", [("TR_ADDRESS", "1453 Sokak numara 8")]),
    ("Çalışanımız Selin Aydın'ın tip 1 diyabet hastası olduğu ve insülin kullandığı bildirildi.",
     [("HEALTH_DATA", "tip 1 diyabet")]),
    ("Raporda hafif depresif bozukluk ve anksiyete tanısı yer alıyor.", [("HEALTH_DATA", "depresif bozukluk")]),
    ("Personel geçen ay bypass ameliyatı oldu, iki hafta istirahatli.", [("HEALTH_DATA", "bypass ameliyatı")]),
    ("Aday sendika üyesi olduğunu ve Alevi inancına sahip olduğunu belirtti.",
     [("SENSITIVE_PERSONAL", "sendika üyesi"), ("SENSITIVE_PERSONAL", "Alevi")]),
    ("Başvuranın adli sicil kaydında hırsızlık suçundan mahkumiyet var.",
     [("SENSITIVE_PERSONAL", "hırsızlık suçundan mahkumiyet")]),
    ("Toplantıya Murat Kılıç ve Elif Şahin katılacak.",
     [("TR_PERSON", "Murat Kılıç"), ("TR_PERSON", "Elif Şahin")]),
]
CLEAN = [
    "Çeyrek bütçe tablosu ortak klasöre yüklendi; yorumlarınızı cuma gününe kadar bekliyoruz.",
    "Sunucu bakımı cumartesi 02:00'de başlayacak, yaklaşık iki saat sürecek.",
    "Satış ekibi yeni ürün kataloğunu müşterilere bu hafta gönderecek.",
    "Toplantı odası rezervasyonu takvime işlendi.",
]
TYPES = ("TR_ADDRESS", "HEALTH_DATA", "SENSITIVE_PERSONAL", "TR_PERSON")


def _overlaps(finding, start: int, end: int) -> bool:
    return finding.start < end and start < finding.end


def run(model: str | None) -> dict:
    from dlpilot.privacy import detector

    if model:
        os.environ["DLPILOT_PII_NER_MODEL"] = model
    else:
        os.environ.pop("DLPILOT_PII_NER_MODEL", None)
    hits = {t: [0, 0] for t in TYPES}
    for text, gold in CASES:
        found = detector.detect(text)
        for kind, value in gold:
            start = text.index(value)
            hits[kind][1] += 1
            # Address and person count if any overlapping span of that type exists.
            if any(f.entity_type == kind and _overlaps(f, start, start + len(value)) for f in found):
                hits[kind][0] += 1
    fps = sum(1 for text in CLEAN for f in detector.detect(text) if f.entity_type in TYPES)
    return {
        "recall": {k: round(v[0] / v[1], 3) if v[1] else None for k, v in hits.items()},
        "found": {k: f"{v[0]}/{v[1]}" for k, v in hits.items()},
        "false_positives_on_clean": fps,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=os.getenv("DLPILOT_PII_NER_MODEL", ""))
    parser.add_argument("--labels", action="store_true", help="Print the model's labels and their mapping")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "learned_ner_eval.json")
    args = parser.parse_args(argv)
    if args.labels:
        from dlpilot.privacy.learned_ner import model_labels
        print(json.dumps(model_labels(args.model), ensure_ascii=False, indent=2))
        return 0
    report = {"rules_only": run(None)}
    if args.model:
        report["rules_plus_model"] = run(args.model)
        report["model"] = args.model
        from dlpilot.privacy.learned_ner import _FAILED
        if args.model in _FAILED:
            report["model_unavailable"] = True  # results above are rules only; see the warning
            print("UYARI: model yüklenemedi; pip install -e \".[transformers]\" ve internet gerekli",
                  file=sys.stderr)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
