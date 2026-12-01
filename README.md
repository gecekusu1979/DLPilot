# DLPilot

DLPilot, Türkçe kurumsal e-postalarda hassas veri sızıntısı riskini azaltmak için hazırlanmış bir veri kaybı önleme (DLP) karar destek prototipidir. İçerik önce yerelde taranıp maskelenir; karar akışında kamuya açık politika parçaları, dil modeli ve deterministik denetimler birlikte kullanılır.

## Proje ekibi

| Ad soyad | Öğrenci numarası | Telefon | E-posta |
|---|---:|---|---|
| Hüseyin Ayhan | 2526006063 | 0 530 646 24 42 | [ayhan43huseyin@gmail.com](mailto:ayhan43huseyin@gmail.com) |
| Berkay Kaya | 2526006071 | 0 533 509 52 00 | [berkyky@gmail.com](mailto:berkyky@gmail.com) |

## Proje dosyaları

- [Proje ekibi bilgileri](oku.txt)
- [Proje öneri raporu](DLPilot_Teslim/DLPilot_Proje_Oneri_Raporu.docx)
- [Literatür ve DLPilot raporu](DLPilot_Teslim/Huseyin_Ayhan_2526006063_DLPilot.docx)
- [Veri ve test planı](DLPilot_Teslim/DLPilot_Veri_ve_Test_Plani.docx)
- [DLPilot içerik işleme akışı (JPG)](DLPilot_Teslim/Sekiller/DLPilot_Islem_Akisi.jpg)
- [Değerlendirme düzeneği (JPG)](DLPilot_Teslim/Sekiller/DLPilot_Degerlendirme_Duzenegi.jpg)

## Sistem akışı

1. Türkçe e-posta metnini alır.
2. TCKN, TR IBAN, kart numarası, e-posta/telefon ve gizli anahtar örüntülerini yerelde arar; desteklenen değerleri doğrular ve bulguları maskeleyebilir.
3. Prompt enjeksiyonu ve bağlam risklerini değerlendirir.
4. Kamuya açık KVKK/GDPR parçalarını ve örnek proje politikasını yerel politika deposunda arar.
5. Karar modelini ve Critic aşamasını çalıştırır; şema, atıf ve deterministik politika tabanlarını doğrular.
6. İzin ver, maskele veya engelle önerisi üretir. Riskli ve belirsiz durumlar insan incelemesine yönlendirilir.

Agentic RAG akışı model çağrısından önce maskeleme yapacak biçimde tasarlanmıştır. E-posta gövdesi güvenilmeyen veri olarak ele alınır ve modelin araç erişimi kapalıdır. Prompt enjeksiyonu veya etkin gizli anahtarda çağrıyı atlayıp gönderimi durdurma hedefi, uygulama ve değerlendirme kapsamında ayrıca doğrulanmalıdır.

## Veri ve gizlilik

- Benchmark 1.000 sentetik Türkçe kurumsal e-posta ve 99 şablon ailesi içerir. Gerçek kişisel veri veya Enron arşivinden kopyalanmış e-posta kullanılmaz.
- Eğitim/test ayrımı şablon ailesine göre yapılır. Sabit ayrımda 737 ileti / 73 aile eğitimde, 263 ileti / 26 görülmemiş aile testtedir; aile kesişimi sıfırdır.
- TCKN, IBAN ve kart değerleri sentetik olarak üretilir ve gerçek kişilerle eşleştirilmez.
- Bulut modeli sağlayıcıya veri gönderir. Bulut değerlendirmeleri sentetik veriyle yürütülmelidir; tespit edilmeyen hassas verilerin kalabileceği göz önünde bulundurulmalıdır.
- Bu prototip hukuki danışmanlık veya üretim ortamı DLP çözümü değildir.

## Kurulum

Python ortamında proje kök dizininden:

```powershell
pip install -e ".[rag,ui,evaluation]"
```

Yalnızca yerel tespit ve baseline geliştirmek için `pip install -e .` yeterlidir. Kişi adı tanıma için ayrıca `pip install -e ".[person-ner]"` ve `python -m spacy download en_core_web_sm` gerekir. SpaCy modeli yerel çalışır.

## Kullanım

Sentetik veri kümesini ve temel sonuçları üretmek için:

```powershell
python scripts/run_week1.py
```

Yerel Ollama sağlayıcısı ile karşılaştırmalı değerlendirme ve demoyu başlatmak için:

```powershell
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4"
python scripts/evaluate_week5.py --provider ollama --ablations
streamlit run src/dlpilot/ui/app.py
```

Bulut sağlayıcısı için `DLPILOT_MODEL_PROVIDER=cloud`, `DLPILOT_CLOUD_API_KEY`, `DLPILOT_CLOUD_MODEL` ve gerekirse `DLPILOT_CLOUD_BASE_URL` ayarlanır. Ham metin seçeneği yalnızca sentetik ve yalıtılmış değerlendirmede kullanılmalıdır.

## Değerlendirme

Temel karşılaştırma, aynı test bölümünde şu üç akışı ele alır:

- **B1 — Regex + checksum:** sabit desenler ve TCKN, TR IBAN, kart doğrulamaları.
- **B2 — Yalnızca LLM:** politika araması olmayan karar modeli; yalnızca sentetik örneklerde ve yalıtılmış değerlendirmede.
- **DLPilot hibrit:** yerel tespit ve maskeleme, politika araması, model kararı ve deterministik son denetim.

Raporlanacak ölçütler arasında aralık precision/recall/F1, yanlış pozitif oranı, karar doğruluğu ve macro-F1, karışıklık matrisi, maskeleme sonrası kalan hassas veri, politika atıf başarısı, gecikme ve varsa API maliyeti bulunur. Model ve sürüm, tohum ve veri bölümü kaydedilir.

## Kod yapısı

```text
data/                 Sentetik olaylar, politika parçaları ve sonuç dosyaları
scripts/              Veri üretimi ve değerlendirme komutları
src/dlpilot/          Tespit, maskeleme, politika arama, ajanlar ve arayüz
tests/                Otomatik testler
reports/              Yöntem ve deney notları
DLPilot_Teslim/       Raporlar, veri/test planı ve şekiller
```

## Testler

```powershell
$env:PYTHONPATH = "src"
python -m pytest tests
```

Prompt enjeksiyonu test vektörleri `data/prompt_injection_cases.jsonl` içindedir. Presidio kurulu değilse buna bağlı testler ve tanıyıcılar devre dışı kalabilir; maskeleme ölçüm çıktısında kullanılan algılayıcı modu kontrol edilmelidir.
