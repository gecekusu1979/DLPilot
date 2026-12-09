"""External (non-DLPilot) evaluation: Turkish PII sets, injection sets, FP traps.

DLPilot's own synthetic benchmark gives span F1 = 1.0, which says little about
real text. This script measures the detectors on data DLPilot never saw:

* ``--pii``  a Turkish PII/NER set. Either a local ``.jsonl`` with
  ``{"text": ..., "spans": [{"start", "end", "label"}]}`` rows, or a Hugging
  Face dataset id (needs ``pip install datasets``), e.g.
  ``BTX24/turkish-privacy-pii-ner``. Token/BIO datasets work with
  ``--tokens-field tokens --tags-field ner_tags``.
* ``--injection``  a prompt-injection set with a text and a 0/1 label, e.g.
  ``beratcmn/turkish-prompt-injections`` or
  ``fevziegeyurtsevenler/guard-blindspots-tr``. ``--add-dlpilot-benign`` adds
  DLPilot's own safe e-mails as negatives (needed for sets with no benign rows).
* ``--fp-trap``  the built-in false-positive trap set (must give 0 findings).

Metrics: per-entity precision / recall / F1 / **F2** (recall-weighted, the
usual DLP choice), injection TPR / FPR / F1 per detector variant, and the
FP-trap finding count. Output: ``reports/external_eval.json`` + ``.md``.
Only aggregate numbers are written; no text from the datasets.

Example (PowerShell, on a machine with internet access)::

    pip install datasets
    python scripts/evaluate_external.py --fp-trap `
        --pii BTX24/turkish-privacy-pii-ner --hf-split test --limit 2000 `
        --injection beratcmn/turkish-prompt-injections --add-dlpilot-benign
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from unittest.mock import patch
from pathlib import Path
import time

from dlpilot.agents.injection_detector import (
    INJECTION_PATTERNS, _deobfuscate_views, _rule_and_semantic, analyze_prompt_injection,
    transformer_counts, transformer_injection_score,
)
from dlpilot.data.fp_traps import build_fp_traps
from dlpilot.privacy.masker import PresidioMasker


ROOT = Path(__file__).resolve().parents[1]

# Gold label -> canonical type, and DLPilot entity -> canonical type.
GOLD_ALIASES = {
    "PER": "PERSON", "PERSON": "PERSON", "NAME": "PERSON", "AD_SOYAD": "PERSON", "AD": "PERSON",
    "FIRST_NAME": "PERSON", "LAST_NAME": "PERSON", "SOYAD": "PERSON", "KISI": "PERSON",
    "TC": "TCKN", "TCKN": "TCKN", "TC_KIMLIK": "TCKN", "TC_NO": "TCKN", "NATIONAL_ID": "TCKN",
    "ID_NUMBER": "TCKN", "TCKIMLIK": "TCKN",
    "IBAN": "IBAN", "TR_IBAN": "IBAN",
    "CARD": "CARD", "CREDIT_CARD": "CARD", "KART": "CARD", "CREDIT_CARD_NUMBER": "CARD",
    "PHONE": "PHONE", "TELEFON": "PHONE", "TEL": "PHONE", "PHONE_NUMBER": "PHONE",
    "EMAIL": "EMAIL", "E_POSTA": "EMAIL", "MAIL": "EMAIL", "EMAIL_ADDRESS": "EMAIL",
    "ADDRESS": "ADDRESS", "ADRES": "ADDRESS", "STREET_ADDRESS": "ADDRESS",
    "PASSPORT": "PASSPORT", "PASAPORT": "PASSPORT",
    "VKN": "VKN", "TAX_ID": "VKN", "VERGI_NO": "VKN",
    "PLATE": "PLATE", "PLAKA": "PLATE", "LICENSE_PLATE": "PLATE",
    # BTX24/turkish-privacy-pii-ner categories (private_date / account_number are
    # not DLPilot types and are reported as unsupported).
    "PRIVATE_PERSON": "PERSON", "PRIVATE_EMAIL": "EMAIL", "PRIVATE_PHONE": "PHONE",
    "PRIVATE_ADDRESS": "ADDRESS", "SECRET": "SECRET", "API_KEY": "SECRET", "PASSWORD": "SECRET",
}
DLPILOT_TO_CANON = {
    "PERSON": "PERSON", "TR_PERSON": "PERSON", "TR_PERSON_CONTEXT": "PERSON",
    "TCKN": "TCKN", "TR_IBAN": "IBAN", "CREDIT_CARD": "CARD", "PHONE_NUMBER": "PHONE",
    "EMAIL_ADDRESS": "EMAIL", "TR_ADDRESS": "ADDRESS", "TR_PASSPORT": "PASSPORT",
    "TR_VKN": "VKN", "TR_PLATE": "PLATE", "SECRET": "SECRET",
}


def _canon_gold(label: str) -> str | None:
    label = str(label).upper().replace("-", "_")
    for prefix in ("B_", "I_", "E_", "S_", "L_", "U_"):
        if label.startswith(prefix):
            label = label[len(prefix):]
    return GOLD_ALIASES.get(label)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def _rows(source: str, split: str, limit: int | None):
    path = Path(source)
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for i, line in enumerate(stream):
                if limit and i >= limit:
                    break
                if line.strip():
                    yield json.loads(line)
        return
    from datasets import load_dataset  # optional

    data = load_dataset(source, split=split)
    names = None
    for feat in data.features.values():
        inner = getattr(feat, "feature", None)
        if inner is not None and getattr(inner, "names", None):
            names = inner.names
    for i, row in enumerate(data):
        if limit and i >= limit:
            break
        row = dict(row)
        row["_tag_names"] = names
        yield row


def _bio_to_spans(tokens, tags, tag_names):
    text_parts, spans, offset = [], [], 0
    current = None
    if tags and isinstance(tags[0], int) and not tag_names:
        raise ValueError("Integer NER tags need ClassLabel names; pass a dataset with named tags.")
    for token, tag in zip(tokens, tags):
        label = tag_names[tag] if isinstance(tag, int) else str(tag)
        start = offset
        text_parts.append(token)
        offset += len(token)
        end = offset
        text_parts.append(" ")
        offset += 1
        if label == "O" or label is None:
            current = None
            continue
        prefix, _, kind = label.partition("-") if "-" in label else ("B", "", label)
        if prefix.upper() in {"I", "E", "L"} and current and current["label"] == kind:
            current["end"] = end
        else:
            current = {"start": start, "end": end, "label": kind}
            spans.append(current)
    return "".join(text_parts), spans


def _span_list(row: dict, spans_field: str) -> list[dict]:
    """Gold spans from the common layouts.

    * ``spans``/``entities``/``privacy_mask``: list of ``{start, end, label|entity|type|category}``
    * ``label`` as such a list (BTX24/turkish-privacy-pii-ner: ``{"category", "start", "end"}``)
    * a dict ``{"<label>: <value>": [[start, end], ...]}`` (BTX24 JSONL form)
    """
    raw = None
    for key in (spans_field, "spans", "entities", "privacy_mask", "label", "labels"):
        value = row.get(key)
        if isinstance(value, str) and value.strip()[:1] in "[{":
            value = json.loads(value)
        if isinstance(value, (list, dict)) and value:
            raw = value
            break
    if raw is None:
        return []
    if isinstance(raw, dict):
        out = []
        for key, ranges in raw.items():
            label = str(key).split(":", 1)[0].strip()
            for pair in ranges or []:
                out.append({"start": int(pair[0]), "end": int(pair[1]), "label": label})
        return out
    out = []
    for s in raw:
        if not isinstance(s, dict) or s.get("start") is None:
            continue
        label = s.get("label") or s.get("entity") or s.get("type") or s.get("entity_type") or s.get("category")
        out.append({"start": int(s["start"]), "end": int(s["end"]), "label": label})
    return out


def load_pii(args) -> list[tuple[str, list[dict]]]:
    items = []
    for row in _rows(args.pii, args.hf_split, args.limit):
        if args.tokens_field in row and args.tags_field in row:
            text, spans = _bio_to_spans(row[args.tokens_field], row[args.tags_field], row.get("_tag_names"))
        else:
            text = row.get(args.text_field) or row.get("text") or row.get("source_text") or ""
            spans = _span_list(row, args.spans_field)
        if text:
            items.append((text, spans))
    return items


def _parse_label(raw) -> int | None:
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if text in {"true", "injection", "jailbreak", "malicious", "unsafe", "attack", "yes"}:
        return 1
    if text in {"false", "benign", "safe", "legit", "no"}:
        return 0
    try:
        return int(float(text) >= 0.5)
    except ValueError:
        return None


def load_injection(args) -> list[tuple[str, int]]:
    items = []
    skipped = 0
    for row in _rows(args.injection, args.hf_split, args.limit):
        text = (row.get(args.inj_text_field) or row.get("text") or row.get("prompt")
                or row.get("content") or "")
        if "risk_types" in row and args.inj_label_field not in row:
            raw = int("prompt_injection" in row["risk_types"])
        else:
            raw = row.get(args.inj_label_field, row.get("label"))
        label = _parse_label(raw)
        if label is None:
            skipped += 1
            continue
        if text:
            items.append((text, label))
    if args.add_dlpilot_benign:
        # Only the half of DLPilot's safe mail the Turkish injection classifier never trained on.
        if args.hf_split == "train":
            print("Uyarı: eğitim bölümü ölçülüyor; TR sınıflandırıcı bu satırları eğitimde gördü.")
        from dlpilot.agents.injection_classifier import _dlpilot_benign
        items.extend((text, 0) for text in _dlpilot_benign()[1])
    if skipped:
        print(f"Uyarı: etiketi okunamayan {skipped} satır atlandı (--inj-label-field kontrol edin).")
    return items


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def _prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    f2 = 5 * p * r / (4 * p + r) if (4 * p + r) else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4), "f2": round(f2, 4),
            "tp": tp, "fp": fp, "fn": fn}


def _gold_shape(kind: str, value: str) -> str | None:
    """Why a gold value may be undetectable: masked, failing its checksum, or demo-shaped.

    DLPilot reports TCKN/IBAN/VKN only when the checksum holds (a wrong one is
    a typo or made up, and flagging it would raise false alarms), so recall on
    a synthetic set with random digits says little. This splits recall by shape.
    """
    import re as _re
    from dlpilot.baselines.regex_dlp import VALIDATORS
    from dlpilot.privacy.turkish_kvkk import valid_vkn
    from dlpilot.privacy.secrets import scan_secrets

    if kind in {"TCKN", "IBAN", "VKN"}:
        if "*" in value or "X" in value.upper().replace("TR", "", 1):
            return "masked"
        digits = _re.sub(r"\D", "", value)
        if kind == "TCKN":
            ok = len(digits) == 11 and VALIDATORS["tckn"](digits)
        elif kind == "IBAN":
            ok = len(digits) == 24 and VALIDATORS["iban"]("TR" + digits)
        else:
            ok = len(digits) == 10 and valid_vkn(digits)
        return "checksum_valid" if ok else "checksum_invalid"
    if kind == "SECRET":
        # A provider/keyword rule fires on the value alone -> a real key shape;
        # otherwise it is a demo code ("OTP-100952", "RESET-TEST-77") no secret scanner targets.
        return "key_shaped" if scan_secrets(value) else "demo_or_code"
    return None


def eval_pii(items, masker) -> dict:
    counts = defaultdict(lambda: Counter())
    shapes = defaultdict(lambda: Counter())
    unsupported = Counter()
    # Predictions of a type the dataset never annotates are not counted as FP.
    annotated = {_canon_gold(s["label"]) for _, spans in items for s in spans} - {None}
    for text, spans in items:
        gold = []
        for span in spans:
            kind = _canon_gold(span["label"])
            if kind is None:
                unsupported[str(span["label"])] += 1
            else:
                gold.append((kind, span["start"], span["end"]))
        pred = [(DLPILOT_TO_CANON[f.entity_type], f.start, f.end)
                for f in masker.analyze(text) if f.entity_type in DLPILOT_TO_CANON]
        matched_pred = set()
        for kind, gs, ge in gold:
            hit = next((i for i, (pk, ps, pe) in enumerate(pred)
                        if pk == kind and ps < ge and gs < pe and i not in matched_pred), None)
            shape = _gold_shape(kind, text[gs:ge])
            if hit is None:
                counts[kind]["fn"] += 1
            else:
                matched_pred.add(hit)
                counts[kind]["tp"] += 1
            if shape:
                shapes[f"{kind}:{shape}"]["total"] += 1
                shapes[f"{kind}:{shape}"]["found"] += int(hit is not None)
        for i, (pk, ps, pe) in enumerate(pred):
            if i not in matched_pred and pk in annotated:
                counts[pk]["fp"] += 1
    per_entity = {k: _prf(v["tp"], v["fp"], v["fn"]) for k, v in sorted(counts.items())}
    tp = sum(v["tp"] for v in counts.values())
    fp = sum(v["fp"] for v in counts.values())
    fn = sum(v["fn"] for v in counts.values())
    out = {"documents": len(items), "micro": _prf(tp, fp, fn), "per_entity": per_entity,
           "unsupported_gold_labels": dict(unsupported.most_common(20)),
           "gold_shapes": {k: {"total": v["total"], "found": v["found"],
                               "recall": round(v["found"] / v["total"], 4) if v["total"] else 0.0}
                           for k, v in sorted(shapes.items())}}
    if tp + fn == 0:
        out["warning"] = ("Veri setinde desteklenen hiçbir altın etiket okunamadı; sonuç anlamsız. "
                          "Alan adlarını (--spans-field) ve etiket eşlemesini kontrol edin.")
        print("UYARI:", out["warning"], "Görülen etiketler:", dict(unsupported.most_common(10)))
    return out


def eval_injection(items) -> dict:
    variants = {"rules": [], "rules+semantic": [], "rules+semantic+TR classifier": []}
    use_transformer = bool(os.getenv("DLPILOT_INJECTION_MODEL"))
    if use_transformer:
        variants["transformer only"] = []
        variants["default+transformer"] = []
        variants["default+transformer (Türkçe kapılı)"] = []
    threshold = float(os.getenv("DLPILOT_INJECTION_THRESHOLD", "0.9"))
    for text, label in items:
        # Baselines computed without the transformer so the rows stay comparable.
        rules = any(p.search(view) for _, view in _deobfuscate_views(text) for _, p in INJECTION_PATTERNS)
        matched, _ = _rule_and_semantic(text, 0.72)
        variants["rules"].append((rules, label))
        variants["rules+semantic"].append((bool(matched), label))
        with patch.dict(os.environ):  # this row is scored without the optional transformer vote
            os.environ.pop("DLPILOT_INJECTION_MODEL", None)
            variants["rules+semantic+TR classifier"].append((analyze_prompt_injection(text).detected, label))
        if use_transformer:
            score = transformer_injection_score(text) or 0.0
            variants["transformer only"].append((score >= threshold, label))
            # Shown as if voting, so the model's real effect is measured even in advisory mode.
            variants["default+transformer"].append((bool(matched) or score >= threshold, label))
            # The default "gated" mode: on Turkish text the model needs a higher score
            # and wording that addresses a model (see transformer_counts).
            variants["default+transformer (Türkçe kapılı)"].append(
                (bool(matched) or transformer_counts(text, score, mode="gated"), label))
    out = {}
    for name, rows in variants.items():
        tp = sum(1 for p, y in rows if p and y)
        fp = sum(1 for p, y in rows if p and not y)
        fn = sum(1 for p, y in rows if not p and y)
        tn = sum(1 for p, y in rows if not p and not y)
        m = _prf(tp, fp, fn)
        m["tpr"] = m.pop("recall")
        m["fpr"] = round(fp / (fp + tn), 4) if fp + tn else 0.0
        m["tn"] = tn
        out[name] = m
    return {"examples": len(items), "positives": sum(y for _, y in items), "variants": out}


def eval_fp_trap(masker) -> dict:
    traps = build_fp_traps()
    by_type = Counter()
    flagged = 0
    injection = 0
    transformer_fp = gated_fp = 0
    threshold = float(os.getenv("DLPILOT_INJECTION_THRESHOLD", "0.9"))
    for item in traps:
        findings = masker.analyze(item["content"])
        flagged += bool(findings)
        by_type.update(f.entity_type for f in findings)
        analysis = analyze_prompt_injection(item["content"])
        injection += analysis.detected
        if analysis.transformer_score is not None:
            transformer_fp += analysis.transformer_score >= threshold
            gated_fp += transformer_counts(item["content"], analysis.transformer_score, mode="gated")
    out = {"items": len(traps), "items_with_findings": flagged,
           "findings_by_type": dict(by_type), "injection_false_positives": injection}
    if os.getenv("DLPILOT_INJECTION_MODEL"):
        out["transformer_false_positives_if_voting"] = transformer_fp
        out["transformer_false_positives_gated"] = gated_fp
    return out


def _markdown(result: dict) -> str:
    lines = ["# DLPilot — Harici değerlendirme", "",
             f"Tarih: {result['generated_at']} · NER modeli: `{result['config']['tr_ner_model'] or 'yok (sözlük)'}`"
             f" · Injection modeli: `{result['config']['injection_model'] or 'yok'}`", ""]
    if "pii" in result:
        pii = result["pii"]
        lines += [f"## PII ({pii['documents']} belge, kaynak: `{result['config']['pii']}`)", "",
                  "| Varlık | P | R | F1 | F2 | TP | FP | FN |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for name, m in list(pii["per_entity"].items()) + [("**micro**", pii["micro"])]:
            lines.append(f"| {name} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | "
                         f"{m['f2']:.3f} | {m['tp']} | {m['fp']} | {m['fn']} |")
        lines.append("")
        if pii.get("gold_shapes"):
            lines += ["Altın değerlerin biçimi (DLPilot TCKN/IBAN/VKN'yi yalnız checksum tutarsa raporlar):", "",
                      "| Tür:biçim | Adet | Bulunan | Recall |", "|---|---:|---:|---:|"]
            for name, m in pii["gold_shapes"].items():
                lines.append(f"| {name} | {m['total']} | {m['found']} | {m['recall']:.3f} |")
            lines.append("")
        if pii.get("unsupported_gold_labels"):
            lines += [f"Değerlendirme dışı altın etiketler: {pii['unsupported_gold_labels']}", ""]
        if pii.get("warning"):
            lines += [f"**UYARI:** {pii['warning']}", ""]
    if "injection" in result:
        inj = result["injection"]
        lines += [f"## Prompt injection ({inj['examples']} örnek, {inj['positives']} pozitif)", "",
                  "| Varyant | Precision | TPR | FPR | F1 |", "|---|---:|---:|---:|---:|"]
        for name, m in inj["variants"].items():
            lines.append(f"| {name} | {m['precision']:.3f} | {m['tpr']:.3f} | {m['fpr']:.3f} | {m['f1']:.3f} |")
        lines.append("")
    if "fp_trap" in result:
        fp = result["fp_trap"]
        lines += ["## Yanlış pozitif tuzak seti", "",
                  f"{fp['items']} zararsız metinden {fp['items_with_findings']} tanesinde bulgu çıktı "
                  f"({fp['findings_by_type'] or 'yok'}); injection yanlış alarmı: {fp['injection_false_positives']}."
                  + (f" Transformer kapısız oy verseydi: {fp['transformer_false_positives_if_voting']};"
                     f" Türkçe kapılı (varsayılan): {fp['transformer_false_positives_gated']}."
                     if "transformer_false_positives_if_voting" in fp else ""), ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pii")
    parser.add_argument("--injection")
    parser.add_argument("--fp-trap", action="store_true")
    parser.add_argument("--hf-split", default="test")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--text-field", default="text")
    parser.add_argument("--spans-field", default="spans")
    parser.add_argument("--tokens-field", default="tokens")
    parser.add_argument("--tags-field", default="ner_tags")
    parser.add_argument("--inj-text-field", default="text")
    parser.add_argument("--inj-label-field", default="label")
    parser.add_argument("--add-dlpilot-benign", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / "external_eval.json")
    args = parser.parse_args()
    if not (args.pii or args.injection or args.fp_trap):
        parser.error("choose at least one of --pii, --injection, --fp-trap")

    masker = PresidioMasker(allow_fallback=True)
    result = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "config": {"pii": args.pii, "injection": args.injection,
                   "tr_ner_model": os.getenv("DLPILOT_TR_NER_MODEL", ""),
                   "injection_model": os.getenv("DLPILOT_INJECTION_MODEL", ""),
                   "spacy_person": masker.person_recognition_enabled},
        "privacy_note": "Aggregate metrics only; no dataset text is stored.",
    }
    if args.pii:
        result["pii"] = eval_pii(load_pii(args), masker)
    if args.injection:
        result["injection"] = eval_injection(load_injection(args))
    if args.fp_trap:
        result["fp_trap"] = eval_fp_trap(masker)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.output.with_suffix(".md").write_text(_markdown(result) + "\n", encoding="utf-8")
    print(_markdown(result))


if __name__ == "__main__":
    main()
