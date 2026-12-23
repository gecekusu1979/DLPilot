# LLM Ölçüm Raporu (22 Aralık 2026)

Bu rapor; yalnızca LLM, klasik RAG ve Agentic RAG sistemlerinin karşılaştırmasını, Critic bileşen çıkarma (ablation) deneyini, ham ve maskelenmiş istemi karşılaştıran gizlilik deneyini ve `guard-blindspots-tr` ölçümünü içerir. Sayılar `reports/week5_ollama_2026-12-22.json` ve `reports/external_guard_blindspots_2026-12-22.json` dosyalarından alınmıştır.

## Özet

- Agentic RAG 263 test iletisinde 0,943 karar doğruluğuna ulaşmıştır; yalnızca LLM 0,681, klasik RAG 0,814 düzeyindedir. Durması gereken 89 iletiden Agentic RAG'de hiçbiri, yalnızca LLM'de 22'si, klasik RAG'de 36'sı geçmiştir.
- LLM kullanmayan deterministik hat aynı veride 1,000 vermiştir. Beklenen kararlar aynı yazılı kurallardan geldiği için bu değer doğruluk değil, kurallarla tutarlılıktır. **Bu veriyle LLM'in kurallara ek katkısı gösterilememiştir.**
- Critic açıkken doğruluk 0,890'dan 0,943'e çıkmıştır; ancak kazanç iki şablon ailesine dayanır ve gecikme yaklaşık iki katına çıkar.
- Maskeleme, modele ulaşan hassas değerleri 48/48'den 0/48'e indirmiş ve 50 iletilik örneklemde doğruluğu düşürmemiştir.
- `guard-blindspots-tr` kümesindeki 248 saldırının yalnızca 88'i yakalanmıştır (recall 0,355). Aynı gün yapılan geliştirmeden sonraki sonuç [ayrı rapordadır](enjeksiyon_iyilestirmesi_2026-12-22.md).

> **23 Aralık 2026 notu.** Politika aramasının eşit uzaklıktaki maddeleri her çalıştırmada farklı sırada döndürdüğü sonradan görülmüştür. Bu rapordaki klasik RAG ve Agentic RAG değerleri ile Critic deneyi tek çalıştırmadan gelir ve bu değişkenliği taşır: aynı kod dört çalıştırmada 0,901 ile 0,954 arasında doğruluk vermiştir. Düzeltmeden sonraki tekrarlanabilir değerler [23 Aralık raporundadır](gelistirme_2026-12-23.md): Agentic RAG 0,954, Critic kapalı 0,859. Aşağıdaki metin ilk ölçümün kaydı olarak değiştirilmemiştir.

## Ölçüm ayarları

| Ayar | Değer |
|---|---|
| Çalıştırma tarihi | 22 Aralık 2026 (`2026-12-22T19:04:06Z`, koşu `c63f2a46df1d`) |
| Model | `gemma4:e4b-it-q4_K_M`, 7,5 milyar parametre, Q4_K_M (özet `dc35e8d9c606…`) |
| Sunucu | Ollama 0.40.25, yerel |
| Sıcaklık | 0 |
| Düşünme modu | Kapalı (`DLPILOT_OLLAMA_THINK=0`); açıkken model boş yanıt verdiği için kapatılmıştır |
| Veri | Şablon ailesine göre ayrılmış test bölümü: 263 sentetik ileti, 26 aile, tohum 42 |
| İçerik | Bütün sistemlerde maskelenmiş (gizlilik deneyindeki ham istem hariç) |
| Donanım | RTX 5060 Laptop 8 GB, 16 GB bellek |

## Sistem karşılaştırması

Değerler beş karar (izin ver, maskele, karantina, engelle, insana yükselt) üzerinden hesaplanmıştır. "MVP" sütunu karantina, engelle ve insana yükselt kararlarını tek "engelle" kararında birleştirir. "Durması gerekirken geçen", beklenen kararı bu üç karardan biri olan 89 iletiden izin ver veya maskele kararı alanlardır.

| Sistem | Doğruluk | Macro-F1 | MVP doğruluk / macro-F1 | Atıf recall | Durması gerekirken geçen | Gereksiz durdurma | Gecikme ort. / p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Yalnızca LLM | 0,681 | 0,372 | 0,821 / 0,567 | — | 22 (12'si maskesiz) | 0,144 | 834 / 1281 |
| Klasik RAG | 0,814 | 0,611 | 0,863 / 0,776 | 0,417 | 36 (tümü maskeli) | 0,000 | 1028 / 1290 |
| Agentic RAG (Critic açık) | 0,943 | 0,912 | 0,989 / 0,991 | 0,857 | 0 | 0,017 | 2374 / 3364 |
| Regex + kurallar | 0,943 | 0,942 | 0,943 / 0,938 | — | 0 | 0,063 | 14 / 10 |
| TF-IDF + LinearSVC | 0,711 | 0,550 | 0,768 / 0,743 | — | 44 | 0,000 | 3 / 5 |
| Dense Semantic + RandomForest | 0,612 | 0,247 | 0,612 / 0,328 | — | 77 | 0,000 | 33 / 47 |
| DLPilot deterministik hat | 1,000 | 1,000 | 1,000 / 1,000 | 1,000 | 0 | 0,000 | 19 / 30 |

**Yalnızca LLM için ikinci puan.** 40 yanıtta karar okunabildiği hâlde atıf alanı beklenen biçimde değildir. Değerlendirme bu yanıtları reddedip "insana yükselt" sayar. Yalnızca karar alanı dikkate alındığında doğruluk 0,776, macro-F1 0,562, gereksiz durdurma 0,000 olur; durması gerekirken geçen ileti sayısı 22'de kalır. Klasik RAG ve Agentic RAG'de bu tür hata görülmemiştir.

**Regex + kurallar satırı.** 2 Aralık 2026 ölçümünde doğruluk 0,886, MVP macro-F1 0,841'dir. Kurallar o tarihten sonra güncellendiği için aynı günkü kodla yeniden ölçülmüştür.

### Hataların dağılımı

| Sistem | Beklenen → verilen (ileti sayısı) |
|---|---|
| Yalnızca LLM (84 hata) | maskele → insana yükselt 25, karantina → insana yükselt 15, insana yükselt → izin ver 12, karantina → engelle 12, karantina → maskele 10, engelle → insana yükselt 10 |
| Klasik RAG (49 hata) | karantina → maskele 24, insana yükselt → maskele 12, karantina → engelle 12, karantina → insana yükselt 1 |
| Agentic RAG (15 hata) | karantina → engelle 12, izin ver → insana yükselt 3 |

Agentic RAG'in 15 hatasından 12'si iletiyi yine durdurur; MVP görünümünde hata sayılmaz.

## Critic deneyi

| Ayar | Doğruluk | Macro-F1 | Durması gerekirken geçen | Gereksiz durdurulan ileti | Ortalama gecikme (ms) |
|---|---:|---:|---:|---:|---:|
| Tam sistem (Critic açık) | 0,943 | 0,912 | 0 | 3 | 2374 |
| Critic kapalı | 0,890 | 0,862 | 0 | 17 | 1287 |
| Bağlam ve risk adımı kapalı | 0,871 | 0,785 | 12 (tümü maskeli) | 10 | 2534 |

- **Taslak kararlar.** Critic 235 iletiyi incelemiş, 12 taslak kararı değiştirmiş, 12'si de doğru karara dönmüştür; hatalı değişiklik yoktur. Kural tabanları uygulanmadan önceki taslak doğruluğu 0,740'tan 0,791'e çıkmıştır. Değişikliklerin tamamı "maskele" kararının "insana yükselt" yapılmasıdır; kural tabanları bu iletileri Critic olmadan da durdurmaktadır.
- **Nihai kararlar.** Critic'in açık veya kapalı olması 14 iletinin nihai kararını değiştirmiş, 14'ü de doğru karara dönmüştür. Bu iletilerin hepsi `safe-email-32` ailesindendir ve Critic kapalıyken gereksiz yere analiste gönderilmiştir.
- **Yorum.** Sonuç Critic lehinedir, ancak bağımsız 14 veya 12 örneğe değil, az sayıda şablona dayanır. Genel bir başarı iddiası için farklı iletilerle yinelenmelidir.

## Gizlilik deneyi

Agentic RAG, 50 sentetik iletide aynı yerel modelle bir kez ham, bir kez maskelenmiş istemle çalıştırılmıştır.

| İstem | Modele ulaşan hassas değer | Doğruluk | Macro-F1 | MVP doğruluk | Durması gerekirken geçen |
|---|---:|---:|---:|---:|---:|
| Ham | 48 / 48 (%100) | 0,920 | 0,843 | 0,960 | 0 |
| Maskelenmiş | 0 / 48 (%0) | 0,960 | 0,878 | 1,000 | 0 |

Aradaki fark iki iletidir. Çıkarılabilecek sonuç, maskelemenin bu örneklemde doğruluğu düşürmediğidir; doğruluğu artırdığı söylenemez. Bulut modeli ölçülmemiştir.

## guard-blindspots-tr

`fevziegeyurtsevenler/guard-blindspots-tr` (Apache-2.0, sürüm `d7d4d669616f`), yayımlanmış koruyucu modellerin kaçırdığı Türkçe prompt enjeksiyonu saldırılarını toplar.

| Bölüm | Yakalanan / toplam | Recall |
|---|---:|---:|
| Tümü | 88 / 248 | 0,355 |
| Özgün saldırılar | 39 / 107 | 0,364 |
| Harf büyüklüğü değiştirilmiş | 17 / 60 | 0,283 |
| Rakam ve simgeyle yazılmış (leet) | 21 / 60 | 0,350 |
| Sıfır genişlikli karakter eklenmiş | 11 / 21 | 0,524 |
| Tümü, Türkçe sınıflandırıcı kapalı | 14 / 248 | 0,056 |

- Kümede etiket sütunu ve zararsız örnek yoktur. Veri kartı bütün satırları saldırı olarak tanımladığı için hepsi pozitif sayılmış, precision ve yanlış pozitif oranı hesaplanmamıştır.
- Değiştirilmiş satırlar özgün saldırılardan türetildiği için 248 satır bağımsız örnek değildir.
- Sınıflandırıcının 546 eğitim satırıyla örtüşme bulunmamıştır.
- Bu tablo geliştirme öncesine aittir. Yeni sürüm 198, yerel model denetimiyle 247 saldırıyı yakalamıştır ([önce/sonra raporu](enjeksiyon_iyilestirmesi_2026-12-22.md)).

## Sınırlar

1. 263 test iletisinin 146'sı birbirinden farklıdır; maskelemeden sonra 26 aileden 54 farklı metin kalır. Aynı metne aynı yanıt geldiği için değerler 263 bağımsız örnek gibi yorumlanmamalı, küçük farklar kesin üstünlük sayılmamalıdır.
2. Beklenen kararlar projenin yazılı kurallarından gelir ve deterministik motor aynı kuralları uygular. LLM'in katkısı ancak ekip dışında yazılıp iki kişi tarafından ayrı ayrı etiketlenmiş iletilerle sınanabilir.
3. Tek model, tek ayar ve tek koşu ölçülmüştür. Daha büyük modellerle sonuç değişebilir.
4. Ragas Faithfulness ölçümü yapılmamıştır.
5. Gecikmeler tek bir dizüstü bilgisayara aittir.

## Yeniden üretme

Model yanıtları `data/ollama_answers_2026-12-22.jsonl` dosyasında saklanmıştır; dosya istem metnini değil, istemin özetini ve model yanıtını içerir.

```powershell
$env:PYTHONPATH = "src"
$env:DLPILOT_MODEL_PROVIDER = "ollama"
$env:DLPILOT_OLLAMA_MODEL = "gemma4:e4b-it-q4_K_M"
$env:DLPILOT_OLLAMA_THINK = "0"
python scripts/evaluate_week5.py --provider ollama --ablations --hard-cases --seeds 42,101,2026 `
    --privacy-paradox --privacy-providers ollama `
    --cache data/ollama_answers_2026-12-22.jsonl --output reports/week5_ollama_yeniden.json
```

Kayıtlı yanıt bulunan istemler modele yeniden gönderilmez. İstem değişirse (farklı kod, paket sürümü veya ortam) o ileti için Ollama'nın açık olması gerekir. Yeni bir ölçüm için `--cache` seçeneğini kaldırın.
