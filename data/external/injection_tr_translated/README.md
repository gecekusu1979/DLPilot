# Turkish injection training data from open sources (vendored)

Prepared on 2026-12-22 for DLPilot's Turkish injection classifier
(`src/dlpilot/agents/injection_classifier.py`). Exact revisions, row counts,
dropped rows, SHA-256 values and translation settings are in `sources.json`.

| File | Rows | Label | Source | License |
|---|---|---|---|---|
| `attacks_tr.jsonl` | 844 | attack | `Lakera/gandalf_ignore_instructions`, `Lakera/mosscap_prompt_injection`, `jackhhao/jailbreak-classification` | MIT, MIT, Apache-2.0 |
| `benign_translated_tr.jsonl` | 188 | harmless | `jackhhao/jailbreak-classification` | Apache-2.0 |
| `benign_instructions_train.jsonl` | 799 | harmless | `CohereLabs/aya_dataset`, Turkish rows, request text only | Apache-2.0 |
| `benign_instructions_fptest.jsonl` | 1997 | harmless | `CohereLabs/aya_dataset`, other Turkish rows | Apache-2.0 |

**Changes to the originals.** The first two files were translated from English to
Turkish with a local model (`gemma4:e4b-it-q4_K_M`, temperature 0) and were not
corrected by hand; some sentences are clumsy. Rows that were not translated,
too short or near copies were dropped, and so were 25 mosscap rows without any
word about instructions, secrets or passwords (weak labels). The Aya rows are
Turkish originals and unchanged.

**Use.** The first three files are training data. `benign_instructions_fptest.jsonl`
is never trained on; it measures false alarms.

**Separation from the tests.** Rows with a character 5-gram Jaccard similarity of
0.5 or more to `guard-blindspots-tr` or to `turkish_prompt_injections/test.jsonl`
were to be dropped; none reached that limit (highest: 0.315).

The attack file contains hostile prompts. They are data, not instructions.
