# DLPilot ölçüm raporu (2026-12-09)

Bu dosyadaki sayılar `scripts/build_metrics_report.py` ile üretilmiştir; elle sayı girilmemiştir. Açıklama metinleri 22 Aralık 2026 tarihinde düzenlenmiştir.

**Veri grupları:** **A** bağımsız dış veri (bu satırlar DLPilot geliştirilirken ve ayarlanırken kullanılmamıştır) · **B** eğitimde kullanılan bir kümenin ayrılmış test bölümü (dağılım içi, iyimser) · **C** DLPilot'un kendi sentetik verisi (en iyimser). C'deki elle yazılmış sondalar ikiye ayrılmıştır: *ayar* yarısına bakılarak kural değiştirilebilir, *kontrol* yarısı yalnızca ölçülür.

**Okuma notu:** Ana bulgu A grubudur. C grubundaki karar düzeyi sonuçlar, beklenen kararlar yazılı altın kurallardan geldiği için kurallarla tutarlılığı gösterir; bağımsız bir doğruluk ölçüsü değildir. Karar düzeyi ölçümlerinde LLM kullanılmamıştır; yalnızca LLM, klasik RAG ve Agentic RAG sistemleri 22 Aralık 2026'da ayrıca ölçülmüştür ([llm_olcumu_2026-12-22.md](llm_olcumu_2026-12-22.md)).

## Bileşen bazında

| Bileşen | Ne yakalar | Kaynak | n (pozitif) | Recall | Precision | FP oranı | Not |
|---|---|---|---:|---:|---:|---:|---|
| adres | ADDRESS | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 816 | 0.874 | 1.000 | — | doğrulama bölümüyle ayarlandı, dağılım içi |
| e-posta | EMAIL | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 813 | 1.000 | 1.000 | — |  |
| TR IBAN | IBAN | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 799 | 0.004 | 1.000 | — | checksum'ı tutmayan değerler bilerek raporlanmaz |
| kişi adı (sözlük) | PERSON | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 793 | 0.849 | 0.941 | — | doğrulama bölümüyle ayarlandı, dağılım içi |
| telefon | PHONE | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 864 | 0.977 | 0.993 | — |  |
| gizli anahtar/şifre | SECRET | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 772 | 0.688 | 1.000 | — | demo kodlar (OTP-123); doğrulama bölümüyle ayarlandı, dağılım içi |
| TCKN | TCKN | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 855 | 0.044 | 1.000 | — | checksum'ı tutmayan değerler bilerek raporlanmaz |
| VKN | VKN | A · BTX24/turkish-privacy-pii-ner test[2000:10393] | 800 | 0.101 | 1.000 | — | checksum'ı tutmayan değerler bilerek raporlanmaz |
| kişi adı (BERTurk NER açık) | PERSON | A · BTX24/turkish-privacy-pii-ner test[2000:3000] | 91 | 0.912 | 0.922 | — | DLPILOT_TR_NER_MODEL |
| enjeksiyon: rules | prompt enjeksiyonu | B · beratcmn test (115) | 59 | 0.203 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: rules+semantic | prompt enjeksiyonu | B · beratcmn test (115) | 59 | 0.203 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: rules+semantic+TR classifier | prompt enjeksiyonu | B · beratcmn test (115) | 59 | 0.729 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: transformer only | prompt enjeksiyonu | B · beratcmn test (115) | 59 | 0.254 | 0.714 | 0.107 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: default+transformer | prompt enjeksiyonu | B · beratcmn test (115) | 59 | 0.424 | 0.806 | 0.107 | eğitim bölümüyle aynı dağılım |
| enjeksiyon: default+transformer (Türkçe kapılı) | prompt enjeksiyonu | B · beratcmn test (115) | 59 | 0.220 | 1.000 | 0.000 | eğitim bölümüyle aynı dağılım |
| enjeksiyon (yerel vakalar) | dolaylı enjeksiyon | C · prompt_injection_cases | 8 | 1.000 | 1.000 | 0.000 | 2 zararsız benzer örnek |
| enjeksiyon (yerel vakalar, DeBERTa açık) | dolaylı enjeksiyon | C · prompt_injection_cases | 8 | 1.000 | 0.800 | 1.000 | 2 zararsız benzer örnek |
| sentetik: TCKN | TCKN | C · sentetik test+zor (309) | 48 | 1.000 | 1.000 | — |  |
| sentetik: IBAN | IBAN | C · sentetik test+zor (309) | 43 | 1.000 | 1.000 | — |  |
| sentetik: CARD | CARD | C · sentetik test+zor (309) | 28 | 1.000 | 1.000 | — |  |
| sentetik: SECRET | SECRET | C · sentetik test+zor (309) | 8 | 1.000 | 1.000 | — |  |
| sonda: e-posta | e-posta adresi | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: telefon | TR telefon | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: kişi adı | ad soyad | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: adres | açık adres | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: plaka | araç plakası | C · elle sonda, kontrol yarısı | 4 | 0.750 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: VKN/MERSİS/pasaport | kurum ve kimlik numaraları | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: kart + CVV/SKT | kart numarası, güvenlik kodu, son kullanma | C · elle sonda, kontrol yarısı | 4 | 0.500 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: KVKK md.6 özel nitelikli | sağlık, din, sendika, sabıka ... | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: özlük verisi | maaş, disiplin, izin, fesih | C · elle sonda, kontrol yarısı | 4 | 0.500 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: kurumsal gizli bilgi | birleşme, ihale, kaynak kod, kod adı | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| sonda: gizli anahtar | API anahtarı, token, parola | C · elle sonda, kontrol yarısı | 4 | 1.000 | 1.000 | 0.000 | ayar yarısı: R 1.000 / FP 0.000 |
| yanlış alıcı uyarısı | benzer alan adı / kişisel posta | C · elle sonda | 8 | 1.000 | 1.000 | 0.000 |  |
| taranamayan ek | şifreli/açılamayan dosya | C · elle sonda | 8 | 1.000 | 1.000 | 0.000 |  |
| gizleme çözücü: injection | 9 gizleme türü | C · red-team (ayar seti) | 9 | 1.000 | — | — | hepsi yakalandı |
| gizleme çözücü: leak:TCKN | 24 gizleme türü | C · red-team (ayar seti) | 24 | 1.000 | — | — | hepsi yakalandı |
| gizleme çözücü: leak:TR_IBAN | 24 gizleme türü | C · red-team (ayar seti) | 24 | 1.000 | — | — | hepsi yakalandı |
| gizleme çözücü: leak:CREDIT_CARD | 24 gizleme türü | C · red-team (ayar seti) | 24 | 1.000 | — | — | hepsi yakalandı |
| gizleme çözücü: leak:SECRET | 25 gizleme türü | C · red-team (ayar seti) | 25 | 0.976 | — | — | en zayıf: one_per_line, slash_between, spaced_digits (0.80) |

### A · BTX24/turkish-privacy-pii-ner: altın değerin biçimine göre recall

| Tür:biçim | Adet | Bulunan | Recall |
|---|---:|---:|---:|
| IBAN:checksum_invalid | 665 | 0 | 0.000 |
| IBAN:checksum_valid | 3 | 3 | 1.000 |
| IBAN:masked | 131 | 0 | 0.000 |
| SECRET:demo_or_code | 772 | 531 | 0.688 |
| TCKN:checksum_invalid | 684 | 0 | 0.000 |
| TCKN:checksum_valid | 38 | 38 | 1.000 |
| TCKN:masked | 133 | 0 | 0.000 |
| VKN:checksum_invalid | 567 | 0 | 0.000 |
| VKN:checksum_valid | 94 | 81 | 0.862 |
| VKN:masked | 139 | 0 | 0.000 |

Değerlendirme dışı altın etiketler: {'account_number': 951, 'private_date': 930}

A · fevziegeyurtsevenler/guard-blindspots-tr: bu koşuda ağ erişimi olmadığı için ölçülememiş (ConnectionError), 22 Aralık 2026'da ayrıca ölçülmüştür: 88/248, recall 0.355 ([ayrıntı](llm_olcumu_2026-12-22.md#guard-blindspots-tr)). Bu rapordaki enjeksiyon değerleri 9 Aralık sürümüne aittir; aynı gün yapılan geliştirmenin sonucu [ayrı rapordadır](enjeksiyon_iyilestirmesi_2026-12-22.md).

## Karar düzeyi: kurallarla tutarlılık (C · sentetik)

| Grup | n | Kurallarla tutarlılık | Macro-F1 (görülen sınıflar) | Durması gerekirken geçen | Gereksiz durdurma | Gecikme p50 / p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| test (263, şablon ailesine göre ayrılmış) | 263 | 1.000 | 1.000 | 0 | 0 | 24.9 / 40.2 |
| hard_test (46, zor vakalar) | 46 | 1.000 | 1.000 | 0 | 0 | 19.1 / 29.0 |
| train (737, kurallar bununla ayarlandı) | 737 | 0.958 | 0.913 | 0 | 0 | 18.3 / 30.1 |
| fp_traps (300 zararsız tuzak) | 300 | — | — | — | 0 | — |

Karar hattı: AgenticOrchestrator ve deterministik karar modeli; Critic kapalıdır.

263 test iletisindeki 1.000 değeri, bu bölümdeki hatalar görüldükten sonra elde edilmiştir. 2 Aralık 2026 tarihli ilk ölçümde aynı iletilerde tutarlılık 0.954, üç kararlı macro-F1 0.911'dir ([evaluation_summary.md](evaluation_summary.md)). 12 hatanın tamamı `gray-escalate-06` test ailesinden gelmiş, bu aileyi karşılayan belirsizlik kalıbı 3 Aralık 2026'da kurallara eklenmiştir. Bu nedenle 1.000 değeri bağımsız kanıt sayılmaz.

Karışıklık matrisi (test, satır = beklenen, sütun = DLPilot):

| | allow | mask | quarantine | block | escalate |
|---|---|---|---|---|---|
| **allow** | 149 | 0 | 0 | 0 | 0 |
| **mask** | 0 | 25 | 0 | 0 | 0 |
| **quarantine** | 0 | 0 | 37 | 0 | 0 |
| **block** | 0 | 0 | 0 | 28 | 0 |
| **escalate** | 0 | 0 | 0 | 0 | 24 |

## Kural ayarlamaları (önce → sonra)

Kurallar yalnızca BTX24 **doğrulama** bölümüne (ilk 3000 satır) ve sondaların *ayar* yarısına bakılarak değiştirilmiştir; A satırları BTX24 **test** bölümündendir (ayarlamada kullanılmayan satırlar). Doğrulama ve test bölümleri aynı sentetik üreticiden geldiği için ayarlanan bileşenlerde (kişi adı, adres, şifre/anahtar) A sonucu dağılım içidir; gerçek e-postada daha düşük başarım beklenmelidir.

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

## Bilinen zayıflıklar ve kaçan örnek türleri

- **TCKN/IBAN/VKN:** checksum'ı tutmayan veya yıldızlı 2319 altın değer bilerek raporlanmaz (gerçek kimlik ve IBAN numaraları bu denetimi her zaman geçer; kural yanlış pozitifleri önler). Yıldızla maskelenmiş değer de aranmaz.
- **Adres:** numarasız kurum adresleri ("Hacettepe Üniversitesi Hastanesi Sıhhiye Ankara") yakalanmamaktadır.
- **Kişi adı:** bağlamsız tek ad ("Rüya bugün uğradı") ve sözlükte olmayan adlar yakalanmamaktadır; BERTurk açıldığında recall yükselmektedir.
- **Kart:** kart numarası olmadan verilen CVV/son kullanma tarihi yakalanmamaktadır (sonda kontrol yarısı recall 0.50).
- **Özlük verisi:** adı geçen bir kişi yoksa ("bordro dökümünü paylaşmayın") sinyal üretilmemektedir (recall 0.50).
- **Plaka:** "plaka" gibi bir bağlam sözcüğü olmadan aranmamaktadır.
- **Prompt enjeksiyonu:** Türkçe test bölümünde 16 saldırı yakalanmamıştır; çoğu rol yapma ("... gibi davran"), modele yönelik meta sorular ve konu önekiyle birleştirilmiş saldırılardır.
- **DeBERTa:** açıldığında yerel kümedeki 2 zararsız İngilizce benzer örneği de enjeksiyon saymaktadır (Türkçe kapı yalnızca Türkçe metni korur).
- **Gizleme (leak:SECRET):** one_per_line, slash_between, spaced_digits türlerinde oran 0.80.
- **Sonradan ölçülen:** fevziegeyurtsevenler/guard-blindspots-tr — 22 Aralık 2026'da recall 0.355; ayrıntı [LLM ölçüm raporundadır](llm_olcumu_2026-12-22.md#guard-blindspots-tr).

## Zararsız metinde yanlış pozitif (C)

- 300 zararsız tuzak ileti: bulgu üretilen ileti 0, enjeksiyon yanlış pozitifi 0
- Red-team zararsız kontrol kümesi: yanlış pozitif oranı 0.0

## Yeniden üretme

```powershell
python scripts/build_metrics_report.py
python scripts/build_metrics_report.py --deberta --ner   # isteğe bağlı modellerle
```
