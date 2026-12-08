# trdlp-email-v1 baselines

Split: `template_holdout`, seed 42, test events 263, provider `ollama` / gemma4.

| System | Decision accuracy | Decision macro-F1 | Sensitive F1 | FPR |
|---|---|---|---|---|
| DLPilot Hybrid (Local + RAG + Early-Stop) | 0.954 | 0.895 | 1.000 | 0.000 |
| Regex DLP + injection/risk rules | 0.886 | 0.811 | 0.960 | 0.083 |
| B2 TF-IDF + LinearSVC | 0.711 | 0.550 | 0.896 | 0.136 |
| B3 Dense Semantic + RandomForest | 0.612 | 0.247 | 0.824 | 0.197 |
