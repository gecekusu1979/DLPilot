# Geliştirme ve Ölçüm Raporu (23 Aralık 2026)

Bu rapor, 23 Aralık 2026'da yapılan beş değişikliği ve her birinin değişiklikten önceki ve sonraki sonuçlarını verir. Olumsuz sonuçlar da tablolardadır. Sayılar `reports/enjeksiyon_2026-12-23_son.json`, `reports/week5_ollama_2026-12-23_son.json` ve `reports/week5_ollama_2026-12-23_sirali_arama.json` dosyalarından alınmıştır.

## Özet

- **Politika araması tekrarlanabilir hâle getirildi.** Aynı kod, aynı iletilerde her çalıştırmada biraz farklı politika maddeleri getiriyordu; Agentic RAG doğruluğu bu yüzden 0,901 ile 0,954 arasında değişiyordu. Düzeltmeden sonra ayrı süreçlerdeki üç çalıştırma aynı sonucu vermiştir (0,954).
- **Critic daha az çağrılabilir.** Yeni ve isteğe bağlı kipte Critic, 263 iletinin 235'i yerine 37'sini incelemiş ve bütün nihai kararlar aynı kalmıştır. 60 iletilik ayrı ölçümde ortalama süre 1.566 ms'den 934 ms'ye inmiştir.
- **Prompt enjeksiyonu.** `beratcmn` test bölümünde yakalanan saldırı 36/59'dan 42/59'a, aynı saldırılar e-posta içine yerleştirildiğinde 21/59'dan 40/59'a çıkmıştır. Buna karşılık sıradan istemlerde yanlış alarm 3'ten 8'e yükselmiştir (1.997 metinde).
- **İki tespit açığı kapatıldı:** kart numarası olmadan verilen CVV ve adı geçmeyen bir çalışana ait özlük bilgisi.
- **Bağımsız test için araç hazırlandı**, ancak ekip dışından yazılmış iletiler henüz toplanmamıştır. LLM'in kurallara karar düzeyindeki ek katkısı bu iletilerle ölçülecektir.

## 1. Politika aramasının tekrarlanabilirliği

Chroma dizini yaklaşık arama yapar ve eşit uzaklıktaki maddeleri her kurulumda farklı sırada döndürebilir. Bu nedenle modele giden maddeler ve bazı kararlar çalıştırmadan çalıştırmaya değişiyordu. Aynı kodla dört ayrı süreçte ölçülen değerler:

| Çalıştırma | 1 | 2 | 3 | 4 |
|---|---:|---:|---:|---:|
| Agentic RAG doğruluğu, düzeltmeden önce | 0,954 | 0,901 | 0,913 | 0,901 |

Artık aday maddelerin tamamı uzaklığa, eşitlikte madde kimliğine göre sıralanır (`policy/retriever.py`). Sıralama ölçütü sonuca bakılmadan seçilmiştir. Düzeltmeden sonra ayrı süreçlerdeki üç çalıştırmada 1.315 aramanın maddeleri ve sırası ile bütün kararlar aynıdır.

**Önceki rapora etkisi.** 22 Aralık tarihli 0,943 değeri ve Critic deneyindeki 0,890 → 0,943 farkı, bu değişkenliği taşıyan tek bir çalıştırmadan gelmiştir. Aşağıdaki değerler onların yerine kullanılmalıdır. Yalnızca LLM, regex ve deterministik hat sonuçları bu hatadan etkilenmemiştir.

İkinci ve üçüncü çalıştırmada model yanıtları kayıttan okunmuştur. Sonuç, arama ve karar akışının tekrarlanabilir olduğunu gösterir; modelin aynı isteme her zaman aynı yanıtı verdiğini göstermez.

## 2. Critic'in yalnızca gerektiğinde çağrılması

`DLPILOT_CRITIC_MODE=on_disagreement` ayarında Critic yalnızca, modelin taslağından çıkan nihai karar ile yazılı kuralların tek başına vereceği karar farklı olduğunda çalışır. Varsayılan değer `always` olarak bırakılmıştır.

263 test iletisi, `gemma4:e4b-it-q4_K_M`, sıcaklık 0, beş karar:

| Ayar | Doğruluk | Macro-F1 | Durması gerekirken geçen | Gereksiz durdurma | Critic'in incelediği |
|---|---:|---:|---:|---:|---:|
| Critic her zaman | 0,954 | 0,926 | 0 / 89 | 0 / 174 | 235 |
| Critic yalnızca anlaşmazlıkta | 0,954 | 0,926 | 0 / 89 | 0 / 174 | 37 |
| Critic kapalı | 0,859 | 0,839 | 0 / 89 | 25 / 174 | 0 |

İki açık kipin nihai kararı 263 iletinin hepsinde aynıdır. Critic kapatıldığında 25 zararsız ileti gereksiz yere analiste gönderilmiştir; Critic açıkken bu iletilere izin verilmiştir. Ancak 25 iletinin tamamı iki şablon ailesinden gelir (`safe-email-32`, `safe-email-49`) ve yalnızca iki farklı metin içerir; Critic'in yararı bu nedenle dar bir örneğe dayanır. Agentic RAG'in kalan 12 hatasının tamamı "karantina" yerine "engelle" kararıdır; ileti iki durumda da durdurulur.

Kayıtlı yanıt kullanılmadan ölçülen süreler (60 farklı ileti, sabit tohum):

| Ayar | Ortalama | Ortanca | p95 | Model çağrısı |
|---|---:|---:|---:|---:|
| Critic her zaman | 1.566 ms | 1.616 ms | 2.107 ms | 118 |
| Critic yalnızca anlaşmazlıkta | 934 ms | 904 ms | 1.478 ms | 69 |

**Sınır.** Yeni kipte model ile kurallar aynı hatada birleşirse Critic çağrılmaz. Bu verideki beklenen kararlar aynı kurallardan geldiği için böyle bir hata burada görülemez. Varsayılanın değiştirilip değiştirilmeyeceğine bağımsız iletilerin sonucuyla karar verilecektir.

## 3. Prompt enjeksiyonu

Sınıflandırıcı artık metni hem bütün olarak hem cümle cümle okur; iki okumanın eşikleri ayrı seçilir. Böylece uzun bir e-postanın içine gizlenmiş tek cümlelik talimat, çevresindeki olağan metin tarafından bastırılmaz. Eşikler çapraz doğrulamayla ve yalnızca eğitim verisiyle belirlenmiştir.

| Yakalanan saldırı | 22 Aralık öncesi | 22 Aralık | 23 Aralık | 23 Aralık, yerel modelle |
|---|---:|---:|---:|---:|
| `beratcmn` test bölümü | 43 / 59 | 36 / 59 | 42 / 59 | 45 / 59 |
| Aynı saldırılar e-posta içinde | 18 / 59 | 21 / 59 | 40 / 59 | 42 / 59 |
| E-postaya gömülü talimatlar | 5 / 84 | 44 / 84 | 44 / 84 | 70 / 84 |
| `guard-blindspots-tr` | 88 / 248 | 198 / 248 | 198 / 248 | 247 / 248 |

| Yanlış alarm | 22 Aralık öncesi | 22 Aralık | 23 Aralık | 23 Aralık, yerel modelle |
|---|---:|---:|---:|---:|
| Sıradan Türkçe istemler | 78 / 1.997 | 3 / 1.997 | 8 / 1.997 | 2 / 400 |
| DLPilot e-postaları, zor örnekler ve tuzaklar | 0 / 577 | 0 / 577 | 0 / 577 | 5 / 400 |
| `beratcmn` test bölümü | 0 / 56 | 0 / 56 | 0 / 56 | 0 / 56 |
| Aynı metinler e-posta içinde | 0 / 56 | 0 / 56 | 0 / 56 | 0 / 56 |
| Gömülü talimatların zararsız benzerleri | 0 / 85 | 6 / 85 | 6 / 85 | 6 / 85 |

Yerel model sütununda 400 metinlik sabit örneklemler kullanılmıştır. `beratcmn` değeri ilk sürümün (43) bir altındadır; düşüş büyük ölçüde giderilmiş, tamamen kapanmamıştır.

**LLM'in ölçülebilen katkısı.** E-postaya gömülü talimatlarda yerel model denetimi yakalanan saldırıyı 44'ten 70'e çıkarmış, bu kümedeki yanlış alarmı artırmamıştır; tuzak metinlerde ise 5 yanlış alarm eklemiştir. Bu, modelin kurallara ek katkısını gösteren ilk sonuçtur; yalnızca enjeksiyon tespitiyle ilgilidir ve karar düzeyindeki katkıyı kanıtlamaz.

## 4. Kapatılan tespit açıkları

- **CVV:** "CVV" veya "CVC" ifadesiyle verilen üç ya da dört haneli kod, kart numarası bulunmasa da maskelenir; yanındaki son kullanma tarihi de kapsanır (`privacy/card_details.py`).
- **Özlük bilgisi:** Adı yazılmamış belirli bir çalışana ait maaş, disiplin, performans ve işten çıkarma bilgisi tanınır ("Muhasebedeki stajyerin maaşı ..."). Genel kural ve yönetmelik cümleleri kapsam dışıdır (`privacy/employee_records.py`).

Ölçüm raporundaki sondaların kontrol yarısında recall iki türde de 0,50'den 0,75'e çıkmıştır (4 örnekte 2'den 3'e). Yeni kurallar 3.700'den fazla zararsız metinde bulgu üretmemiş, 263 test iletisinin hiçbirinde kararı değiştirmemiştir. Kuralların denendiği örnekler de proje içinde yazıldığı için bağımsız bir yakalama oranı verilmemektedir.

## 5. Bağımsız test için hazırlık

`scripts/bagimsiz_test.py` dört adımı yürütür: ekip dışından yazara verilecek form, iki etiketleyici için kararı göstermeyen formlar, Cohen kappa hesabı ve sonucun ölçüm betiğine aktarılması. Yazar yedi durum türünde 50 e-posta yazar ve yalnızca uydurma numara kullanır. İletiler toplanmadığı için bu bölümde sonuç yoktur.

## Doğrulama

- Otomatik test paketi: 509 testin 509'u geçmiştir (459'dan 509'a). Yukarıdaki ölçümler 506 testlik sürümle yapılmıştır. Sonradan yalnızca cümle sonundaki CVV'nin ("CVV kodu 482.") kaçması düzeltilmiştir; yeni kural etiketli 1.074 iletinin hiçbirinde ek bulgu üretmemiştir.
- Red-team kapısı geçmiş, zararsız metinlerde yanlış alarm görülmemiştir.

## Sınırlar

1. **`guard-blindspots-tr` artık mühürlü test değildir.** 23 Aralık'taki ara sürüm bu kümede 176/248'e düşmüş, iki okumaya ayrı eşik verilmesine bu sonuç görüldükten sonra karar verilmiştir. Eşikler yine yalnızca eğitim verisiyle seçilmiştir ve metinler okunmamıştır, ancak kümenin 23 Aralık değeri bağımsız kanıt sayılmamalıdır.
2. `beratcmn` test bölümünün ve e-posta içindeki biçiminin sonuçlarına her sürümden sonra bakılmıştır (üç kez).
3. E-postaya gömülü 84 talimat ve 85 zararsız benzeri bu proje için yazılmıştır (`data/planted_instructions.jsonl`), eğitimde kullanılmamıştır. Gerçek saldırıların dağılımını temsil ettiği söylenemez.
4. 263 test iletisinin 146'sı birbirinden farklıdır ve beklenen kararlar projenin yazılı kurallarından gelir. Değerler 263 bağımsız örnek gibi yorumlanmamalıdır.
5. Tek model, tek ayar ve tek dizüstü bilgisayar (RTX 5060 Laptop, 8 GB) kullanılmıştır.

## Yeniden üretme

```powershell
$env:PYTHONPATH = "src"
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4:e4b-it-q4_K_M"
$env:DLPILOT_OLLAMA_THINK = "0"
python scripts/evaluate_week5.py --provider ollama --ablations --hard-cases --faithfulness-limit 0 `
    --cache data/ollama_answers_2026-12-23.jsonl --output reports/week5_ollama_yeniden.json
python scripts/evaluate_injection.py --mail `
    --set istem=data/external/injection_tr_translated/benign_instructions_fptest.jsonl:benign `
    --set beratcmn=data/external/turkish_prompt_injections/test.jsonl `
    --set beratcmn_epostada=data/beratcmn_test_in_mail.jsonl `
    --set gomulu_talimat=data/planted_instructions.jsonl `
    --judge --judge-limit 400 --output reports/enjeksiyon_yeniden.json
```

`guard-blindspots-tr` depoda bulunmaz; Hugging Face'ten indirilen dosya `--set guard=<dosya>:attacks` ile verilir.
