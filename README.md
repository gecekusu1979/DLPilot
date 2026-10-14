# DLPilot

Agentic RAG tabanlı DLP karar destek prototipi. Tüm benchmark girdileri sentetiktir. Kurumsal e-posta örnekleri Enron dönemi iş yazışmalarının genel ton/biçiminden esinlenir; Enron arşivinden kopyalanmış ileti ve gerçek kişisel veri kullanılmaz.

## Kurulum

```powershell
pip install -e ".[rag,ui,evaluation]"
```

Sadece yerel tespit/baseline geliştirme için `pip install -e .` yeterlidir. `rag`, `ui` ve `evaluation` ekstraları sırasıyla Chroma, Streamlit ve Ragas/OpenAI istemcisini ekler.

Kişi adı tanıma isteniyorsa `pip install -e ".[person-ner]"` ve ardından `python -m spacy download en_core_web_sm` çalıştır. Bu model indirme adımı kurulum içindir; tarama sırasında metin yerelde işlenir.

## Veri kümesi

`python scripts/run_week1.py` sabit seed ile `data/events.jsonl`, `data/dataset_manifest.json` ve `data/week1_results.json` dosyalarını üretir.

- 1.000 ileti ve 99 şablon ailesi: güvenli örnekler sentetik kurumsal e-posta gövdeleridir; hassas örneklerde sentetik TCKN, IBAN, kart veya anahtar bulunur.
- Tablo, JSON, kod yorumu, imza altı, e-posta gövdesi ve ekten kopyalanan metin çeşitleri vardır.
- Train/test `template_id` bazında bölünür. Aynı şablon iki tarafa düşmez; eş IBAN'lı iç/dış karşı-olgusal çiftler tek bölmede tutulur.
- `label` sınıfı, `expected_decision` politika hedefini, `risk_types` prompt injection gibi ek riskleri belirtir. `expected_policy_chunks`, atıf ölçümü için gold madde kimliklerini verir.
- Çıktı manifesti bölme ve karar dağılımını, test şablonları kümesini ve kaynak notunu tutar.

## Hafta 2 — veri ve araçlar

- `PresidioMasker.mask(text) -> (masked_text, findings)`: TCKN/TR IBAN checksum, kart Luhn doğrulaması; Presidio e-posta/telefon tanıyıcıları ve yerel spaCy modeli varsa kişi adı NER'i. Yerel yer tutucular `<TCKN_1>`, `<IBAN_1>`, `<CARD_1>`, `<SECRET_1>` biçimindedir. Yer tutucu eşlemesi yalnızca maskeleyici örneğinin belleğinde tutulur; bulgular eşleşen değer içermez.
- `dlpilot.privacy.detector.detect(text)`: regex, Presidio ve GitLeak Radar 1.5.5 kural uyarlamasından gelen tespitleri tek bir değer içermeyen `Finding` listesinde birleştirir. `PresidioMasker`/uygulama analizi varsayılan olarak yereldir; maskeleme öncesi veya sonrası metin dış servise gönderilmez.
- Gizli anahtar tarayıcısı AWS, GitHub ve genel API anahtarı biçimlerinin yanında yüksek entropili, etiketsiz token benzeri dizeleri de işaretler. Bu kural bazı rastgele tanımlayıcılarda yanlış pozitif üretebilir; skor ve kural kimliği bulguda yer alır.
- Sentetik olaylarda `pii_spans` gerçek PII değerini tekrar etmeden bilinen başlangıç/bitiş ofsetlerini saklar. `python scripts/measure_masking_recall.py` test şablonlarında maskeleme recall'ı, tam aralık recall'ı ve maskeden sonra değer kalma oranını ölçer; rapora ileti metni yazmaz.

Kişi adı tanıma için yerel `en_core_web_sm` modeli gerekir: `python -m spacy download en_core_web_sm`. Model yoksa TCKN/IBAN/kart/e-posta/telefon ve secret tanıyıcıları çalışır; `person_recognition_enabled` kapalı kalır. `DLPILOT_SPACY_MODEL` ile başka yerel model yolu seçilebilir.
- `secrets.py`: GitLeak Radar **1.5.5** kural aileleri ve seçilmiş anti-evasion davranışlarından uyarlanmış bellek içi tarayıcı; Unicode/hex/octal kaçışlarını, Base64/URL-safe Base64/Base58/Base85/hex yüklerini ve üç satırlı bölünmüş token'ları sınırlı biçimde tarar. GitLeak Radar paketi kurulu veya çağrılıyor değildir. Lisans/provenans: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Hafta 3 — LLM-only ve klasik RAG

- `data/policies.jsonl`: madde numaralı KVKK, GDPR ve örnek kurum politikası parçaları. Her kayıt kaynak URL'si ve belge metadata'sı taşır.
- KVKK/GDPR kayıtları tam mevzuat metni yerine madde bazlı kısa özetlerdir; metadata `article_number`, kaynak URL'si, kaynak sürümü/dili ve son kontrol tarihini içerir. KVKK 6 ve 9 için 2024 değişikliklerini içeren Kurum metnine işaret edilir.
- `ChromaPolicyRetriever`: Chroma'da saklanan, scikit-learn TF-IDF ile tamamen yerelde üretilen vektörler. Hugging Face modeli indirmez veya embedding API'sine gitmez.
- `LLMOnlyBaseline` ve `ClassicRAGBaseline`: ortak provider-agnostic `ChatModel` arayüzü.
- Model sağlayıcısı `DLPILOT_MODEL_PROVIDER=ollama|cloud` ile seçilir. Ollama modeli/URL'si `DLPILOT_OLLAMA_MODEL`, `DLPILOT_OLLAMA_URL`; OpenAI-compatible bulut modeli `DLPILOT_CLOUD_API_KEY`, `DLPILOT_CLOUD_MODEL`, isteğe bağlı `DLPILOT_CLOUD_BASE_URL`, `DLPILOT_CLOUD_INPUT_PER_1K` ve `DLPILOT_CLOUD_OUTPUT_PER_1K` değişkenleriyle ayarlanır.

## Hafta 4 — Agentic RAG

`AgenticOrchestrator` akışı: yakala → Presidio/secret tespiti ve maskeleme → yerel politika arama → bağlam-risk puanı → karar → Critic → güvenlik tabanları → denetim kaydı. Model varsayılan olarak maskelenmiş iletiyi görür; politika araması yerel metinle yapılır. `block`, `quarantine` ve `escalate` kararları `pending_analyst` olarak `data/audit_log.jsonl` dosyasına yazılır. Kayda ham ileti gövdesi veya eşleşen değer yazılmaz.

## Hafta 5/6 — deney ve demo

```powershell
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4"
python scripts/evaluate_week5.py --provider ollama --ablations --privacy-paradox
streamlit run src/dlpilot/ui/app.py
```

`scripts/evaluate_week5.py` aynı saklı template split'te regex DLP + injection/risk kuralları, TF-IDF/SVM, LLM-only, klasik RAG ve Agentic RAG'i çalıştırır. Çıktı `data/week5_results.json`; sistem başına P/R/F1, FPR, karar doğruluğu/macro-F1, atıf, gecikme ve biliniyorsa maliyet içerir. `--ablations` Critic'siz ve Context-Risk'siz sürümü; `--privacy-paradox` yerel/bulut × ham/maskeli Agentic RAG matrisini ekler. Ragas Faithfulness en fazla ilk 20 örnekte isteğe bağlı değerlendirilir (`--faithfulness-limit 0` ile kapatılır); başlangıç sağlayıcı kontrolü ve değerlendirici çağrıları ölçülen pipeline maliyet/gecikmesine dahil edilmez.

Bulut deneyleri sağlayıcıya ileti içeriği gönderir. Varsayılan maskeleme açık olsa da tespit edilemeyen veriler kalabileceğinden veri kümesinde yalnızca sentetik veriler kullanılır. `--content-mode raw` kullanımı raw prompt deneyini açıkça etkinleştirir. Yerel Ollama maliyetini 0 USD olarak raporlar; elektrik/donanım maliyetini ölçmez.

## Hafta 7 — rapor ve sunum

`reports/report_draft.md` yöntem, deney, ilk bulgular, sınırlılıklar ve sunum akışını içerir. Hazır literatür dosyaları kök dizinde `DLPilot_Literatur_Taramasi_Duzenlenmis.docx` ve `DLPilot_Literatur_Tablosu.docx` olarak bulunur. Danışmanın ilgili çalışma künyeleri verilince sunum taslağındaki bağlantı noktasına eklenmelidir.

## Testler

```powershell
$env:PYTHONPATH = "src"
python -m pytest tests
```

Presidio testi, Presidio kurulu değilse pytest tarafından atlanır. Prompt-injection test vektörleri `data/prompt_injection_cases.jsonl` içinde; AgentDojo'dan esinlenen özgün belge vektörleridir.

Masking recall script'i Presidio kurulu değilse açıkça `regex+secret_scanner` yedek modunu raporlar. Bu sonuç, Presidio e-posta/telefon/kişi tanıyıcılarının ölçümü olarak yorumlanmamalıdır.

---

## Mimari

### Dizin Ağacı

```
DLPilot/
├── pyproject.toml
├── data/
│   ├── events.jsonl                # 1 000 sentetik e-posta olayı
│   ├── dataset_manifest.json
│   ├── policies.jsonl              # KVKK / GDPR madde parçaları
│   ├── prompt_injection_cases.jsonl
│   ├── week1_results.json
│   ├── week5_results.json
│   └── masking_quality_results.json
├── scripts/
│   ├── run_week1.py                # Veri kümesi üretimi
│   ├── evaluate_week5.py           # Karşılaştırmalı değerlendirme
│   └── measure_masking_recall.py
├── src/dlpilot/
│   ├── schema.py                   # ContentEvent, Channel, Decision
│   ├── evaluation.py
│   ├── privacy/
│   │   ├── finding.py
│   │   ├── detector.py             # Birleşik detect() arayüzü
│   │   ├── masker.py               # PresidioMasker
│   │   └── secrets.py              # GitLeak Radar 1.5.5 uyarlaması
│   ├── policy/
│   │   └── retriever.py            # ChromaPolicyRetriever (Chroma + TF-IDF)
│   ├── models/
│   │   ├── base.py                 # ChatModel protokolü
│   │   ├── factory.py
│   │   └── providers.py            # OllamaChatModel, OpenAICompatibleChatModel
│   ├── baselines/
│   │   ├── regex_dlp.py
│   │   ├── tfidf_svm.py
│   │   └── llm.py                  # LLMOnlyBaseline, ClassicRAGBaseline
│   ├── agents/
│   │   ├── classification.py
│   │   ├── context_risk.py         # RiskAssessment (0-100 skor)
│   │   ├── policy_agent.py         # PolicyDecisionAgent, CriticAgent
│   │   └── orchestrator.py         # AgenticOrchestrator, AuditLogger
│   ├── validators/checks.py
│   └── ui/app.py                   # Streamlit arayüzü
├── tests/
└── reports/report_draft.md
```

### Bileşen Haritası

| Katman | Modül | Sorumluluk |
|---|---|---|
| Şema | `schema.py` | `ContentEvent`, `Channel`, `Label`, `Decision` |
| Doğrulayıcılar | `validators/checks.py` | TCKN checksum, TR IBAN, Luhn |
| Gizli Tarama | `privacy/secrets.py` | AWS/GH/API anahtar kalıpları + yüksek entropi |
| Tespit | `privacy/detector.py` | Regex + Presidio + secrets → birleşik `Finding` listesi |
| Maskeleme | `privacy/masker.py` | `<TCKN_1>`, `<IBAN_1>`, `<CARD_1>`, `<SECRET_1>` |
| Politika Deposu | `policy/retriever.py` | Chroma + yerel TF-IDF vektörü (API'siz) |
| LLM Sağlayıcılar | `models/` | Ollama (yerel) / OpenAI-compat (bulut) |
| Baseline'lar | `baselines/` | Regex · TF-IDF+SVM · LLM-only · ClassicRAG |
| Risk Değerlendirme | `agents/context_risk.py` | Prompt injection + ambiguity; 0-100 skor → low/medium/high/critical |
| Politika Ajanları | `agents/policy_agent.py` | PolicyDecisionAgent → CriticAgent (ikinci geçiş) |
| Orkestratör | `agents/orchestrator.py` | Tam pipeline + AuditLogger |
| UI | `ui/app.py` | Tespit önizleme, karar, atıf, analist kuyruğu |

### Agentic RAG Veri Akışı

```
ContentEvent
  → PresidioMasker          (PII tespiti + maskeleme)
  → detect()                (Regex + Presidio + SecretScanner)
  → assess_risk()           (0-100 risk skoru, tier)
  → PolicyRetrievalAgent    (Chroma TF-IDF top-k)
  → PolicyDecisionAgent     (LLM → decision + citations)
  → CriticAgent             (ikinci geçiş doğrulama)
  → _apply_policy_floors()  (deterministic güvenlik tabanları)
  → AuditLogger             (maskelenmiş JSONL kaydı)
  → AgenticResult
```

### Karar Türleri

| Karar | Anlamı |
|---|---|
| `allow` | İçerik güvenli |
| `mask` | PII maskelendi; iletişim devam eder |
| `quarantine` | Tutulur; analist incelemesi bekler |
| `block` | Gönderim engellendi |
| `escalate` | Politika yetersiz; insan kararı zorunlu |

`block`, `quarantine`, `escalate` → `data/audit_log.jsonl` → `pending_analyst` kuyruğu

### Model Sağlayıcı Konfigürasyonu

```powershell
# Yerel Ollama
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL   = "gemma4"
$env:DLPILOT_OLLAMA_URL     = "http://localhost:11434"

# Bulut (OpenAI uyumlu)
$env:DLPILOT_MODEL_PROVIDER     = "cloud"
$env:DLPILOT_CLOUD_API_KEY      = "..."
$env:DLPILOT_CLOUD_MODEL        = "..."
$env:DLPILOT_CLOUD_BASE_URL     = "https://api.openai.com/v1"
```
