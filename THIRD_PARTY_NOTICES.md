# Third-party notices

## GitLeak Radar detection-rule adaptation

`src/dlpilot/privacy/secrets.py` adapts credential-detection rule families and selected in-memory anti-evasion behavior from [gecekusu1979/gitleak-radar](https://github.com/gecekusu1979/gitleak-radar), version **1.5.5** ([tagged rule source](https://github.com/gecekusu1979/gitleak-radar/blob/v1.5.5/src/detectors/rules.ts)). The upstream project and rule catalogue are licensed under **GNU GPL version 3 or later**. The DLPilot translation is marked `GPL-3.0-or-later` in its source file. Upstream license text: [GNU GPL-3.0](https://www.gnu.org/licenses/gpl-3.0.txt).

The rule adaptation was written for DLPilot's in-memory content scanning. It includes bounded Unicode/hex/octal escape normalization, Base64/Base64URL/Base58/Base85/hex payload checks, entropy filtering, and three-line sliding windows; findings keep coordinates only and point to the encoded span when appropriate. It is not the GitLeak Radar scanner and does not include its CLI, filesystem/archive traversal, Git-history scanning, API verification, Aho-Corasick engine, reporting, or other implementation code. Provider-side live verification is intentionally omitted so email scanning never sends secrets to external services.

## gitleaks default rule configuration

`src/dlpilot/privacy/rules/gitleaks.toml` is the unmodified default configuration of [gitleaks](https://github.com/gitleaks/gitleaks) (fetched 2026-12-03 from the `master` branch), Copyright (c) 2019 Zachary Rice, licensed under the **MIT License** (`src/dlpilot/privacy/rules/GITLEAKS_LICENSE`). `src/dlpilot/privacy/gitleaks_rules.py` loads it, translates RE2-only regex syntax to Python, and applies gitleaks' keyword pre-filter, entropy thresholds and allow lists in memory. Only the rule catalogue is used; no gitleaks code is included or executed.

## Turkish Prompt Injections dataset

`data/external/turkish_prompt_injections/` contains the unmodified `train.jsonl` and `test.jsonl` of [beratcmn/turkish-prompt-injections](https://huggingface.co/datasets/beratcmn/turkish-prompt-injections) (revision c40c38f8, a Turkish translation of `deepset/prompt-injections`), licensed under the **Apache License 2.0**. The train split trains DLPilot's Turkish injection classifier (`src/dlpilot/agents/injection_classifier.py`); the test split is used only for evaluation.

## Injection training data from open sources

`data/external/injection_tr_translated/` contains selected rows of [Lakera/gandalf_ignore_instructions](https://huggingface.co/datasets/Lakera/gandalf_ignore_instructions) and [Lakera/mosscap_prompt_injection](https://huggingface.co/datasets/Lakera/mosscap_prompt_injection) (**MIT License**) and [jackhhao/jailbreak-classification](https://huggingface.co/datasets/jackhhao/jailbreak-classification) (**Apache License 2.0**), translated to Turkish with a local model, and unmodified Turkish request texts of [CohereLabs/aya_dataset](https://huggingface.co/datasets/CohereLabs/aya_dataset) (**Apache License 2.0**). Revisions, row counts and changes are listed in the folder's `README.md` and `sources.json`. The data trains DLPilot's Turkish injection classifier; `benign_instructions_fptest.jsonl` only measures false alarms.

## Optional models (not bundled)

When the user opts in with `DLPILOT_TR_NER_MODEL` or `DLPILOT_INJECTION_MODEL`, Hugging Face models are downloaded by the `transformers` library under their own licenses, e.g. `akdeniz27/bert-base-turkish-cased-ner` (MIT), `protectai/deberta-v3-base-prompt-injection-v2` (Apache-2.0) or `meta-llama/Llama-Prompt-Guard-2-86M` (Llama 4 Community License). With `DLPILOT_PII_NER_MODEL`: `ytu-ce-cosmos/modernbert-tr-pii-ner` (Apache-2.0) or `ersanbil/kvkk-pii-ner` (Apache-2.0). No model weights are shipped with DLPilot.

## Optional tools (not bundled)

- [`cryptography`](https://github.com/pyca/cryptography) (Apache-2.0 or BSD-3-Clause) is used through the optional `crypto` extra for AES-GCM sealed placeholder maps.
- [promptfoo](https://github.com/promptfoo/promptfoo) (MIT) is only invoked with `npx` in CI against `redteam/promptfooconfig.yaml`; no promptfoo code is included.
- [aiosmtpd](https://github.com/aio-libs/aiosmtpd) (Apache-2.0) is used through the optional `smtp` extra by `dlpilot smtp-filter`.
- [LiteLLM](https://github.com/BerriAI/litellm) (MIT, outside its `enterprise/` folder) is only imported when DLPilot runs as a LiteLLM proxy guardrail (optional `llm-guard` extra).
- [TruffleHog](https://github.com/trufflesecurity/trufflehog) (AGPL-3.0) is never bundled or linked. When an administrator enables `DLPILOT_SECRET_VERIFY`, the separately installed `trufflehog` binary is run as its own process; no TruffleHog code is part of DLPilot.
