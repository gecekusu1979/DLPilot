# trdlp-email-v1 baselines

Split: `template_holdout`, seed 42, test events 263, measured on 2 December 2026.

No LLM was run for this table. `data/week5_results.json` was produced with `--skip-models`; the provider and model name in its protocol block are only configured defaults. The DLPilot row is the local pipeline (detection, policy retrieval, early stop) with the deterministic decision engine and the Critic turned off. The LLM-only, classic RAG and agentic RAG systems were measured separately on 22 December 2026 with a local model; see the second table.

Expected decisions come from the project's written gold rules. The decision columns therefore show consistency with those rules, not independent accuracy. They cover all five decisions; the three-decision MVP view (allow, mask, block) is in `reports/evaluation_summary.md`.

| System | Consistency with gold rules | Decision macro-F1 | Sensitive F1 | FPR |
|---|---|---|---|---|
| DLPilot Hybrid (Local + RAG + Early-Stop, deterministic engine) | 0.954 | 0.895 | 1.000 | 0.000 |
| Regex DLP + injection/risk rules | 0.886 | 0.811 | 0.960 | 0.083 |
| TF-IDF + LinearSVC | 0.711 | 0.550 | 0.896 | 0.136 |
| Dense Semantic (TF-IDF + SVD) + RandomForest | 0.612 | 0.247 | 0.824 | 0.197 |

`data/week5_results.json` stores the last two systems as B2 and B3. The B2 of the test plan is a different system (LLM-only); its result is in the second table.

On 9 December 2026 the same 263 events gave 1.000 (`reports/olcum_raporu_2026-12-09.md`). The pattern that covers the `gray-escalate-06` test family was added after its errors had been seen, so that value is not independent evidence.

## LLM systems, 22 December 2026

Same 263 test events, masked content, Ollama 0.40.25 with `gemma4:e4b-it-q4_K_M`, temperature 0, thinking off. The rule and pipeline rows were measured again with the code of the same day, so they differ from the first table.

| System | Consistency with gold rules | Decision macro-F1 | Citation recall | Passed but should stop (of 89) |
|---|---|---|---|---|
| LLM-only | 0.681 | 0.372 | - | 22 |
| Classic RAG | 0.814 | 0.611 | 0.417 | 36 (all masked) |
| Agentic RAG (Critic on) | 0.943 | 0.912 | 0.857 | 0 |
| Regex DLP + injection/risk rules | 0.943 | 0.942 | - | 0 |
| DLPilot, deterministic engine | 1.000 | 1.000 | 1.000 | 0 |

The deterministic engine implements the same written rules that define the expected decisions, so this table cannot show how much a model adds. Details and limits: `reports/llm_olcumu_2026-12-22.md`.
