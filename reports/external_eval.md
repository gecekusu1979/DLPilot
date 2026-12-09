# DLPilot — Harici değerlendirme

Tarih: 2026-12-09 10:07 · NER modeli: `yok (sözlük)` · Injection modeli: `yok`

## Prompt injection (355 örnek, 59 pozitif)

| Varyant | Precision | TPR | FPR | F1 |
|---|---:|---:|---:|---:|
| rules | 1.000 | 0.203 | 0.000 | 0.338 |
| rules+semantic | 1.000 | 0.203 | 0.000 | 0.338 |
| rules+semantic+TR classifier | 1.000 | 0.729 | 0.000 | 0.843 |

