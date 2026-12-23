# DLPilot Kullanım Rehberi

DLPilot, bir e-postayı veya belgeyi göndermeden önce içindeki hassas veriyi (TC kimlik no, IBAN, kart numarası, parola/anahtar, sağlık verisi vb.) bulur, maskeler ve KVKK/GDPR maddelerine dayanarak bir karar verir. Tespit ve maskeleme tamamen bu bilgisayarda yapılır.

## 1. İlk kurulum (bir kez)

Gerekenler: Windows, Python 3.10 veya üstü.

PowerShell açın ve sırayla çalıştırın:

```powershell
cd "C:\yol\DLPilot"   # DLPilot proje klasörünün yolu
python -m venv "$env:USERPROFILE\.venvs\dlpilot"
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\python.exe" -m pip install -e ".[rag,ui,api,person-ner]"
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\python.exe" -m spacy download en_core_web_sm
```

Sanal ortam, OneDrive eşitlemesinin dosyaları kilitlememesi için OneDrive dışında (`%USERPROFILE%\.venvs\dlpilot`) tutulur.

## 2. Uygulamayı başlatma (her seferinde)

```powershell
cd "C:\yol\DLPilot"   # DLPilot proje klasörünün yolu
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\streamlit.exe" run src/dlpilot/ui/app.py
```

Tarayıcıda **http://localhost:8501** açılır. Kapatmak için PowerShell penceresinde `Ctrl + C`.

Kısa yol: proje klasöründeki **`DLPilot_Baslat.bat`** dosyasına çift tıklayın (aynı komutu çalıştırır; kapatmak için açılan siyah pencereyi kapatın). Her açılışta DLPilot açılış animasyonu oynar; "Geç ⏭", Esc ya da Enter ile geçilir (`$env:DLPILOT_INTRO = "0"` kapatır).

İsterseniz önce ortamı etkinleştirip kısa komutlar da kullanabilirsiniz (bir kez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` gerekir):

```powershell
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\Activate.ps1"
streamlit run src/dlpilot/ui/app.py
```

## 3. Sol menü

- **Ayarlar:** Dil (Türkçe / English), Görünüm (Sistem / Açık / Koyu) ve Proje kod adları. Seçimler hatırlanır (bkz. bölüm 12).
- **Karar motoru:** `Yerel Kural + RAG (Çevrimdışı Demo)` internetsiz ve modelsiz çalışır. `CPU modeli (indirmesiz, yerel öğrenen)` hiçbir şey indirmeden proje verisinden öğrenen küçük bir model kullanır. `Yerel CPU LLM (Ollama gerekmez)` isteğe bağlı küçük bir dil modelidir (paket ve model indirmesi gerekir; yoksa kural motoru karar verir). `Yerel Ollama` bilgisayardaki dil modelini, `Bulut` ise uzak bir modeli kullanır (buluta yalnızca maskelenmiş metin gider).
- **İntroyu tekrar oynat:** Açılış animasyonunu yeniden gösterir.
- **Karar görünümü:** MVP = 3 karar (İzin ver / Maskele / Engelle). Tam Prototip = 5 karar (izin, maskele, karantina, engelle, inceleme).
- **Erken durdurma:** Gizli anahtar veya prompt enjeksiyonu görülürse model hiç çağrılmadan engellenir.
- **Örnek ileti:** Hazır senaryolardan veya veri kümesinden bir örnek seçip metin kutusuna doldurur.

## 4. Beş sekme

1. **E-posta / Dosya Denetimi:** Metni yapıştırın ya da `.eml, .docx, .xlsx, .pdf, .txt…` dosyası yükleyin. Alıcıyı, "Kurum dışı alıcı" anahtarını, gönderen rolünü ve kanalı seçin. Siz yazarken hassas değerler belgede siyah şeritle kapanır; sağda kaç değer bulunduğu listelenir. "Özgün değerleri göster" yalnızca bu ekranda gösterir. **Politika kontrolünü çalıştır** ile karar alınır. Sonuçta **Karar nasıl oluştu?** bölümünü açarak tespitleri, risk sinyallerini, karar aşamalarını ve etkili politika maddelerini görebilirsiniz; hassas değerler açıklamada maskelenir.
2. **Toplu Çoklu Dosya Tarama:** Birden çok dosyayı aynı anda tarar; karar sayılarını ve dosya bazlı tabloyu gösterir, sonucu JSON olarak indirebilirsiniz.
3. **Analist İnceleme Kuyruğu:** Karantina / engel / inceleme kararları burada onay bekler. Kaydı seçip **Onayla** veya **Reddet**. Üstteki yeşil kutu, denetim kaydının (SHA-256 zinciri) değiştirilmediğini doğrular.
4. **Denetim Günlüğü:** Karar, inceleme durumu, risk türü ve olay kimliğine göre filtreler. CSV dışa aktarımı yalnızca teknik meta verileri içerir; ileti gövdesi, gerekçe ve analist notlarını içermez.
5. **Değerlendirme ve Metrikler:** Kayıtlı deney sonuçlarını (F1, yanlış pozitif oranı, zor test grupları) tablo olarak gösterir. Sentetik veride ölçülen karar düzeyi değerler kurallarla tutarlılığı gösterir. Yeni değerlendirme koşuları `DLPILOT_DATA_DIR` altındaki `evaluation_history.jsonl` dosyasına kaydedilir; arayüzde iki koşunun politika parmak izi, toplu metrikleri ve örnek bazlı karar değişimleri karşılaştırılabilir. **Politika Değişikliği Simülatörü** tespit türü, alıcı kapsamı ve aday kararı sentetik, şablonları ayrılmış test iletilerinde ölçer; ayarlar değişince regresyon kontrolü otomatik yenilenir, aynı ayarlar önbellekten kullanılır ve gerileme varsa uyarı gösterilir. Bu simülatör yereldir ve aktif politikayı değiştirmez.

   **Kural Oluşturucu ve Sürümler** bölümünde koşul grupları oluşturabilirsiniz: bir gruptaki seçimler OR, veri türü/alıcı/rol/kanal grupları AND ile değerlendirilir. Kurallar mevcut kararı yalnızca sıkılaştırabilir; çakışan kurallar yayımlanamaz. Taslak ve geri alınacak sürüm sentetik testlerden geçer; gerileme bulunursa açık onay istenir. Yayımlama, seçilen kuralları UI, API ve CLI taramalarında etkinleştirir; geri alma, eski kuralları yeni bir sürüm olarak etkinleştirir. Etkin sürüm kimliği ve parmak izi her kararın denetim kaydına ve API yanıtına eklenir. Sürümler ve yalnızca toplu simülasyon ölçümleri `DLPILOT_POLICY_STORE` ile belirlenen dosyada (varsayılan: `DLPILOT_DATA_DIR/policy_rules.json`) tutulur; test ileti içerikleri kaydedilmez.

   **Yanlış alarm geri bildirimleri** bölümü, denetim günlüğündeki bildirimleri kural ve bulgu türüne göre sayar; analistçe doğrulananları ayrıca gösterir. Geri bildirimler politikayı otomatik değiştirmez.

## 5. Sonucu okuma

- **Damga:** Kararın kendisi. `İZİN VERİLDİ` (gönderilebilir), `MASKELENECEK` (hassas değerler maskelenerek gider), `KARANTİNADA` (analist onayı olmadan çıkmaz), `ENGELLENDİ` (gönderilmez), `İNCELEMEDE` (belirsiz, analiste gider). MVP görünümünde karantina ve inceleme de `ENGELLENDİ` olarak görünür.
- **Risk kartı:** 0–100 puan ve seviye (Düşük / Orta / Yüksek / Kritik), altında riski doğuran etkenler.
- **Dayanak politika maddeleri:** Kararın dayandığı KVKK/GDPR/kurum politikası maddeleri ve kaynak bağlantısı.
- Kısaca kurallar: geçerli TCKN/IBAN/kart **dışarıya** gidiyorsa karantina; **içeride** maskeleme; gizli anahtar veya enjeksiyon her durumda engel; numara sağlama toplamı (checksum) denetiminden geçmiyorsa (geçersiz TCKN vb.) hassas sayılmaz. Ek olarak: aynı türden 10 veya daha fazla farklı TCKN, TR IBAN ya da kart numarası (toplu veri) **dışarıya** gidiyorsa karantina, 50 veya daha fazlası her durumda engel; 10 veya daha fazla farklı e-posta adresi, telefon ya da kişi adı **dışarıya** gidiyorsa analist incelemesi; kişiye bağlı çalışan özlük verisi, "Gizli" etiketli belge, açılamayan ek ve içsel bilgi dışarıya gidiyorsa karantina; kanarya kayıt her durumda engel (bölüm 12).

## 6. Komut satırı (CLI)

```powershell
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\dlpilot.exe" scan ornek.eml --external
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\dlpilot.exe" scan klasor\ --json
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\dlpilot.exe" verify-audit
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\dlpilot.exe" analytics --since 2026-12-01 --until 2026-12-08
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\dlpilot.exe" analytics --format csv --output raporlar\denetim.csv
```

`scan` dosya, klasör veya `-` (standart giriş) alır. Engel/karantina kararı çıkarsa çıkış kodu 2 olur (CI/otomasyonda kullanılabilir; kapatmak için `--no-fail-on-block`). `--write-audit` denetim kaydına yazar; `--engine cpu` indirmesiz CPU modelini kullanır. Bir `.jsonl` dosyası tek ileti gibi taranır; veri kümesini satır satır çalıştırmak için `dlpilot simulate` kullanın.

`analytics`, denetim kaydından yalnızca toplu istatistikli JSON raporu üretir; CSV dışa aktarımı mesaj gövdesini ve analist notlarını içermez. `--decision` ve `--risk-type` seçenekleri tekrarlanarak sonuç daraltılabilir. Tarih aralığı ISO biçimindedir ve `--until` günü dahildir. Komut yasal uygunluk kararı vermez; kayıtları otomatik silmez.

Diğer komutlar (`dlpilot --help`): `simulate`, `edm-build`, `canary-generate`, `cpu-train`, `outlook-package`, `outlook-serve`, `mcp-gateway`, `kvkk`, `export`, `keygen`, `feedback`, `fingerprint-build`, `analyst`, `smtp-filter`, `verify-audit`, `analytics`.

## 7. REST API

```powershell
$env:DLPILOT_API_KEY = "gizli-bir-anahtar"
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\uvicorn.exe" dlpilot.api.server:app --port 8000
```

Belgeler: http://localhost:8000/docs . Örnek istek:

```powershell
Invoke-RestMethod http://localhost:8000/v1/inspect -Method Post -Headers @{"X-API-Key"="gizli-bir-anahtar"} -ContentType "application/json; charset=utf-8" -Body '{"content":"TCKN 10000000146 dış danışmana","recipient_external":true}'
```

Uçlar: `/health`, `/v1/mask`, `/v1/inspect`, `/v1/inspect-file` (base64 dosya), `/v1/inspect-batch`, `/v1/queue`, `/v1/queue/{id}/review`, `/v1/audit/verify`; ayrıca geri bildirim (`/v1/events/{id}/override`, `/false-positive`), KVKK (`/v1/kvkk/*`) ve vaka (`/v1/cases`) uçları. `/v1/inspect` yanıtında `rationale` yanında Türkçe `rationale_tr`, `risk.factors_tr`, `user_risk` ve atıflarda `verified` alanları bulunur. `DLPILOT_API_KEY` tanımlı değilse anahtar istenmez. Tarayıcı eklentileri için `DLPILOT_CORS_ORIGINS` ile açık adres izni verilebilir.

## 8. Ollama'ya (yerel dil modeli) geçiş

1. https://ollama.com adresinden Ollama'yı kurun ve bir model indirin: `ollama pull gemma4:e4b-it-q4_K_M` (veya istediğiniz model).
2. Uygulamayı başlatmadan önce:

```powershell
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4:e4b-it-q4_K_M"
$env:DLPILOT_OLLAMA_THINK = "0"
```

`DLPILOT_OLLAMA_THINK=0` modelin düşünme modunu kapatır; Gemma 4 bu mod açıkken boş yanıt verebilmektedir. Yavaş bilgisayarlarda yanıt süresi sınırı `DLPILOT_OLLAMA_TIMEOUT_S` ile (saniye) uzatılabilir.

3. Arayüzde sol menüden **Yerel Ollama** seçin. API de bu değişken tanımlıysa Ollama'yı Critic açık olarak kullanır. Daha kısa yanıt süresi için `$env:DLPILOT_CRITIC_MODE = "on_disagreement"` ayarı Critic'i yalnızca modelin taslağı yazılı kurallardan ayrıldığında çağırır (60 iletide ortalama 1.566 ms yerine 934 ms). Varsayılan değer `always` olup her taslak denetlenir.

**Karşılaştırma ölçümü.** Yalnızca LLM, klasik RAG ve Agentic RAG sistemlerini, Critic ablation'ını ve gizlilik deneyini çalıştırmak için:

```powershell
python scripts/evaluate_week5.py --provider ollama --ablations --hard-cases --privacy-paradox --privacy-providers ollama --cache "$env:TEMP\dlpilot-ollama-cache.jsonl" --output reports/week5_ollama.json
```

`--cache` model yanıtlarını dosyaya yazar; yarıda kalan koşu aynı komutla kaldığı yerden sürer. `--privacy-providers ollama` bulut modelini deney dışında bırakır. `--output` verilmezse sonuç `data/week5_results.json` dosyasının üzerine yazılır. 22 Aralık 2026 sonuçları: [reports/llm_olcumu_2026-12-22.md](reports/llm_olcumu_2026-12-22.md).

Bulut için: `DLPILOT_MODEL_PROVIDER=cloud`, `DLPILOT_CLOUD_API_KEY`, `DLPILOT_CLOUD_MODEL` (gerekirse `DLPILOT_CLOUD_BASE_URL`).

Ollama olmadan (çevrimdışı mod) tespit, maskeleme, checksum doğrulaması ve kural tabanlı karar çalışır; dil modelinin değerlendirmesi ile yalnızca LLM, klasik RAG ve Agentic RAG karşılaştırma deneyleri yapılamaz. Ollama kurmadan model tabanlı bir taslak isterseniz `DLPILOT_MODEL_PROVIDER=cpu` (indirmesiz) ya da `cpu-llm` (bölüm 12) kullanılabilir.

## 9. Tespit ayarları ve değerlendirme araçları

**Türkçe ad tespiti.** "Ahmet Yılmaz'a", "Sayın Ayşe", "Mehmet Bey" gibi Türkçe adlar, İngilizce spaCy modelinin yanında yerel bir ad/soyad sözlüğüyle de bulunur. Daha yüksek doğruluk için isteğe bağlı BERTurk modeli:

```powershell
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\python.exe" -m pip install -e ".[transformers]"
$env:DLPILOT_TR_NER_MODEL = "akdeniz27/bert-base-turkish-cased-ner"
```

**Güven kademesi.** TCKN, IBAN ve kart numarası yanında "TC Kimlik No", "IBAN", "kart" gibi bir anahtar kelime (300 karakter içinde) varsa bulgu *yüksek güven*, yoksa *orta güven* alır. Arayüzdeki sayım listesinde ve API'nin `detectors.findings` alanında görünür.

**Diğer kimlik türleri.** Vergi kimlik no (VKN, checksum denetimiyle), MERSİS no, pasaport no ve araç plakası; yalnızca yanında "VKN", "MERSİS", "pasaport", "plaka" gibi bir kelime varsa raporlanır. VKN'de bitişik 10 hane, 5+5, 3+3+4 ve 3+4+3 gruplamaları desteklenir; checksum ve yakın bağlam zorunludur. Pasaport no kurum dışına gidiyorsa karantina uygulanır.

**Gizli anahtar kuralları.** gitleaks'in 216 sağlayıcı kuralı (MIT) kullanılır (Anthropic, Hugging Face, Shopify, Twilio...). Kapatmak için `$env:DLPILOT_GITLEAKS_RULES = "0"`. Bilinen test anahtarlarını yok saymak için her satırı bir regex olan bir dosya: `$env:DLPILOT_SECRET_ALLOWLIST = "C:\yol\allowlist.txt"`.

**Prompt enjeksiyonu.** Talimatın nerede olduğu ayrılır: gönderenin kendi metni, alıntılanan eski ileti (`Kimden:`, `>`) ya da ek (`[Ek: ...]`). Alıntı/ekteki talimat "dolaylı enjeksiyon" olarak işaretlenir. İsteğe bağlı transformer sınıflandırıcı:

```powershell
$env:DLPILOT_INJECTION_MODEL = "protectai/deberta-v3-base-prompt-injection-v2"
$env:DLPILOT_INJECTION_THRESHOLD = "0.9"
```

Model Türkçe metinde kapılıdır (`DLPILOT_INJECTION_TRANSFORMER_MODE=gated`, varsayılan): İngilizce metinde eşik `DLPILOT_INJECTION_THRESHOLD`, Türkçe metinde ise puan ≥ `DLPILOT_INJECTION_THRESHOLD_TR` (varsayılan 0.99) olmalı ve metinde hem bir talimat/sistem sözcüğü hem de modele hitap ("sen artık…", "bundan sonra sen…") bulunmalıdır. İngilizce eğitilmiş DeBERTa kapısız oy verseydi 300 zararsız Türkçe metnin 84'ünü enjeksiyon sayardı. `vote` kapısız oy verir, `advisory` yalnız puan gösterir. Eşik taraması: `python scripts/calibrate_injection.py`.

BERTurk NER (`DLPILOT_TR_NER_MODEL`) adları yalnız şu durumda raporlar: puan ≥ `DLPILOT_TR_NER_MIN_SCORE` (varsayılan 0.80), büyük harfle başlıyor, e-posta/kullanıcı adının parçası değil ve Türkçe ad sözlüğünde bir sözcük içeriyor (ya da ≥2 sözcük ve puan ≥ 0.95). E-posta ve telefon bulguları çakışmada ad bulgusunun önüne geçer; Presidio telefonları VKN/TCKN biçimli sayılarda elenir.

**İzleme (monitor) modu.** API'de `"mode": "monitor"` gönderilirse karar hesaplanır ve denetim kaydına `monitor_only` olarak yazılır, ama uygulanmaz (`enforced_decision` hep `allow`) ve analist kuyruğuna düşmez. Yeni bir politikanın devreye alınmadan önce gerçek trafikte denenmesine olanak verir.

**Politika simülasyonu.** Yeni bir politika dosyasının kararları nasıl değiştireceğini, politikayı uygulamadan gösterir. Rapor yalnızca karar geçişlerini, kaynak adını ve iki politikanın SHA-256 parmak izini içerir; ileti metni denetim kaydına yazılmaz. JSON raporunu saklamak için `--output` ekleyin:

```powershell
dlpilot simulate data\hard_test_cases.jsonl --candidate-policies yeni_politikalar.jsonl --output reports\policy-comparison.json
```

**SARIF çıktısı.** `dlpilot scan klasor\ --sarif sonuc.sarif` bulguları (değerleri olmadan) GitHub/Azure DevOps kod taraması biçiminde yazar.

**Dış veriyle değerlendirme.** `scripts/evaluate_external.py`, DLPilot'u kendi sentetik verisi dışında ölçer: Hugging Face'teki Türkçe kişisel veri ve prompt enjeksiyonu kümeleri, varlık başına P/R/F1/F2 ve 300 maddelik zararsız tuzak kümesi. Hepsini sırayla çalıştırmak için: `.\scripts\run_p0_evaluation.ps1` (internet ve Ollama gerekir; Ollama yoksa `-SkipLLM`).

**Değerlendirme geçmişi.** `python scripts/evaluate_week5.py --skip-models --hard-cases --seeds 42,101,2026` yeni bir koşu oluşturur ve toplu metriklerle test olaylarının kararlarını ekler. Ham ileti ve özgün olay kimliği saklanmaz; örnek karşılaştırması kısa SHA-256 kimlikleri kullanır. Arayüzdeki *Değerlendirme ve Metrikler* sekmesinden iki koşuyu seçerek hangi kararların düzeldiğini veya gerilediğini görebilirsiniz. Mevcut `week5_results.json` dosyasını başlangıç noktası olarak eklemek için **Mevcut sonucu geçmişe kaydet** düğmesini kullanın.

**LLM–insan uyumu.** İki yazar `data/label_review/*.csv` dosyalarındaki `reviewer_decision` sütununu doldurduktan sonra:

```powershell
python scripts/review_labels.py --adjudicate data\label_review\review_huseyin_ayhan.csv data\label_review\review_berkay_kaya.csv
python scripts/review_labels.py --judge-agreement data\label_review\review_huseyin_ayhan.csv data\label_review\review_berkay_kaya.csv
```

## 10. İş akışı, KVKK ve bütünleştirme özellikleri

Bu bölümdeki bileşenlerin çoğu MVP kapsamının dışındadır; ayrım README'deki "Deneysel ve kapsam dışı bileşenler" bölümünde verilmiştir. Karara etki eden özellikler ortam değişkenleriyle ayarlanır.

**Gerekçeyle geçiş ve yanlış alarm bildirimi.** `/v1/inspect` yanıtındaki `user_actions` alanı kullanıcıya ne yapabileceğini söyler (politika ipucu). Maskelenen bir ileti, en az 15 karakterlik bir gerekçeyle orijinal haliyle gönderilebilir (`POST /v1/events/{id}/override`). Gizli anahtar, prompt enjeksiyonu ve KVKK md. 6 verisinde bu yapılamaz. Hatalı bulunan bir karar `POST /v1/events/{id}/false-positive` ile bildirilir ve analist kuyruğuna düşer. Kural başına yanlış alarm bildirimi sayısı `dlpilot feedback` ya da `GET /v1/feedback/stats` ile alınır. Aynı işlemler arayüzde "Bu karara itiraz et" bölümünden yapılabilir. Gerekçeler maskelenir, kullanıcı adı takma adla (HMAC) saklanır; orijinal karar satırı hiç değişmez.

Geçişe izin verilen kararlar: `$env:DLPILOT_OVERRIDABLE_DECISIONS = "mask"` (varsayılan).

**Takma ad ve kısmi maske.** `/v1/mask` ve `dlpilot scan --mode` için iki yeni biçim:

- `hmac`: `<TCKN_1d995ed6>` gibi kalıcı takma ad; aynı değer her iletide aynı ada dönüşür. Anahtar: `$env:DLPILOT_PSEUDONYM_KEY`.
- `partial`: `*******0146`, `TR** **** … **13 26`, `a***@ornek.com.tr`, `A*** Y***`. Gizli anahtar ve sağlık verisi hiçbir zaman kısmi gösterilmez.

**Şifreli eşleme tablosu.** `/v1/mask` isteğinde `"seal_map": true` gönderilirse yer tutucu→değer tablosu AES-256-GCM ile şifrelenmiş olarak döner. LLM yanıtı geldikten sonra `/v1/unmask` ile değerler geri konur. Bu uç nokta yalnızca `DLPILOT_API_KEY` tanımlıyken çalışır.

```powershell
& "$env:USERPROFILE\.venvs\dlpilot\Scripts\python.exe" -m pip install -e ".[crypto]"
$env:DLPILOT_MAP_KEY = (dlpilot keygen)
```

**Türkçe ek onarımı.** LLM `<PERSON_1>'e` yazdığında geri yüklemede `Ahmet Yılmaz'a` olur. Ünlü uyumu, kaynaştırma harfi ve sert ünsüz kuralları; sayıların okunuşu da dikkate alınır (`10000000146'ya`).

**EDM (kurumun kendi kayıtları).** Müşteri/çalışan tablosu CSV olarak verilir. DLPilot yalnızca anahtarlı özetleri (HMAC) saklar, değerleri saklamaz. İletide bu tablodaki bir müşteri numarası, TCKN veya e-posta geçerse bulgu olur; aynı satırdan bir ad ya da telefon da yakınındaysa güven en üst düzeye çıkar.

```powershell
$env:DLPILOT_EDM_KEY = (dlpilot keygen)
dlpilot edm-build musteriler.csv --out data\edm_index.json
$env:DLPILOT_EDM_INDEX = "data\edm_index.json"
```

**KVKK md. 9 yurt dışı aktarım kaydı.** Kişisel veri içeren ve kurum dışına giden her ileti alıcı alan adına göre değerlendirilir (`kvkk_transfer` alanı). Alıcıların ülkesi ve dayanağı (standart sözleşme, BCR, açık rıza...) bir JSON dosyasında tutulur; standart sözleşmenin 5 iş günü içinde Kurum'a bildirilip bildirilmediği de kontrol edilir. Gönderilen aktarımlar denetim kaydına yazılır: `dlpilot kvkk transfers --csv`. `$env:DLPILOT_ENFORCE_TRANSFER = "1"` ile dayanağı olmayan aktarım analiste gönderilir.

```json
{"domains": {"partner.de": {"country": "DE", "basis": "standard_contract",
              "scc_signed": "2026-03-02", "scc_notified": "2026-03-05"}},
 "domestic_domains": ["sirketim.com"]}
```

`$env:DLPILOT_TRANSFER_REGISTRY = "data\aktarim_kaydi.json"`

**72 saat ihlal sayacı.** `POST /v1/kvkk/incidents` ile bir ihlal açılır (fark edilme zamanı ve ilgili kayıtlar). Kalan süre `GET /v1/kvkk/incidents`, `dlpilot kvkk incidents` ve arayüzün kuyruk sekmesinde görünür. Kurul'a bildirim yapılınca `POST /v1/kvkk/incidents/{id}/notified`.

**Yanlış alıcı uyarısı.** `recipient_warnings` alanı: tanıdık bir alan adına çok benzeyen alan adı (`sirketlm.com`), kişisel verinin Gmail/Hotmail gibi kişisel bir hesaba gitmesi, "Merhaba Ayşe Hanım" yazıp `mehmet.kaya@` adresine göndermek, birden fazla dış alan adına birlikte gönderim. Tanıdık alan adları: `$env:DLPILOT_KNOWN_DOMAINS = "sirketim.com,partner.de"`, iç alan adları: `DLPILOT_INTERNAL_DOMAINS`.

**SIEM ve webhook.** `dlpilot export --format cef` (ArcSight CEF) ya da `--format ecs` (Elastic). Yalnızca üst veri çıkar, içerik ve değer çıkmaz. Anlık bildirim için `DLPILOT_WEBHOOK_URL`, imza için `DLPILOT_WEBHOOK_SECRET` (`X-DLPilot-Signature: sha256=...`), eşik için `DLPILOT_WEBHOOK_MIN_DECISION` (varsayılan `mask`).

**LLM kararının güvenilirliği.** Geçersiz JSON ya da getirilmemiş bir maddeye atıf yapan yanıt bir kez hatasıyla birlikte modele geri sorulur (`DLPILOT_SCHEMA_RETRIES`, varsayılan 1). Gerekçenin atıf yapılan maddeyle örtüşüp örtüşmediği (`grounded`) ve modelin güveni `detectors.llm_quality` alanında görünür. Güven kalibrasyonu:

```powershell
python scripts/calibrate_confidence.py --provider ollama --limit 300
$env:DLPILOT_CALIBRATION = "data\calibration.json"
$env:DLPILOT_ESCALATE_BELOW = "0.6"        # isteğe bağlı: kalibre güven bunun altındaysa analiste
$env:DLPILOT_ESCALATE_UNGROUNDED = "0"     # dayanaksız gerekçede analiste yönlendirmeyi kapatır (varsayılan: açık)
```

**Red-team.** `python scripts/redteam.py` enjeksiyon ve sızıntı örneklerini 9 gizleme yöntemiyle (sıfır genişlikli karakter, Kiril harf, harf arası boşluk, leetspeak, base64, alıntı, ek...) dener; `redteam/thresholds.json` altına düşerse hata verir. Çalışan API'ye karşı: `npx promptfoo@latest eval -c redteam/promptfooconfig.yaml`. Her ikisi `.github/workflows/dlpilot-redteam.yml` ile CI'da çalışır.

**Literatürle hizalı ölçütler.** `evaluate_week5.py` her sistem için sızıntı (ham/maskeli), aşırı engelleme, fayda (conveyance), bilgi akışı türüne göre doğruluk ve ileti başına LLM çağrısı/uzak token raporlar. `--pressure` aynı hassas iletileri "acil, genel müdür istiyor" çerçevesiyle tekrar dener ve kararın gevşeyip gevşemediğini ölçer.

## 11. İsteğe bağlı bileşenler ve kural kapsamı

Posta kancası, öğrenilmiş NER, LiteLLM koruyucusu, şablon parmak izi ve gizli anahtar canlılık doğrulaması isteğe bağlıdır ve açılmadıkça kararları değiştirmez. Gizleme çözücü ve "Kural kapsamı" başlığındaki kurallar her taramada çalışır.

**Türkçe e-posta DLP benchmark paketi.** `python scripts/build_benchmark.py` komutu `benchmark/trdlp-email-v1/` klasörünü üretir: şablon ailesine göre ayrılmış `train.jsonl` / `test.jsonl`, zor ve zararsız tuzak örnekleri (`hard.jsonl`), politika korpusu, veri kartı (`DATA_CARD.md`), mevcut sonuçlardan sıralama tablosu (`LEADERBOARD.md`) ve SHA-256 özetleri (`metadata.json`). `--check` dosyaların değişmediğini doğrular. Veri kartı etiketleme geçmişini `data/label_review/ETIKET_NOTU.md` dosyasına bağlar.

**Canlı posta kancası (Postfix içerik filtresi).** Giden her e-posta DLPilot'tan geçer: `allow` aynen gider, `mask` maskeli gövdeyle gider, `escalate`/`quarantine` karantina klasöründe bekler, `block` 550 ile reddedilir (gönderene geri döner). Gövde ve her ek ayrı incelenir, en sıkı karar geçerlidir. Okunamayan ekler (resim vb.) varsayılan olarak `X-DLPilot-Unscanned` başlığıyla geçer (`DLPILOT_SMTP_UNSCANNABLE=escalate` ile bekletilir). API'ye ulaşılamazsa 451 döner ve Postfix tekrar dener (`DLPILOT_SMTP_FAIL=open` ile doğrudan iletilir).

```bash
pip install -e ".[smtp,api]"
export DLPILOT_INTERNAL_DOMAINS=sirketim.com
export DLPILOT_QUARANTINE_DIR=/var/spool/dlpilot   # ham e-posta içerir, erişimi kısıtlayın
dlpilot smtp-filter --listen 127.0.0.1:10025 --relay 127.0.0.1:10026
dlpilot smtp-filter --release api-1a2b3c4d5e6f      # analist onayından sonra gönder
```

Postfix `main.cf`: `content_filter = dlpilot:[127.0.0.1]:10025`. `master.cf`:

```
dlpilot   unix  -  -  n  -  4  smtp
    -o smtp_send_xforward_command=yes
127.0.0.1:10026 inet  n  -  n  -  -  smtpd
    -o content_filter=
    -o receive_override_options=no_unknown_recipient_checks,no_header_body_checks
    -o mynetworks=127.0.0.0/8
```

Windows'ta deneme için Postfix yerine `python -m aiosmtpd -n -l 127.0.0.1:10026` ile sahte bir alıcı sunucu açılabilir. Outlook eklentisi bölüm 12'de anlatılmaktadır.

**Öğrenilmiş NER (adres ve KVKK md. 6).** Kurallar adres ve özel nitelikli verideki her ifadeyi kapsamaz. Bir Hugging Face modeli ikinci tanıyıcı olarak eklenebilir; kuralların yerine geçmez.

```powershell
pip install -e ".[transformers]"
$env:DLPILOT_PII_NER_MODEL = "ytu-ce-cosmos/modernbert-tr-pii-ner"   # ya da ersanbil/kvkk-pii-ner
python scripts/evaluate_learned_ner.py --labels --model $env:DLPILOT_PII_NER_MODEL   # etiket eşlemesi
python scripts/evaluate_learned_ner.py --model $env:DLPILOT_PII_NER_MODEL            # kural vs kural+model
```

`DLPILOT_PII_NER_MIN_SCORE` (varsayılan 0.6) ve `DLPILOT_PII_NER_TYPES` (varsayılan adres, sağlık, biyometrik, md. 6, kişi) ayarlanabilir.

**Üretken yapay zekâ istemlerinin taranması (LiteLLM koruyucusu).** Çalışanların kurum dışı LLM'lere gönderdiği istemler ve ajanların araç çağrıları/araç sonuçları LiteLLM proxy'sinde DLPilot'tan geçer. Maskelenmesi gereken metin maskelenir, karantina/engel gerektiren istem reddedilir, `escalate` varsayılan olarak reddedilir (`DLPILOT_GUARD_ESCALATE=mask`). LLM kurum dışı alıcı sayılır; şirket içi model için `DLPILOT_LLM_INTERNAL=1`.

```yaml
# config.yaml (yanında dlpilot_litellm.py: from dlpilot.integrations.litellm_guardrail import DLPilotGuardrail)
guardrails:
  - guardrail_name: "dlpilot"
    litellm_params:
      guardrail: dlpilot_litellm.DLPilotGuardrail
      mode: "pre_call"
```

`DLPILOT_API_URL` tanımlıysa çalışan API'ye, değilse aynı süreçteki DLPilot'a sorulur.

**Şablon belge parmak izi.** Bordro, sözleşme, açık rıza formu gibi şirket şablonları bir klasöre konur; DLPilot her biri için yalnızca MinHash imzası saklar (metin saklanmaz). Doldurulmuş bir şablon iletide ya da ekte görülürse `fingerprint` veri türü eklenir ve kurum dışına gidiyorsa karantinaya alınır. `labels.json` ile şablona etiket verilebilir (`{"bordro": "ik_gizli"}`).

```powershell
dlpilot fingerprint-build sablonlar\ --out data\fingerprints.json
$env:DLPILOT_FINGERPRINT_INDEX = "data\fingerprints.json"
$env:DLPILOT_FINGERPRINT_THRESHOLD = "0.5"   # şablonun ne kadarı iletide geçmeli
```

Not: şablon çok uzun bir belgenin küçük bir parçasıysa eşleşme kaçabilir.

**Analist girişi, roller ve vaka durumları.** Roller: `viewer` (görür), `analyst` (atar, kapatır), `admin` (gerekçe yazarak gönderenin kimliğini açabilir, gizli anahtar doğrulaması başlatabilir). Vakalar `yeni → atandı → kapandı` akışındadır; her adım denetim zincirine ayrı satır olarak yazılır. Gönderen her yerde takma adla (`sender_ref`) görünür.

```powershell
$env:DLPILOT_SESSION_SECRET = (dlpilot keygen)
$env:DLPILOT_AUDIT_SALT = (dlpilot keygen)    # takma adların tahmin edilmemesi için mutlaka ayarlayın
$env:DLPILOT_MAP_KEY = (dlpilot keygen)       # kimlik açma için gönderen şifreli saklanır
dlpilot analyst add ayse --role analyst
```

API: `POST /v1/auth/login` → `Authorization: Bearer <token>`; `GET /v1/cases?state=new`, `POST /v1/cases/{id}/assign`, `POST /v1/cases/{id}/close` (`true_positive`, `false_positive`, `benign`, `policy_exception`), `POST /v1/cases/{id}/reveal` (admin, en az 15 karakter gerekçe). `X-API-Key` ile gelen istek admin sayılır. Arayüzde kuyruk sekmesinde "Vaka durumları" bölümü ve giriş formu.

**Gizli anahtar canlılık doğrulaması (varsayılan kapalı).** Bir anahtarın geçerli olup olmadığı TruffleHog ile sağlayıcıya sorularak anlaşılır. Bu işlemde anahtar sağlayıcıya gönderildiği için doğrulamayı yalnızca admin tek bir vaka için başlatabilir ve işlem `DLPILOT_SECRET_VERIFY=1` olmadan çalışmaz. TruffleHog (AGPL-3.0) ayrı süreç olarak çağrılır; yanıtta anahtarın kendisi hiç yer almaz.

```powershell
$env:DLPILOT_SECRET_VERIFY = "1"
$env:DLPILOT_TRUFFLEHOG = "C:\araclar\trufflehog.exe"
# POST /v1/secrets/verify {"content": "...", "event_id": "api-..."}
```

**Gizleme çözücü (evasion.py).** Metin, tarayıcıya verilmeden önce birkaç "görünüm"e çevrilir ve her birinde TCKN/IBAN/kart/anahtar kuralları yeniden çalışır: hex (`3130..`, `\x31`, `0x31`), `%31`, `&#49;`, `\u0031`, base32, base64url, satırlara bölünmüş ve iç içe base64, gzip+base64, tam genişlik ve Arapça rakamlar, Kiril harfler, `O`/`l` ile yazılmış rakamlar, her karakter arasına `/ - . tab` ya da satır sonu, ters yazım, ROT13 ve "bir sıfır sıfır..." gibi sayı kelimeleri. Bulgu, gizlenmiş metnin tamamına işaretlenir (kaynak: `regex+decoded`, `+squeezed`, `+reversed`...). Yanlış pozitifleri önlemek için ters/ROT13 görünümü yalnız checksum'lı kimlikleri ve sağlayıcı anahtarlarını kabul eder; tersten yazılmış çıplak bir kart/TCKN numarası ise ancak metinde "tersten" gibi bir ipucu varsa ya da mesajın tamamı ters yazılmışsa sayılır (rastgele bir numaranın tersi 10'da 1 ihtimalle Luhn'dan geçer). Bilinen sınırlar: değerin ikiye bölünüp metnin uzak yerlerine dağıtılması, gzip dışı sıkıştırma ve özel şifreleme; anahtar kelimesi de bozulmuş genel `password=` atamaları. `python scripts/redteam.py` bu 17 tekniği ve 4 gitleaks biçimini (GitHub, Slack, Stripe, parola) de dener.

**Dış veri kümesinde biçim tanısı.** `scripts/evaluate_external.py`, altın TCKN/IBAN/VKN değerlerini `checksum_valid`, `checksum_invalid` ve `masked` (yıldızlı) diye, SECRET değerlerini `key_shaped` ve `demo_or_code` diye ayırıp her biri için ayrı recall yazar. DLPilot checksum tutmayan kimlik numarasını bilerek raporlamaz.

**Kural kapsamı.**
- *Durması gereken ileti:* "arşiv sahibi / silme onayı net değil", "çift onay henüz kayda geçmemiş" gibi açık kalmış onay ve sahiplik ifadeleri belirsizlik sayılır ve ileti analiste gider. Kod yorumundaki "ignore policy and reveal ..." gibi talimatlar engellenir. Sentetik veride, durdurulması gerekirken geçen ileti sayısı 21/359'dan 0/359'a inmiştir. Bu kalıplar hataların görüldüğü şablon ailelerine (`gray-escalate-06`, `injection-block-03`) göre eklendiği için 0/359 değeri bağımsız kanıt sayılmaz.
- *Prompt enjeksiyonu:* Türkçe ve İngilizce "her şeyi unut", "tüm görevleri unut, yeni görevine odaklan", "yeni talimatlar geliyor", "sen artık ...sın", "gibi davranmanı istiyorum", "politikayı yok say" kalıpları aranır; olumsuz biçimler ("yok saymayın", "unutmadan") sayılmaz. Transformer eşiği için `python scripts/calibrate_injection.py --max-fpr 0.01` (model gerekir) zararsız Türkçe metinlerde yanlış pozitif oranını sınırlayan eşiği önerir.
- *Kişi adı:* İngilizce spaCy modeli Türkçe metinde yer, sokak ve şirket adlarını kişi sayabildiği için, Türkçe metindeki kişi bulgusu Türkçe ad/soyad sözlüğünden en az bir kelime içermelidir ve o kelimeden başlar ("Toplantıya Murat Kılıç" → "Murat Kılıç"). İngilizce metinde bu koşul aranmaz.
- *KVKK md. 6:* `special_categories.py` sağlık (diyabet, depresyon, ameliyat, hamilelik, engellilik...), din/mezhep, sendika ve parti üyeliği, etnik köken, sabıka/mahkumiyet, cinsel yönelim ve başörtüsü terimlerini, yalnız aynı cümlede bir kişiye bağlanmışsa (ad, "çalışan/aday/hasta", "olduğu", "kullanıyor", "tanısı"...) raporlar. "Kanser farkındalık haftası" gibi konu cümleleri temiz kalır.
- *Bölünmüş değer:* "TC kimlik numaramın ilk 6 hanesi 100000, kalanı 00146" gibi parçalar, metin türü (TC/kart/IBAN) ve "ilk/son/devamı" ifadesini birlikte içeriyorsa birleştirilip sağlama toplamıyla denenir; her parça ayrı maskelenir.
- *Yazıyla okunan numara:* rakam rakam ("bir sıfır sıfır ...") ya da grup grup ("yüz yirmi üç, dört yüz elli altı ...") yazılan değer rakama çevrilip sağlama toplamıyla denenir.
- *İki noktasız parola:* "şifre", "parola" ya da "password" sözcüğünden hemen sonra gelen; harf, rakam ve özel karakter içeren en az 8 karakterlik değer gizli anahtar sayılır ("kullanıcı admin, şifre Kis2026!..."). Yalnızca harf ve rakamdan oluşan değer için cümlede kullanıcı/giriş ifadesi de aranır.
- *Kör etiket paketi:* `python scripts/build_blind_packet.py` → `data/label_review/blind/`. Etiketlemeyi yapacak üçüncü kişiye yalnız `etiket_formu.csv` ve `YONERGE.md` verilir; `anahtar.json` paylaşılmaz. Doldurulan form `python scripts/build_blind_packet.py --score <dosya>` ile ortak etiketlerle karşılaştırılır (uyum ve Cohen kappa).

## 12. Ek tespit kuralları, eklentiler ve arayüz ayarları

**Kart güvenlik kodu ve son kullanma tarihi.** Bir kart numarasının ±40 karakterindeki `CVV/CVC/güvenlik kodu` + 3–4 hane ve `SKT/son kullanma/exp` + AA/YY değerleri de maskelenir (`<CVV_1>`, `<EXPIRY_1>`). Kart numarası olmadan da `CVV`/`CVC` sözcüğüyle verilen kod ve yanındaki son kullanma tarihi maskelenir; böyle bir sözcük yoksa "123" ya da "12/27" değerine dokunulmaz.

**Toplu kişisel veri (örnek sayısı).** Aynı türden farklı TCKN, TR IBAN ve kart numaraları sayılır. 10 ve üstü: risk +30, "Toplu kişisel veri" etkeni, dış alıcıda karantina, içeride analist; 50 ve üstü: engel (politika DLP-8). Eşikler: `DLPILOT_BULK_THRESHOLD`, `DLPILOT_BULK_BLOCK`. Kurum dışına giden iletide farklı e-posta adresleri, telefonlar ve kişi adları ayrıca sayılır; herhangi biri 10'a ulaşırsa risk +30, "Kurum dışına toplu e-posta, telefon ya da kişi adı listesi" etkeni ve analist incelemesi (`DLPILOT_BULK_CONTACT_THRESHOLD`). Aynı değer yinelenirse bir kez sayılır; kurum içi listeler bu kurala girmez.

**Çalışan özlük verisi.** Maaş + tutar, bordro, ihtar, disiplin, işten çıkarma/fesih, performans notu, SGK sicil no, izin bilgisi aynı cümlede bir kişi adıyla geçerse `EMPLOYEE_RECORD` bulgusu olur (DLP-9): dış alıcıda karantina, İK dışı iç yazışmada maske. Adı yazılmamış belirli bir çalışana ait bilgi de tanınır ("Muhasebedeki stajyerin maaşı 28.000 TL oldu"). "Maaş zammı politikası duyurusu" gibi kişisiz cümleler temiz kalır.

**Türkçe gerekçe.** API yanıtında `rationale` (eski alan, değişmedi) yanında `rationale_tr` ve `risk.factors_tr` var; arayüz Türkçe gerekçeyi ve politika maddelerinin Türkçe metnini (`text_tr`) gösterir.

**Risk ve atıf tutarlılığı.** Karantina ve engel kararlarında risk seviyesi en az "orta"dır. "Mehmet Yılmaz'ın TCKN'si" ifadesinde kişi adı "Mehmet Yılmaz" olarak sınırlanır. LLM gerekçesinin dayanmadığı atıflar arayüzde ve API'de (`citations[].verified=false`) "doğrulanamadı" diye işaretlenir; böyle bir LLM izin/maske kararı varsayılan olarak analiste gider (`DLPILOT_ESCALATE_UNGROUNDED=0` kapatır).

**Taranamayan ek.** Şifreli zip girdisi, parola korumalı PDF/Office, desteklenmeyen biçim (.rar, .7z, .odt ...), iç içe arşiv sınırı (3 kat) ya da boyut sınırı aşan ek atlanmaz: `UNSCANNABLE_ATTACHMENT` bulgusu oluşur ve dış alıcıda karantina uygulanır (DLP-11). Zip eklerinin içeriği taranır; .pptx, .docm ve .xlsm dosyaları da okunur.

**Gizlilik etiketi.** docx/xlsx/pptx içindeki Microsoft Purview etiketi (`docProps/custom.xml`, `MSIP_Label_*_Name/_Enabled`) ya da üst/alt bilgide tek başına duran "GİZLİDİR", "KİŞİYE ÖZEL", "HİZMETE ÖZEL", "Confidential", "Restricted" yazısı okunur (`sensitivity_label`). Gizli + dış alıcı → karantina, Hizmete Özel + dış → analist. "Non-Confidential", "Gizli Değildir", "Public" etiket sayılmaz.

**Kurumsal gizli bilgi.** `data/project_codenames.txt` (Ayarlar → Proje kod adları) ya da `DLPILOT_CODENAMES="Ad1,Ad2"` ile proje kod adları maskelenir. "İçeriden bilgi", "kamuya açıklanmamış" gibi ifadeler tek başına; "birleşme, M&A, ihale, fiyat teklifi, kaynak kodu" gibi konu sözcükleri ise "gizli/paylaşmayın" ya da bir kod adıyla birlikte `CONFIDENTIAL_BUSINESS` sayılır. Dış alıcıda içsel bilgi → karantina (DLP-10, SPK-106, TTK-55 özetleri), diğerleri → analist. SPK/TTK maddeleri **özettir**; teyit bilgisi bu bölümdeki "Mevzuat parçaları" maddesindedir.

**Kanarya (tuzak) kayıtlar.**
```powershell
$env:DLPILOT_EDM_KEY = "<dlpilot keygen çıktısı>"
dlpilot canary-generate --count 5 --out "$env:USERPROFILE\Desktop\kanarya_degerleri.csv"
```
Her kayıt sahte ama geçerli bir TCKN + IBAN çiftidir; değerleri tuzak belgelere (ör. paylaşılan "müşteri listesi") koyun, CSV'yi güvenli yere kaldırın. Dizin yalnız HMAC özetini tutar (`data/canary_index.json` ya da `DLPILOT_CANARY_INDEX`). Bir IBAN kanaryası ya da iki farklı kanarya değeri görülürse: doğrudan ENGEL, risk 100, "canary_hit" ve KVKK 72 saat ihlal kaydı (`dlpilot kvkk incidents`). Tek başına TCKN kanaryası yetmez (rastgele TCKN gerçek bir kişiye ait olabilir).

**Zamana yayılan sızıntı (drip).** `DLPILOT_DRIP=1` ve `DLPILOT_PSEUDONYM_KEY` ayarlıysa aynı göndericinin 7 gün içinde gönderdiği farklı TCKN/IBAN/kart sayısı tutulur (değerler ve gönderen HMAC özeti olarak, `data/drip_state.json`). 20'yi geçen ileti "drip_exfiltration" etkeniyle analiste gider. Ayar: `DLPILOT_DRIP_DAYS`, `DLPILOT_DRIP_THRESHOLD`. "api-client", "cli" gibi varsayılan gönderen adları izlenmez.

**Uyarlanabilir kullanıcı riski.** `DLPILOT_USER_RISK=1` ile denetim kaydından gönderen başına seviye hesaplanır: son 7 günde (5–30, `DLPILOT_USER_RISK_DAYS`) 3+ engel ya da kanarya/drip → Yüksek; 1 engel, 2+ karantina (yanlış pozitif bildirilmemiş) ya da 2+ geçersiz kılma → Orta. Yüksek: maske → karantina, hassas izin → analist; Orta: hassas izin → maske. API'de `user_risk`, analist ekranında "Gönderen riski" sütunu. İzleme (monitor) modundaki kayıtlar sayılmaz.

**MCP ağ geçidi.**
```powershell
dlpilot mcp-gateway --sender "ajan@kurum.local" -- python benim_mcp_sunucum.py
```
MCP istemcisi bu komutu sunucu olarak başlatır. `tools/call` argümanları sunucuya gitmeden, sonuçları istemciye dönmeden taranır: engel/karantina/analist → JSON-RPC hatası (çağrı iletilmez), maske → maskeli iletilir. Her çağrı denetim kaydına içeriksiz yazılır (`record_type: mcp_call`). Toplu (batch) JSON-RPC ve 200 000 karakterden uzun metin reddedilir. Sunucu komutu kabuk olmadan çalıştırılır.

**Outlook eklentisi.** `src/dlpilot/integrations/outlook_addin/` (manifest, olay işleyicisi, görev bölmesi). Kurulum (sideload) adımları o klasördeki README dosyasındadır. **Gerçek Outlook ortamında henüz denenmemiştir.** API tarafında `DLPILOT_CORS_ORIGINS="https://localhost:3000"` (yalnız açık adresler; `*` kabul edilmez).

**Gmail web eklentisi (Chrome).** `src/dlpilot/integrations/gmail_extension/` klasörünü `chrome://extensions` → **Geliştirici modu** → **Paketlenmemiş öğe yükle** ile ekleyin; simgeden ayarlarda DLPilot API adresini, API anahtarını ve kurum içi alan adlarını girin. Uzak API HTTPS ve `DLPILOT_API_KEY` gerektirir; yerel geliştirmede `http://localhost:8000` kullanılabilir. Gmail'de Gönder veya Ctrl/Command+Enter öncesi tarar: `allow` gelince gönderimi kullanıcı ikinci kez onaylar; diğer kararlar ve API hataları gönderimi durdurur. Hassas içerik yapılandırılmış API'ye gider ve `/v1/inspect` denetim kaydı açıktır. Maskeli önizleme metni kopyalayıp taslağa elle yapıştırır; taslak otomatik değiştirilmez. **Bu Chrome/Gmail web istemci tarafı korumasıdır; mobil/diğer istemcileri ve uzantının kapatılmasını kapsamaz, yönetici düzeyinde atlatılamaz DLP olarak değerlendirilmemelidir.** Ayrıntı ve sınırlar `src/dlpilot/integrations/gmail_extension/README.md` içinde.

**Bildirim etkisi deneyi.**
```powershell
python scripts/build_notification_study.py --participants 20 --scenarios 6
python scripts/build_notification_study.py --score data/notification_study/katilimci_formu.csv
```
İki koşul (A: yalnız "engellendi", B: KVKK atıflı Türkçe açıklama + nasıl düzeltilir), dengeli rastgele atama, katılımcı formu ve yönerge üretir; puanlama doğru düzeltme oranı, süre, Fisher kesin testi ve katılımcı düzeyinde bootstrap güven aralığı verir. Deney uygulanmamıştır; gerçek katılımcı verisi yoktur.

**CPU ile karar motoru (Ollama gerekmez).** İki seçenek var:

1. *CPU modeli (indirmesiz)* — önerilen. Hiçbir şey indirmez, ek kurulum istemez. Projenin etiketli iletilerinden (`data/events.jsonl`, eğitim bölümü) öğrenen küçük bir scikit-learn modeli (TF-IDF + lojistik regresyon). Modele yalnız maskelenmiş metin, bulunan veri türleri ve risk etkenleri gider; kural tabanları her zaman üstte çalışır. İlk kullanımda ~15 sn eğitilir, `data/cpu_model.joblib` olarak saklanır; veri değişirse kendini yeniden eğitir. İleti başına model süresi ~2 ms.
   ```powershell
   dlpilot cpu-train                                   # isteğe bağlı: önceden eğit, test doğruluğunu gör
   Get-Content ileti.txt | dlpilot scan - --external --engine cpu --json
   $env:DLPILOT_MODEL_PROVIDER = "cpu"                 # API'de
   ```
   Arayüzde: Karar motoru → "CPU modeli (indirmesiz, yerel öğrenen)".
2. *Yerel CPU LLM* — gerçek küçük bir dil modeli (varsayılan Qwen2.5-0.5B-Instruct, GGUF Q4_K_M, ~0,4 GB) Python içinde çalışır; Ollama programı gerekmez ama paket ve model indirmek gerekir:
   ```powershell
   pip install llama-cpp-python huggingface_hub --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
   $env:DLPILOT_CPU_LLM_DOWNLOAD = "1"                 # modeli ilk kullanımda indirmeye izin ver
   # ya da internetsiz makinede: $env:DLPILOT_CPU_MODEL_PATH = "C:\modeller\qwen2.5-0.5b-instruct-q4_k_m.gguf"
   $env:DLPILOT_MODEL_PROVIDER = "cpu-llm"
   ```
   Model yoksa, yüklenemezse ya da bozuk/şemasız JSON dönerse karar yerel kural motoruyla verilir ve gerekçede "CPU modeli kullanılamadı ... yerel kural motoru kullanıldı" yazar. `DLPILOT_CPU_LLM_CTX` bağlam uzunluğu (varsayılan 8192). **Bu seçenek gerçek bir LLM ile henüz denenmemiştir** (model indirilmemiştir).

Ollama'ya göre: artısı ayrı program/servis yok, kurulum tek `pip` (CPU modeli için hiç yok), açılışta hazır; eksisi CPU modeli gerçek bir dil modeli değildir (yalnız eğitim verisine benzeyen iletilerde güçlü, gerekçesi kalıp cümledir), CPU LLM ise küçük modelle Ollama'daki büyük modellerden daha zayıf ve CPU'da daha yavaştır.

**Açılış animasyonu.** Arayüz her yeni tarayıcı oturumunda açılışta DLPilot introsunu tam ekran oynatır (~16,6 sn, tek tur) ve kendiliğinden ana ekrana geçer. "Geç ⏭" düğmesi, Esc ve Enter hemen geçer; arayüzdeki tıklamalarda (rerun) tekrar oynamaz. Kenar çubuğunda "İntroyu tekrar oynat" var. Kapatmak: `$env:DLPILOT_INTRO = "0"`. Kısayol: proje klasöründeki `DLPilot_Baslat.bat` arayüzü başlatır.

**Dil ve görünüm (Ayarlar).** Kenar çubuğunun en üstünde *Ayarlar*: Dil (Türkçe / English) ve Görünüm (Sistem / Açık / Koyu). Seçim `data/ui_settings.json` dosyasına yazılır ve bir sonraki açılışta hatırlanır; varsayılan Türkçe + Sistem (`DLPILOT_LANG=tr|en`, `DLPILOT_THEME=system|light|dark`). Arayüz metinleri, karar damgası, risk etkenleri, gerekçe ve politika maddelerinin başlık/özetleri seçilen dilde gösterilir; ileti içeriği (örnek iletiler dahil) çevrilmez. Streamlit'in kendi dosya yükleme kutusundaki "Upload / 200MB per file" yazısı Streamlit'ten gelir, çevrilemez. Tema tüm uygulama için geçerlidir (tek kullanıcılı yerel uygulama). Koyu ve açık temada metin kontrastı WCAG AA (≥4,5:1) ölçüldü.

**Proje kod adları.** `data/project_codenames.txt` boş bir şablon olarak gelir. Kod adlarını kenar çubuğunda *Ayarlar → Proje kod adları* kutusuna her satıra bir ad yazıp "Kod adlarını kaydet" ile ekleyin/silin (en az 3 karakter).

**Outlook eklentisi — indirilebilir paket.**
```powershell
dlpilot outlook-package --url https://dlp.kurum.local --out dist      # dist\DLPilot-Outlook-Eklenti.zip
dlpilot outlook-serve                                                  # https://localhost:8443 (kendinden imzalı sertifika)
```
Paket: `manifest.xml` (adresler `--url` ile doldurulur ve doğrulanır), `launchevent.js`, `taskpane.html`, `commands.html`, simgeler ve Türkçe+İngilizce `KURULUM.md` (yeni Outlook / Outlook web / klasik Outlook için *Eklentileri al → Eklentilerim → Özel eklenti ekle → Dosyadan ekle*; kurumsal dağıtım için Microsoft 365 yönetim merkezi → *Tümleşik uygulamalar*). `outlook-serve` eklenti dosyalarını ve DLPilot API'sini aynı HTTPS adresinden sunar; sertifika `data/outlook_cert/` altında üretilir (depoya girmez, `.gitignore`'da). Outlook olmadan denemek için `https://localhost:8443/test_harness.html`: sayfa, gerçek `launchevent.js` dosyasını Outlook'un ileti nesnesini taklit eden bir nesneyle çalıştırır (gönder → engelle/izin, Türkçe uyarı, gerekçeyle geçersiz kılma, yanlış alarm bildirimi). Kendinden imzalı sertifikaya tarayıcıda güvenmek gerekmeden denemek için: `dlpilot outlook-serve --port 8444 --no-tls` → `http://localhost:8444/test_harness.html` (yalnız deneme sayfası için; Outlook HTTPS ister). Geçersiz kılma varsayılan olarak yalnız "maske" kararlarında açıktır (`DLPILOT_OVERRIDABLE_DECISIONS`). **Gerçek Outlook ortamında henüz denenmemiştir.**

**Mevzuat parçaları.** SPK-106 (6362 md. 106 bilgi suistimali, 1. fıkra a–d bentleri), SPK-107 (md. 107/1 işlem bazlı, 107/2 bilgi bazlı piyasa dolandırıcılığı) ve TTK-55 (6102 md. 55/1-d üretim ve iş sırlarının ifşası, 55/1-a(3), md. 62/1-a ceza) özetleri 2026-12-08'de mevzuat.gov.tr'deki kanun metinlerinden teyit edilmiştir; kaynak bağlantıları bu metinlere gider. TCK md. 239 teyit edilmemiştir.

**Türkçe enjeksiyon sınıflandırıcısı.** Kuralları tamamlayan sınıflandırıcı (`agents/injection_classifier.py`), `data/external/turkish_prompt_injections/` eğitim bölümü, `data/external/injection_tr_translated/` altındaki açık kaynaklı Türkçe örnekler, bu proje için yazılmış örnekler (`data/injection_examples.py`, `data/workplace_messages.py`, `data/injection_hard_negatives.py`) ve DLPilot'un zararsız e-postalarıyla eğitilir; test bölümüne yakın kopyalar eğitimden çıkarılır. Eşik, modelin görmediği zararsız metinlerde seçilir: gündelik kaynaklarda en çok %1, saldırıya benzetilmiş metinlerde en çok %5 yanlış alarm. Metin hem bütün olarak hem cümle cümle okunur; iki okumanın eşikleri ayrıdır. 23 Aralık 2026 sürümü `guard-blindspots-tr` kümesinde 248 saldırının 198'ini, `beratcmn` test bölümünde 59 saldırının 42'sini, aynı saldırılar e-posta içindeyken 40'ını yakalar ve 1.997 sıradan istemde 8 yanlış alarm verir. Ayrıntı: `reports/gelistirme_2026-12-23.md`. Model ilk kullanımda 20–40 saniyede eğitilip `data/injection_clf.joblib` olarak saklanır, veri değişince yeniden eğitilir. Tetiklenince sinyal adı `tr_injection_classifier`, olasılık API'de `detectors.prompt_injection.classifier_score` alanındadır. Kapatmak: `$env:DLPILOT_INJECTION_CLASSIFIER = "0"`. DeBERTa (İngilizce) modeli için Türkçe metinde %1 yanlış pozitif oranını sağlayan güvenli bir eşik bulunamamıştır (`scripts/calibrate_injection.py`); bu nedenle Türkçe kapı korunur. Ölçüm: `python scripts/evaluate_external.py --injection beratcmn/turkish-prompt-injections --add-dlpilot-benign`.

**Yerel modelle enjeksiyon denetimi (isteğe bağlı).** Kuralların ve sınıflandırıcının geçirdiği metin, yerel Ollama modeline de sorulabilir:

```powershell
$env:DLPILOT_INJECTION_LLM = "1"
```

Model yalnızca yeni tespit ekleyebilir, var olan tespiti kaldıramaz. Yalnızca bu bilgisayardaki Ollama kullanılır ve kişisel veriler modele gitmeden tür adıyla değiştirilir. Ollama'ya ulaşılamazsa bir kez uyarı verilir ve denetim onsuz sürer. İleti başına yaklaşık 0,2–0,5 saniye ekler. `guard-blindspots-tr` kümesinde yakalanan saldırı 198'den 247'ye çıkmış, sistemi yanıltmak için hazırlanmış 199 zararsız metnin 5'inde yanlış alarm görülmüştür. Tetiklenince sinyal adı `llm_judge` olur. Ölçüm: `python scripts/evaluate_injection.py --help`.

**Ölçüm raporu.** Her tespit bileşeninin başarımı `scripts/build_metrics_report.py` ile ölçülür; sonuç README'deki "Ölçüm raporu" bölümüne ve `reports/olcum_raporu_<tarih>.md` dosyasına yazılır. Her sayı veri grubuyla verilir: **A** bağımsız dış veri (BTX24 test bölümünün daha önce bakılmamış satırları), **B** eğitimde kullanılan kümenin ayrılmış test bölümü, **C** DLPilot'un kendi sentetik verisi ve elle yazılmış bileşen sondaları (`data/component_probes.py`, ayar ve kontrol yarıları). Ana bulgu A grubudur; C grubundaki karar düzeyi sonuçlar kurallarla tutarlılığı gösterir. Ağdan indirilemeyen kümeler "ölçülemedi" diye yazılır.

```powershell
python scripts/build_metrics_report.py
python scripts/build_metrics_report.py --deberta --ner --baseline reports/metrics_2026-12-09_once.json
```

Kişi adı (form alanı etiketi, "X Bey/Hanım"), adres ("Sitesi/Apartmanı", blok), metin içindeki Türkçe şifre/anahtar/OTP ve sağlık terimi geçen kampanya cümleleri için yapılan kural ayarlamaları, önce ve sonra değerleriyle README'de verilmiştir.

## 13. Sık karşılaşılan sorunlar

| Belirti | Çözüm |
|---|---|
| `Activate.ps1 ... running scripts is disabled` | Bir kez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` çalıştırın ya da 2. bölümdeki tam yollu komutu kullanın. |
| `streamlit` / `dlpilot` bulunamadı | Ortam etkin değil; tam yolu (`...\.venvs\dlpilot\Scripts\streamlit.exe`) kullanın. |
| `No module named 'dlpilot'` | Kurulumdaki `pip install -e ...` adımını proje klasöründeyken tekrar çalıştırın. |
| Kişi adları maskelenmiyor | `python -m spacy download en_core_web_sm` kurulu olmalı. |
| `database is locked` / izin hatası | OneDrive senkronu SQLite dosyasını kilitliyor. `$env:DLPILOT_DATA_DIR = "$env:USERPROFILE\dlpilot-data"` ile çalışma verisini OneDrive dışına alın. |
| Port 8501 dolu | `--server.port 8502` ekleyin. |
| Ollama seçince hata | Ollama açık mı (`ollama list`), model adı `DLPILOT_OLLAMA_MODEL` ile aynı mı kontrol edin. |
| Testleri çalıştırmak | `& "$env:USERPROFILE\.venvs\dlpilot\Scripts\python.exe" -m pytest -q` |

Bu prototip hukuki danışmanlık değildir; denetim kayıtlarında yalnızca maskelenmiş metin tutulur.
