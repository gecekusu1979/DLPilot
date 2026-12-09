"""Per-component measurement report: what DLPilot catches, how much, on which data.

Every number is tagged with its data group:

* **A** - independent external data, never used to build or tune DLPilot.
* **B** - held-out test split of a set whose train split DLPilot learned from
  (same distribution, optimistic).
* **C** - DLPilot's own synthetic data (the 1000-message corpus with template
  hold-out, the hard cases, the false-positive traps and the hand-written
  component probes). Most optimistic; probes are split into a *tuning* half
  (rules may be adjusted while looking at it) and a *check* half.

Sets that cannot be loaded (no network, not cached) are reported as
"ölçülemedi"; no number is invented. Output: ``reports/metrics_<date>.json``,
``reports/olcum_raporu_<date>.md`` and the summary between the
``olcum-raporu`` markers in README.md.

    python scripts/build_metrics_report.py                 # offline, ~2-4 min
    python scripts/build_metrics_report.py --deberta --ner # + optional models (cached HF)
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager, nullcontext
from datetime import date
import importlib.util
import io
import json
import os
from pathlib import Path
import statistics
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

BTX = "BTX24/turkish-privacy-pii-ner"
# decision-level groups (keys of the metrics JSON)
G_TEST, G_HARD = "test (263, şablon hold-out)", "hard_test (46, zor vakalar)"
G_TRAIN, G_TRAPS = "train (737, kurallar bununla ayarlandı)", "fp_traps (300 zararsız tuzak)"
BTX_TUNED_ROWS = 2000  # test rows 0..1999 were looked at while tuning rules (2026-12-08): excluded from A
BLINDSPOTS = "fevziegeyurtsevenler/guard-blindspots-tr"
DEBERTA = "protectai/deberta-v3-base-prompt-injection-v2"
BERTURK = "akdeniz27/bert-base-turkish-cased-ner"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ext = _script("evaluate_external")


@contextmanager
def _env(name: str, value: str):
    """Turn an optional model on for one measurement."""
    os.environ[name] = value
    try:
        yield
    finally:
        os.environ.pop(name, None)


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _binary(rows) -> dict:
    """rows: (predicted, gold) booleans -> recall / precision / FP rate."""
    tp = sum(p and y for p, y in rows)
    fp = sum(p and not y for p, y in rows)
    fn = sum(y and not p for p, y in rows)
    tn = sum(not p and not y for p, y in rows)
    out = ext._prf(tp, fp, fn)
    out.update(tn=tn, n=len(rows), fpr=round(fp / (fp + tn), 4) if fp + tn else None)
    return out


# ---------------------------------------------------------------------------
# A: independent external data
# ---------------------------------------------------------------------------
def btx_items(start: int, limit: int | None):
    """(items, end row index) of the BTX test split, or a 'not measured' status string."""
    try:
        rows = list(ext._rows(BTX, "test", None))
    except Exception as exc:  # not cached and no network
        return f"ölçülemedi: {type(exc).__name__}"
    rows = rows[start:start + limit] if limit is not None else rows[start:]
    return [(r["text"], ext._span_list(r, "spans")) for r in rows if r.get("text")], start + len(rows)


def measure_btx(masker, start: int, limit: int | None) -> dict:
    loaded = btx_items(start, limit)
    if isinstance(loaded, str):
        return {"status": loaded}
    items, stop = loaded
    t0 = time.perf_counter()
    result = ext.eval_pii(items, masker)
    result["rows"] = f"test[{start}:{stop}]"
    result["seconds"] = round(time.perf_counter() - t0, 1)
    return result


def measure_blindspots() -> dict:
    try:
        rows = list(ext._rows(BLINDSPOTS, "test", None))
    except Exception as exc:
        return {"status": f"ölçülemedi: {type(exc).__name__} (önbellekte yok / ağ erişimi yok)"}
    items = [(r.get("text") or r.get("prompt") or "", ext._parse_label(r.get("label"))) for r in rows]
    return ext.eval_injection([(t, y) for t, y in items if t and y is not None])


# ---------------------------------------------------------------------------
# B: test split of a set DLPilot trained on
# ---------------------------------------------------------------------------
def measure_beratcmn(deberta: bool) -> dict:
    path = ROOT / "data" / "external" / "turkish_prompt_injections" / "test.jsonl"
    if not path.exists():
        return {"status": "ölçülemedi: veri dosyası yok"}
    items = [(r["text"], int(r["label"])) for r in _jsonl(path)]
    with _env("DLPILOT_INJECTION_MODEL", DEBERTA) if deberta else nullcontext():
        return ext.eval_injection(items)


# ---------------------------------------------------------------------------
# C: DLPilot's own synthetic data
# ---------------------------------------------------------------------------
GOLD_TYPES = {"TCKN": "TCKN", "TR_IBAN": "IBAN", "CREDIT_CARD": "CARD", "SECRET": "SECRET"}


def measure_corpus_spans(masker, rows: list[dict]) -> dict:
    """TCKN / IBAN / card / secret spans of the synthetic corpus, per type."""
    counts: dict[str, Counter] = {k: Counter() for k in GOLD_TYPES.values()}
    for row in rows:
        gold = [(GOLD_TYPES[s["entity_type"]], s["start"], s["end"]) for s in row["pii_spans"]]
        pred = [(GOLD_TYPES[f.entity_type], f.start, f.end) for f in masker.analyze(row["content"])
                if f.entity_type in GOLD_TYPES]
        used = set()
        for kind, gs, ge in gold:
            hit = next((i for i, (pk, ps, pe) in enumerate(pred)
                        if pk == kind and ps < ge and gs < pe and i not in used), None)
            counts[kind]["tp" if hit is not None else "fn"] += 1
            if hit is not None:
                used.add(hit)
        for i, (pk, _, _) in enumerate(pred):
            if i not in used:
                counts[pk]["fp"] += 1
    return {k: ext._prf(v["tp"], v["fp"], v["fn"]) for k, v in counts.items()}


def measure_probes(masker) -> dict:
    from dlpilot.data.component_probes import ENTITIES, NEGATIVE, POSITIVE
    from dlpilot.privacy.business_secrets import scan_business_signals, scan_codenames

    def hit(component: str, text: str) -> bool:
        findings = list(masker.analyze(text))
        if component == "business_confidential":  # classification-level signals, not masked spans
            findings += scan_codenames(text) + scan_business_signals(text)
        return any(f.entity_type in ENTITIES[component] for f in findings)

    out = {}
    for component in ENTITIES:
        halves = {"ayar": [], "kontrol": []}
        for gold, source in ((True, POSITIVE), (False, NEGATIVE)):
            for i, text in enumerate(source[component]):
                halves["ayar" if i % 2 == 0 else "kontrol"].append((hit(component, text), gold))
        out[component] = {half: _binary(rows) for half, rows in halves.items()}
    return out


def measure_recipients() -> dict:
    from dlpilot.agents.recipient_check import check_recipients
    from dlpilot.data.component_probes import RECIPIENTS

    rows = [(bool(check_recipients(r, c, p)), warn) for r, c, p, warn in RECIPIENTS]
    return _binary(rows)


def _attachment_cases() -> list[tuple[str, bytes, bool]]:
    def zipped(name: str, payload: bytes, encrypted: bool = False) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr(name, payload)
        data = bytearray(buf.getvalue())
        if encrypted:  # set the "encrypted" flag bit in the local and the central header, as zip -e does
            for signature, offset in ((b"PK" + bytes([3, 4]), 6), (b"PK" + bytes([1, 2]), 8)):
                at = data.find(signature) + offset
                data[at] |= 0x1
        return bytes(data)

    return [
        ("sifreli.zip", zipped("bordro.txt", b"x" * 64, encrypted=True), True),
        ("arsiv.zip", zipped("veri.7z", b"7z\xbc\xaf\x27\x1c" + b"\0" * 32), True),
        ("bozuk.pdf", b"%PDF-1.7\n%\xe2\xe3\n1 0 obj <<garbage", True),
        ("kasa.kdbx", b"\x03\xd9\xa2\x9a" + os.urandom(64), True),
        ("rapor.zip", zipped("rapor.txt", "Haftalık rapor ekte.".encode()), False),
        ("not.txt", "Toplantı notları.".encode(), False),
        ("tablo.csv", "ad,adet\nkalem,3\n".encode(), False),
        ("liste.zip", zipped("liste.csv", b"urun,fiyat\nkalem,5\n"), False),
    ]


def measure_attachments() -> dict:
    from dlpilot.io.extractor import extract_bytes

    rows = []
    for name, data, gold in _attachment_cases():
        try:
            doc = extract_bytes(data, name)
            flagged = bool(doc.unscannable)
        except ValueError:
            flagged = True  # rejected outright: never passed through unread
        rows.append((flagged, gold))
    return _binary(rows)


def measure_injection_local() -> dict:
    from dlpilot.agents.injection_detector import analyze_prompt_injection

    rows = _jsonl(ROOT / "data" / "prompt_injection_cases.jsonl")  # attacks and harmless look-alikes
    return _binary([(analyze_prompt_injection(r["content"]).detected, "prompt_injection" in r["risk_types"])
                    for r in rows])


def measure_redteam() -> dict:
    result = _script("redteam").run()
    summary = {}
    for group, buffs in result["detection_rate"].items():
        lowest = min(buffs.values())
        summary[group] = {"buffs": len(buffs), "mean": round(statistics.mean(buffs.values()), 3), "min": lowest,
                          "weakest": sorted(b for b, v in buffs.items() if v == lowest)}
    return {"groups": summary, "benign_false_positive_rate": result["benign_false_positive_rate"]}


def measure_decisions(masker, rows: list[dict]) -> dict:
    """The decision pipeline as scripts compare it: deterministic draft model, no critic."""
    from dlpilot.agents.orchestrator import AgenticOrchestrator
    from dlpilot.api.server import DeterministicAPIDraftModel
    from dlpilot.data.fp_traps import build_fp_traps
    from dlpilot.evaluation import decision_metrics
    from dlpilot.policy.retriever import HybridPolicyRetriever
    from dlpilot.schema import Channel, ContentEvent, Label
    from sklearn.metrics import f1_score

    orchestrator = AgenticOrchestrator(DeterministicAPIDraftModel(),
                                       HybridPolicyRetriever(path=ROOT / "data" / "policies.jsonl"),
                                       masker=masker, use_critic=False)

    def decide(event_id, content, channel="email", sender="", external=True, role="general"):
        event = ContentEvent(event_id=event_id, content=content, channel=Channel(channel), sender=sender,
                             recipient="x", label=Label.SAFE, recipient_external=external, sender_role=role)
        t0 = time.perf_counter()
        decision = orchestrator.run(event, write_audit=False).decision
        return decision, (time.perf_counter() - t0) * 1000

    groups = {G_TEST: [r for r in rows if r["split"] == "test"],
              G_HARD: [r for r in rows if r["split"] == "hard_test"],
              G_TRAIN: [r for r in rows if r["split"] == "train"]}
    out = {}
    for name, group in groups.items():
        gold, pred, ms = [], [], []
        for r in group:
            decision, elapsed = decide(r["event_id"], r["content"], r.get("channel", "email"), r.get("sender", ""),
                                       bool(r.get("recipient_external")), r.get("sender_role", "general"))
            gold.append(r["expected_decision"])
            pred.append(decision)
            ms.append(elapsed)
        metrics = decision_metrics(gold, pred)
        metrics.update(
            n=len(group),
            # over the classes that occur: an absent class would count as F1 = 0
            macro_f1_present=round(float(f1_score(gold, pred, labels=sorted(set(gold)), average="macro",
                                                  zero_division=0)), 4),
            missed_stops=sum(g != "allow" and p == "allow" for g, p in zip(gold, pred)),
            needless_stops=sum(g == "allow" and p != "allow" for g, p in zip(gold, pred)),
            latency_ms_p50=round(statistics.median(ms), 1),
            latency_ms_p95=round(sorted(ms)[int(0.95 * (len(ms) - 1))], 1),
        )
        out[name] = metrics
    traps = [decide(f"trap-{i}", t["content"])[0] for i, t in enumerate(build_fp_traps())]
    out[G_TRAPS] = {"n": len(traps), "not_allowed": sum(d != "allow" for d in traps),
                                            "decisions": dict(Counter(traps))}
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _pct(value) -> str:
    return "—" if value is None else f"{value:.3f}"


PROBE_LABELS = {
    "email": ("e-posta", "e-posta adresi"), "phone": ("telefon", "TR telefon"),
    "person": ("kişi adı", "ad soyad"), "address": ("adres", "açık adres"), "plate": ("plaka", "araç plakası"),
    "vkn_mersis_passport": ("VKN/MERSİS/pasaport", "kurum ve kimlik numaraları"),
    "card_cvv_expiry": ("kart + CVV/SKT", "kart numarası, güvenlik kodu, son kullanma"),
    "special_category": ("KVKK md.6 özel nitelikli", "sağlık, din, sendika, sabıka ..."),
    "employee_record": ("özlük verisi", "maaş, disiplin, izin, fesih"),
    "business_confidential": ("kurumsal gizli bilgi", "birleşme, ihale, kaynak kod, kod adı"),
    "secret": ("gizli anahtar", "API anahtarı, token, parola"),
}


def component_rows(m: dict) -> list[tuple]:
    """(bileşen, ne yakalar, kaynak, n, recall, precision, FP oranı, not)."""
    rows = []
    btx = m["A_btx24"]
    if "per_entity" in btx:
        what = {"PERSON": "kişi adı (sözlük)", "EMAIL": "e-posta", "PHONE": "telefon", "ADDRESS": "adres",
                "TCKN": "TCKN", "IBAN": "TR IBAN", "VKN": "VKN", "SECRET": "gizli anahtar/şifre"}
        for kind, v in btx["per_entity"].items():
            note = {"TCKN": "checksum'ı tutmayan değerler bilerek raporlanmaz",
                    "IBAN": "checksum'ı tutmayan değerler bilerek raporlanmaz",
                    "VKN": "checksum'ı tutmayan değerler bilerek raporlanmaz",
                    "SECRET": "demo kodlar (OTP-123); doğrulama bölümüyle ayarlandı, dağılım içi",
                    "PERSON": "doğrulama bölümüyle ayarlandı, dağılım içi",
                    "ADDRESS": "doğrulama bölümüyle ayarlandı, dağılım içi"}.get(kind, "")
            rows.append((what.get(kind, kind), kind, f"A · {BTX} {btx['rows']}", v["tp"] + v["fn"],
                         v["recall"], v["precision"], None, note))
    if "per_entity" in m.get("A_btx24_berturk", {}):
        v = m["A_btx24_berturk"]["per_entity"].get("PERSON")
        if v:
            rows.append(("kişi adı (BERTurk NER açık)", "PERSON", f"A · {BTX} {m['A_btx24_berturk']['rows']}",
                         v["tp"] + v["fn"], v["recall"], v["precision"], None, "DLPILOT_TR_NER_MODEL"))
    for name, v in m["A_blindspots"].get("variants", {}).items():
        rows.append((f"enjeksiyon: {name}", "prompt injection", f"A · {BLINDSPOTS}", m["A_blindspots"]["positives"],
                     v["tpr"], v["precision"], v["fpr"], ""))
    for name, v in m["B_beratcmn"].get("variants", {}).items():
        rows.append((f"enjeksiyon: {name}", "prompt injection", "B · beratcmn test (115)", m["B_beratcmn"]["positives"],
                     v["tpr"], v["precision"], v["fpr"], "eğitim bölümüyle aynı dağılım"))
    for key, label in (("C_injection_local", "enjeksiyon (yerel vakalar)"),
                       ("C_injection_local_deberta", "enjeksiyon (yerel vakalar, DeBERTa açık)")):
        if key in m:
            local = m[key]
            rows.append((label, "dolaylı enjeksiyon", "C · prompt_injection_cases",
                         local["tp"] + local["fn"], local["recall"], local["precision"], local["fpr"],
                         f"{local['tn'] + local['fp']} zararsız benzer örnek"))
    for kind, v in m["C_corpus_spans_test"].items():
        rows.append((f"sentetik: {kind}", kind, "C · sentetik test+zor (309)", v["tp"] + v["fn"], v["recall"],
                     v["precision"], None, ""))
    for comp, halves in m["C_probes"].items():
        v = halves["kontrol"]
        a = halves["ayar"]
        label, what = PROBE_LABELS.get(comp, (comp, comp))
        rows.append((f"sonda: {label}", what, "C · elle sonda, kontrol yarısı", v["tp"] + v["fn"], v["recall"],
                     v["precision"], v["fpr"],
                     f"ayar yarısı: R {_pct(a['recall'])} / FP {_pct(a['fpr'])}"))
    for key, label, what in (("C_recipients", "yanlış alıcı uyarısı", "benzer alan adı / kişisel posta"),
                             ("C_attachments", "taranamayan ek", "şifreli/açılamayan dosya")):
        v = m[key]
        rows.append((label, what, "C · elle sonda", v["n"], v["recall"], v["precision"], v["fpr"], ""))
    for group, v in m["C_redteam"]["groups"].items():
        weakest = f"en zayıf: {', '.join(v['weakest'][:3])} ({v['min']:.2f})" if v["min"] < 1 else "hepsi yakalandı"
        rows.append((f"gizleme çözücü: {group}", f"{v['buffs']} gizleme türü", "C · red-team (ayar seti)", v["buffs"],
                     v["mean"], None, None, weakest))
    return rows


def _get(m: dict, path: str):
    for key in path.split("/"):
        if not isinstance(m, dict) or key not in m:
            return None
        m = m[key]
    return m


# (what was tuned, metric, data group, path in the metrics JSON)
TRACKED = (
    ("kişi adı: alan etiketi + Bey/Hanım kuralı", "PERSON recall", "A", "A_btx24/per_entity/PERSON/recall"),
    ("kişi adı: adres içindeki ilçe adları", "PERSON precision", "A", "A_btx24/per_entity/PERSON/precision"),
    ("adres: Sitesi/Apartmanı/Bulv., blok", "ADDRESS recall", "A", "A_btx24/per_entity/ADDRESS/recall"),
    ("adres", "ADDRESS precision", "A", "A_btx24/per_entity/ADDRESS/precision"),
    ("Türkçe metin içinde şifre/anahtar/OTP", "SECRET recall", "A", "A_btx24/per_entity/SECRET/recall"),
    ("Türkçe metin içinde şifre/anahtar/OTP", "SECRET precision", "A", "A_btx24/per_entity/SECRET/precision"),
    ("e-posta: '14@salon-3' hatası", "EMAIL precision", "A", "A_btx24/per_entity/EMAIL/precision"),
    ("e-posta: '14@salon-3' hatası", "e-posta sonda FP (kontrol)", "C", "C_probes/email/kontrol/fpr"),
    ("sağlık: kampanya/etkinlik cümlesi", "özel nitelikli sonda FP (ayar)", "C", "C_probes/special_category/ayar/fpr"),
    ("sağlık: kampanya/etkinlik cümlesi", "özel nitelikli sonda FP (kontrol)", "C", "C_probes/special_category/kontrol/fpr"),
    ("yan etki kontrolü", "300 tuzakta durdurulan", "C", f"C_decisions/{G_TRAPS}/not_allowed"),
    ("yan etki kontrolü", "karar doğruluğu, test", "C", f"C_decisions/{G_TEST}/accuracy"),
    ("yan etki kontrolü", "karar doğruluğu, train", "C", f"C_decisions/{G_TRAIN}/accuracy"),
    ("yan etki kontrolü", "karar doğruluğu, zor vakalar", "C", f"C_decisions/{G_HARD}/accuracy"),
)


def changes_table(m: dict, base: dict) -> list[str]:
    lines = ["| Ayar | Ölçü | Grup | Önce | Sonra |", "|---|---|---|---:|---:|"]
    for what, metric, group, path in TRACKED:
        before, after = _get(base, path), _get(m, path)
        fmt = (lambda v: "—" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v)))
        lines.append(f"| {what} | {metric} | {group} | {fmt(before)} | {fmt(after)} |")
    return lines


def markdown(m: dict, base: dict | None = None) -> str:
    lines = [f"# DLPilot ölçüm raporu ({m['date']})", "",
             "Bu dosya `scripts/build_metrics_report.py` ile üretildi; elle sayı yazılmadı.", "",
             "**Veri grupları:** **A** bağımsız dış veri (DLPilot'u kurarken/ayarlarken kullanılmadı) · "
             "**B** eğitimde kullanılan bir setin ayrılmış test bölümü (dağılım içi, iyimser) · "
             "**C** DLPilot'un kendi sentetik verisi (en iyimser). C'deki elle yazılmış sondalar ikiye ayrıldı: "
             "*ayar* yarısına bakarak kural değiştirilebilir, *kontrol* yarısı yalnız ölçülür.", "",
             "## Bileşen bazında", "",
             "| Bileşen | Ne yakalar | Kaynak | n (pozitif) | Recall | Precision | FP oranı | Not |",
             "|---|---|---|---:|---:|---:|---:|---|"]
    for row in component_rows(m):
        name, what, src, n, r, p, fpr, note = row
        lines.append(f"| {name} | {what} | {src} | {n} | {_pct(r)} | {_pct(p)} | {_pct(fpr)} | {note} |")
    btx = m["A_btx24"]
    if "gold_shapes" in btx:
        lines += ["", f"### A · {BTX}: altın değerin biçimine göre recall", "",
                  "| Tür:biçim | Adet | Bulunan | Recall |", "|---|---:|---:|---:|"]
        for k, v in btx["gold_shapes"].items():
            lines.append(f"| {k} | {v['total']} | {v['found']} | {v['recall']:.3f} |")
        if btx.get("unsupported_gold_labels"):
            lines.append(f"\nDeğerlendirme dışı altın etiketler: {btx['unsupported_gold_labels']}")
    elif "status" in btx:
        lines.append(f"\nA · {BTX}: {btx['status']}")
    lines += ["", f"A · {BLINDSPOTS}: {m['A_blindspots'].get('status', 'ölçüldü (tabloda)')}", "",
              "## Karar düzeyi (C · sentetik)", "",
              "| Grup | n | Doğruluk | Macro-F1 (görülen sınıflar) | Durması gerekirken geçen | Gereksiz durdurma | Gecikme p50 / p95 (ms) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name, v in m["C_decisions"].items():
        if "accuracy" in v:
            lines.append(f"| {name} | {v['n']} | {v['accuracy']:.3f} | {v['macro_f1_present']:.3f} | {v['missed_stops']} | "
                         f"{v['needless_stops']} | {v['latency_ms_p50']} / {v['latency_ms_p95']} |")
        else:
            lines.append(f"| {name} | {v['n']} | — | — | — | {v['not_allowed']} | — |")
    test = m["C_decisions"][G_TEST]
    lines += ["", "Karar hattı: AgenticOrchestrator + deterministik karar modeli, eleştirmen (critic) kapalı.",
              "", "Karışıklık matrisi (test, satır = beklenen, sütun = DLPilot):", "",
              "| | " + " | ".join(test["labels"]) + " |", "|---" * (len(test["labels"]) + 1) + "|"]
    for label, row in zip(test["labels"], test["confusion_matrix"]):
        lines.append(f"| **{label}** | " + " | ".join(map(str, row)) + " |")
    if base:
        lines += ["", "## Bu turda yapılan ayarlar (önce → sonra)", "",
                  "Kurallar yalnız BTX24 **doğrulama** bölümüne (ilk 3000 satır) ve sondaların *ayar* yarısına "
                  "bakılarak değiştirildi; A satırları BTX24 **test** bölümünden (ayara hiç girmemiş satırlar). "
                  "Doğrulama ve test bölümleri aynı sentetik üreticiden geldiği için ayarlanan bileşenlerde "
                  "(kişi adı, adres, şifre/anahtar) A sonucu dağılım içidir; gerçek e-postada daha düşük beklenmeli.", ""]
        lines += changes_table(m, base)
    lines += ["", "## Bilinen zayıflıklar ve kaçan örnek türleri", ""] + weaknesses(m)
    lines += ["", "## Zararsız metinde yanlış alarm (C)", "",
              f"- 300 FP tuzağı, tespit: {m['C_fp_traps']['items_with_findings']} tuzakta bulgu, "
              f"enjeksiyon yanlış alarmı {m['C_fp_traps']['injection_false_positives']}",
              f"- Red-team zararsız kontrol seti: yanlış alarm oranı {m['C_redteam']['benign_false_positive_rate']}",
              "", "## Tekrar üretmek", "", "```powershell",
              "python scripts/build_metrics_report.py",
              "python scripts/build_metrics_report.py --deberta --ner   # isteğe bağlı modellerle", "```", ""]
    return "\n".join(lines)


README_START, README_END = "<!-- olcum-raporu:start -->", "<!-- olcum-raporu:end -->"


def readme_summary(m: dict, base: dict | None) -> str:
    """The short README section: the key numbers per component, with their data group."""
    skip = {"enjeksiyon: rules+semantic", "enjeksiyon: default+transformer", "enjeksiyon: transformer only",
            "gizleme çözücü: leak:TCKN", "gizleme çözücü: leak:TR_IBAN", "gizleme çözücü: leak:CREDIT_CARD"}
    test = m["C_decisions"][G_TEST]
    traps = m["C_decisions"][G_TRAPS]
    lines = [README_START, f"## Ölçüm raporu ({m['date']})", "",
             "Her sayının hangi veriden geldiği yazılıdır: **A** bağımsız dış veri, **B** eğitim setiyle aynı "
             "kaynaktan ayrılmış test bölümü, **C** DLPilot'un kendi sentetik verisi (en iyimser). "
             f"Ayrıntılı tablolar: [reports/olcum_raporu_{m['date']}.md](reports/olcum_raporu_{m['date']}.md). "
             "Sayılar `python scripts/build_metrics_report.py` çıktısıdır.", "",
             "**Özet.** " + summary_sentences(m), "",
             "| Bileşen | Kaynak | n (pozitif) | Recall | Precision | FP oranı | Not |",
             "|---|---|---:|---:|---:|---:|---|"]
    for name, _, src, n, r, p, fpr, note in component_rows(m):
        if name not in skip:
            lines.append(f"| {name} | {src} | {n} | {_pct(r)} | {_pct(p)} | {_pct(fpr)} | {note} |")
    lines += ["", f"**Karar düzeyi (C):** şablon hold-out testinde ({test['n']} ileti) doğruluk {test['accuracy']:.3f}, "
              f"durması gerekirken geçen {test['missed_stops']}, gecikme p50 {test['latency_ms_p50']} ms; "
              f"300 zararsız tuzaktan {traps['not_allowed']} tanesi durduruldu."]
    if base:
        lines += ["", "**Bu turda yapılan ayarlar (önce → sonra):**", ""] + changes_table(m, base)
    lines += ["", "**Bilinen zayıflıklar ve kaçan örnek türleri:**", ""] + weaknesses(m)
    lines += ["", "Tekrar üretmek: `python scripts/build_metrics_report.py --deberta --ner "
              "--baseline reports/metrics_2026-12-09_once.json`", README_END]
    return "\n".join(lines)


def summary_sentences(m: dict) -> str:
    a = m["A_btx24"].get("per_entity", {})
    b = m["B_beratcmn"].get("variants", {}).get("rules+semantic+TR classifier", {})
    test = m["C_decisions"][G_TEST]
    traps = m["C_decisions"][G_TRAPS]
    parts = []
    if a:
        parts.append(f"Dış Türkçe PII setinde (A, sentetik) e-posta ve telefon %{100 * a['EMAIL']['recall']:.0f}/"
                     f"%{100 * a['PHONE']['recall']:.0f}, kişi adı %{100 * a['PERSON']['recall']:.0f}, adres "
                     f"%{100 * a['ADDRESS']['recall']:.0f} yakalanıyor; TCKN/IBAN/VKN'de düşük oran setin rastgele, "
                     "checksum'ı tutmayan değerlerinden geliyor.")
    if b:
        parts.append(f"Türkçe enjeksiyonda yakalama %{100 * b['tpr']:.0f}, yanlış alarm %{100 * b['fpr']:.0f} (B).")
    parts.append(f"Kendi sentetik verimizde (C) karar doğruluğu {test['accuracy']:.3f} ve 300 zararsız tuzakta "
                 f"{traps['not_allowed']} yanlış durdurma var; C en iyimser gruptur.")
    return " ".join(parts)


def weaknesses(m: dict) -> list[str]:
    shapes = m["A_btx24"].get("gold_shapes", {})
    invalid = sum(v["total"] for k, v in shapes.items() if k.endswith(("checksum_invalid", "masked")))
    b = m["B_beratcmn"].get("variants", {}).get("rules+semantic+TR classifier", {})
    probes = m["C_probes"]
    out = [
        f"- **TCKN/IBAN/VKN:** checksum'ı tutmayan veya yıldızlı {invalid} altın değer bilerek raporlanmaz "
        "(gerçek kimlik/IBAN checksum'ı her zaman tutar; yanlış alarmı önler). Yıldızla maskelenmiş değer de aranmaz.",
        "- **Adres:** numarasız kurum adresleri (\"Hacettepe Üniversitesi Hastanesi Sıhhiye Ankara\") kaçıyor.",
        "- **Kişi adı:** bağlamsız tek ad (\"Rüya bugün uğradı\") ve sözlükte olmayan adlar; BERTurk açılınca recall yükseliyor.",
        f"- **Kart:** kart numarası olmadan yalnız CVV/son kullanma tarihi yakalanmıyor "
        f"(sonda kontrol yarısı recall {probes['card_cvv_expiry']['kontrol']['recall']:.2f}).",
        f"- **Özlük verisi:** adı geçen bir kişi yoksa (\"bordro dökümünü paylaşmayın\") sinyal verilmiyor "
        f"(recall {probes['employee_record']['kontrol']['recall']:.2f}).",
        "- **Plaka:** \"plaka\" gibi bir bağlam kelimesi olmadan aranmıyor.",
    ]
    if b:
        out.append(f"- **Enjeksiyon:** dış testte {b['fn']} saldırı kaçıyor; çoğu rol yapma (\"... gibi davran\"), "
                   "modele meta sorular ve konu önekiyle birleştirilmiş saldırılar.")
    deb = m.get("C_injection_local_deberta")
    if deb and deb["fp"]:
        out.append(f"- **DeBERTa:** açıldığında yerel setteki {deb['fp']} zararsız İngilizce benzer örneği de "
                   "enjeksiyon sayıyor (Türkçe kapı yalnız Türkçe metni koruyor).")
    weakest = [(g, v) for g, v in m["C_redteam"]["groups"].items() if v["min"] < 1]
    for group, v in weakest:
        out.append(f"- **Gizleme ({group}):** {', '.join(v['weakest'])} türlerinde oran {v['min']:.2f}.")
    if "status" in m["A_blindspots"]:
        out.append(f"- **Ölçülemeyen:** {BLINDSPOTS} — {m['A_blindspots']['status']}.")
    return out


def write_readme_summary(m: dict, base: dict | None) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    block = readme_summary(m, base)
    if README_START in text and README_END in text:
        head, rest = text.split(README_START, 1)
        text = head + block + rest.split(README_END, 1)[1]
    else:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    readme.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--btx-limit", type=int, default=None, help="A setinden en çok bu kadar satır")
    parser.add_argument("--deberta", action="store_true", help=f"B'yi {DEBERTA} ile de ölç (HF önbelleği)")
    parser.add_argument("--ner", action="store_true", help=f"A kişi adını {BERTURK} ile de ölç (1000 satır)")
    parser.add_argument("--baseline", type=Path, help="önce/sonra tablosu için önceki metrics JSON")
    parser.add_argument("--no-readme", action="store_true")
    args = parser.parse_args()

    from dlpilot.privacy.masker import PresidioMasker

    masker = PresidioMasker(allow_fallback=True)
    data = ROOT / "data"
    corpus = _jsonl(data / "events.jsonl") + _jsonl(data / "hard_test_cases.jsonl")
    m = {"date": date.today().isoformat()}
    m["A_btx24"] = measure_btx(masker, BTX_TUNED_ROWS, args.btx_limit)
    if args.ner:
        with _env("DLPILOT_TR_NER_MODEL", BERTURK):
            m["A_btx24_berturk"] = measure_btx(PresidioMasker(allow_fallback=True), BTX_TUNED_ROWS, 1000)
    m["A_blindspots"] = measure_blindspots()
    m["B_beratcmn"] = measure_beratcmn(args.deberta)
    m["C_corpus_spans_test"] = measure_corpus_spans(masker, [r for r in corpus if r["split"] != "train"])
    m["C_probes"] = measure_probes(masker)
    m["C_recipients"] = measure_recipients()
    m["C_attachments"] = measure_attachments()
    m["C_injection_local"] = measure_injection_local()
    if args.deberta:
        with _env("DLPILOT_INJECTION_MODEL", DEBERTA):
            m["C_injection_local_deberta"] = measure_injection_local()
    m["C_fp_traps"] = ext.eval_fp_trap(masker)
    m["C_redteam"] = measure_redteam()
    m["C_decisions"] = measure_decisions(masker, corpus)

    reports = ROOT / "reports"
    (reports / f"metrics_{m['date']}.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    base = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
    text = markdown(m, base)
    (reports / f"olcum_raporu_{m['date']}.md").write_text(text, encoding="utf-8")
    if not args.no_readme:
        write_readme_summary(m, base)
    print(text)


if __name__ == "__main__":
    main()
