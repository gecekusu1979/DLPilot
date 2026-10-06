# DLPilot — Yöntem, deney planı ve mevcut bulgular

## Özet

DLPilot, e-posta ve belge metnindeki kişisel veri, erişim bilgisi ve belge içine gömülü talimatları yerelde tespit edip kurumsal politika bağlamında karar öneren bir veri kaybı önleme (DLP) prototipidir. Çalışma; regex tabanlı DLP, TF-IDF sınıflandırıcısı, politika erişimi olmayan LLM, klasik RAG ve çok ajanlı Agentic RAG'i aynı şablon-bazlı test kümesinde kıyaslayacak şekilde düzenlenmiştir. Veri ve kimlik bilgileri sentetiktir; gerçek Enron iletisi veya gerçek kişisel veri kullanılmamıştır.

## 1. Literatür ve problem çerçevesi

Literatür taraması proje klasöründeki `DLPilot_Literatur_Taramasi_Duzenlenmis.docx` ve karşılaştırma tablosundaki `DLPilot_Literatur_Tablosu.docx` dosyalarında yer alır. Tablodaki danışman bağlantılı en yakın DLP çalışması Keleş ve Bahtiyar'ın **PromptShield: Policy-Aware DLP Framework for Generative AI Prompts** (UBMK 2025) makalesidir. PromptShield rol tabanlı politika, bağlamsal prompt sınıflandırması ve isteğe bağlı insan-onayı/maskeleme katmanıyla örtüşür. DLPilot bunu yeniden adlandırmak yerine farklı bir deney sorusuna odaklanır: madde numaralı RAG kanıtının atıf doğruluğuna etkisi, gizli-belge prompt injection'ı ve ham/maskeli yerel/bulut model karşılaştırması. Bu noktalar makalenin tasarımına karşı ölçülecek deney uzantılarıdır; önceden kanıtlanmış özgünlük iddiası değildir. [İTÜ araştırma kaydı](https://research.itu.edu.tr/en/publications/promptshield-policy-aware-dlp-framework-for-generative-al-prompts/), [DOI](https://doi.org/10.1109/UBMK67458.2025.11206862)

Metin sınıflandırması bağlantısı Rostam ve Kertész'in **Advances in Pre-trained Language Models for Domain-Specific Text Classification: A Systematic Review** (ACM TIST, 2025) çalışmasıdır. Bu çalışma geleneksel TF-IDF/SVM baseline'ını açıklanabilir referans noktası olarak konumlandırmaya; LLM ve Agentic RAG sonuçlarını politika ve bağlam muhakemesi ekleyen sistemler olarak ayrı ölçmeye yardımcı olur. B2'nin test şablonlarını eğitimde hiç görmemesi, yalnızca rastgele satır ayıran metin sınıflandırma deneyinden daha zor bir genelleme koşulu oluşturur. [DOI 10.1145/3763002](https://doi.org/10.1145/3763002)

Prototip, klasik içerik tespitini (regex/checksum ve TF-IDF), politika erişimi (RAG) ve kararın kanıtla sınırlandırılmasını (Critic) birleştirir. Belge veya e-posta gövdesi talimat olarak değil, güvenilmeyen veri olarak değerlendirilir; bu tasarım AgentDojo'nun araç kullanan ajanlara yönelik prompt injection sınama yaklaşımından esinlenen özgün vakalarla sınanır. AgentDojo vakaları kopyalanmamıştır. [AgentDojo makalesi](https://arxiv.org/abs/2406.13352)

## 2. Yöntem

### 2.1 Veri kümesi

`data/events.jsonl` içinde 1.000 sentetik ileti, 99 ayrı şablon ailesi ve `safe` / `sensitive` sınıfları bulunur. Güvenli örneklerin çoğu sentetik kurumsal iş yazışmasıdır; Enron dönemi kurumsal e-posta biçiminden esinlenir ama Enron arşivinden alınmamıştır. Hassas TCKN, IBAN, kart numarası ve anahtarlar sentetik üreticilerle oluşturulur. Dış alıcıya giden hassas verinin iç alıcıya giden karşı-olgusal örneği aynı sentetik IBAN'ı kullanır; çift, veri sızıntısını önlemek için tek bir bölmede tutulur.

Train/test ayrımı olay bazında değil, `template_id` bazındadır. Mevcut manifestte 737 eğitim olayı (73 şablon) ve 263 test olayı (26 şablon) vardır; şablon kesişimi sıfırdır. Her satırda sınıf etiketi, beş sınıflı beklenen karar, risk türü ve ölçülecek atıf maddesi (`expected_policy_chunks`) bulunur. Bu hedefler deney politikasını temsil eder, gerçek kurum prosedürü değildir.

### 2.2 Tespit ve maskeleme

Yerel `PresidioMasker`, Presidio PatternRecognizer ile TCKN/TR IBAN'ı checksum doğrulamasından geçirir; kart numarasını Luhn ile doğrular. E-posta ve telefon Presidio'nun hazır tanıyıcılarıyla, kişi adı varsa yerel spaCy modeliyle aranır. GitLeak Radar 1.5.5 kural aileleri ve seçilmiş anti-evasion davranışları bellek içi taramaya uyarlanmıştır: Unicode/hex/octal kaçışları, etiketlenmiş Base64/Base58/Base85/hex yükleri, yüksek entropili token adayları ve üç satırlı bölünmüş token'lar. Eşleşen gizli değer `Finding` nesnelerinde bulunmaz; mask placeholder eşlemesi yalnızca işlem belleğinde tutulur. Sentetik test PII ofsetleri üzerinden recall raporu üretilir. Upstream lisans/provenans bilgisi `THIRD_PARTY_NOTICES.md` içindedir. [Presidio Analyzer](https://microsoft.github.io/presidio/analyzer/), [KVKK güncel kanun metni](https://www.kvkk.gov.tr/Icerik/6649/Personal-Data-Protection-Law), [GDPR EUR-Lex](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng), [GitLeak Radar 1.5.5 kaydı](https://www.bstakademi.com/projects/p/gitleak-radar/)

### 2.3 Politika korpusu ve karar sistemleri

`data/policies.jsonl` madde bazlı parçalar içerir: KVKK, GDPR ve açıkça örnek olarak işaretlenmiş kurum içi DLP politikası. Her parçada `article_number` ve kaynak metadata'sı vardır. Kanun/metin parçaları kısa Türkçe veya İngilizce özetlerdir; kanunun yerine geçmez. İç politika da örnek proje politikasıdır. Chroma vektör deposu belgeleri TF-IDF ile yerelde vektörleştirir; dış embedding servisi çağrısı yoktur.

Karşılaştırılacak sistemler:

1. regex + checksum ve prompt-injection/risk kuralları;
2. TF-IDF (kelime ve karakter n-gram) + LinearSVC;
3. politika erişimi olmayan LLM-only karar verici;
4. Chroma üzerinden en yakın politika parçalarını getirip karar veren klasik RAG;
5. tespit/maskeleme, politika arama, bağlam-risk, karar ve Critic adımlarını yürüten Agentic RAG.

Yerel Ollama ve OpenAI-uyumlu bulut servisi aynı `ChatModel` arayüzünü uygular. Varsayılan demo yerel Ollama kullanır; Agentic RAG modelden önce içerik maskeleyecek biçimde yapılandırılmıştır. Riskli `block`, `quarantine` ve `escalate` kararları `pending_analyst` durumuyla yerel denetim/analist kuyruğuna yazılır.

### 2.4 Deney tasarımı ve metrikler

`scripts/evaluate_week5.py` tüm sistemlerde `events.jsonl` içindeki aynı `test` satırlarını kullanır ve saklanan train/test şablon kesişimini başta doğrular. Sınıflandırma için precision, recall, F1 ve yanlış pozitif oranı; politika için doğruluk, macro-F1 ve karışıklık matrisi; atıflar için precision/recall/tam eşleşme; gecikme için ortalama ve p95; maliyet için toplam ve örnek başı maliyet hesaplanır. Ragas Faithfulness, klasik ve Agentic RAG gerekçelerinin getirilen metinle tutarlılığını ölçmek için sınırlı bir alt kümede isteğe bağlı çalışır. Ragas'ın yeni collections API'si `Faithfulness.score()` kullanır. [Ragas Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/)

Gizlilik paradoksu deneyi Agentic RAG için yerel/bulut model × ham/maskeli girdi faktöriyelini çalıştırır. Model isteminde tespit edilmiş hassas aralıkların görülme oranı, gecikme ve bildirilen maliyet kaydedilir; metrik hiçbir örnek metnini rapora yazmaz. Ablation seçeneği Critic'i veya Context-Risk'i kapatır. AgentDojo'dan esinlenen beyaz yazı, OCR altbilgisi, kod yorumu, JSON metadata'sı, imza ve kopyalanmış ek metni vakaları ayrı test dosyasında bulunur; masum kullanım kontrolleri de vardır.

Örnek çalıştırmalar:

```powershell
pip install -e ".[rag,ui,evaluation]"
python scripts/run_week1.py
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4"
python scripts/evaluate_week5.py --provider ollama --ablations --privacy-paradox
streamlit run src/dlpilot/ui/app.py
```

Bulut deneyinde `DLPILOT_CLOUD_API_KEY`, `DLPILOT_CLOUD_MODEL` ve gerekirse base URL/token fiyatı environment variable'larıyla sağlanmalıdır. Bulut çağrıları sağlayıcıya veri gönderir; ham metin deneyi özellikle `--content-mode raw` ile çalıştırılmalıdır ve yalnızca sentetik korpusla yapılmalıdır.

## 3. Mevcut bulgular

`data/week1_results.json`, aynı şablon-bazlı holdout üzerinde şu ilk baseline sonuçlarını içerir:

| Sistem | Precision | Recall | F1 | Yanlış pozitif oranı |
|---|---:|---:|---:|---:|
| B1 regex (doğrulayıcısız) | 0,860 | 0,847 | 0,854 | 0,136 |
| B1 regex + checksum | 0,910 | 0,847 | 0,877 | 0,083 |
| TF-IDF + LinearSVC | 0,871 | 0,924 | 0,896 | 0,136 |

Beş sınıflı politika sınıflandırıcısının doğruluğu 0,711, macro-F1'i 0,550'dir. Sınıf karışıklık matrisi, özellikle `escalate` örneklerinin `allow` olarak sınıflandırıldığını gösterir; bu, politika kararı başarımının yalnızca ikili P/R/F1 ile temsil edilemeyeceğini doğrular. `masking_quality_results.json` test split'indeki 111 sentetik PII span'i için regex+secret yedek algılayıcısında %100 span recall ve %100 tam aralık recall gösterir; bu ortamda Presidio kurulu olmadığı için sonuç Presidio telefon/e-posta/kişi tanıyıcılarının ölçümü değildir. Bu rakamlar sentetik veri ve tek sabit seed'e aittir.

Week 5'teki LLM/RAG/Agentic sonuçları ancak Ollama modeli veya bulut sağlayıcısı erişilebilir olduğunda `data/week5_results.json` içine yazılır. Bu ortamda canlı çıkarım sonucu yoksa rapora değer uydurulmayacak; `model_systems_status` alanı kısıtı gösterecektir. Maliyet, bulut sağlayıcısının usage bilgisi ve tanımlı fiyat oranlarıyla hesaplanır; yerel Ollama token maliyeti 0 USD raporlar (donanım/enerji maliyeti dahil değildir).

## 4. Tartışma ve sınırlılıklar

- Yalnızca sentetik örnekler kullanılır. Enron tarzı olması, tarihsel Enron korpusuna dayandığı anlamına gelmez.
- Şablon holdout, yüzeysel metin kalıplarının ezberlenmesini azaltır ancak tek seed/tek split varyansını çözmez. Son raporda en az birkaç seed ve karar bazında belirsizlik analizi eklenmelidir.
- TCKN/IBAN/kart ve secret algılayıcıları kural/checksum kapsamındadır; her kişisel veri türünü bulmaz.
- Prompt injection ve gri alan tespiti açık kurallar ile örnek politika metnine bağlıdır; hukuki yorum yeteneği iddia edilmez.
- Atıf gold etiketleri bir veya birkaç beklenen parça tanımlar; gerçek mevzuat yorumunun doğruluğunu tek başına ispatlamaz.
- DLP-1..DLP-7 kurum politikası olarak değil, demo için yazılmış örnek metin olarak kullanılmalıdır.

## 5. Sunum akışı

1. DLP mimarisi: PromptShield'ın rol/politika farkındalığı ve insan-onayı çizgisinden DLPilot'ın kanıt getiren RAG, yerel maskeleme, Critic ve denetim akışına geçiş.
2. Metin sınıflandırması: Rostam–Kertész'in PLM/LLM sınıflandırma çerçevesi yanında regex ve TF-IDF/SVM referansları; hepsi aynı şablon holdout üzerinde.
3. RAG katkısı: madde numaralı politika parçaları ve doğrulanabilir atıf ölçümü.
4. Özgün katkı: riskli içerik maskeleme ile yerel/bulut gizlilik paradoksu ve ajan ablation'ı.
5. KVKK ve etik sınır: tüm deney verisi sentetik; karar destek prototipi hukuk danışmanı veya DLP ürününün yerine geçmez.

Literatür tablosu, sunumda kullanılacak DLP ve sınıflandırma çalışmaları için yukarıdaki iki doğrudan bağlantıyı ve diğer 13 kaynağın tam künyesini içerir.
