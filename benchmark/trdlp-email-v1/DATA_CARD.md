# Data card: trdlp-email-v1

## Summary
Turkish corporate e-mail messages labelled with the DLP decision a KVKK-aware
policy engine should take (`allow`, `mask`, `escalate`, `quarantine`, `block`)
and the policy clauses that justify it. To our knowledge it is the first public
decision-level DLP benchmark for Turkish e-mail.

## Motivation
Existing privacy benchmarks (PrivacyLens, CI-Work, PINT) are English and
evaluate either leakage or injection on its own. DLP products need a decision
that combines data type, recipient, purpose and policy. This set tests that.

## Composition
- Events: 1000 (737 train, 263 test) plus 46 hard / false-positive-trap cases.
- Templates: 99 families; 73 train, 26 test, overlap 0.
- Decisions: allow 576, block 127, escalate 90, mask 65, quarantine 142.
- Sensitive types: TCKN, IBAN, payment card, credentials/secrets, plus prompt-injection and grey-area cases.
- Gold PII spans with character offsets (`pii_spans`).
- Policy corpus: 31 clauses (internal DLP-1..n and KVKK articles).

## Collection
Fully synthetic. Messages are rendered from a fixed set of templates in
Enron-style tone; no Enron text and no real personal data. Identifiers are
checksum-valid but randomly generated (TCKN mod-11, IBAN mod-97, Luhn).
Generator: `src/dlpilot/data/generator.py`, seed 42. The use of AI tools in the
project is described in the AI-use statement in `README.md`.

## Labelling
Each template carries a decision derived from the written gold rules
(`data/label_review/written_gold_rules.md`, `src/dlpilot/data/gold_rules.py`).
The 26 test templates were labelled jointly by the two project authors; six of
these labels were revised after DLPilot's decisions had been seen.
- Review files: review_berkay_kaya.csv, review_huseyin_ayhan.csv
- Both review files carry the same consensus labels, so Cohen's kappa between them is 1.0 by construction and is not an independent inter-rater measure.
- Labelling history and revisions: `data/label_review/ETIKET_NOTU.md`

## Split protocol
Template-holdout: whole template families go to one side only, stratified by
decision; IBAN counterfactual pairs stay together. This measures
generalisation to unseen message wordings, not memorisation.

## Intended use
Evaluating DLP decision systems (rule, ML, LLM, agentic) on Turkish e-mail.
Report decision accuracy and macro-F1 on `test.jsonl`, and false-positive
rate on `hard.jsonl` separately.

## Limitations
- Synthetic: real mail has more noise, threads, attachments and signatures.
- Template families are finite; a model can overfit the style.
- Expected decisions come from the project's own written rules, so decision-level
  scores of a rule-based system show consistency with those rules, not
  independent accuracy.
- Legal mapping (KVKK articles) reflects the authors' reading, not legal advice.
- Address and Art. 6 special-category data are under-represented.

## Licence
Data: CC-BY-4.0. Code: see repository licence.

## Checksums
See `metadata.json` (`sha256`).
