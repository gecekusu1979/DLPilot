# TODO

## Açık

### Ölçüm ve final raporu
- [ ] 12. Ragas Faithfulness ölçümü (`evaluate_week5.py`, isteğe bağlı) ve bulut modeliyle karşılaştırma yapılmadı; diğer LLM ölçümleri 22 Aralık 2026'da tamamlandı (51. madde)
- [ ] 45. Ekip dışından kişilerce yazılmış 50 e-postalık bağımsız test kümesi toplanacak; iki etiketleyici ve Cohen kappa raporlanacak. Yazma formu, etiketleme formları, kappa hesabı ve aktarma hazır: `scripts/bagimsiz_test.py`. Critic'in varsayılan kipi (`always` / `on_disagreement`) ve LLM'in kurallara katkısı bu kümeyle değerlendirilecek
- [ ] 21. Bağımsız etiket uyumu: kör etiketleme paketi hazır (`data/label_review/blind/`). Etiketlemeyi yapacak üçüncü kişiye `etiket_formu.csv` ve `YONERGE.md` verilecek, sonuç `python scripts/build_blind_packet.py --score <dosya>` ile ölçülecek
- [ ] 42. A grubu (bağımsız dış veri) genişletilecek: BTX24 sentetik olduğundan gerçek, etiketli Türkçe kurumsal e-posta örneklemi toplanacak; toplu iletişim listesi kuralının yanlış alarm oranı da bu örneklemde ölçülecek
- [ ] 41. Ölçüm raporundaki zayıflıklar: numarasız kurum adresleri ("X Üniversitesi Y İlçe İl"), bağlamsız tek ad, bağlam kelimesi olmadan plaka (bkz. `reports/olcum_raporu_2026-12-09.md`)
- [ ] 47. Final raporu 12 ve 46. maddelerin sonuçlarıyla güncellendi (2026-12-22); ekip dışı e-posta kümesinin (45) sonucu geldiğinde eklenecek

### Belgeler ve depo düzeni
- [ ] 9. Yayıncı izni olmayan makale PDF'leri klasörlerden kaldırılıp yerlerine bağlantı listesi kondu (`Hafta-2/Kaynak_Baglantilari.md`, 2026-12-22). Dosyalar Git geçmişinde durmaktadır; geçmişin temizlenip temizlenmeyeceğine iki yazar birlikte karar verecek
- [ ] 49. Yinelenen belgeler (kök dizindeki literatür PDF'si, Hafta-2 kopyaları) tek belge klasöründe toplanacak

### Tespit ve sınıflandırma
- [ ] 37. Prompt enjeksiyonu: `beratcmn` test bölümünde 17/59, e-postaya gömülü talimatlarda 40/84 saldırı yakalanmamaktadır (yerel model denetimiyle 14/84). E-postaya gömülmüş gerçek Türkçe saldırılar toplanıp ölçülecek. `guard-blindspots-tr` sonucu 23 Aralık'ta bir tasarım kararını etkilediği için yeni bir mühürlü küme gerekir
- [ ] 38. Enjeksiyon sınıflandırıcısının e-postalardaki yanlış pozitif oranı gerçek kullanımda ölçülecek (sentetik 980 zararsız metinde 0, 1.997 sıradan istemde 8, saldırıya benzetilmiş 85 metinde 6); isteğe bağlı yerel model denetiminin yanlış pozitif oranı da aynı örneklemde ölçülecek (tuzak metinlerde 5/199)
- [ ] 43. Türkçe şifre/anahtar kuralı (`generic-credential-tr`) dış testte recall 0,69 (precision için dar tutulmuştur); kaçan örneklere göre genişletilecek
- [ ] 44. DeBERTa açıkken yerel kümedeki 2 zararsız İngilizce benzer örnek de enjeksiyon sayılmaktadır (İngilizce metinde kapı yoktur)
- [ ] 32. CPU modeli sentetik test bölümünde %100 doğruluk vermiştir; bu değer kurallarla tutarlılığı gösterir. Dış Türkçe e-postada ölçülecek (aşırı uyum riski)

### Deneysel ve kapsam dışı bileşenler
- [ ] 17. Yerel LLM ile kalibrasyon ve baskı ölçümleri: `scripts/calibrate_confidence.py --provider ollama`, `evaluate_week5.py --pressure`, promptfoo (`npx promptfoo@latest eval -c redteam/promptfooconfig.yaml`)
- [ ] 19. KVKK aktarım kaydı (`DLPILOT_TRANSFER_REGISTRY`) gerçek alıcı alan adlarıyla doldurulacak; 7499 sayılı Kanun değişiklikleri Resmî Gazete'den teyit edilecek
- [ ] 20. Canlı denemeler: `evaluate_learned_ner.py --model ytu-ce-cosmos/modernbert-tr-pii-ner` (etiket eşlemesi `--labels` ile denetlenir), Postfix/aiosmtpd ile `dlpilot smtp-filter`, LiteLLM proxy ile koruyucu
- [ ] 25. Outlook eklentisi gerçek Outlook ortamında denenecek (web ve klasik Windows); fetch/CORS davranışı doğrulanmamıştır (`src/dlpilot/integrations/outlook_addin/README.md`)
- [ ] 34. Outlook paketi gerçek Outlook ortamında denenecek: `dlpilot outlook-package --url https://<sunucu>`; HTTPS sertifikası güvenilir olmalıdır (`outlook-serve` sertifikası kendinden imzalıdır)
- [ ] 26. Bildirim etkisi deneyi uygulanacak: `python scripts/build_notification_study.py`, katılımcı onamı, kör değerlendirici, `--score` (gerçek katılımcı verisi yoktur)
- [ ] 28. Kurumun proje kod adları eklenecek (`data/project_codenames.txt` boş şablondur, arayüzden düzenlenebilir); kanarya değerleri (`dlpilot canary-generate`) tuzak belgelere yerleştirilecek
- [ ] 29. Zamana yayılan sızıntı (drip) ve kullanıcı riski yük altında ölçülecek: drip her iletide JSON dosyasını yeniden yazar, kullanıcı riski denetim kaydını bellekte tutar (gerekirse SQLite)
- [ ] 31. Yerel CPU LLM'i (`DLPILOT_MODEL_PROVIDER=cpu-llm`) gerçek modelle denenecek: `pip install llama-cpp-python huggingface_hub --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`, `DLPILOT_CPU_LLM_DOWNLOAD=1` (~0,4 GB); ileti başına süre ve JSON uyumu, `evaluate_week5.py --provider cpu-llm` ile küçük bir alt kümede ölçülecek
- [ ] 35. TCK md. 239 (ticari sır) mevzuat.gov.tr'den teyit edilip TTK-55 özetine eklenecek

## Bitti
- [x] 53. Politika araması tekrarlanabilir hâle getirildi (Agentic RAG doğruluğu 0,901–0,954 arasında değişirken üç çalıştırmada 0,954); `DLPILOT_CRITIC_MODE=on_disagreement` ile Critic 235 yerine 37 ileti inceler, kararlar aynı kalır; enjeksiyon sınıflandırıcısı metni cümle cümle de okur (`beratcmn` 36/59 → 42/59, e-posta içinde 21/59 → 40/59, sıradan istemde yanlış alarm 3 → 8); kart numarası olmadan CVV ve adı geçmeyen çalışana ait özlük bilgisi tanınır; bağımsız test aracı eklendi. Rapor: `reports/gelistirme_2026-12-23.md`; 459 → 509 test (2026-12-23)
- [x] 52. Prompt enjeksiyonu yakalama oranı artırıldı: gizlenmiş yazımın çözülmesi, genişletilmiş eğitim verisi, iki üyeli sınıflandırıcı ve isteğe bağlı yerel model denetimi. `guard-blindspots-tr` 88/248 → 198/248, yerel modelle 247/248; 1.997 sıradan istemde yanlış alarm 78 → 3; `beratcmn` test recall 0,729 → 0,610. Rapor: `reports/enjeksiyon_iyilestirmesi_2026-12-22.md`; 427 → 459 test (2026-12-22)
- [x] 48. Görev dağılımında arayüz çalışmaları yazar adlarıyla belirtildi, kod incelemesinin karşılıklı yapıldığı yazıldı (2026-12-22)
- [x] 10. Berkay Kaya'nın e-posta adresi bütün belgelerde `berkyky@gmail.com` olarak birleştirildi (2026-12-22)
- [x] 51. LLM ölçümleri (Ollama, `gemma4:e4b-it-q4_K_M`, sıcaklık 0, 263 test iletisi): yalnızca LLM 0,681, klasik RAG 0,814, Agentic RAG 0,943; Critic ablation'ı 0,890 → 0,943; yerel modelle ham/maskeli gizlilik deneyi (48/48 → 0/48); `guard-blindspots-tr` recall 0,355. Rapor: `reports/llm_olcumu_2026-12-22.md`; 426 → 427 test (2026-12-22)
- [x] 50. Belgeler güncel kodla uyumlu hale getirildi; yapay zekâ kullanım beyanı yazılımı da kapsayacak biçimde güncellendi, sentetik karar sonuçları "kurallarla tutarlılık" olarak adlandırıldı (2026-12-22)
- [x] 14. Dış Türkçe veriyle değerlendirme yapıldı (`reports/external_eval*.md`, `reports/olcum_raporu_2026-12-09.md`); sonuçlar DLPilot raporuna eklendi (2026-12-22)
- [x] 11. Kök dizine `LICENSE` eklendi (2026-12-09)
- [x] 46. Dış alıcıya toplu e-posta adresi, telefon ve kişi adı gönderimi için kural (DLP-8, analist incelemesi); iki nokta kullanılmadan yazılan parolalar; yazıyla ve rakam gruplarıyla verilen TCKN; alt alta iki telefonun kart numarası sanılması düzeltildi. 28 yeni zor ileti ayrı dosyada: düzeltme öncesi 12/28, sonrası 28/28; 263 test, 737 eğitim ve 46 zor iletide karar değişmedi, 300 tuzakta bulgu 0. Rapor: `reports/kural_iyilestirmesi_2026-12-22.md`; 397 → 426 test (2026-12-22)
- [x] 40. Ölçüm raporu: `scripts/build_metrics_report.py` ile bileşen bazında A/B/C veri gruplu ölçüm, README "Ölçüm raporu" bölümü ve `reports/olcum_raporu_2026-12-09.md`. Kural ayarlamaları (BTX24 doğrulama bölümü ve sondaların ayar yarısıyla): kişi adı recall 0,74→0,85, adres 0,82→0,87, Türkçe şifre/anahtar 0→0,69, sağlık konu cümlelerindeki yanlış pozitif giderildi. Düzeltilen hatalar: "14@salon-3" ifadesinin e-posta sayılması, sağlık bulgusunun e-posta adresini kapsaması. 1046 olay ve 300 tuzakta karar değişmedi; 379 → 397 test (2026-12-09)
- [x] 39. Türkçe enjeksiyon sınıflandırıcısı (`agents/injection_classifier.py`): beratcmn/turkish-prompt-injections eğitim bölümü, DLPilot'un zararsız e-postaları ve gündelik istemler; çapraz doğrulamayla %1 yanlış pozitif eşiği. Türkçe test bölümünde recall 0,203→0,729, yanlış pozitif 0; 1046 olayda karar değişmedi; 373 → 379 test (2026-12-09)
- [x] 23. DeBERTa eşik kalibrasyonu (`scripts/calibrate_injection.py`): Türkçe metinde %1 yanlış pozitif oranını sağlayan eşik bulunamadı (0,999'da %5,4), Türkçe kapı korundu (2026-12-09)
- [x] 27. SPK 106/1 a–d, 107/1, 107/2 ve TTK 55/1-d, 55/1-a(3), 62/1-a özetleri mevzuat.gov.tr metninden teyit edildi (2026-12-08)
- [x] 2. Eski `.venv`, yedek ve önbellek klasörleri kaldırıldı (2026-12-08)
- [x] 36. Türkçe/İngilizce arayüz, Sistem/Açık/Koyu tema (`data/ui_settings.json`), iki dilli politika başlıkları ve gerekçeler, kod adı düzenleme alanı, indirilebilir Outlook paketi (`outlook-package`), HTTPS deneme sunucusu (`outlook-serve`) ve Outlook gerektirmeyen deneme sayfası; 333 → 344 test (2026-12-08)
- [x] 33. İndirme gerektirmeyen CPU karar motoru (scikit-learn, `--engine cpu`, `DLPILOT_MODEL_PROVIDER=cpu`, `dlpilot cpu-train`), isteğe bağlı CPU LLM sağlayıcısı, açılış introsu (`DLPILOT_INTRO=0` kapatır), `DLPilot_Baslat.bat`; 325 → 333 test (2026-12-08)
- [x] 30. CVV/SKT maskeleme, toplu veri eşiği (DLP-8), çalışan özlük verisi (DLP-9), Türkçe gerekçe ve politika `text_tr`, risk/karar tutarlılığı, kişi adı sınırları, atıf dayanak denetimi ve analiste yönlendirme, taranamayan ek ve arşiv sınırları, drip, uyarlanabilir kullanıcı riski, gizlilik etiketi, kurumsal gizli bilgi ve kod adları (SPK-106/TTK-55 özetleri), kanarya kayıtlar ve 72 saat sayacı, MCP ağ geçidi, Outlook eklentisi iskeleti ve CORS, bildirim deneyi paketi, ReDoS düzeltmesi; 300 → 325 test (2026-12-08)
- [x] 24. Dış veri kümesinde görülen dört zayıflık: transformer için Türkçe kapısı (kapısız 300 metinde 84 yanlış pozitif), alan adı uzantısı olmayan e-posta adresleri ve bulgu önceliği, telefon bulgularında VKN/TCKN elemesi, BERTurk kişi adı filtresi; ReDoS düzeltmesi (2026-12-03)
- [x] 18. Sentetik veride durdurulması gerekirken maskeyle veya izinle geçen iletiler 21/359 → 0/359 (`gray-escalate-06` ve `injection-block-03` ailelerindeki kalıplar eklendi); ayrıca gizleme çözücü, esnek adres, KVKK md. 6 sözlüğü, bölünmüş değer, kişi adı hassasiyeti (2026-12-03)
- [x] 13. Etiket incelemesi: `data/label_review` CSV'leri iki yazarın ortak kararlarıyla dolduruldu; sistemle uyum ilk turda %77, 6 etiketin yazılı kurallara göre revizyonundan sonra %96 (2026-12-03)
- [x] 22. Benchmark paketi ve veri kartı, Postfix içerik filtresi, öğrenilmiş NER seçeneği, LiteLLM koruyucusu, MinHash parmak izi, analist girişi, rolleri ve vaka durumları, TruffleHog doğrulaması (varsayılan kapalı) (2026-12-03)
- [x] 15. Gerekçeli geçiş ve yanlış alarm bildirimi, HMAC/kısmi maske, şifreli eşleme, Türkçe ek onarımı, EDM, KVKK md. 9 kaydı ve 72 saat sayacı, yanlış alıcı uyarısı, SIEM/webhook, LLM yanıtını yeniden sorma, dayanak denetimi ve kalibrasyon, red-team ve CI, literatür ölçütleri (2026-12-03)
- [x] 16. Türkçe ad sözlüğü ve BERTurk seçeneği, güven kademesi, VKN/MERSİS/pasaport/plaka, gitleaks 216 kural, izin listesi ve SARIF, dolaylı enjeksiyon ve transformer seçeneği, dedektör dökümü, izleme modu, `dlpilot simulate`, dış değerlendirme betiği, zararsız tuzak kümesi, LLM–insan uyumu (2026-12-03)
- [x] 8. Eski taslaklar kaldırıldı: projeyle ilgisi olmayan `pdf_extract.txt` ve yerini final raporunun aldığı `reports/report_draft.md` (2026-12-22)
- [x] 1. Taşıma sonrası `.venv` ve düzenlenebilir (editable) kurulum onarıldı (2026-12-02)
- [x] 3. `data/` yolları proje köküne sabitlendi, `DLPILOT_DATA_DIR` eklendi (2026-12-02)
- [x] 4. Raporlama betiklerindeki kişisel klasör yolları kaldırıldı (2026-12-02)
- [x] 5. `server.py` gecikmeli yüklenen uygulama ve `DLPILOT_MODEL_PROVIDER` desteği (2026-12-02)
- [x] 6. Streamlit toplu taraması seçili karar motorunu kullanıyor (2026-12-02)
- [x] 7. Türkçe başlıkların kişi adı olarak maskelenmesi giderildi (808 → 0) (2026-12-02)
