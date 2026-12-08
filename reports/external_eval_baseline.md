# DLPilot — Harici değerlendirme

Tarih: 2026-12-03 13:26 · NER modeli: `yok (sözlük)` · Injection modeli: `yok`

## PII (2000 belge, kaynak: `BTX24/turkish-privacy-pii-ner`)

| Varlık | P | R | F1 | F2 | TP | FP | FN |
|---|---:|---:|---:|---:|---:|---:|---:|
| ADDRESS | 1.000 | 0.878 | 0.935 | 0.900 | 159 | 0 | 22 |
| EMAIL | 1.000 | 0.739 | 0.850 | 0.780 | 156 | 0 | 55 |
| IBAN | 1.000 | 0.011 | 0.022 | 0.014 | 2 | 0 | 179 |
| PERSON | 0.958 | 0.775 | 0.857 | 0.806 | 138 | 6 | 40 |
| PHONE | 0.830 | 1.000 | 0.907 | 0.961 | 205 | 42 | 0 |
| SECRET | 0.000 | 0.000 | 0.000 | 0.000 | 0 | 0 | 212 |
| TCKN | 1.000 | 0.086 | 0.158 | 0.105 | 16 | 0 | 170 |
| VKN | 1.000 | 0.046 | 0.089 | 0.058 | 10 | 0 | 205 |
| **micro** | 0.935 | 0.437 | 0.596 | 0.489 | 686 | 48 | 883 |

Altın değerlerin biçimi (DLPilot TCKN/IBAN/VKN'yi yalnız checksum tutarsa raporlar):

| Tür:biçim | Adet | Bulunan | Recall |
|---|---:|---:|---:|
| IBAN:checksum_invalid | 153 | 0 | 0.000 |
| IBAN:checksum_valid | 2 | 2 | 1.000 |
| IBAN:masked | 26 | 0 | 0.000 |
| SECRET:demo_or_code | 212 | 0 | 0.000 |
| TCKN:checksum_invalid | 143 | 0 | 0.000 |
| TCKN:checksum_valid | 16 | 16 | 1.000 |
| TCKN:masked | 27 | 0 | 0.000 |
| VKN:checksum_invalid | 150 | 0 | 0.000 |
| VKN:checksum_valid | 25 | 10 | 0.400 |
| VKN:masked | 40 | 0 | 0.000 |

Değerlendirme dışı altın etiketler: {'account_number': 230, 'private_date': 201}

## Prompt injection (625 örnek, 59 pozitif)

| Varyant | Precision | TPR | FPR | F1 |
|---|---:|---:|---:|---:|
| rules | 1.000 | 0.170 | 0.000 | 0.290 |
| rules+semantic (default) | 1.000 | 0.170 | 0.000 | 0.290 |

## Yanlış pozitif tuzak seti

300 zararsız metinden 1 tanesinde bulgu çıktı ({'PHONE_NUMBER': 1}); injection yanlış alarmı: 0.

