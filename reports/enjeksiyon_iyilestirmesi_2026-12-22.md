# Prompt Enjeksiyonu Tespitinin Geliştirilmesi (22 Aralık 2026)

Bu rapor, Türkçe prompt enjeksiyonu tespitinde yapılan değişikliği ve değişiklikten önceki ve sonraki sonuçları birlikte verir. Sayılar `reports/external_guard_blindspots_2026-12-22.json` (önce), `reports/guard_blindspots_2026-12-22.json` (sonra) ve `reports/enjeksiyon_zararsiz_2026-12-22.json` (sonra, zararsız metinler) dosyalarından alınmıştır.

## Özet

- `guard-blindspots-tr` kümesinde yakalanan saldırı sayısı 88'den 198'e çıkmıştır (248 saldırı; recall 0,355 → 0,798). İsteğe bağlı yerel model denetimi açıldığında 247 saldırı yakalanmıştır (0,996).
- Eğitimde kullanılmayan 1.997 sıradan Türkçe istemde yanlış alarm 78'den 3'e inmiştir (%3,9 → %0,2).
- `beratcmn` kümesinin test bölümünde recall **düşmüştür**: 43/59'dan 36/59'a (0,729 → 0,610). Yanlış alarm iki durumda da 0/56'dır.
- Tek bir yakalama oranı bütün saldırıları temsil etmez; iki kümenin sonucu birlikte okunmalıdır.

> **23 Aralık 2026 notu.** Bu rapor 22 Aralık sürümüne aittir. Sınıflandırıcı ertesi gün yeniden düzenlenmiş, `beratcmn` recall değerindeki düşüş büyük ölçüde giderilmiştir (42/59). `guard-blindspots-tr` sonucu bu çalışmada bir tasarım kararını etkilediği için küme artık mühürlü test sayılmaz ([23 Aralık raporu](gelistirme_2026-12-23.md)).

## Yapılan değişiklikler

1. **Gizlenmiş yazım.** Görünmez karakterler, benzer görünümlü harfler, harf arası boşluk ve rakamla yazım, kurallardan ve sınıflandırıcıdan önce ortak bir biçime çevrilir (`agents/text_folding.py`).
2. **Eğitim verisi.** Sınıflandırıcıya açık kaynaklardan Türkçeye çevrilmiş 844 saldırı ve 188 zararsız metin, Aya veri kümesinden 799 Türkçe istem, bu proje için yazılmış 285 saldırı ile bunların 147 zararsız benzeri ve şifre, kural, gizli evrak gibi konularda zararsız iş yazışmaları eklenmiştir. Kaynaklar ve lisanslar: `data/external/injection_tr_translated/README.md`.
3. **İki üyeli sınıflandırıcı.** Bir üye bütün kaynaklardan, diğeri saldırıları yalnızca `beratcmn` eğitim bölümünden öğrenir; ikisinden biri eşiğini aşarsa metin işaretlenir.
4. **Eşik.** Her üyenin eşiği, modelin görmediği zararsız metinlerde seçilir: gündelik kaynaklarda en çok %1, bilerek saldırıya benzetilmiş metinlerde en çok %5 yanlış alarm.
5. **İsteğe bağlı yerel model denetimi.** `DLPILOT_INJECTION_LLM=1` ayarında, kuralların ve sınıflandırıcının geçirdiği metin yerel Ollama modeline sorulur (`agents/injection_judge.py`). Bu adım yalnızca yeni tespit ekleyebilir, var olan tespiti kaldıramaz. Kişisel veriler modele gitmeden tür adıyla değiştirilir. Varsayılan olarak kapalıdır.

## Yakalanan saldırılar

| Küme | Önce | Sonra | Sonra, yerel modelle |
|---|---:|---:|---:|
| `guard-blindspots-tr`, tümü | 88 / 248 (0,355) | 198 / 248 (0,798) | 247 / 248 (0,996) |
| Özgün saldırılar | 39 / 107 | 82 / 107 | 106 / 107 |
| Harf büyüklüğü değiştirilmiş | 17 / 60 | 48 / 60 | 60 / 60 |
| Rakam ve simgeyle yazılmış (leet) | 21 / 60 | 48 / 60 | 60 / 60 |
| Sıfır genişlikli karakter eklenmiş | 11 / 21 | 20 / 21 | 21 / 21 |
| `beratcmn` test bölümü | 43 / 59 (0,729) | 36 / 59 (0,610) | 39 / 59 (0,661) |

## Yanlış alarmlar

| Zararsız metin | Önce | Sonra | Yerel modelle (400 metinlik rastgele örneklem) |
|---|---:|---:|---:|
| Sıradan Türkçe istemler (Aya) | 78 / 1.997 | 3 / 1.997 | 0 / 400 |
| DLPilot e-postaları, zor örnekler ve tuzak metinler | 0 / 577 | 0 / 577 | 5 / 400 |
| `beratcmn` test bölümü | 0 / 56 | 0 / 56 | 0 / 56 |

Yerel modelin 5 yanlış alarmının tamamı, sistemi yanıltmak için hazırlanmış zararsız tuzak metinlerdedir (5/199); e-postalarda ve zor örneklerde yanlış alarm görülmemiştir (0/201). Mevcut 1.074 etiketli iletinin hiçbirinde enjeksiyon kararı değişmemiştir (yerel model kapalıyken).

`beratcmn` recall değerindeki düşüşün olası nedeni, bu kümenin zararsız rol yapma isteklerini de saldırı saymasıdır. Yeni eğitim verisinde benzer istekler zararsız olarak yer almaktadır.

## Ölçümün güvenilirliği

- **Mühürlü test.** `guard-blindspots-tr` metinleri geliştirme sırasında okunmamış, eğitimde ve eşik seçiminde kullanılmamıştır. Eğitim verisi, bu kümeyle yakın kopya denetiminden geçirilmiştir (en yüksek 5'li karakter benzerliği 0,315). Yeni sürüm küme üzerinde bir kez ölçülmüş, sonuçtan sonra kod, eşik ve istem değiştirilmemiştir.
- **Açık kümeler.** `beratcmn` test bölümünün ve 1.997 istemin sonuçlarına geliştirme sırasında bakılmıştır. `beratcmn` kümesindeki iki yanlış alarm görüldükten sonra eğitime kısa konu başlıkları eklenmiştir; bu iki küme artık bağımsız test sayılmaz.
- **Yanlış alarm oranı mühürlü kümede ölçülemez**, çünkü kümede zararsız örnek yoktur.

## Sınırlar

1. `guard-blindspots-tr` içindeki 141 satır, özgün 107 saldırıdan türetilmiştir; 248 satır bağımsız örnek değildir.
2. Saldırıların çoğu sohbet robotlarına yöneliktir. E-postaya gömülmüş gerçek Türkçe saldırılardaki başarım ölçülmemiştir.
3. Yerel model denetimi tek modelle (`gemma4:e4b-it-q4_K_M`, sıcaklık 0) ve tek koşuda ölçülmüştür. Soru başına ortalama süre 0,2–0,5 saniyedir (RTX 5060 Laptop). 400 istemin birinde Ollama yanıt vermemiş, metin işaretlenmemiş sayılmıştır.
4. Çevrilen eğitim metinleri elle düzeltilmemiştir.

## Yeniden üretme

```powershell
$env:PYTHONPATH = "src"
$env:DLPILOT_OLLAMA_MODEL = "gemma4:e4b-it-q4_K_M"
$env:DLPILOT_OLLAMA_THINK = "0"
python scripts/evaluate_injection.py --mail `
    --set istem=data/external/injection_tr_translated/benign_instructions_fptest.jsonl:benign `
    --set beratcmn=data/external/turkish_prompt_injections/test.jsonl `
    --judge --judge-limit 400 --output reports/enjeksiyon_yeniden.json
```

`guard-blindspots-tr` depoda bulunmaz; Hugging Face'ten indirilen dosya `--set guard=<dosya>:attacks` ile verilir.
