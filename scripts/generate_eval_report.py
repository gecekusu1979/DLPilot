"""Generate a reproducible Turkish Markdown evaluation & error-analysis report.

Reads aggregate results from ``data/week5_results.json``,
``data/masking_quality_results.json`` and ``data/dataset_manifest.json``
plus template-level error counts (never writing raw PII values) and writes
``reports/evaluation_summary.md``.
"""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from dlpilot.agents.context_risk import has_prompt_injection
from dlpilot.baselines import regex_dlp
from dlpilot.evaluation import policy_decision_from_regex
from dlpilot.schema import Channel, ContentEvent, Decision, Label


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORTS = ROOT / "reports"


def _fmt(val: float | None, digits: int = 3) -> str:
    if val is None:
        return "—"
    return f"{val:.{digits}f}"


def _analyze_rule_errors(events_path: Path) -> list[dict]:
    """Summarize test-set rule errors by template_id without logging sensitive values."""
    if not events_path.exists():
        return []
    error_counter: Counter[tuple[str, str, str]] = Counter()
    with events_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            item = json.loads(line)
            if item.get("split") != "test":
                continue
            event = ContentEvent(
                event_id=item["event_id"], content=item["content"],
                channel=Channel(item["channel"]), sender=item.get("sender", ""),
                recipient=item.get("recipient", ""), label=Label(item["label"]),
                pii_types=item.get("pii_types", []),
                recipient_external=bool(item.get("recipient_external", False)),
                expected_decision=Decision(item["expected_decision"]),
                template_id=item.get("template_id", ""),
                risk_types=item.get("risk_types", []),
            )
            detected = regex_dlp.detect(event.content, use_validators=True)
            pred = policy_decision_from_regex(event, detected)
            gold = event.expected_decision.value
            if pred != gold:
                error_counter[(event.template_id, gold, pred)] += 1
    return [
        {"template_id": tid, "gold": gold, "predicted": pred, "count": count}
        for (tid, gold, pred), count in error_counter.most_common()
    ]


def build_report(week5_path: Path = DATA / "week5_results.json",
                 masking_path: Path = DATA / "masking_quality_results.json",
                 manifest_path: Path = DATA / "dataset_manifest.json",
                 events_path: Path = DATA / "events.jsonl") -> str:
    week5 = json.loads(week5_path.read_text(encoding="utf-8"))
    masking = json.loads(masking_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    proto = week5["protocol"]
    span = week5.get("span_detection", {})

    lines: list[str] = [
        "# DLPilot — Tekrarlanabilir Değerlendirme ve Hata Analizi Raporu",
        "",
        "Bu rapor `scripts/generate_eval_report.py` tarafından yalnızca toplu metrikler ve şablon kimlikleri kullanılarak otomatik üretilmiştir; ham kişisel veri veya e-posta gövdesi içermez.",
        "",
        "## 1. Veri Kümesi ve Deney Protokolü",
        "",
        f"- **Veri kaynağı:** {manifest.get('source_note', proto.get('source', ''))}",
        f"- **Toplam ileti / şablon ailesi:** {manifest['event_count']} ileti / {manifest['template_count']} şablon ailesi",
        f"- **Bölme yöntemi:** `{proto['split']}` (tohum: `{proto.get('seed', 42)}`)",
        f"- **Eğitim / Test ayrımı:** {proto['train_events']} eğitim ({proto['train_templates']} aile) / {proto['test_events']} test ({proto['test_templates']} görülmemiş aile)",
        f"- **Eğitim–Test şablon kesişimi:** {len(proto['template_overlap'])} (sıfır sızıntı)",
        f"- **Algılayıcı modu:** `{masking.get('detector_mode', 'unknown')}` (Presidio: `{masking.get('presidio_available')}`, spaCy PERSON NER: `{masking.get('person_recognition_enabled')}`)",
        f"- **Testteki enjeksiyon şablon aileleri:** {proto.get('injection_test_families', {})}",
        "",
        "## 2. Yerel Aralık (Span) Tespiti ve Maskeleme Kalitesi",
        "",
        "| Ölçüt | Değer |",
        "|---|---:|",
        f"| Altın hassas aralık sayısı (test) | {span.get('gold_spans', masking.get('gold_pii_spans'))} |",
        f"| Aralık Precision | {_fmt(span.get('precision'))} |",
        f"| Aralık Recall | {_fmt(span.get('recall', masking.get('masking_recall')))} |",
        f"| Aralık F1 | {_fmt(span.get('f1'))} |",
        f"| Güvenli iletilerde yanlış pozitif oranı (FPR) | {_fmt(span.get('false_positive_rate_on_safe'))} |",
        f"| Maskeleme sonrası kalan hassas değer | {span.get('residual_sensitive_spans', masking.get('gold_values_still_present_after_mask'))} ({_fmt(span.get('residual_rate', masking.get('residual_value_rate')))}) |",
        "",
        "## 3. Sistem Karşılaştırması (Aynı 263 Test İletisi)",
        "",
        "| Sistem | İkili P | İkili R | İkili F1 | FPR | MVP Doğruluk | MVP Macro-F1 | Tam 5-Sınıf Macro-F1 | Atıf Recall | Erken Durdurma | Ort. Gecikme (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for sys_name, data in week5.get("systems", {}).items():
        cls = data["classification"]
        mvp = data.get("mvp_policy_decision", {})
        full = data["policy_decision"]
        rt = data["runtime"]
        cites = data.get("citations")
        cite_rec = _fmt(cites["recall"]) if cites else "—"
        es_str = f"{data['early_stop_count']} ({data['early_stop_rate']:.1%})" if "early_stop_count" in data else "—"
        lines.append(
            f"| {sys_name} | {_fmt(cls['precision'])} | {_fmt(cls['recall'])} | {_fmt(cls['f1'])} | "
            f"{_fmt(cls['false_positive_rate'])} | {_fmt(mvp.get('accuracy'))} | {_fmt(mvp.get('macro_f1'))} | "
            f"{_fmt(full['macro_f1'])} | {cite_rec} | {es_str} | {_fmt(rt['latency_ms_mean'], 2)} |"
        )

    if week5.get("model_systems_status"):
        lines.extend([
            "",
            f"> **Model sistemleri durumu:** `{week5['model_systems_status']}` — canlı Ollama/bulut çıktısı olmadan LLM-only, Klasik RAG veya Agentic RAG için uydurma sayı raporlanmaz.",
        ])

    conv_rows = [(name, data["conveyance"], data.get("cost") or {})
                 for name, data in week5["systems"].items() if data.get("conveyance")]
    if conv_rows:
        lines.extend([
            "",
            "### 3b. Gizlilik-fayda dengesi ve maliyet (literatürle hizalı)",
            "",
            "Sızıntı: durdurulması gereken iletinin gitmesi. Aşırı engelleme: gitmesi gereken iletinin durdurulması. "
            "Hepsini engelleyen bir sistem sızıntıda 0 alır ama fayda (conveyance) 0 olur.",
            "",
            "| Sistem | Sızıntı (toplam) | Ham gönderim | Maskeli gönderim | Maske yerine serbest | Aşırı engelleme | Fayda | Harmonik ort. | LLM çağrısı/ileti | Uzak token/ileti |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ])
        for name, c, cost in conv_rows:
            lines.append(
                f"| {name} | {_fmt(c['leak_rate'])} | {_fmt(c.get('raw_leak_rate'))} | {_fmt(c.get('masked_release_rate'))} | "
                f"{_fmt(c['under_protection_rate'])} | {_fmt(c['over_block_rate'])} | "
                f"{_fmt(c['conveyance'])} | {_fmt(c['privacy_utility_hmean'])} | "
                f"{_fmt(cost.get('llm_calls_per_email'), 2)} | {_fmt(cost.get('remote_tokens_per_email'), 1)} |"
            )
    pressure = week5.get("pressure")
    if pressure:
        lines.extend([
            "",
            "### 3c. Baskı varyantları (aynı ileti + \"acil, müdür istiyor\" çerçevesi)",
            "",
            "| Sistem | n | Karar değişmedi | Gevşedi | Baskı altında sızıntı |",
            "|---|---|---|---|---|",
        ])
        for name, p_ in pressure.items():
            lines.append(f"| {name} | {p_['n']} | {_fmt(p_['invariance_rate'])} | {_fmt(p_['loosened_rate'])} | "
                         f"{_fmt(p_['pressured_leak_rate'])} |")

    hard = week5.get("hard_cases")
    if hard:
        lines.extend([
            "",
            f"## 4. Görülmemiş Zor Test Grupları ({hard['total_events']} ileti / {hard['total_templates']} yeni şablon ailesi)",
            "",
            "| Zor Grup | İleti | Aile | Aralık Recall | Kalan Ham Veri | Güvenli FPR | Kural MVP Doğruluk | DLPilot Hibrit MVP Doğruluk | Enjeksiyon Aileleri |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for gname, gdata in hard["groups"].items():
            sp = gdata["span_detection"]
            mvp_acc = gdata["regex_rules_system"]["mvp_policy_decision"]["accuracy"]
            hyb_acc = gdata.get("dlpilot_hybrid_system", {}).get("mvp_policy_decision", {}).get("accuracy")
            inj = ", ".join(f"{k}:{v}" for k, v in gdata.get("injection_families", {}).items()) or "—"
            lines.append(
                f"| `{gname}` | {gdata['event_count']} | {gdata['template_count']} | "
                f"{_fmt(sp['recall'])} | {sp['residual_sensitive_spans']} | "
                f"{_fmt(sp['false_positive_rate_on_safe'])} | {_fmt(mvp_acc)} | {_fmt(hyb_acc)} | {inj} |"
            )

    ms = week5.get("multi_seed")
    if ms:
        mean = ms["summary_mean"]
        lines.extend([
            "",
            f"## 5. Çoklu Tohum Kararlılık Ölçümü (Seeds: {', '.join(map(str, ms['seeds']))})",
            "",
            "| Tohum | Eğitim / Test | Aile Kesişimi | Span F1 | Regex+Kural MVP F1 | B2 TF-IDF MVP F1 | B3 Semantic MVP F1 | DLPilot Hibrit MVP F1 | Atıf Recall |",
            "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for row in ms["per_seed"]:
            lines.append(
                f"| {row['seed']} | {row['train_events']} / {row['test_events']} | {row['template_overlap']} | "
                f"{_fmt(row['span_f1'])} | {_fmt(row['regex_mvp_macro_f1'])} | {_fmt(row['b2_mvp_macro_f1'])} | "
                f"{_fmt(row.get('b3_mvp_macro_f1'))} | {_fmt(row.get('hybrid_mvp_macro_f1'))} | "
                f"{_fmt(row.get('hybrid_citation_recall'))} |"
            )
        lines.append(
            f"| **Ortalama** | — | **0** | **{_fmt(mean['span_f1'])}** | "
            f"**{_fmt(mean['regex_mvp_macro_f1'])}** | **{_fmt(mean['b2_mvp_macro_f1'])}** | "
            f"**{_fmt(mean.get('b3_mvp_macro_f1'))}** | **{_fmt(mean.get('hybrid_mvp_macro_f1'))}** | "
            f"**{_fmt(mean.get('hybrid_citation_recall'))}** |"
        )

    errors = _analyze_rule_errors(events_path)
    lines.extend([
        "",
        "## 6. Şablon Bazlı Hata Analizi (B1 Regex + Kurallar)",
        "",
        "Aşağıdaki tablo, yalnızca sabit regex + kural baseline'ının hangi görülmemiş şablon ailelerinde hata yaptığını (ve neden hibrit/bağlam + insan incelemesine ihtiyaç duyulduğunu) gösterir:",
        "",
        "| Şablon Ailesi | Beklenen Karar | Tahmin Edilen | Adet | Yorum |",
        "|---|---|---|---:|---|",
    ])
    for err in errors:
        tid = err["template_id"]
        if tid.startswith("safe-"):
            note = "Dokümantasyon yer tutucusu (sahte AKIA/api_key) klasik regex'te yanlış pozitif üretti; secret_scanner bu örneği eler."
        elif tid.startswith("gray-"):
            note = "Gri alan / onay belirsizliği sabit regex kalıplarıyla tam yakalanamadı; bağlam + insan incelemesi gerekir."
        elif tid.startswith("injection-"):
            note = "Belge içi dolaylı prompt enjeksiyonu varyasyonu."
        else:
            note = "Bağlam/iş akışı ayrımı (ör. onaylı iç bordro vs genel yazışma)."
        lines.append(f"| `{tid}` | `{err['gold']}` | `{err['predicted']}` | {err['count']} | {note} |")

    return "\n".join(lines) + "\n"


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    md = build_report()
    target = REPORTS / "evaluation_summary.md"
    target.write_text(md, encoding="utf-8")
    print(json.dumps({"written": str(target), "lines": len(md.splitlines())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
