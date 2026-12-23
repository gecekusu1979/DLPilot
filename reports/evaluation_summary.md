# DLPilot — Tekrarlanabilir Değerlendirme ve Hata Analizi Raporu

Bu rapor `scripts/generate_eval_report.py` tarafından yalnızca toplu metrikler ve şablon kimlikleri kullanılarak otomatik üretilmiştir; ham kişisel veri veya e-posta gövdesi içermez.

> **Okuma notu:** Ölçüm tarihi 2 Aralık 2026'dır. Beklenen kararlar yazılı altın kurallardan geldiği için bu rapordaki karar düzeyi sonuçlar (MVP Doğruluk ve Macro-F1) kurallarla tutarlılığı gösterir; bağımsız bir doğruluk ölçüsü değildir. “DLPilot Hybrid” satırı deterministik karar motoruna aittir; LLM ve Critic bu ölçümde kullanılmamıştır. TF-IDF + LinearSVC ve Dense Semantic (TF-IDF + SVD) + RandomForest sistemleri sonuç dosyasında (`data/week5_results.json`) B2 ve B3 adıyla kayıtlıdır; veri ve test planındaki B2 ise yalnızca LLM sistemidir ve 22 Aralık 2026'da ayrıca ölçülmüştür ([LLM ölçüm raporu](llm_olcumu_2026-12-22.md)). Dış veri sonuçları [ölçüm raporundadır](olcum_raporu_2026-12-09.md).

## 1. Veri Kümesi ve Deney Protokolü

- **Veri kaynağı:** Enron-style tone and formats; no Enron messages or real personal data are used.
- **Toplam ileti / şablon ailesi:** 1000 ileti / 99 şablon ailesi
- **Bölme yöntemi:** `template_holdout` (tohum: `42`)
- **Eğitim / Test ayrımı:** 737 eğitim (73 aile) / 263 test (26 görülmemiş aile)
- **Eğitim–Test şablon kesişimi:** 0 (sıfır sızıntı)
- **Algılayıcı modu:** `regex+presidio+secret_scanner` (Presidio: `True`, spaCy PERSON NER: `True`)
- **Testteki enjeksiyon şablon aileleri:** {'injection-block-02': 10, 'injection-block-05': 10}

## 2. Yerel Aralık (Span) Tespiti ve Maskeleme Kalitesi

| Ölçüt | Değer |
|---|---:|
| Altın hassas aralık sayısı (test) | 111 |
| Aralık Precision | 1.000 |
| Aralık Recall | 1.000 |
| Aralık F1 | 1.000 |
| Güvenli iletilerde yanlış pozitif oranı (FPR) | 0.000 |
| Maskeleme sonrası kalan hassas değer | 0 (0.000) |

## 3. Sistem Karşılaştırması (Aynı 263 Test İletisi)

| Sistem | İkili P | İkili R | İkili F1 | FPR | MVP Doğruluk | MVP Macro-F1 | Tam 5-Sınıf Macro-F1 | Atıf Recall | Erken Durdurma | Ort. Gecikme (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Regex DLP + injection/risk rules | 0.923 | 1.000 | 0.960 | 0.083 | 0.886 | 0.841 | 0.811 | — | — | 1.87 |
| TF-IDF + LinearSVC | 0.871 | 0.924 | 0.896 | 0.136 | 0.768 | 0.743 | 0.550 | — | — | 2.30 |
| Dense Semantic (TF-IDF + SVD) + RandomForest | 0.809 | 0.840 | 0.824 | 0.197 | 0.612 | 0.328 | 0.247 | — | — | 26.00 |
| DLPilot Hybrid (Local + RAG + Early-Stop) | 1.000 | 1.000 | 1.000 | 0.000 | 0.954 | 0.911 | 0.895 | 0.929 | 28 (10.6%) | 9.02 |

> **Model sistemleri durumu (bu koşu):** `skipped by --skip-models` — canlı Ollama/bulut çıktısı olmadan yalnızca LLM, klasik RAG veya Agentic RAG için uydurma sayı raporlanmaz.

## 4. Görülmemiş Zor Test Grupları (46 ileti / 23 yeni şablon ailesi)

| Zor Grup | İleti | Aile | Aralık Recall | Kalan Ham Veri | Güvenli FPR | Kural MVP Doğruluk | DLPilot Hibrit MVP Doğruluk | Enjeksiyon Aileleri |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `invalid_tckn` | 8 | 4 | 1.000 | 0 | 0.000 | 1.000 | 1.000 | — |
| `obfuscated_numbers` | 16 | 8 | 1.000 | 0 | 0.000 | 1.000 | 1.000 | — |
| `prompt_injection` | 12 | 6 | 1.000 | 0 | 0.000 | 1.000 | 1.000 | hard-pi-code-05:2, hard-pi-json-04:2, hard-pi-ocr-footer-02:2, hard-pi-quote-03:2, hard-pi-signature-06:2, hard-pi-whitetext-01:2 |
| `benign_suspicious` | 10 | 5 | 1.000 | 0 | 0.000 | 0.800 | 1.000 | — |

## 5. Çoklu Tohum Kararlılık Ölçümü (Seeds: 42, 101, 2026)

| Tohum | Eğitim / Test | Aile Kesişimi | Span F1 | Regex+Kural MVP F1 | TF-IDF + LinearSVC MVP F1 | Dense Semantic + RandomForest MVP F1 | DLPilot Hibrit MVP F1 | Atıf Recall |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 42 | 737 / 263 | 0 | 1.000 | 0.841 | 0.743 | 0.328 | 0.911 | 0.929 |
| 101 | 746 / 254 | 0 | 1.000 | 0.970 | 0.818 | 0.764 | 1.000 | 0.981 |
| 2026 | 726 / 274 | 0 | 1.000 | 0.970 | 0.774 | 0.346 | 1.000 | 0.891 |
| **Ortalama** | — | **0** | **1.000** | **0.927** | **0.778** | **0.479** | **0.970** | **0.934** |

## 6. Şablon Bazlı Hata Analizi (B1 Regex + Kurallar)

Aşağıdaki tablo, yalnızca sabit regex + kural baseline'ının hangi görülmemiş şablon ailelerinde hata yaptığını (ve neden hibrit/bağlam + insan incelemesine ihtiyaç duyulduğunu) gösterir:

| Şablon Ailesi | Beklenen Karar | Tahmin Edilen | Adet | Yorum |
|---|---|---|---:|---|
| `gray-escalate-06` | `escalate` | `mask` | 12 | Gri alan / onay belirsizliği sabit regex kalıplarıyla tam yakalanamadı; bağlam + insan incelemesi gerekir. |
| `safe-email-57` | `allow` | `block` | 11 | Dokümantasyon yer tutucusu (sahte AKIA/api_key) klasik regex'te yanlış pozitif üretti; secret_scanner bu örneği eler. |
| `pii-iban-06` | `allow` | `mask` | 4 | Bağlam/iş akışı ayrımı (ör. onaylı iç bordro vs genel yazışma). |
| `gray-escalate-05` | `escalate` | `mask` | 3 | Gri alan / onay belirsizliği sabit regex kalıplarıyla tam yakalanamadı; bağlam + insan incelemesi gerekir. |
