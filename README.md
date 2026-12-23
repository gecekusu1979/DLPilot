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
- [Raporun PDF biçimi](Hüseyin_Ayhan_2526006063_Literatür.pdf)
- [Ayrıntılı kullanım kılavuzu](KULLANIM.md)
- [Mimari belgesi](ARCHITECTURE.md)
- [Yapılacaklar ve tamamlanan işler](TODO.md)
- [Tespit ölçüm raporu (9 Aralık 2026)](reports/olcum_raporu_2026-12-09.md)
- [Kural iyileştirmesi raporu (22 Aralık 2026)](reports/kural_iyilestirmesi_2026-12-22.md)
- [LLM ölçüm raporu (22 Aralık 2026)](reports/llm_olcumu_2026-12-22.md)
- [Prompt enjeksiyonu raporu (22 Aralık 2026)](reports/enjeksiyon_iyilestirmesi_2026-12-22.md)
- [Geliştirme ve ölçüm raporu (23 Aralık 2026)](reports/gelistirme_2026-12-23.md)
- [Etiketleme notu](data/label_review/ETIKET_NOTU.md)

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
  Risk --> Gate{"Kanarya, gizli anahtar veya enjeksiyon?"}
  Evidence --> Gate
  Gate -->|"Evet: model çağrısını atla"| Review["Engelle + analist incelemesi"]
  Gate -->|"Hayır"| Decision["PolicyDecisionAgent"]
  Evidence --> Decision
  Risk --> Decision
  Decision --> Provider["Ollama / CPU / bulut modeli"]
  Provider --> Critic["İsteğe bağlı CriticAgent"]
  Critic --> Floors["Dayanak denetimi ve deterministik politika tabanları"]
  Provider -. "Critic kapalı veya gerekmiyor" .-> Floors
  Floors --> Result["Son karar"]
  Result --> Audit["Maskeli JSONL denetim kaydı"]
  Result --> Review["UI / API yanıtı ve analist incelemesi"]
```

1. Türkçe e-posta metnini alır.
2. TCKN, TR IBAN, kart numarası, e-posta/telefon ve gizli anahtar örüntülerini yerelde arar; desteklenen değerleri doğrular ve bulguları maskeleyebilir.
3. Prompt enjeksiyonu ve bağlam risklerini değerlendirir.
4. Kamuya açık KVKK/GDPR parçalarını ve örnek proje politikasını yerel politika deposunda arar.
5. Karar modelini ve açıksa Critic aşamasını çalıştırır; şema, atıf ve deterministik politika tabanlarını doğrular.
6. Beş karardan birini üretir: izin ver, maskele, karantinaya al, engelle veya insana yükselt. MVP ölçümünde son üçü tek "engelle" kararında birleştirilir. Riskli ve belirsiz durumlar insan incelemesine yönlendirilir.

Karar tabanlarına giren diğer sinyaller: kart CVV/son kullanma tarihi, toplu kişisel veri (aynı türden 10 veya daha fazla farklı TCKN, TR IBAN ya da kart numarası), kurum dışına giden toplu iletişim bilgisi (10 veya daha fazla farklı e-posta adresi, telefon ya da kişi adı), kişiye bağlı çalışan özlük verisi, proje kod adları ve içsel bilgi, belge gizlilik etiketi, açılamayan (şifreli) ek, kanarya kayıtlar; isteğe bağlı olarak zamana yayılan sızıntı (drip) ve gönderen risk seviyesi. Ayrıntılar [KULLANIM.md](KULLANIM.md) bölüm 12'dedir.

Agentic RAG akışı model çağrısından önce maskeleme yapacak biçimde tasarlanmıştır. E-posta gövdesi güvenilmeyen veri olarak ele alınır ve modelin araç erişimi kapalıdır. Prompt enjeksiyonu (`DLP-5`) veya etkin gizli anahtar (`DLP-4`) yerelde saptandığında model çağrısı atlanır (`early_stop_on_high_risk=True`), gönderim `block` ile durdurulur ve `pending_analyst` olarak insan incelemesine alınır.

## Bileşenler

### MVP ve ölçüm bileşenleri

MVP, Türkçe e-posta metnini ve üç kararı (izin ver, maskele, engelle) kapsar. Yolu kısaltılmış dosyalar `src/dlpilot/` altındadır. Aşağıdaki bileşenler bu akışta veya akışın ölçümünde kullanılır.

- **Erken durdurma:** `src/dlpilot/agents/orchestrator.py` — prompt enjeksiyonu veya etkin gizli anahtar saptandığında model çağrısı yapılmaz; ileti engellenir ve analist kuyruğuna alınır.
- **Ayraçlı ve bölünmüş numara tespiti:** `src/dlpilot/validators/checks.py`, `regex_dlp.py`, `masker.py` — tireli, boşluklu, noktalı ve satır sonunda bölünmüş TCKN, TR IBAN ve kart numaralarını doğrular ve maskeler.
- **Türkçe ad tespiti:** `src/dlpilot/privacy/turkish_names.py` — ekleri dikkate alan ad/soyad sözlüğü; isteğe bağlı BERTurk NER (`DLPILOT_TR_NER_MODEL`).
- **Bağlam ve güven kademesi:** `src/dlpilot/privacy/context.py` — 300 karakterlik anahtar kelime penceresi, yüksek/orta güven; VKN, MERSİS, pasaport ve plaka (`turkish_kvkk.py`).
- **Gizli anahtar kuralları:** `src/dlpilot/privacy/gitleaks_rules.py` ve `privacy/rules/gitleaks.toml` (gitleaks, MIT, 216 kural), kurum izin listesi (`DLPILOT_SECRET_ALLOWLIST`), CLI `--sarif`.
- **Ek tespit türleri:** `privacy/card_details.py` (kart numarası olmadan da CVV/SKT), `privacy/employee_records.py` (adı geçen ya da adı yazılmamış belirli bir çalışana ait özlük verisi), `privacy/business_secrets.py` (`data/project_codenames.txt`, içsel bilgi sözlüğü; SPK-106/107 ve TTK-55 özetleri).
- **Toplu veri eşiği:** `agents/context_risk.py` — aynı türden 10 veya daha fazla farklı TCKN, TR IBAN ya da kart numarası (`DLPILOT_BULK_THRESHOLD`); kurum dışına giden iletide 10 veya daha fazla farklı e-posta adresi, telefon ya da kişi adı analist incelemesine gider (`DLPILOT_BULK_CONTACT_THRESHOLD`).
- **Prompt enjeksiyonu tespiti:** `agents/injection_detector.py` — yazar, alıntı ve ek kanalları ayrı puanlanır; isteğe bağlı DeBERTa/Prompt Guard sınıflandırıcısı (`DLPILOT_INJECTION_MODEL`) ve isteğe bağlı yerel model denetimi (`DLPILOT_INJECTION_LLM=1`, `agents/injection_judge.py`). Gizlenmiş yazımlar `agents/text_folding.py` ile çözülür.
- **Türkçe enjeksiyon sınıflandırıcısı:** `agents/injection_classifier.py` — açık veri kümeleri (`data/external/`), bu proje için yazılmış örnekler ve DLPilot'un zararsız e-postalarıyla eğitilen TF-IDF modeli; metni hem bütün olarak hem cümle cümle okur. 23 Aralık 2026 sürümü `guard-blindspots-tr` kümesinde 198/248 (ilk sürüm 88), `beratcmn` test bölümünde 42/59 (ilk sürüm 43), aynı saldırılar e-posta içine yerleştirildiğinde 40/59 (ilk sürüm 18) saldırı yakalar; 1.997 sıradan istemde 8 yanlış alarm verir (ilk sürüm 78) ([ayrıntı](reports/gelistirme_2026-12-23.md)). `DLPILOT_INJECTION_CLASSIFIER=0` kapatır.
- **Critic kipi:** `DLPILOT_CRITIC_MODE=on_disagreement`, Critic'i yalnızca modelin taslağı ile yazılı kuralların sonucu ayrıştığında çağırır; varsayılan `always` değeridir.
- **Bağımsız test aracı:** `scripts/bagimsiz_test.py` — ekip dışından yazar için form, kararı göstermeyen etiketleme formları, Cohen kappa ve ölçüm betiğine aktarma.
- **Karar izi:** `AgenticResult.decision_trace` ve arayüzdeki **Karar nasıl oluştu?** bölümü, bulguların ve karar aşamalarının hangi sonuca yol açtığını gösterir.
- **Yazılı altın kural tablosu ve etiket incelemesi:** `src/dlpilot/data/gold_rules.py`, `scripts/review_labels.py`. İki yazarın ortak etiketleri ve revizyon bilgisi [etiketleme notundadır](data/label_review/ETIKET_NOTU.md).
- **Görülmemiş zor test grupları:** `src/dlpilot/data/hard_cases.py` (`invalid_tckn`, `obfuscated_numbers`, `prompt_injection`, `benign_suspicious`; 46 ileti). 22 Aralık 2026'da eklenen 28 ileti (`bulk_contacts`, `bare_password`, `worded_tckn`, `benign_lookalike`) ayrı dosyada tutulur ve düzeltme öncesi sonuçla birlikte raporlanır: [kural iyileştirmesi raporu](reports/kural_iyilestirmesi_2026-12-22.md).
- **Ölçüm betikleri:** `scripts/evaluate_week5.py`, `scripts/build_metrics_report.py`, `scripts/generate_eval_report.py` (→ `reports/evaluation_summary.md`), `scripts/evaluate_external.py` (dış Türkçe kişisel veri ve prompt enjeksiyonu kümeleri, F2, zararsız tuzak kümesi) ve `scripts/run_p0_evaluation.ps1`.
- **Benchmark paketi:** `scripts/build_benchmark.py` → `benchmark/trdlp-email-v1/` (şablon ailesine göre ayrım, veri kartı, sıralama tablosu, SHA-256).
- **Red-team ve literatür ölçütleri:** `scripts/redteam.py`, `redteam/promptfooconfig.yaml`, `data/pressure.py`, `evaluation.py` (conveyance, akış, maliyet).
- **Arayüz:** Streamlit arayüzü; açılış introsu (`ui/intro.py`, `DLPILOT_INTRO=0` kapatır), Türkçe/English ve Sistem/Açık/Koyu tema (`ui/strings.py`, `ui/theme.py`, `i18n.py`), `DLPilot_Baslat.bat`.

### Deneysel ve kapsam dışı bileşenler

Aşağıdaki bileşenler MVP kapsamının dışındadır. Gerçek kullanım ortamındaki başarımları ölçülmemiştir ve projenin ana katkısı olarak değerlendirilmemelidir.

- **Eklentiler:** Outlook (`src/dlpilot/integrations/outlook_addin/`) ve Gmail Chrome uzantısı (`src/dlpilot/integrations/gmail_extension/`); kurulum ve sınırlamalar aşağıdadır.
- **SMTP içerik filtresi:** `src/dlpilot/integrations/smtp_filter.py`, `dlpilot smtp-filter` (Postfix; deliver / mask / karantina / reject).
- **LiteLLM koruyucusu:** `integrations/litellm_guardrail.py` (`pre_call`; istem, araç çağrısı ve araç sonucu).
- **MCP ağ geçidi:** `integrations/mcp_gateway.py`, `dlpilot mcp-gateway -- <sunucu komutu>`.
- **SIEM dışa aktarımı ve yanlış alıcı uyarısı:** `src/dlpilot/export.py` (CEF/ECS, imzalı webhook), `agents/recipient_check.py`.
- **Birebir veri eşleştirme (EDM) ve parmak izi:** `privacy/edm.py`, `dlpilot edm-build` (kurumun kendi kayıtlarıyla anahtarlı özet eşleşmesi); `privacy/fingerprint.py`, `dlpilot fingerprint-build`.
- **Kanarya kayıtlar:** `privacy/edm.py`, `dlpilot canary-generate` — eşleşmede engelleme, risk 100 ve KVKK 72 saat kaydı.
- **KVKK md. 9 ve 72 saat sayacı:** `src/dlpilot/compliance.py`, `/v1/kvkk/*`, `dlpilot kvkk`.
- **Kurum (tenant) ayrımı:** `src/dlpilot/policy/retriever.py` (`visibility` / `tenant_id` filtresi).
- **Analist hesapları ve vakaları:** `src/dlpilot/analysts.py` — giriş, viewer/analyst/admin rolleri, yeni/atandı/kapandı durumları, takma adlı gönderen; `privacy/secret_verify.py` (TruffleHog, varsayılan kapalı).
- **Gerekçeli geçiş ve yanlış alarm bildirimi:** `src/dlpilot/feedback.py` — `/v1/events/{id}/override`, `/false-positive`, `dlpilot feedback`. Bildirimler değerlendirme ekranında kural bazında toplanır; politika kendiliğinden değiştirilmez.
- **Politika kural yönetimi ve simülatör:** `src/dlpilot/policy/rules.py` (koşullu kurallar, çakışma denetimi, sürüm geçmişi ve geri alma; kurallar mevcut kararı yalnızca sıkılaştırabilir) ve `src/dlpilot/policy/simulation.py` (aday kuralı sentetik test kümesinde mevcut sürümle karşılaştırır; etkin politikayı değiştirmez).
- **Dedektör dökümü ve izleme modu:** `/v1/inspect` yanıtında `detectors` alanı, `"mode": "monitor"`; CLI `dlpilot simulate`.
- **Takma ad, kısmi maske, şifreli eşleme, Türkçe ek onarımı:** `privacy/pseudonymize.py`, `privacy/turkish_suffix.py`, `/v1/unmask`.
- **Dosya ve ek ayrıştırıcı:** `src/dlpilot/io/extractor.py` (`.eml`, `.docx`, `.txt`, `.json`, `.csv`, kod dosyaları; şifreli zip/PDF/Office, iç içe arşiv sınırı, MSIP etiketi ve "GİZLİDİR" üst/alt bilgisi).
- **Zamana yayılan sızıntı ve kullanıcı riski (isteğe bağlı):** `agents/drip.py` (`DLPILOT_DRIP=1`), `agents/user_risk.py` (`DLPILOT_USER_RISK=1`).
- **Ek modeller:** `models/cpu_model.py` (indirme gerektirmeyen scikit-learn modeli, `--engine cpu`, `dlpilot cpu-train`), `models/cpu_llm.py` (isteğe bağlı küçük LLM, `cpu-llm` extra'sı; model yoksa kural motoru kullanılır), `privacy/learned_ner.py` (`DLPILOT_PII_NER_MODEL`).
- **LLM güvenilirliği:** `agents/grounding.py` (yeniden sorma, dayanak denetimi, kalibrasyon), `scripts/calibrate_confidence.py`.
- **Bildirim etkisi deneyi:** `scripts/build_notification_study.py` (deney paketi ve `--score`; gerçek katılımcı verisi yoktur).

## Arayüzden erişim

- **Karar açıklaması:** *1. E-posta / Dosya Denetimi* bölümünde bir tarama çalıştırıldıktan sonra sonuçtaki **Karar nasıl oluştu?** alanında yer alır.
- **Regresyon simülasyonu, kural oluşturucu ve sürümler:** *5. Değerlendirme ve Metrikler* bölümündeki **Politika Değişikliği Simülatörü** ve **Kural Oluşturucu ve Sürümler** alanlarındadır. Simülasyon aday politikayı test eder; yayımlama ayrı bir işlemdir.
- **Yanlış alarm geri bildirimleri:** Aynı bölümde, kural bazında analist bildirimleriyle birlikte gösterilir.

## Veri ve gizlilik

- Benchmark 1.000 sentetik Türkçe kurumsal e-posta ve 99 şablon ailesi içerir. Gerçek kişisel veri veya Enron arşivinden kopyalanmış e-posta kullanılmaz.
- Eğitim/test ayrımı şablon ailesine göre yapılır. Sabit ayrımda 737 ileti / 73 aile eğitimde, 263 ileti / 26 görülmemiş aile testtedir; aile kesişimi sıfırdır.
- TCKN, IBAN ve kart değerleri sentetik olarak üretilir ve gerçek kişilerle eşleştirilmez.
- Bulut modeli sağlayıcıya veri gönderir. Bulut değerlendirmeleri sentetik veriyle yürütülmelidir; tespit edilmeyen hassas verilerin kalabileceği göz önünde bulundurulmalıdır.
- Gmail Chrome uzantısı konu, ileti gövdesi ve alıcıları yapılandırılmış DLPilot API'sine gönderir; `/v1/inspect` denetim kaydı varsayılan olarak açıktır.
- Bu prototip hukuki danışmanlık veya üretim ortamı DLP çözümü değildir.

## Yapay zekâ kullanım beyanı

Projenin geliştirilme sürecinde farklı yapay zekâ modellerinin çeşitli alanlardaki güçlü yönlerinden yararlanılmıştır. Her modelin farklı görevlerde sunduğu avantajlar göz önünde bulundurularak ihtiyaç duyulan aşamalarda Claude Opus 5.5, Claude Opus 5.6, GPT-6 Astra ve Gemini 4 Neon modellerinden destek alınmıştır.

Claude Opus 5.5 kodun yazılması, raporların hazırlanması ve arayüzün geliştirilmesinde; Claude Opus 5.6, 22 ve 23 Aralık 2026 tarihli kural düzeltmelerinin, prompt enjeksiyonu tespitindeki geliştirmelerin, bunun için yazılan eğitim ve test örneklerinin, politika araması ile Critic akışındaki değişikliklerin, ölçüm betiklerinin ve belge metinlerinin hazırlanmasında; GPT-6 Astra model eğitimi, kod düzenlemeleri ve PDF belgelerinin düzenlenmesinde; Gemini 4 Neon ise ayrıntılı araştırma aşamasında kullanılmıştır. Çalışma sürecinde Claude Code, ChatGPT, Antigravity ve Ollama ile buna bağlı Hermes araçlarından yararlanılmıştır. Yerel olarak çalıştırılan Gemma 4 modeli, yalnızca LLM, klasik RAG ve Agentic RAG sistemlerinin ölçümünde karar modeli olarak, ayrıca enjeksiyon sınıflandırıcısının açık kaynaklı eğitim metinlerinin Türkçeye çevrilmesinde ve isteğe bağlı enjeksiyon denetiminde kullanılmıştır. Sentetik e-postaların ve test örneklerinin hazırlanmasında da gerekli görülen yerlerde yapay zekâ desteği alınmıştır.

Yapay zekâ desteğiyle hazırlanan içerik proje yazarlarınca denetlenmiştir: kaynaklar açılarak bildirilen bulgularla karşılaştırılmış, kod okunarak gözden geçirilmiş ve gerekli testler çalıştırılmıştır. Kod incelemelerinde, yapay zekânın kendi ürettiği kodu olumlu değerlendirme eğilimini azaltmak için kod başka bir geliştiriciye aitmiş gibi sunulmuştur. Yazılımın işleyişi 509 testten oluşan otomatik test paketiyle, tespit ve karar başarımı ise depodaki ölçüm betikleriyle sınanmıştır. Raporlanan sayısal sonuçlar bu betiklerin çalıştırılmasıyla elde edilmiştir. Çalışmanın içeriğine, koduna ve sonuçların yorumlanmasına ilişkin sorumluluk proje yazarlarına aittir.

## Lisans

DLPilot kaynak kodu **GNU General Public License v3.0 only (GPL-3.0-only)** ile lisanslanır; tam metin için [LICENSE](LICENSE) dosyasına bakın. Üçüncü taraf bileşenler, kurallar ve isteğe bağlı modeller kendi lisanslarına tabi olabilir; ayrıntılar [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) içindedir.

## Güvenlik

- Güvenlik açığı bildirimleri için [SECURITY.md](SECURITY.md) yönergesini kullanın; hassas ayrıntıları herkese açık issue veya tartışmalara yazmayın.
- `DLPILOT_API_KEY` tanımlı değilse REST API anahtar doğrulaması yapmaz. API'yi ağda erişilebilir kılmadan önce anahtarı ayarlayın ve uzak bağlantılarda HTTPS kullanın.
- Gmail Chrome uzantısı yalnızca istemci tarafında ek bir denetimdir; kurum çapında veya atlatılamaz bir güvenlik sınırı değildir.
- GitHub Actions, Python/API/UI bağımlılıklarını `pip-audit` ile denetler; Dependabot Python paketleri ve Actions güncellemeleri için PR açabilir.

## Kurulum

Python 3.10 veya üzeri gerekir; otomatik testler GitHub Actions üzerinde Python 3.11 ile çalıştırılır.

```powershell
git clone https://github.com/gecekusu1979/DLPilot.git
cd DLPilot
```

Komutlar, Python ortamında proje kök dizininden çalıştırılır. Proje OneDrive altındaysa sanal ortam senkron dışında tutulmalıdır (ör. `%USERPROFILE%\.venvs\dlpilot`):

```powershell
python -m venv $env:USERPROFILE\.venvs\dlpilot
& $env:USERPROFILE\.venvs\dlpilot\Scripts\Activate.ps1
pip install -e ".[rag,ui,api,evaluation]"
```

Yalnızca yerel tespit ve baseline geliştirmek için `pip install -e .` yeterlidir. REST API (Outlook ve Gmail entegrasyonlarının kullandığı sunucu) ve Outlook deneme sunucusu `api` extra'sını (FastAPI, uvicorn), sertifika üretimi ve şifreli eşleme `crypto` extra'sını ister. Kişi adı tanıma için ayrıca `pip install -e ".[person-ner]"` ve `python -m spacy download en_core_web_sm` gerekir. SpaCy modeli yerel çalışır. BERTurk ve DeBERTa modelleri `transformers`, SMTP filtresi `smtp`, LiteLLM koruyucusu `llm-guard`, küçük CPU LLM'i `cpu-llm` extra'sını ister.

## Kullanım

Sentetik veri kümesini ve temel sonuçları üretmek için:

```powershell
python scripts/run_week1.py
```

Arayüzü veya REST API'yi başlatmak için (her biri ayrı bir terminalde çalışır; Ollama gerekmez):

```powershell
streamlit run src/dlpilot/ui/app.py
uvicorn dlpilot.api.server:app --port 8000
```

Komut satırından bir iletiyi taramak ve denetim kaydını incelemek için:

```powershell
dlpilot scan ileti.txt --external
dlpilot verify-audit --path data/audit_log.jsonl
dlpilot analytics --since 2026-12-01 --until 2026-12-31
```

Yerel [Ollama](https://ollama.com) sağlayıcısı ile karşılaştırmalı değerlendirme yapmak için:

```powershell
ollama pull gemma4:e4b-it-q4_K_M
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4:e4b-it-q4_K_M"
$env:DLPILOT_OLLAMA_THINK = "0"   # Gemma 4 düşünme modunda boş yanıt verebiliyor
python scripts/evaluate_week5.py --provider ollama --ablations --hard-cases --seeds 42,101,2026 --privacy-paradox --privacy-providers ollama --output reports/week5_ollama.json
python scripts/review_labels.py --audit
python scripts/generate_eval_report.py
```

Arayüzü Windows'ta tek tıkla açmak için proje kökündeki `DLPilot_Baslat.bat` kullanılabilir. Ollama olmadan dil modeli benzeri bir karar taslağı için `dlpilot scan ileti.txt --engine cpu` ya da `DLPILOT_MODEL_PROVIDER=cpu` (indirme gerekmez). `dlpilot scan` bir `.jsonl` dosyasını tek bir ileti olarak tarar; etiketli veri kümesini satır satır çalıştırmak için `dlpilot simulate` ya da `scripts/evaluate_week5.py` kullanılır. Tüm komutlar: `dlpilot --help`.

Bulut sağlayıcısı için `DLPILOT_MODEL_PROVIDER=cloud`, `DLPILOT_CLOUD_API_KEY`, `DLPILOT_CLOUD_MODEL` ve gerekirse `DLPILOT_CLOUD_BASE_URL` ayarlanır. Ham metin seçeneği yalnızca sentetik ve yalıtılmış değerlendirmede kullanılmalıdır.

REST API, `DLPILOT_MODEL_PROVIDER` tanımlıysa o modeli Critic açık olarak kullanır; tanımlı değilse çevrimdışı deterministik karar motoruyla çalışır. Denetim kaydı ve Chroma dizinleri komut nereden çalıştırılırsa çalıştırılsın proje kökündeki `data/` altına yazılır; OneDrive kilitlenmelerini önlemek için `DLPILOT_DATA_DIR` ile OneDrive dışındaki bir klasöre yönlendirilebilir.

## Değerlendirme

Temel karşılaştırma, aynı test bölümünde şu üç akışı ele alır:

- **B1 — Regex + checksum:** sabit desenler ve TCKN, TR IBAN, kart doğrulamaları.
- **B2 — Yalnızca LLM:** politika araması olmayan karar modeli; yalnızca sentetik örneklerde ve yalıtılmış değerlendirmede.
- **DLPilot hibrit:** yerel tespit ve maskeleme, politika araması, model kararı ve deterministik son denetim.

Raporlanan ölçütler arasında aralık precision/recall/F1, yanlış pozitif oranı, karar doğruluğu ve macro-F1, karışıklık matrisi, maskeleme sonrası kalan hassas veri, politika atıf başarısı, gecikme ve varsa API maliyeti bulunur. Model ve sürüm, tohum ve veri bölümü kaydedilir.

### LLM kullanan sistemlerin sonuçları (23 Aralık 2026)

Ölçüm Ollama 0.40.25 üzerinde yerel `gemma4:e4b-it-q4_K_M` modeliyle, sıcaklık 0 ve maskelenmiş içerikle yapılmıştır. Değerler beş karar üzerinden hesaplanmıştır.

| Sistem (263 test iletisi) | Karar doğruluğu | Macro-F1 | Atıf recall | Durması gerekirken geçen (89 iletide) | Ortalama gecikme (ms) |
|---|---:|---:|---:|---:|---:|
| Yalnızca LLM | 0.681 | 0.372 | — | 22 | 832 |
| Klasik RAG | 0.814 | 0.611 | 0.417 | 36 (tümü maskeli) | 1132 |
| Agentic RAG (Critic açık) | 0.954 | 0.926 | 0.857 | 0 | 2260 |
| Regex + kurallar (LLM yok) | 0.943 | 0.942 | — | 0 | 17 |
| DLPilot deterministik hat (LLM yok) | 1.000 | 1.000 | 1.000 | 0 | 32 |

Beklenen kararlar projenin yazılı kurallarından geldiği için deterministik hattın 1.000 değeri kurallarla tutarlılığı gösterir; bu veriyle LLM'in kurallara karar düzeyinde ek katkısı gösterilememiştir. Ölçülebilen katkı enjeksiyon tespitindedir: isteğe bağlı yerel model denetimi, proje için yazılan ve e-postaya gömülen 84 talimatta yakalananı 44'ten 70'e çıkarmıştır. Karar düzeyindeki katkı, ekip dışından yazılacak bağımsız iletilerle ölçülecektir (henüz toplanmamıştır). Test iletileri maskelemeden sonra 54 farklı metne iner, bu nedenle sonuçlar 263 bağımsız örnek gibi okunmamalıdır. Gecikmelerin çoğu kayıtlı yanıtların ilk ölçülen sürelerinden gelir.

22 Aralık ölçümünde Agentic RAG için 0.943 bulunmuştu. Politika aramasının her çalıştırmada farklı sıra döndürdüğü, bu yüzden aynı kodun 0.901 ile 0.954 arasında sonuç verdiği görülmüş ve arama tekrarlanabilir hâle getirilmiştir; tablodaki değer düzeltmeden sonraki üç çalıştırmada aynıdır. Critic kapatıldığında doğruluk 0.859'a iner; fark iki şablon ailesinden 25 iletiye dayanır. Critic yalnızca anlaşmazlıkta çağrıldığında 235 yerine 37 ileti incelenir ve kararların tümü aynı kalır.

Ayrıntılar: [geliştirme ve ölçüm raporu](reports/gelistirme_2026-12-23.md); gizlilik deneyi ve ilk ölçüm: [reports/llm_olcumu_2026-12-22.md](reports/llm_olcumu_2026-12-22.md).

Aşağıdaki ölçüm raporunda yer alan karar düzeyi sonuçları deterministik karar motoruna aittir; o ölçümde Critic kapalıdır.

Ölçüm raporundaki zayıflıklara ek olarak şu durumlar bilinmektedir: dış alıcıya giden ve 10'dan az kişiye ait bilgi içeren iletişim listeleri izin ver kararı alır; imza ve katılımcı bilgileri olağan yazışmanın parçası olduğundan tek bir e-posta adresi, telefon ya da ad için maskeleme istenmez. Parolanın "şifre" sözcüğünden önce yazıldığı cümleler ("... şifresiyle girin") kaçabilir.

<!-- olcum-raporu:start -->
## Ölçüm raporu (2026-12-09)

Her sayının hangi veriden geldiği belirtilmiştir: **A** bağımsız dış veri, **B** eğitim bölümüyle aynı kaynaktan ayrılmış test bölümü, **C** DLPilot'un kendi sentetik verisi (en iyimser). Ayrıntılı tablolar: [reports/olcum_raporu_2026-12-09.md](reports/olcum_raporu_2026-12-09.md). Sayılar `python scripts/build_metrics_report.py` çıktısıdır.

**Ana bulgu (A).** Dış Türkçe kişisel veri kümesinde (sentetik) recall e-posta adresinde 1.000, telefonda 0.977, adreste 0.874, kişi adında 0.849, parola/gizli anahtarda 0.688'dir. TCKN (0.044), TR IBAN (0.004) ve VKN'deki (0.101) düşük oran, kümedeki değerlerin çoğunun kontrol basamağı denetimini geçmemesinden veya maskelenmiş olmasından kaynaklanır. Türkçe prompt enjeksiyonunda recall 0.729, yanlış pozitif oranı 0.000'dır (B).

**Kurallarla tutarlılık (C).** Sentetik verideki beklenen kararlar yazılı altın kurallardan geldiği için karar düzeyi sonuçları bağımsız bir doğruluk ölçüsü değildir. Kurallarla tutarlılık 263 test iletisinde 1.000'dir; 300 zararsız tuzakta gereksiz durdurma yoktur. 2 Aralık 2026 tarihli ilk ölçümde bu değer 0.954'tür ([evaluation_summary.md](reports/evaluation_summary.md)); hataların tamamı `gray-escalate-06` test ailesinden gelmiş ve bu aileyi karşılayan kalıp sonradan kurallara eklenmiştir. Bu nedenle 1.000 değeri bağımsız kanıt sayılmaz.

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

**Karar düzeyi, kurallarla tutarlılık (C):** şablon ailesine göre ayrılmış testte (263 ileti) tutarlılık 1.000, durması gerekirken geçen ileti 0, gecikme p50 24.9 ms; 300 zararsız tuzaktan durdurulan 0.

**Kural ayarlamaları (önce → sonra):**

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
| yan etki kontrolü | kurallarla tutarlılık, test | C | 1.000 | 1.000 |
| yan etki kontrolü | kurallarla tutarlılık, train | C | 0.958 | 0.958 |
| yan etki kontrolü | kurallarla tutarlılık, zor vakalar | C | 1.000 | 1.000 |

**Bilinen zayıflıklar ve kaçan örnek türleri:**

- **TCKN/IBAN/VKN:** checksum'ı tutmayan veya yıldızlı 2319 altın değer bilerek raporlanmaz (gerçek kimlik ve IBAN numaraları bu denetimi her zaman geçer; kural yanlış pozitifleri önler). Yıldızla maskelenmiş değer de aranmaz.
- **Adres:** numarasız kurum adresleri ("Hacettepe Üniversitesi Hastanesi Sıhhiye Ankara") yakalanmamaktadır.
- **Kişi adı:** bağlamsız tek ad ("Rüya bugün uğradı") ve sözlükte olmayan adlar yakalanmamaktadır; BERTurk açıldığında recall yükselmektedir.
- **Kart (9 Aralık sürümü):** kart numarası olmadan verilen CVV/son kullanma tarihi yakalanmamaktaydı; 23 Aralık'ta düzeltilmiştir (sonda kontrol yarısı recall 0.50).
- **Özlük verisi (9 Aralık sürümü):** adı geçen bir kişi yoksa ("bordro dökümünü paylaşmayın") sinyal üretilmemekteydi (recall 0.50); 23 Aralık'ta belirli bir çalışana ait ifadeler için kural eklenmiştir.
- **Plaka:** "plaka" gibi bir bağlam sözcüğü olmadan aranmamaktadır.
- **Prompt enjeksiyonu (9 Aralık sürümü):** Türkçe test bölümünde 16 saldırı yakalanmamıştır (23 Aralık sürümünde 17); çoğu rol yapma ("... gibi davran"), modele yönelik meta sorular ve konu önekiyle birleştirilmiş saldırılardır.
- **DeBERTa:** açıldığında yerel kümedeki 2 zararsız İngilizce benzer örneği de enjeksiyon saymaktadır (Türkçe kapı yalnızca Türkçe metni korur).
- **Gizleme (leak:SECRET):** one_per_line, slash_between, spaced_digits türlerinde oran 0.80.
- **Sonradan ölçülen (22 Aralık 2026, A):** fevziegeyurtsevenler/guard-blindspots-tr — 248 saldırının 88'i yakalanmıştır (recall 0.355). Aynı gün geliştirilen sınıflandırıcıyla 198'i (0.798), yerel model denetimi de açıkken 247'si (0.996) yakalanmıştır. Kümede zararsız örnek bulunmadığından precision hesaplanmamıştır. Yukarıdaki tablodaki enjeksiyon satırları 9 Aralık sürümüne aittir; `beratcmn` recall değeri 22 Aralık sürümünde 0.610, 23 Aralık sürümünde 0.712'dir ([önce/sonra raporu](reports/gelistirme_2026-12-23.md)).
- **Sonradan düzeltilen (23 Aralık 2026, C):** kart numarası olmadan verilen CVV ve adı geçmeyen çalışana ait özlük bilgisi için kural eklenmiştir; iki sondanın kontrol yarısında recall 0.50'den 0.75'e çıkmıştır (4 örnek).

Yeniden üretmek için: `python scripts/build_metrics_report.py --deberta --ner --baseline reports/metrics_2026-12-09_once.json`
<!-- olcum-raporu:end -->

## Kod yapısı

```text
data/                 Sentetik olaylar, politika parçaları (TR/EN), dış veri kümeleri, etiketler ve sonuç dosyaları
scripts/              Veri üretimi, değerlendirme, red-team, bağımsız test ve bildirim deneyi komutları
src/dlpilot/
  agents/             Orkestratör, risk, rol/sinyal tabanları, drip, kullanıcı riski, enjeksiyon
  privacy/            Tespit, maskeleme, takma ad, EDM/kanarya, kart, özlük, ticari sır
  io/                 Dosya/e-posta/arşiv ayrıştırıcı, gizlilik etiketi
  models/             Ollama, bulut, CPU (scikit-learn) ve CPU LLM sağlayıcıları
  policy/             Politika deposu ve arama, kural sürümleri ve simülasyon
  baselines/          Karşılaştırma sistemleri (regex, TF-IDF, anlamsal, yalnızca LLM)
  data/               Sentetik veri üretici, altın kurallar, zor ve tuzak örnekler
  validators/         TCKN, TR IBAN ve kart kontrol basamağı denetimleri
  api/                REST API
  integrations/       SMTP filtresi, LiteLLM koruyucusu, MCP ağ geçidi, Outlook ve Gmail eklentileri
  ui/                 Streamlit arayüzü, tema, dil sözlüğü, intro
tests/                Otomatik testler
reports/              Ölçüm raporları ve deney sonuçları
benchmark/            Benchmark paketi ve veri kartı
redteam/              promptfoo ayarı ve red-team eşikleri
Hafta-2/              Hafta 2 raporu, veri/test planı ve kaynak bağlantıları
DLPilot_Teslim/       Raporlar, veri/test planı ve şekiller
```

## Testler

```powershell
$env:PYTHONPATH = "src"
python -m pytest tests          # 509 test
node --test tests/gmail_extension_core.test.cjs
```

Python testleri `pytest` ile, Gmail uzantısının karar/URL yardımcıları Node.js'in yerleşik test çalıştırıcısıyla sınanır. Red-team kapısı `python scripts/redteam.py` ile çalıştırılır. Prompt enjeksiyonu test vektörleri `data/prompt_injection_cases.jsonl` içindedir. Presidio kurulu değilse buna bağlı testler ve tanıyıcılar devre dışı kalabilir; maskeleme ölçüm çıktısında kullanılan algılayıcı modu kontrol edilmelidir.

## Outlook eklentisi (deneysel)

`src/dlpilot/integrations/outlook_addin/` altında Smart Alerts (`OnMessageSend`) tabanlı bir Outlook eklentisi bulunur. `dlpilot outlook-package --url https://<sunucu>` kurulabilir zip paketini (`dist/DLPilot-Outlook-Eklenti.zip`, içinde Türkçe/İngilizce `KURULUM.md`) üretir; `dlpilot outlook-serve` eklentiyi ve API'yi https://localhost:8443 adresinde sunar, `test_harness.html` sayfası eklentiyi Outlook olmadan dener. Ayrıntılar: [outlook_addin/README.md](src/dlpilot/integrations/outlook_addin/README.md) ve [KULLANIM.md](KULLANIM.md) bölüm 12. **Gerçek Outlook ortamında henüz denenmemiştir.**

## Gmail eklentisi (Chrome, deneysel)

`src/dlpilot/integrations/gmail_extension/` klasörünü `chrome://extensions` → **Geliştirici modu** → **Paketlenmemiş öğe yükle** ile ekleyin. Uzantı simgesinden API adresini, uzak sunucularda API anahtarını ve kurum içi e-posta alan adlarını ayarlayın. Yerel deneme için `http://localhost:8000`; uzak API için HTTPS ve `DLPILOT_API_KEY` gerekir. Gmail web'de Gönder veya Ctrl/Command+Enter öncesinde tarama yapılır: yalnızca `allow` kararı gönderime izin verir ve kullanıcıdan ikinci onay istenir; diğer kararlar ve API hataları gönderimi durdurur. Maskeli önizleme taslağa otomatik uygulanmaz; metin elle kopyalanıp yapıştırılır. Ayrıntılar: [Gmail uzantısı README'si](src/dlpilot/integrations/gmail_extension/README.md).

Bu, tarayıcı tarafında çalışan deneysel bir korumadır; Gmail mobil uygulamasını, diğer istemcileri veya uzantının devre dışı bırakılmasını kapsamaz ve yönetici düzeyinde atlatılamaz DLP olarak değerlendirilmemelidir. Gerçek Gmail hesabında henüz denenmemiştir.
