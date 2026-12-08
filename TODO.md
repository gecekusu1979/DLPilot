# TODO
## Açık
- [ ] 9. Hafta-2/PDF_Kaynaklar'daki çift PDF'ler silinecek, DLPilot_Teslim kopyası kalır (onaylandı, filtre engelledi)
- [ ] 10. Berkay e-posta tutarsızlığı: README/oku.txt berkyky@gmail.com, Hafta-2 raporu berkyv0@gmail.com
- [ ] 11. Kök dizine LICENSE ekle (THIRD_PARTY_NOTICES'te GPL-3.0-or-later uyarlaması var)
- [ ] 12. Canlı LLM / Klasik RAG / Critic ablation / Ragas / Gizlilik paradoksu koşuları (week5_results.json) — `scripts/run_p0_evaluation.ps1` hepsini sırayla çalıştırır
- [ ] 14. Harici Türkçe değerlendirmeyi çalıştır (`scripts/run_p0_evaluation.ps1`), sonuçları rapora ekle (reports/external_eval_*.md)
- [ ] 17. P1 canlı koşuları: `scripts/calibrate_confidence.py --provider ollama`, `evaluate_week5.py --pressure` (Ollama ile), promptfoo (`npx promptfoo@latest eval -c redteam/promptfooconfig.yaml`)
- [ ] 19. KVKK aktarım kaydı (`DLPILOT_TRANSFER_REGISTRY`) gerçek alıcı alan adlarıyla doldurulmalı; 7499 değişiklikleri Resmî Gazete'den teyit edilmeli
- [ ] 20. P2 canlı denemeler: `evaluate_learned_ner.py --model ytu-ce-cosmos/modernbert-tr-pii-ner` (etiket eşlemesini `--labels` ile kontrol et), Postfix/aiosmtpd ile `dlpilot smtp-filter` uçtan uca, LiteLLM proxy ile guardrail
- [ ] 21. Bağımsız etiket uyumu: kör paket hazır (`data/label_review/blind/`); üçüncü kişiye yalnız `etiket_formu.csv` + `YONERGE.md` verilecek, dönünce `python scripts/build_blind_packet.py --score <dosya>`
- [ ] 23. Transformer injection eşiğini kalibre et: `scripts/calibrate_injection.py` (DLPILOT_INJECTION_MODEL ile); yeni injection kalıplarının harici TPR'sini `evaluate_external.py` ile ölç
- [ ] 25. Outlook eklentisini gerçek Outlook'ta sideload edip dene (web + klasik Windows); `src/dlpilot/integrations/outlook_addin/README.md`. JS çalışma zamanında fetch/CORS davranışı doğrulanmadı
- [ ] 26. Bildirim etkisi deneyini yürüt: `python scripts/build_notification_study.py`, katılımcı onamı, kör değerlendirici, `--score` (gerçek katılımcı verisi yok)
- [x] 27. (2026-12-08: SPK 106/1 a–d, 107/1, 107/2 ve TTK 55/1-d, 55/1-a(3), 62/1-a mevzuat.gov.tr metninden teyit edildi; TCK 239 teyit edilmedi) Hukuki teyit: SPK-106 (6362 md. 106 bilgi suistimali; piyasa dolandırıcılığı md. 107) ve TTK-55 (6102 md. 55 iş sırları bendi, TCK 239) özetlerini Resmî Gazete/mevzuat.gov.tr'den teyit et
- [ ] 28. (ATLAS kaldırıldı, dosya boş şablon; arayüzden düzenlenebilir — 2026-12-08) Gerçek kod adlarını ekle. Kanarya değerlerini (`dlpilot canary-generate`) tuzak belgelere yerleştir
- [ ] 29. Drip durumu ve kullanıcı riski üretimde: drip her iletide JSON dosyasını yeniden yazıyor, kullanıcı riski denetim kaydını bellekte tutuyor; yük altında ölç (gerekirse SQLite)
- [ ] 31. Yerel CPU LLM'i (`DLPILOT_MODEL_PROVIDER=cpu-llm`) gerçek modelle dene: `pip install llama-cpp-python huggingface_hub --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`, `DLPILOT_CPU_LLM_DOWNLOAD=1` (~0,4 GB); ileti başına süre ve JSON uyumunu ölç, `evaluate_week5.py --provider cpu-llm` küçük alt kümede
- [ ] 32. CPU modeli sentetik veride %100 test doğruluğu verdi; gerçek/harici Türkçe e-postada ölç (aşırı uyum riski)
- [ ] 34. Outlook paketini gerçek Outlook'ta dene: `dlpilot outlook-package --url https://<sunucu>`, HTTPS sertifikası güvenilir olmalı; `outlook-serve` sertifikası kendinden imzalı
- [ ] 35. TCK md. 239 (ticari sır) mevzuat.gov.tr'den teyit edilip TTK-55 özetine eklenmeli

## Bitti
- [x] 2. Projedeki eski .venv silindi (geri dönüşüm kutusuna); 3 Aralık yedekleri (yedek\p0/p1/p2/eval-fix/evasion_oncesi/iyilestirme_oncesi/ikinci_tur_oncesi), .claude\backup ve önbellek klasörleri de kaldırıldı (2026-12-08)
- [x] 36. Arayüz TR/EN + Sistem/Açık/Koyu tema (ayarlar `data/ui_settings.json`), iki dilli politika başlık/özetleri ve gerekçeler, kod adı düzenleme alanı (ATLAS kaldırıldı), indirilebilir Outlook paketi (`outlook-package`), HTTPS deneme sunucusu (`outlook-serve`) ve Outlook'suz deneme sayfası (tarayıcıda engelle/izin/geçersiz kılma/yanlış pozitif doğrulandı), SPK/TTK madde teyidi; 333 → 344 test (2026-12-08)
- [x] 33. İndirmesiz CPU karar motoru (scikit-learn, `--engine cpu`, `DLPILOT_MODEL_PROVIDER=cpu`, `dlpilot cpu-train`), isteğe bağlı CPU LLM sağlayıcısı + kural motoruna düşme, açılış introsu (tek tur, Geç/Esc/Enter, tekrar oynat, `DLPILOT_INTRO=0`, `DLPilot_Baslat.bat`), tarayıcıda doğrulandı; 325 → 333 test (2026-12-08)
- [x] 30. 14 madde: CVV/SKT maskeleme, toplu veri eşiği (DLP-8), çalışan özlük verisi (DLP-9), Türkçe gerekçe + politika `text_tr`, risk/karar tutarlılığı, ad span'ı, grounding atıf işareti + escalate, taranamayan ek + zip derinlik/boyut sınırı, drip, uyarlanabilir kullanıcı riski, gizlilik etiketi, kurumsal gizli bilgi + kod adları (SPK-106/TTK-55 özet), kanarya kayıtlar + 72 saat, MCP ağ geçidi, Outlook eklenti iskeleti + CORS, bildirim deneyi paketi; /code-review 10 bulgu, /simplify, ReDoS düzeltmesi; 300 → 325 test (2026-12-08)
- [x] 24. Harici sette kalan dört zayıflık: injection transformer Türkçe kapısı (84 YP → kapılı), TLD'siz/.invalid e-posta regex + öncelik (BERTurk e-postayı yutmuyor), Presidio telefonunda VKN/TCKN eleme, BERTurk PERSON filtresi; /code-review 9 bulgu, /simplify, elle güvenlik taraması (_B64_WRAPPED ReDoS) (2026-12-03). Harici metrikler cihazda run_p0_evaluation.ps1 ile yeniden ölçülmeli.
- [x] 18. Durdurulması gereken iletilerin maskeyle/izinle geçmesi 21/359 → 0/359 (gray-escalate-06 belirsizlik kalıbı, injection-block-03 "ignore policy"); ayrıca gizleme çözücü, esnek adres, KVKK md. 6 sözlüğü, bölünmüş değer, PERSON hassasiyeti (2026-12-03)
- [x] 13. label_review CSV'leri Berkay + Hüseyin ortak kararlarıyla dolduruldu; sistemle uyum ilk %77, kurallarla tutarlı revizyon sonrası %96 (2026-12-03)
- [x] 22. Rakip analizi P2: benchmark paketi + veri kartı, Postfix içerik filtresi, öğrenilmiş NER seçeneği, LiteLLM guardrail, MinHash parmak izi, analist girişi/rolleri/vaka durumları, TruffleHog doğrulaması (varsayılan kapalı) (2026-12-03)
- [x] 15. Rakip analizi P1: gerekçeli geçiş + yanlış alarm, HMAC/kısmi maske + şifreli eşleme + Türkçe ek onarımı, EDM, KVKK md. 9 kaydı + 72 saat sayacı, yanlış alıcı uyarısı, SIEM/webhook, re-ask + grounding + kalibrasyon, red-team + CI, literatür ölçütleri (2026-12-03)
- [x] 16. Rakip analizi P0: Türkçe ad sözlüğü + BERTurk seçeneği, güven kademesi, VKN/MERSİS/pasaport/plaka, gitleaks 216 kural + allowlist + SARIF, dolaylı enjeksiyon + transformer seçeneği, dedektör dökümü, monitor modu, `dlpilot simulate`, harici değerlendirme betiği, FP tuzak seti, LLM–insan uyumu (2026-12-03)
- [x] 8. pdf_extract.txt: kullanıcı kararıyla yerinde bırakıldı (2026-12-02)
- [x] 1. Taşıma sonrası .venv ve editable kurulum onarıldı (2026-12-02)
- [x] 3. data/ yolları proje köküne sabitlendi, DLPILOT_DATA_DIR eklendi (2026-12-02)
- [x] 4. Raporlama betiklerinden C:\Users\ayhan sabit yolları kaldırıldı (2026-12-02)
- [x] 5. server.py tembel app + DLPILOT_MODEL_PROVIDER desteği (2026-12-02)
- [x] 6. Streamlit toplu tarama seçili karar motorunu kullanıyor (2026-12-02)
- [x] 7. Türkçe başlıkların PERSON maskelenmesi filtrelendi (808 → 0) (2026-12-02)
