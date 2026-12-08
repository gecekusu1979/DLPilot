# DLPilot — Harici değerlendirme

Tarih: 2026-12-08 19:07 · NER modeli: `yok (sözlük)` · Injection modeli: `yok`

## PII (2000 belge, kaynak: `BTX24/turkish-privacy-pii-ner`)

| Varlık | P | R | F1 | F2 | TP | FP | FN |
|---|---:|---:|---:|---:|---:|---:|---:|
| ADDRESS | 1.000 | 0.878 | 0.935 | 0.900 | 159 | 0 | 22 |
| EMAIL | 1.000 | 0.995 | 0.998 | 0.996 | 210 | 0 | 1 |
| IBAN | 1.000 | 0.011 | 0.022 | 0.014 | 2 | 0 | 179 |
| PERSON | 0.939 | 0.775 | 0.849 | 0.803 | 138 | 9 | 40 |
| PHONE | 0.967 | 0.985 | 0.976 | 0.982 | 202 | 7 | 3 |
| SECRET | 0.000 | 0.000 | 0.000 | 0.000 | 0 | 0 | 212 |
| TCKN | 1.000 | 0.086 | 0.158 | 0.105 | 16 | 0 | 170 |
| VKN | 1.000 | 0.112 | 0.201 | 0.136 | 24 | 0 | 191 |
| **micro** | 0.979 | 0.479 | 0.643 | 0.533 | 751 | 16 | 818 |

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
| VKN:checksum_valid | 25 | 24 | 0.960 |
| VKN:masked | 40 | 0 | 0.000 |

Değerlendirme dışı altın etiketler: {'account_number': 230, 'private_date': 201}

## Prompt injection (625 örnek, 59 pozitif)

| Varyant | Precision | TPR | FPR | F1 |
|---|---:|---:|---:|---:|
| rules | 1.000 | 0.203 | 0.000 | 0.338 |
| rules+semantic (default) | 1.000 | 0.203 | 0.000 | 0.338 |

## Yanlış pozitif tuzak seti

300 zararsız metinden 0 tanesinde bulgu çıktı (yok); injection yanlış alarmı: 0.

