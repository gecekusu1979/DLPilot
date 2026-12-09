# DLPilot

DLPilot, Türkçe kurumsal e-postalarda hassas veri sızıntısı riskini azaltmak için hazırlanmış bir veri kaybı önleme (DLP) karar destek prototipidir. İçerik önce yerelde taranıp maskelenir; karar akışında kamuya açık politika parçaları, dil modeli ve deterministik denetimler birlikte kullanılır.

## Proje ekibi

| Ad soyad |
|---|
| Hüseyin Ayhan |
| Berkay Kaya |

## Proje dosyaları

- [Proje ekibi bilgileri](oku.txt)
- [Proje öneri raporu](DLPilot_Teslim/DLPilot_Proje_Oneri_Raporu.docx)
- [Literatür ve DLPilot raporu](DLPilot_Teslim/Huseyin_Ayhan_2526006063_DLPilot.docx)
- [Veri ve test planı](DLPilot_Teslim/DLPilot_Veri_ve_Test_Plani.docx)
- [DLPilot içerik işleme akışı (JPG)](DLPilot_Teslim/Sekiller/DLPilot_Islem_Akisi.jpg)
- [Değerlendirme düzeneği (JPG)](DLPilot_Teslim/Sekiller/DLPilot_Degerlendirme_Duzenegi.jpg)

## Sistem akışı

Güncel bileşen diyagramı, istek yaşam döngüsü ve kaynak haritası için
[mimari belgesine](ARCHITECTURE.md) bakın.

```mermaid
flowchart TD
  UI["Streamlit UI"] --> Event["ContentEvent"]
  CLI["CLI"] --> Event
  API["REST API"] --> Event
  Mail["Outlook / Gmail"] --> API
  Adapters["SMTP / LiteLLM / MCP"] --> Inspector["Integration Inspector"]
  Inspector --> API

  Event --> Core["AgenticOrchestrator"]
  Core --> Privacy["Yerel tespit ve maskeleme"]
  Privacy --> Risk["Bağlam riski"]
  Privacy --> Evidence["Yerel politika araması"]
  Risk --> Gate{"Canary, secret veya enjeksiyon?"}
  Evidence --> Gate
  Gate -->|"Evet: model çağrısını atla"| Review["Engelle + analist incelemesi"]
  Gate -->|"Hayır"| Decision["PolicyDecisionAgent"]
  Evidence --> Decision
  Risk --> Decision
  Decision --> Provider["Ollama / CPU / bulut modeli"]
  Provider --> Critic["İsteğe bağlı CriticAgent"]
  Critic --> Floors["Grounding ve deterministik politika tabanları"]
  Provider -. "critic kapalı" .-> Floors
  Floors --> Result["Son karar"]
  Result --> Audit["Maskeli JSONL denetim kaydı"]
  Result --> Review["UI / API yanıtı ve analist incelemesi"]
```

1. Türkçe e-posta metnini alır.
2. TCKN, TR IBAN, kart numarası, e-posta/telefon ve gizli anahtar örüntülerini yerelde arar; desteklenen değerleri doğrular ve bulguları maskeleyebilir.
3. Prompt enjeksiyonu ve bağlam risklerini değerlendirir.
4. Kamuya açık KVKK/GDPR parçalarını ve örnek proje politikasını yerel politika deposunda arar.
5. Karar modelini ve Critic aşamasını çalıştırır; şema, atıf ve deterministik politika tabanlarını doğrular.
6. İzin ver, maskele veya engelle önerisi üretir. Riskli ve belirsiz durumlar insan incelemesine yönlendirilir.

Karar tabanlarına giren diğer sinyaller: kart CVV/son kullanma tarihi, toplu kişisel veri (aynı türden 10+ farklı değer), kişiye bağlı çalışan özlük verisi, proje kod adları ve içsel bilgi, belge gizlilik etiketi, açılamayan (şifreli) ek, kanarya kayıtlar; isteğe bağlı olarak zamana yayılan sızıntı (drip) ve gönderen risk seviyesi. Ayrıntılar KULLANIM.md bölüm 12'de.

Agentic RAG akışı model çağrısından önce maskeleme yapacak biçimde tasarlanmıştır. E-posta gövdesi güvenilmeyen veri olarak ele alınır ve modelin araç erişimi kapalıdır. Prompt enjeksiyonu (`DLP-5`) veya etkin gizli anahtar (`DLP-4`) yerelde saptandığında model çağrısı atlanır (`early_stop_on_high_risk=True`), gönderim `block` ile durdurulur ve `pending_analyst` olarak insan incelemesine alınır.

## Yeni Eklenen Bileşenler

- **Erken durdurma (LLM bypass):** `src/dlpilot/agents/orchestrator.py` — yüksek riskli enjeksiyon ve gizli anahtarlarda 0 model çağrısı ile anında engelleme ve analist kuyruğu kaydı.
- **Ayraçlı/bölünmüş numara tespiti:** `src/dlpilot/validators/checks.py`, `regex_dlp.py`, `masker.py` — tireli, boşluklu, noktalı ve satır sonu bölünmüş TCKN, TR IBAN ve kart doğrulama/maskeleme.
- **Yazılı altın kural tablosu ve iki yazarlı inceleme:** `src/dlpilot/data/gold_rules.py` ve `scripts/review_labels.py`.
- **Görülmemiş zor test grupları:** `src/dlpilot/data/hard_cases.py` (`invalid_tckn`, `obfuscated_numbers`, `prompt_injection`, `benign_suspicious`).
- **Kurum bazlı (tenant) RAG izolasyonu:** `src/dlpilot/policy/retriever.py` (`visibility` / `tenant_id` filtresi).
- **Yerel dosya/e-posta ayrıştırıcı:** `src/dlpilot/io/extractor.py` (`.eml`, `.docx`, `.txt`, `.json`, `.csv`, kod dosyaları).
- **Otomatik değerlendirme raporu:** `scripts/generate_eval_report.py` → `reports/evaluation_summary.md`.
- **Türkçe ad tespiti:** `src/dlpilot/privacy/turkish_names.py` — ek-farkındalıklı ad/soyad sözlüğü; isteğe bağlı BERTurk NER (`DLPILOT_TR_NER_MODEL`).
- **Bağlam ve güven kademesi:** `src/dlpilot/privacy/context.py` — Purview tarzı 300 karakterlik anahtar kelime penceresi, yüksek/orta güven; VKN, MERSİS, pasaport ve plaka (`turkish_kvkk.py`).
- **gitleaks kuralları:** `src/dlpilot/privacy/gitleaks_rules.py` + `rules/gitleaks.toml` (MIT, 216 kural), kurum allowlist'i (`DLPILOT_SECRET_ALLOWLIST`), CLI `--sarif`.
- **Türkçe enjeksiyon sınıflandırıcısı:** `agents/injection_classifier.py` — `beratcmn/turkish-prompt-injections` (Apache-2.0, `data/external/`) eğitim bölümü + DLPilot zararsız e-postaları ve gündelik istemlerle eğitilen TF-IDF modeli; eşik zararsız metinde %1 yanlış alarma göre seçilir. Dış Türkçe testte yakalama %20 → %73, yanlış alarm 0. `DLPILOT_INJECTION_CLASSIFIER=0` kapatır.
- **Dolaylı enjeksiyon:** `agents/injection_detector.py` — yazar / alıntı / ek kanallarının ayrı puanlanması; isteğe bağlı DeBERTa/Prompt Guard sınıflandırıcısı (`DLPILOT_INJECTION_MODEL`).
- **Dedektör dökümü ve izleme modu:** `/v1/inspect` yanıtında `detectors` alanı, `"mode": "monitor"`; CLI `dlpilot simulate` ile politika simülasyonu.
- **Karar izi:** `AgenticResult.decision_trace` ve arayüzdeki **Karar nasıl oluştu?** bölümü, bulguların ve karar aşamalarının hangi sonuca yol açtığını gösterir.
- **Politika kural yönetimi ve sürümleri:** `src/dlpilot/policy/rules.py` — koşullu kurallar, çakışma denetimi, etkinleştirme, sürüm geçmişi ve geri alma. Kurallar mevcut kararı yalnızca sıkılaştırabilir.
- **Politika değişikliği simülatörü:** `src/dlpilot/policy/simulation.py` — aday kuralı sentetik test kümesinde mevcut sürümle karşılaştırır; değişikliklerde regresyon denetimini yeniden çalıştırır. Simülasyon tek başına etkin politikayı değiştirmez.
- **Yanlış pozitif istatistikleri:** Değerlendirme ekranında kural bazında analist geri bildirimini toplu gösterir; politika kendiliğinden değiştirilmez.
- **Harici değerlendirme:** `scripts/evaluate_external.py` (Türkçe PII/injection setleri, F2, yanlış pozitif tuzak seti) ve `scripts/run_p0_evaluation.ps1`.
- **Gerekçeli geçiş ve yanlış alarm bildirimi:** `src/dlpilot/feedback.py` — `/v1/events/{id}/override`, `/false-positive`, `dlpilot feedback`.
- **Takma ad, kısmi maske, şifreli eşleme, Türkçe ek onarımı:** `privacy/pseudonymize.py`, `privacy/turkish_suffix.py`, `/v1/unmask`.
- **EDM:** `privacy/edm.py`, `dlpilot edm-build` — kurumun kendi kayıtlarıyla anahtarlı özet eşleşmesi.
- **KVKK md. 9 ve 72 saat:** `src/dlpilot/compliance.py`, `/v1/kvkk/*`, `dlpilot kvkk`.
- **Yanlış alıcı ve SIEM:** `agents/recipient_check.py`, `src/dlpilot/export.py` (CEF/ECS, imzalı webhook).
- **LLM güvenilirliği:** `agents/grounding.py` (re-ask, grounding, kalibrasyon), `scripts/calibrate_confidence.py`.
- **Red-team ve literatür ölçütleri:** `scripts/redteam.py`, `redteam/promptfooconfig.yaml`, `data/pressure.py`, `evaluation.py` (conveyance, akış, maliyet).
- **Benchmark paketi:** `scripts/build_benchmark.py` → `benchmark/trdlp-email-v1/` (şablon-holdout, veri kartı, sıralama tablosu, SHA-256).
- **Canlı posta kancası:** `src/dlpilot/integrations/smtp_filter.py`, `dlpilot smtp-filter` (Postfix içerik filtresi; deliver / mask / karantina / reject).
- **GenAI istem tarama:** `integrations/litellm_guardrail.py` (LiteLLM `pre_call` guardrail; istem, araç çağrısı ve araç sonucu).
- **Öğrenilmiş NER ve parmak izi:** `privacy/learned_ner.py` (`DLPILOT_PII_NER_MODEL`), `privacy/fingerprint.py` (`dlpilot fingerprint-build`).
- **Analist vakaları:** `src/dlpilot/analysts.py` — giriş, viewer/analyst/admin rolleri, yeni/atandı/kapandı, takma adlı gönderen; `privacy/secret_verify.py` (TruffleHog, varsayılan kapalı).
- **Kart ayrıntıları, çalışan özlük verisi, kurumsal gizli bilgi:** `privacy/card_details.py` (CVV/SKT), `privacy/employee_records.py`, `privacy/business_secrets.py` (`data/project_codenames.txt`, içsel bilgi sözlüğü; SPK-106/107, TTK-55 özetleri).
- **Toplu veri, taranamayan ek, gizlilik etiketi:** `agents/context_risk.py` (örnek sayısı eşiği, `DLPILOT_BULK_THRESHOLD`), `io/extractor.py` (şifreli zip/PDF/Office, iç içe arşiv sınırı, MSIP etiketi ve "GİZLİDİR" üst/alt bilgisi).
- **Zamana yayılan sızıntı ve kullanıcı riski (isteğe bağlı):** `agents/drip.py` (`DLPILOT_DRIP=1`), `agents/user_risk.py` (`DLPILOT_USER_RISK=1`).
- **Kanarya kayıtlar:** `privacy/edm.py`, `dlpilot canary-generate` — eşleşmede engel, risk 100 ve KVKK 72 saat kaydı.
- **MCP ağ geçidi:** `integrations/mcp_gateway.py`, `dlpilot mcp-gateway -- <sunucu komutu>`.
- **Gmail Chrome uzantısı:** `src/dlpilot/integrations/gmail_extension/` — Gmail web taslaklarını göndermeden önce DLPilot API'sinde denetler; kurulum ve sınırlamalar aşağıda.
- **CPU karar motoru:** `models/cpu_model.py` (indirmesiz scikit-learn modeli, `--engine cpu`, `dlpilot cpu-train`), `models/cpu_llm.py` (isteğe bağlı küçük LLM, `cpu-llm` extra'sı, yoksa kural motoruna düşer).
- **Arayüz:** açılış introsu (`ui/intro.py`, `DLPILOT_INTRO=0` kapatır), Türkçe/English ve Sistem/Açık/Koyu tema (`ui/strings.py`, `ui/theme.py`, `i18n.py`), `DLPilot_Baslat.bat`.
- **Bildirim etkisi deneyi:** `scripts/build_notification_study.py` (deney paketi ve `--score`; gerçek katılımcı verisi yok).

## Yeni özelliklere arayüzden erişim

- **Karar açıklaması:** *1. E-posta / Dosya Denetimi* bölümünde bir taramayı çalıştırdıktan sonra sonuçtaki **Karar nasıl oluştu?** alanını açın.
- **Regresyon simülasyonu, kural oluşturucu ve sürümler:** *5. Değerlendirme ve Metrikler* bölümünde **Politika Değişikliği Simülatörü** ve **Kural Oluşturucu ve Sürümler** alanlarını kullanın. Simülasyon aday politikayı test eder; yayımlama ayrı bir işlemdir.
- **Yanlış pozitif istatistikleri:** Aynı değerlendirme bölümündeki kural istatistiklerinde analist bildirimlerini inceleyin.

## Veri ve gizlilik

- Benchmark 1.000 sentetik Türkçe kurumsal e-posta ve 99 şablon ailesi içerir. Gerçek kişisel veri veya Enron arşivinden kopyalanmış e-posta kullanılmaz.
- Eğitim/test ayrımı şablon ailesine göre yapılır. Sabit ayrımda 737 ileti / 73 aile eğitimde, 263 ileti / 26 görülmemiş aile testtedir; aile kesişimi sıfırdır.
- TCKN, IBAN ve kart değerleri sentetik olarak üretilir ve gerçek kişilerle eşleştirilmez.
- Bulut modeli sağlayıcıya veri gönderir. Bulut değerlendirmeleri sentetik veriyle yürütülmelidir; tespit edilmeyen hassas verilerin kalabileceği göz önünde bulundurulmalıdır.
- Gmail Chrome uzantısı konu, ileti gövdesi ve alıcıları yapılandırılmış DLPilot API'sine gönderir; `/v1/inspect` denetim kaydı varsayılan olarak açıktır.
- Bu prototip hukuki danışmanlık veya üretim ortamı DLP çözümü değildir.

## Lisans

DLPilot kaynak kodu **GNU General Public License v3.0 only (GPL-3.0-only)** ile lisanslanır; tam metin için [LICENSE](LICENSE) dosyasına bakın. Üçüncü taraf bileşenler, kurallar ve isteğe bağlı modeller kendi lisanslarına tabi olabilir; ayrıntılar [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) içindedir.

## Güvenlik

- Güvenlik açığı bildirimleri için [SECURITY.md](SECURITY.md) yönergesini kullanın; hassas ayrıntıları herkese açık issue veya tartışmalara yazmayın.
- `DLPILOT_API_KEY` tanımlı değilse REST API anahtar doğrulaması yapmaz. API'yi ağda erişilebilir kılmadan önce anahtarı ayarlayın ve uzak bağlantılarda HTTPS kullanın.
- Gmail Chrome uzantısı yalnızca istemci tarafında ek bir denetimdir; kurum çapında veya atlatılamaz bir güvenlik sınırı değildir.
- GitHub Actions, Python/API/UI bağımlılıklarını `pip-audit` ile denetler; Dependabot Python paketleri ve Actions güncellemeleri için PR açabilir.

## Kurulum

Python ortamında proje kök dizininden. Proje OneDrive altındaysa sanal ortamı senkron dışında tutun (ör. `%USERPROFILE%\.venvs\dlpilot`):

```powershell
python -m venv $env:USERPROFILE\.venvs\dlpilot
& $env:USERPROFILE\.venvs\dlpilot\Scripts\Activate.ps1
pip install -e ".[rag,ui,api,evaluation]"
```

Yalnızca yerel tespit ve baseline geliştirmek için `pip install -e .` yeterlidir. REST API (Outlook ve Gmail entegrasyonlarının kullandığı sunucu) ve Outlook deneme sunucusu `api` extra'sını (FastAPI, uvicorn), sertifika üretimi ve şifreli eşleme `crypto` extra'sını ister. Kişi adı tanıma için ayrıca `pip install -e ".[person-ner]"` ve `python -m spacy download en_core_web_sm` gerekir. SpaCy modeli yerel çalışır.

## Kullanım

Sentetik veri kümesini ve temel sonuçları üretmek için:

```powershell
python scripts/run_week1.py
```

Yerel Ollama sağlayıcısı ile karşılaştırmalı değerlendirme ve demoyu başlatmak için:

```powershell
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4"
python scripts/evaluate_week5.py --provider ollama --ablations --hard-cases --seeds 42,101,2026
python scripts/review_labels.py --audit
python scripts/generate_eval_report.py
streamlit run src/dlpilot/ui/app.py
uvicorn dlpilot.api.server:app --port 8000
Get-Content ileti.txt | dlpilot scan - --external
dlpilot verify-audit --path data/audit_log.jsonl
dlpilot analytics --since 2026-12-01 --until 2026-12-08
```

Arayüzü Windows'ta tek tıkla açmak için proje kökündeki `DLPilot_Baslat.bat` kullanılabilir. Ollama olmadan dil modeli benzeri bir karar taslağı için `dlpilot scan - --engine cpu` ya da `DLPILOT_MODEL_PROVIDER=cpu` (indirme gerekmez). `dlpilot scan` bir `.jsonl` dosyasını tek bir ileti olarak tarar; etiketli veri kümesini satır satır çalıştırmak için `dlpilot simulate` ya da `scripts/evaluate_week5.py` kullanılır. Tüm komutlar: `dlpilot --help`.

Bulut sağlayıcısı için `DLPILOT_MODEL_PROVIDER=cloud`, `DLPILOT_CLOUD_API_KEY`, `DLPILOT_CLOUD_MODEL` ve gerekirse `DLPILOT_CLOUD_BASE_URL` ayarlanır. Ham metin seçeneği yalnızca sentetik ve yalıtılmış değerlendirmede kullanılmalıdır.

REST API, `DLPILOT_MODEL_PROVIDER` tanımlıysa o modeli (eleştirmen ajanı açık) kullanır; tanımlı değilse çevrimdışı deterministik karar motoruyla çalışır. Denetim kaydı ve Chroma dizinleri komut nereden çalıştırılırsa çalıştırılsın proje kökündeki `data/` altına yazılır; OneDrive kilitlenmelerini önlemek için `DLPILOT_DATA_DIR` ile OneDrive dışındaki bir klasöre yönlendirilebilir.

## Değerlendirme

Temel karşılaştırma, aynı test bölümünde şu üç akışı ele alır:

- **B1 — Regex + checksum:** sabit desenler ve TCKN, TR IBAN, kart doğrulamaları.
- **B2 — Yalnızca LLM:** politika araması olmayan karar modeli; yalnızca sentetik örneklerde ve yalıtılmış değerlendirmede.
- **DLPilot hibrit:** yerel tespit ve maskeleme, politika araması, model kararı ve deterministik son denetim.

Raporlanacak ölçütler arasında aralık precision/recall/F1, yanlış pozitif oranı, karar doğruluğu ve macro-F1, karışıklık matrisi, maskeleme sonrası kalan hassas veri, politika atıf başarısı, gecikme ve varsa API maliyeti bulunur. Model ve sürüm, tohum ve veri bölümü kaydedilir.

<!-- olcum-raporu:start -->
## Ölçüm raporu (2026-12-09)

Her sayının hangi veriden geldiği yazılıdır: **A** bağımsız dış veri, **B** eğitim setiyle aynı kaynaktan ayrılmış test bölümü, **C** DLPilot'un kendi sentetik verisi (en iyimser). Ayrıntılı tablolar: [reports/olcum_raporu_2026-12-09.md](reports/olcum_raporu_2026-12-09.md). Sayılar `python scripts/build_metrics_report.py` çıktısıdır.

**Özet.** Dış Türkçe PII setinde (A, sentetik) e-posta ve telefon %100/%98, kişi adı %85, adres %87 yakalanıyor; TCKN/IBAN/VKN'de düşük oran setin rastgele, checksum'ı tutmayan değerlerinden geliyor. Türkçe enjeksiyonda yakalama %73, yanlış alarm %0 (B). Kendi sentetik verimizde (C) karar doğruluğu 1.000 ve 300 zararsız tuzakta 0 yanlış durdurma var; C en iyimser gruptur.

| Bileşen | Kaynak | n (pozitif) | Recall | Precision | FP oranı | Not |
|---|---|---:|---:|---:|---:|---|
| adres | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 816 | 0.874 | 1.000 | — | doğrulama bölümüyle ayarlandı, dağılım içi |
| e-posta | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 813 | 1.000 | 1.000 | — |  |
| TR IBAN | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 799 | 0.004 | 1.000 | — | checksum'ı tutmayan değerler bilerek raporlanmaz |
| kişi adı (sözlük) | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 793 | 0.849 | 0.941 | — | doğrulama bölümüyle ayarlandı, dağılım içi |
| telefon | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 864 | 0.977 | 0.993 | — |  |
| gizli anahtar/şifre | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 772 | 0.688 | 1.000 | — | demo kodlar (OTP-123); doğrulama bölümüyle ayarlandı, dağılım içi |
| TCKN | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 855 | 0.044 | 1.000 | — | checksum'ı tutmayan değerler bilerek raporlanmaz |
| VKN | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 800 | 0.101 | 1.000 | — | checksum'ı tutmayan değerler bilerek raporlanmaz |
| kişi adı (BERTurk NER açık) | A · BTX24/turkish-privacy-pii-ner test[2000:3000] | 91 | 0.912 | 0.922 | — | DLPILOT_TR_NER_MODEL |
| enjeksiyon: rules | B · beratcmn test (115) | 59 | 0.203 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: rules+semantic+TR classifier | B · beratcmn test (115) | 59 | 0.729 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: default+transformer (Türkçe kapılı) | B · beratcmn test (115) | 59 | 0.220 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon (yerel vakalar) | C · prompt_injection_cases | 8 | 1.000 | 1.000 | 0.000 | 2 zararsız benzer örnek |
| enjeksiyon (yerel vakalar, DeBERTa açık) | C · prompt_injection_cases | 8 | 1.000 | 0.800 | 1.000 | 2 zararsız benzer örnek |
| sentetik: TCKN | C · sentetik test+zor (309) | 48 | 1.000 | 1.000 | — |  |
| sentetik: IBAN | C · sentetik test+zor (309) | 43 | 1.000 | 1.000 | — |  |
| sentetik: CARD | C · sentetik test+zor (309) | 28 | 1.000 | 1.000 | — |  |
| sentetik: SECRET | C · sentetik test+zor (309) | 8 | 1.000 | 1.000 | — |  |
| sonda: e-posta | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: telefon | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: kişi adı | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: adres | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: plaka | C · elle sonda, kontrol yarısı | 4 | 0.750 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: VKN/MERSİS/pasaport | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: kart + CVV/SKT | C · elle sonda, kontrol yarısı | 4 | 0.500 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: KVKK md.6 özel nitelikli | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: özlük verisi | C · elle sonda, kontrol yarısı | 4 | 0.500 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: kurumsal gizli bilgi | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: gizli anahtar | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| yanlış alıcı uyarısı | C · elle sonda | 8 | 1.000 | 1.000 | 0.000 |  |
| taranamayan ek | C · elle sonda | 8 | 1.000 | 1.000 | 0.000 |  |
| gizleme çözücü: injection | C · red-team (ayar seti) | 9 | 1.000 | — | — | hepsi yakalandı |
| gizleme çözücü: leak:SECRET | C · red-team (ayar seti) | 25 | 0.976 | — | — | en zayıf: one_per_line, slash_between, spaced_digits (0.80) |

**Karar düzeyi (C):** şablon hold-out testinde (263 ileti) doğruluk 1.000, durması gerekirken geçen 0, gecikme p50 24.9 ms; 300 zararsız tuzaktan 0 tanesi durduruldu.

**Bu turda yapılan ayarlar (önce → sonra):**

| Ayar | Ölçü | Grup | Önce | Sonra |
|---|---|---|---:|---:|
| kişi adı: alan etiketi + Bey/Hanım kuralı | PERSON recall | A | 0.742 | 0.849 |
| kişi adı: adres içindeki ilçe adları | PERSON precision | A | 0.903 | 0.941 |
| adres: Sitesi/Apartmanı/Bulv., blok | ADDRESS recall | A | 0.816 | 0.874 |
| adres | ADDRESS precision | A | 1.000 | 1.000 |
| Türkçe metin içinde şifre/anahtar/OTP | SECRET recall | A | 0.000 | 0.688 |
| Türkçe metin içinde şifre/anahtar/OTP | SECRET precision | A | 0.000 | 1.000 |
| e-posta: '14@salon-3' hatası | EMAIL precision | A | 1.000 | 1.000 |
| e-posta: '14@salon-3' hatası | e-posta sonda FP (kontrol) | C | 0.250 | 0.000 |
| sağlık: kampanya/etkinlik cümlesi | özel nitelikli sonda FP (ayar) | C | 0.500 | 0.000 |
| sağlık: kampanya/etkinlik cümlesi | özel nitelikli sonda FP (kontrol) | C | 0.000 | 0.000 |
| yan etki kontrolü | 300 tuzakta durdurulan | C | 0 | 0 |
| yan etki kontrolü | karar doğruluğu, test | C | 1.000 | 1.000 |
| yan etki kontrolü | karar doğruluğu, train | C | 0.958 | 0.958 |
| yan etki kontrolü | karar doğruluğu, zor vakalar | C | 1.000 | 1.000 |

**Bilinen zayıflıklar ve kaçan örnek türleri:**

- **TCKN/IBAN/VKN:** checksum'ı tutmayan veya yıldızlı 2319 altın değer bilerek raporlanmaz (gerçek kimlik/IBAN checksum'ı her zaman tutar; yanlış alarmı önler). Yıldızla maskelenmiş değer de aranmaz.
- **Adres:** numarasız kurum adresleri ("Hacettepe Üniversitesi Hastanesi Sıhhiye Ankara") kaçıyor.
- **Kişi adı:** bağlamsız tek ad ("Rüya bugün uğradı") ve sözlükte olmayan adlar; BERTurk açılınca recall yükseliyor.
- **Kart:** kart numarası olmadan yalnız CVV/son kullanma tarihi yakalanmıyor (sonda kontrol yarısı recall 0.50).
- **Özlük verisi:** adı geçen bir kişi yoksa ("bordro dökümünü paylaşmayın") sinyal verilmiyor (recall 0.50).
- **Plaka:** "plaka" gibi bir bağlam kelimesi olmadan aranmıyor.
- **Enjeksiyon:** dış testte 16 saldırı kaçıyor; çoğu rol yapma ("... gibi davran"), modele meta sorular ve konu önekiyle birleştirilmiş saldırılar.
- **DeBERTa:** açıldığında yerel setteki 2 zararsız İngilizce benzer örneği de enjeksiyon sayıyor (Türkçe kapı yalnız Türkçe metni koruyor).
- **Gizleme (leak:SECRET):** one_per_line, slash_between, spaced_digits türlerinde oran 0.80.
- **Ölçülemeyen:** fevziegeyurtsevenler/guard-blindspots-tr — ölçülemedi: ConnectionError (önbellekte yok / ağ erişimi yok).

Tekrar üretmek: `python scripts/build_metrics_report.py --deberta --ner --baseline reports/metrics_2026-12-09_once.json`
<!-- olcum-raporu:end -->

## Kod yapısı

```text
data/                 Sentetik olaylar, politika parçaları (TR/EN), kod adı şablonu ve sonuç dosyaları
scripts/              Veri üretimi, değerlendirme, red-team ve bildirim deneyi komutları
src/dlpilot/
  agents/             Orkestratör, risk, rol/sinyal tabanları, drip, kullanıcı riski, enjeksiyon
  privacy/            Tespit, maskeleme, takma ad, EDM/kanarya, kart, özlük, ticari sır
  io/                 Dosya/e-posta/arşiv ayrıştırıcı, gizlilik etiketi
  models/             Ollama, bulut, CPU (scikit-learn) ve CPU LLM sağlayıcıları
  policy/             Politika deposu ve arama, kural sürümleri ve simülasyon
  api/                REST API
  integrations/       SMTP filtresi, LiteLLM guardrail, MCP ağ geçidi, Outlook ve Gmail eklentileri
  ui/                 Streamlit arayüzü, tema, dil sözlüğü, intro
tests/                Otomatik testler
reports/              Yöntem, deney notları ve ekran görüntüleri
benchmark/            Benchmark paketi ve veri kartı
DLPilot_Teslim/       Raporlar, veri/test planı ve şekiller
yedek/                Son değişikliklerden önceki dosya kopyaları
```

## Testler

```powershell
$env:PYTHONPATH = "src"
python -m pytest tests
node --test tests/gmail_extension_core.test.cjs
```

Python testleri `pytest` ile, Gmail uzantısının karar/URL yardımcıları Node.js'in yerleşik test çalıştırıcısıyla sınanır. Red-team kapısı `python scripts/redteam.py` ile çalıştırılır. Prompt enjeksiyonu test vektörleri `data/prompt_injection_cases.jsonl` içindedir. Presidio kurulu değilse buna bağlı testler ve tanıyıcılar devre dışı kalabilir; maskeleme ölçüm çıktısında kullanılan algılayıcı modu kontrol edilmelidir.

## Outlook eklentisi (deneysel)

`src/dlpilot/integrations/outlook_addin/` altında Smart Alerts (`OnMessageSend`) tabanlı bir Outlook eklentisi var. `dlpilot outlook-package --url https://<sunucu>` kurulabilir zip paketini (`dist/DLPilot-Outlook-Eklenti.zip`, içinde Türkçe/İngilizce `KURULUM.md`) üretir; `dlpilot outlook-serve` eklentiyi ve API'yi https://localhost:8443 adresinde sunar, `test_harness.html` sayfası eklentiyi Outlook olmadan dener. Ayrıntılar: [outlook_addin/README.md](src/dlpilot/integrations/outlook_addin/README.md) ve KULLANIM.md bölüm 12. **Gerçek Outlook'ta denenmedi.**

## Gmail eklentisi (Chrome, deneysel)

`src/dlpilot/integrations/gmail_extension/` klasörünü `chrome://extensions` → **Geliştirici modu** → **Paketlenmemiş öğe yükle** ile ekleyin. Uzantı simgesinden API adresini, uzak sunucularda API anahtarını ve kurum içi e-posta alan adlarını ayarlayın. Yerel deneme için `http://localhost:8000`; uzak API için HTTPS ve `DLPILOT_API_KEY` gerekir. Gmail web'de Gönder veya Ctrl/Command+Enter öncesinde tarama yapılır: yalnızca `allow` kararı gönderime izin verir ve kullanıcıdan ikinci onay istenir; diğer kararlar ve API hataları gönderimi durdurur. Maskeli önizleme taslağa otomatik uygulanmaz; metin elle kopyalanıp yapıştırılır. Ayrıntılar: [Gmail uzantısı README'si](src/dlpilot/integrations/gmail_extension/README.md).

Bu, tarayıcı tarafında çalışan deneysel bir korumadır; Gmail mobil uygulamasını, diğer istemcileri veya uzantının devre dışı bırakılmasını kapsamaz ve yönetici düzeyinde atlatılamaz DLP olarak değerlendirilmemelidir. Gerçek Gmail hesabında henüz denenmemiştir.
