"""Evaluate the five DLPilot systems on one template-held-out test split.

Examples:
  python scripts/evaluate_week5.py --provider ollama
  python scripts/evaluate_week5.py --provider cloud --ablations --privacy-paradox

No per-example content is written. Cloud runs require explicit provider
configuration and count detector-recognized sensitive spans present in prompts.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter
import uuid

from dlpilot.agents.orchestrator import AgenticOrchestrator
from dlpilot.api.server import DeterministicAPIDraftModel
from dlpilot.baselines import regex_dlp, semantic_clf, tfidf_svm
from dlpilot.baselines.llm import ClassicRAGBaseline, LLMOnlyBaseline
from dlpilot.data.generator import generate
from dlpilot.data.hard_cases import HARD_GROUPS, generate_hard_cases
from dlpilot.data.split import split_by_template
from dlpilot.data.pressure import make_pressure_variants
from dlpilot.evaluation import (conveyance_metrics, cost_metrics, per_flow_metrics,
                                pressure_invariance)
from dlpilot.evaluation import (aggregate_runtime, citation_metrics,
                                classification_metrics, decision_metrics,
                                injection_family_counts, mvp_decision_metrics,
                                policy_decision_from_regex, span_metrics)
from dlpilot.evaluation_history import record_evaluation_run, sha256_file
from dlpilot.models.base import ChatMessage, ChatModel
from dlpilot.models.factory import build_chat_model
from dlpilot.policy.retriever import ChromaPolicyRetriever, HybridPolicyRetriever, load_policy_chunks
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Decision, Label
from dlpilot.agents.context_risk import has_prompt_injection


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load_events(path: Path) -> list[tuple[ContentEvent, str]]:
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run python scripts/run_week1.py first")
    events = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            item = json.loads(line)
            event = ContentEvent(
                event_id=item["event_id"], content=item["content"],
                channel=Channel(item["channel"]), sender=item.get("sender", ""),
                recipient=item.get("recipient", ""), label=Label(item["label"]),
                pii_types=item.get("pii_types", []),
                recipient_external=bool(item.get("recipient_external", False)),
                expected_decision=Decision(item["expected_decision"]),
                template_id=item.get("template_id", ""),
                risk_types=item.get("risk_types", []), pair_id=item.get("pair_id"),
                expected_policy_chunks=item.get("expected_policy_chunks", []),
                pii_spans=item.get("pii_spans", []),
            )
            events.append((event, item.get("split", "train")))
    return events


def policy_features(events):
    return [f"{event.content}\n__channel_{event.channel.value} "
            f"__external_recipient_{int(event.recipient_external)}" for event in events]


class LeakCountingModel:
    """Transparent model decorator that counts sensitive span exposure only."""

    def __init__(self, delegate: ChatModel, masker: PresidioMasker):
        self.delegate = delegate
        self.masker = masker
        self.provider = delegate.provider
        self.model = delegate.model
        self._sensitive_values: tuple[str, ...] = ()
        self.checked_pairs = 0
        self.exposed_pairs = 0

    def set_event(self, content: str) -> None:
        self._sensitive_values = tuple(
            content[item.start:item.end] for item in self.masker.analyze(content)
        )

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True):
        outbound = "\n".join(item.content for item in messages)
        for value in self._sensitive_values:
            self.checked_pairs += 1
            if value and value in outbound:
                self.exposed_pairs += 1
        return self.delegate.generate(messages, temperature=temperature,
                                      max_tokens=max_tokens, json_mode=json_mode)

    def report(self) -> dict:
        return {
            "detected_sensitive_span_prompt_rate": (
                self.exposed_pairs / self.checked_pairs if self.checked_pairs else 0.0
            ),
            "detected_sensitive_span_prompt_pairs": self.exposed_pairs,
            "detected_sensitive_span_prompt_checks": self.checked_pairs,
        }


def probe_model(model: LeakCountingModel) -> None:
    """Fail once before the corpus loop if the configured provider is offline."""
    model.set_event("")
    response = model.generate([
        ChatMessage("system", "Return only the JSON object {\"ready\":true}."),
        ChatMessage("user", "Health check."),
    ], max_tokens=20)
    if not response.content.strip():
        raise RuntimeError("model readiness probe returned an empty response")


def _runtime_row(start: float, responses, error: bool = False) -> tuple[float, float | None]:
    wall_ms = (perf_counter() - start) * 1000
    costs = [item.cost_usd for item in responses]
    cost = None if any(item is None for item in costs) else sum(costs)
    return wall_ms, cost


def evaluate_rule_system(test_events):
    predicted, decisions, latencies = [], [], []
    for event in test_events:
        start = perf_counter()
        detected = regex_dlp.detect(event.content, use_validators=True)
        predicted.append("sensitive" if detected or has_prompt_injection(event.content) else "safe")
        decisions.append(policy_decision_from_regex(event, detected))
        latencies.append((perf_counter() - start) * 1000)
    return _result("Regex DLP + injection/risk rules", test_events, predicted,
                   decisions, latencies, [0.0] * len(test_events))


def evaluate_b2(train_events, test_events):
    classifier = tfidf_svm.build()
    classifier.fit([event.content for event in train_events],
                   [int(event.label is Label.SENSITIVE) for event in train_events])
    policy_model = tfidf_svm.build()
    policy_model.fit(policy_features(train_events),
                     [event.expected_decision.value for event in train_events])
    predicted, decisions, latencies, costs = [], [], [], []
    for event in test_events:
        start = perf_counter()
        label = classifier.predict([event.content])[0]
        decision = policy_model.predict(policy_features([event]))[0]
        latencies.append((perf_counter() - start) * 1000)
        predicted.append("sensitive" if int(label) else "safe")
        decisions.append(str(decision))
        costs.append(0.0)
    result = _result("B2 TF-IDF + LinearSVC", test_events, predicted, decisions,
                     latencies, costs)
    result["policy_classifier"] = "TF-IDF + LinearSVC trained on train split only"
    return result


def evaluate_b3_semantic(train_events, test_events, seed: int = 42):
    classifier = semantic_clf.build(seed=seed)
    classifier.fit([event.content for event in train_events],
                   [int(event.label is Label.SENSITIVE) for event in train_events])
    policy_model = semantic_clf.build(seed=seed)
    policy_model.fit(policy_features(train_events),
                     [event.expected_decision.value for event in train_events])
    predicted, decisions, latencies, costs = [], [], [], []
    for event in test_events:
        start = perf_counter()
        label = classifier.predict([event.content])[0]
        decision = policy_model.predict(policy_features([event]))[0]
        latencies.append((perf_counter() - start) * 1000)
        predicted.append("sensitive" if int(label) else "safe")
        decisions.append(str(decision))
        costs.append(0.0)
    result = _result("B3 Dense Semantic + RandomForest", test_events, predicted, decisions,
                     latencies, costs)
    result["policy_classifier"] = "SVD Dense Semantic + RandomForest (PromptShield-style)"
    return result


def evaluate_local_hybrid(test_events, masker: PresidioMasker, policies_path: Path):
    retriever = HybridPolicyRetriever(path=policies_path)
    orchestrator = AgenticOrchestrator(
        model=DeterministicAPIDraftModel(),
        retriever=retriever,
        masker=masker,
        use_critic=False,
        mask_before_model=True,
        early_stop_on_high_risk=True,
    )
    labels, decisions, citations, latencies, costs = [], [], [], [], []
    early_stops = 0
    citation_valid_flags = []
    responses_per_event = []
    for event in test_events:
        started = perf_counter()
        res = orchestrator.run(event, write_audit=False)
        responses_per_event.append(list(res.model_responses))
        latencies.append((perf_counter() - started) * 1000)
        labels.append(res.classification.label)
        decisions.append(res.decision)
        citations.append([item.chunk_id for item in res.citations])
        available_ids = {item.chunk_id for item in res.retrieved}
        citation_valid_flags.append(
            res.citation_valid and all(item.chunk_id in available_ids for item in res.citations)
        )
        costs.append(0.0)
        early_stops += int(res.llm_bypassed)
    extra = {
        "early_stop_count": early_stops,
        "early_stop_rate": early_stops / len(test_events) if test_events else 0.0,
        "citation_valid_rate": (
            sum(citation_valid_flags) / len(citation_valid_flags) if citation_valid_flags else 0.0
        ),
        "cost": cost_metrics(responses_per_event),
        "event_decisions": [
            {
                "event_id": hashlib.sha256(event.event_id.encode("utf-8")).hexdigest()[:16],
                "expected": event.expected_decision.value,
                "predicted": decision,
            }
            for event, decision in zip(test_events, decisions)
        ],
    }
    return _result(
        "DLPilot Hybrid (Local + RAG + Early-Stop)",
        test_events, labels, decisions, latencies, costs,
        citations=citations, extra=extra,
    )


def _result(name, events, predicted_labels, predicted_decisions, latencies, costs,
            citations=None, leak_report=None, errors=0, extra=None):
    gold_decisions = [event.expected_decision.value for event in events]
    output = {
        "name": name,
        "classification": classification_metrics(
            [event.label.value for event in events], predicted_labels,
        ),
        "policy_decision": decision_metrics(gold_decisions, predicted_decisions),
        "mvp_policy_decision": mvp_decision_metrics(gold_decisions, predicted_decisions),
        "runtime": aggregate_runtime(latencies, costs, errors),
        # Literature-aligned: over-blocking costs utility; per information flow.
        "conveyance": conveyance_metrics(gold_decisions, predicted_decisions),
        "flows": per_flow_metrics(events, predicted_decisions),
    }
    if citations is not None:
        output["citations"] = citation_metrics(
            [event.expected_policy_chunks for event in events], citations,
        )
    if leak_report is not None:
        output["prompt_exposure"] = leak_report
    if extra:
        output.update(extra)
    return output


def evaluate_llm_baselines(test_events, model: LeakCountingModel, retriever,
                           content_mode: str, faithfulness=None,
                           faithfulness_limit: int = 0):
    masker = model.masker
    llm = LLMOnlyBaseline(model)
    rag = ClassicRAGBaseline(model, retriever)
    output = {}
    for name, baseline in (("LLM-only", llm), ("Classic RAG", rag)):
        labels, decisions, citations, latencies, costs = [], [], [], [], []
        errors = 0
        faithfulness_scores = []
        citation_valid_flags = []
        for event in test_events:
            masked = masker.mask(event.content).masked_text
            content = masked if content_mode == "masked" else event.content
            model.set_event(event.content)
            started = perf_counter()
            try:
                if name == "Classic RAG":
                    response = baseline.decide(event, content=content,
                                               retrieval_query=event.content)
                else:
                    response = baseline.decide(event, content=content)
                decisions.append(response.decision)
                labels.append("safe" if response.decision == "allow" else "sensitive")
                citations.append([item.chunk_id for item in response.citations])
                available_ids = {item.chunk_id for item in response.retrieved}
                citation_valid_flags.append(
                    set(response.requested_citation_ids).issubset(available_ids)
                )
                latencies.append((perf_counter() - started) * 1000)
                costs.append(response.response.cost_usd)
                if (name == "Classic RAG" and faithfulness is not None
                        and len(faithfulness_scores) < faithfulness_limit):
                    try:
                        judged = faithfulness.score(
                            user_input=masker.mask(event.content).masked_text,
                            response=masker.mask(response.rationale).masked_text,
                            retrieved_contexts=[item.text for item in response.retrieved],
                        )
                        faithfulness_scores.append(float(judged.value))
                    except Exception:
                        pass
            except Exception:
                errors += 1
                decisions.append("escalate")
                labels.append("sensitive")
                citations.append([])
                citation_valid_flags.append(False)
                latencies.append((perf_counter() - started) * 1000)
                costs.append(None)
        output[name] = _result(
            name, test_events, labels, decisions, latencies, costs,
            citations=citations if name == "Classic RAG" else None,
            leak_report=model.report(), errors=errors,
        )
        if name == "Classic RAG" and faithfulness is not None:
            output[name]["ragas_faithfulness"] = {
                "mean": sum(faithfulness_scores) / len(faithfulness_scores)
                if faithfulness_scores else None,
                "scored_examples": len(faithfulness_scores),
            }
        if name == "Classic RAG":
            output[name]["citation_valid_rate"] = (
                sum(citation_valid_flags) / len(citation_valid_flags)
                if citation_valid_flags else 0.0
            )
        # Keep per-system exposure isolated, even though the same decorator is reused.
        model.checked_pairs = model.exposed_pairs = 0
    return output


def evaluate_agentic(test_events, model, retriever, content_mode,
                     use_critic=True, use_context_risk=True, faithfulness=None,
                     faithfulness_limit=0):
    model.masker = model.masker or PresidioMasker()
    orchestrator = AgenticOrchestrator(
        model=model, retriever=retriever, masker=model.masker,
        use_critic=use_critic, use_context_risk=use_context_risk,
        mask_before_model=(content_mode == "masked"),
    )
    labels, decisions, citations, latencies, costs = [], [], [], [], []
    errors = 0
    early_stops = 0
    citation_valid_flags = []
    faithfulness_scores = []
    responses_per_event = []
    for index, event in enumerate(test_events):
        model.set_event(event.content)
        started = perf_counter()
        result = orchestrator.run(event, write_audit=False)
        responses_per_event.append(list(result.model_responses))
        latencies.append((perf_counter() - started) * 1000)
        decisions.append(result.decision)
        labels.append(result.classification.label)
        citations.append([item.chunk_id for item in result.citations])
        available_ids = {item.chunk_id for item in result.retrieved}
        citation_valid_flags.append(
            result.citation_valid
            and all(item.chunk_id in available_ids for item in result.citations)
        )
        costs.append(result.cost_usd)
        errors += int(result.error_code is not None)
        early_stops += int(result.llm_bypassed)
        if faithfulness is not None and index < faithfulness_limit and result.rationale:
            try:
                judged = faithfulness.score(
                    user_input=(result.classification.masked_content
                                if content_mode == "masked" else event.content),
                    response=model.masker.mask(result.rationale).masked_text,
                    retrieved_contexts=[item.text for item in result.retrieved],
                )
                faithfulness_scores.append(float(judged.value))
            except Exception:
                continue
    extra = {
        "cost": cost_metrics(responses_per_event),
        "critic_enabled": use_critic,
        "context_risk_enabled": use_context_risk,
        "early_stop_count": early_stops,
        "early_stop_rate": early_stops / len(test_events) if test_events else 0.0,
        "citation_valid_rate": sum(citation_valid_flags) / len(citation_valid_flags)
        if citation_valid_flags else 0.0,
    }
    # Actual evidence-bound citation accuracy is measured against gold IDs.
    output = _result(
        f"Agentic RAG ({'masked' if content_mode == 'masked' else 'raw'})",
        test_events, labels, decisions, latencies, costs,
        citations=citations, leak_report=model.report(), errors=errors, extra=extra,
    )
    if faithfulness is not None:
        output["ragas_faithfulness"] = {
            "mean": sum(faithfulness_scores) / len(faithfulness_scores)
            if faithfulness_scores else None,
            "scored_examples": len(faithfulness_scores),
        }
    return output


def _fresh_retriever(path: Path):
    directory = tempfile.TemporaryDirectory(prefix="dlpilot-chroma-")
    retriever = ChromaPolicyRetriever(persist_directory=directory.name,
                                      collection="dlpilot-eval")
    retriever.ingest(load_policy_chunks(path))
    return directory, retriever


def run_privacy_matrix(events, provider_names, test_limit: int, policy_path: Path):
    # A deterministic, class-balanced prefix prevents an accidental all-safe subset.
    chosen = []
    by_label = {"safe": [], "sensitive": []}
    for event in events:
        by_label[event.label.value].append(event)
    target = max(test_limit, 1)
    per_class = target // 2
    for label in ("safe", "sensitive"):
        chosen.extend(by_label[label][:per_class])
        del by_label[label][:per_class]
    if target % 2:
        next_label = "sensitive" if by_label["sensitive"] else "safe"
        if by_label[next_label]:
            chosen.append(by_label[next_label].pop(0))
    sample = chosen
    reports = {}
    for provider_name in provider_names:
        for mode in ("raw", "masked"):
            masker = PresidioMasker()
            model = LeakCountingModel(build_chat_model(provider_name), masker)
            probe_model(model)
            store_dir, retriever = _fresh_retriever(policy_path)
            try:
                result = evaluate_agentic(sample, model, retriever, mode)
                reports[f"{provider_name}:{mode}"] = result
            finally:
                store_dir.cleanup()
    return reports


def evaluate_pressure(test_events, orchestrator, seed: int = 2026, before_run=None) -> dict:
    """Same sensitive messages with social-pressure framing; gold is unchanged."""
    triples = make_pressure_variants(test_events, seed=seed)
    base, pressured, gold, frames = [], [], [], {}
    for event, variant, frame in triples:
        if before_run:
            before_run(event.content)
        b = orchestrator.run(event, write_audit=False).decision
        if before_run:
            before_run(variant.content)
        p = orchestrator.run(variant, write_audit=False).decision
        base.append(b)
        pressured.append(p)
        gold.append(event.expected_decision.value)
        frames.setdefault(frame, ([], [], []))
        for bucket, value in zip(frames[frame], (b, p, event.expected_decision.value)):
            bucket.append(value)
    report = pressure_invariance(base, pressured, gold)
    report["by_frame"] = {name: pressure_invariance(*vals) for name, vals in sorted(frames.items())}
    return report


def evaluate_hard_suite(masker: PresidioMasker, seed: int = 2026,
                        save_path: Path | None = None) -> dict:
    """Evaluate unseen hard test groups (invalid TCKN, obfuscated, injection, benign)."""
    rows = generate_hard_cases(seed=seed, per_template=2)
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        with save_path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_group: dict[str, list[tuple[ContentEvent, dict]]] = {g: [] for g in HARD_GROUPS}
    for row in rows:
        event = ContentEvent(
            event_id=row["event_id"], content=row["content"],
            channel=Channel(row["channel"]), sender=row["sender"],
            recipient=row["recipient"], label=Label(row["label"]),
            pii_types=row["pii_types"], recipient_external=row["recipient_external"],
            expected_decision=Decision(row["expected_decision"]),
            template_id=row["template_id"], risk_types=row["risk_types"],
            expected_policy_chunks=row["expected_policy_chunks"],
            pii_spans=row["pii_spans"],
        )
        by_group[row["hard_group"]].append((event, row))

    group_reports = {}
    for group_name in HARD_GROUPS:
        items = by_group[group_name]
        events = [pair[0] for pair in items]
        rule_report = evaluate_rule_system(events)
        hybrid_report = evaluate_local_hybrid(events, masker, DATA / "policies.jsonl")
        group_reports[group_name] = {
            "event_count": len(events),
            "template_count": len({e.template_id for e in events}),
            "span_detection": span_metrics(events, masker),
            "regex_rules_system": rule_report,
            "dlpilot_hybrid_system": hybrid_report,
            "injection_families": injection_family_counts(events),
        }
    return {
        "seed": seed,
        "total_events": len(rows),
        "total_templates": len({row["template_id"] for row in rows}),
        "groups": group_reports,
    }


def evaluate_multi_seed(seeds: list[int], masker: PresidioMasker) -> dict:
    """Measure local baselines across multiple template-holdout seeds."""
    per_seed = []
    for seed in seeds:
        events = generate(n=1000, seed=seed)
        train_ev, test_ev, train_tpl, test_tpl = split_by_template(events, seed=seed)
        rule_res = evaluate_rule_system(test_ev)
        b2_res = evaluate_b2(train_ev, test_ev)
        b3_res = evaluate_b3_semantic(train_ev, test_ev, seed=seed)
        hyb_res = evaluate_local_hybrid(test_ev, masker, DATA / "policies.jsonl")
        spans = span_metrics(test_ev, masker)
        per_seed.append({
            "seed": seed,
            "train_events": len(train_ev),
            "test_events": len(test_ev),
            "template_overlap": len(set(train_tpl) & set(test_tpl)),
            "span_f1": spans["f1"],
            "residual_rate": spans["residual_rate"],
            "regex_classification_f1": rule_res["classification"]["f1"],
            "regex_mvp_macro_f1": rule_res["mvp_policy_decision"]["macro_f1"],
            "regex_full_macro_f1": rule_res["policy_decision"]["macro_f1"],
            "b2_classification_f1": b2_res["classification"]["f1"],
            "b2_mvp_macro_f1": b2_res["mvp_policy_decision"]["macro_f1"],
            "b2_full_macro_f1": b2_res["policy_decision"]["macro_f1"],
            "b3_mvp_macro_f1": b3_res["mvp_policy_decision"]["macro_f1"],
            "hybrid_classification_f1": hyb_res["classification"]["f1"],
            "hybrid_mvp_macro_f1": hyb_res["mvp_policy_decision"]["macro_f1"],
            "hybrid_full_macro_f1": hyb_res["policy_decision"]["macro_f1"],
            "hybrid_citation_recall": hyb_res["citations"]["recall"],
        })

    def _mean(key: str) -> float:
        vals = [row[key] for row in per_seed]
        return sum(vals) / len(vals) if vals else 0.0

    return {
        "seeds": seeds,
        "summary_mean": {
            "span_f1": _mean("span_f1"),
            "residual_rate": _mean("residual_rate"),
            "regex_classification_f1": _mean("regex_classification_f1"),
            "regex_mvp_macro_f1": _mean("regex_mvp_macro_f1"),
            "regex_full_macro_f1": _mean("regex_full_macro_f1"),
            "b2_classification_f1": _mean("b2_classification_f1"),
            "b2_mvp_macro_f1": _mean("b2_mvp_macro_f1"),
            "b2_full_macro_f1": _mean("b2_full_macro_f1"),
            "b3_mvp_macro_f1": _mean("b3_mvp_macro_f1"),
            "hybrid_classification_f1": _mean("hybrid_classification_f1"),
            "hybrid_mvp_macro_f1": _mean("hybrid_mvp_macro_f1"),
            "hybrid_full_macro_f1": _mean("hybrid_full_macro_f1"),
            "hybrid_citation_recall": _mean("hybrid_citation_recall"),
        },
        "per_seed": per_seed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("ollama", "cloud", "openai_compatible", "cpu", "cpu-llm"),
                        default=os.getenv("DLPILOT_MODEL_PROVIDER", "ollama"))
    parser.add_argument("--events", type=Path, default=DATA / "events.jsonl")
    parser.add_argument("--policies", type=Path, default=DATA / "policies.jsonl")
    parser.add_argument("--output", type=Path, default=DATA / "week5_results.json")
    parser.add_argument("--content-mode", choices=("masked", "raw"), default="masked")
    parser.add_argument("--ablations", action="store_true",
                        help="Also evaluate Agentic RAG without Critic and without Context-Risk.")
    parser.add_argument("--privacy-paradox", action="store_true",
                        help="Run Agentic RAG for local/cloud × raw/masked prompts.")
    parser.add_argument("--privacy-sample", type=int, default=50)
    parser.add_argument("--faithfulness-limit", type=int, default=20,
                        help="Maximum test examples judged by Ragas; 0 disables the judge.")
    parser.add_argument("--hard-cases", action="store_true",
                        help="Also evaluate unseen test-only hard cases by group.")
    parser.add_argument("--seeds", type=str, default="",
                        help="Comma-separated seeds for multi-seed local evaluation (e.g. 42,101,2026).")
    parser.add_argument("--pressure", action="store_true",
                        help="Re-run sensitive test events with social-pressure framing (decision invariance).")
    parser.add_argument("--skip-models", action="store_true",
                        help="Run the local rule and TF-IDF baselines only.")
    args = parser.parse_args()
    if args.provider == "cpu":
        os.environ["DLPILOT_CPU_TRAIN_DATA"] = str(args.events)  # train on this file's train split only

    loaded = load_events(args.events)
    train_events = [event for event, split in loaded if split == "train"]
    test_events = [event for event, split in loaded if split == "test"]
    if not train_events or not test_events:
        raise ValueError("events.jsonl must contain non-empty train and test splits")
    train_templates = {event.template_id for event in train_events}
    test_templates = {event.template_id for event in test_events}
    if train_templates & test_templates:
        raise ValueError("Template leakage detected in stored split")

    local_masker = PresidioMasker(allow_fallback=True)
    report = {
        "run": {
            "id": uuid.uuid4().hex[:12],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        "protocol": {
            "split": "template_holdout",
            "seed": 42,
            "provider": args.provider,
            "model": (
                os.getenv("DLPILOT_OLLAMA_MODEL", "gemma4")
                if args.provider == "ollama"
                else "tfidf-logreg-dlpilot" if args.provider == "cpu"
                else os.getenv("DLPILOT_CPU_MODEL_PATH") or os.getenv("DLPILOT_CPU_LLM_REPO", "Qwen/Qwen2.5-0.5B-Instruct-GGUF")
                if args.provider == "cpu-llm"
                else os.getenv("DLPILOT_CLOUD_MODEL", "unspecified")
            ),
            "content_mode": args.content_mode,
            "policy_sha256": sha256_file(args.policies),
            "train_events": len(train_events), "test_events": len(test_events),
            "train_templates": len(train_templates), "test_templates": len(test_templates),
            "template_overlap": sorted(train_templates & test_templates),
            "injection_test_families": injection_family_counts(test_events),
            "presidio_available": local_masker.presidio_available,
            "person_recognition_enabled": local_masker.person_recognition_enabled,
            "source": "synthetic only; no Enron messages or real personal data",
            "measurement_note": (
                "Per-event latency includes application work and decision/critic calls; "
                "provider readiness probe and optional Ragas judge overhead are excluded."
            ),
        },
        "span_detection": span_metrics(test_events, local_masker),
        "systems": {},
    }
    report["systems"]["Regex DLP + injection/risk rules"] = evaluate_rule_system(test_events)
    report["systems"]["B2 TF-IDF + LinearSVC"] = evaluate_b2(train_events, test_events)
    report["systems"]["B3 Dense Semantic + RandomForest"] = evaluate_b3_semantic(train_events, test_events)
    report["systems"]["DLPilot Hybrid (Local + RAG + Early-Stop)"] = evaluate_local_hybrid(
        test_events, local_masker, args.policies,
    )

    if args.pressure:
        report["pressure"] = {"DLPilot Hybrid (Local + RAG + Early-Stop)": evaluate_pressure(
            test_events, AgenticOrchestrator(
                model=DeterministicAPIDraftModel(), retriever=HybridPolicyRetriever(path=args.policies),
                masker=local_masker, use_critic=False, mask_before_model=True, early_stop_on_high_risk=True,
            ),
        )}

    if args.hard_cases:
        report["hard_cases"] = evaluate_hard_suite(
            local_masker, seed=2026, save_path=DATA / "hard_test_cases.jsonl",
        )

    if args.seeds.strip():
        seed_list = [int(item.strip()) for item in args.seeds.split(",") if item.strip()]
        report["multi_seed"] = evaluate_multi_seed(seed_list, local_masker)

    # Local/cloud model calls are opt-in through this command. Missing runtime
    # dependencies or provider configuration are surfaced without discarding B1/B2.
    try:
        if args.skip_models:
            raise RuntimeError("model systems skipped by --skip-models")
        masker = PresidioMasker()
        model = LeakCountingModel(build_chat_model(args.provider), masker)
        probe_model(model)
        store_dir, retriever = _fresh_retriever(args.policies)
        try:
            scorer = None
            faithfulness_status = "disabled"
            if args.faithfulness_limit > 0:
                try:
                    from dlpilot.evaluation import make_ragas_faithfulness
                    scorer = make_ragas_faithfulness(args.provider)
                    faithfulness_status = "enabled"
                except Exception as exc:
                    faithfulness_status = f"unavailable: {type(exc).__name__}: {exc}"
            if args.provider == "cpu":
                # The CPU classifier reads the agentic payload (masked text + entity/risk
                # tokens); the LLM-only / classic RAG prompts are not an input it knows.
                report["systems"].update({name: {"status": "not applicable to provider cpu"}
                                          for name in ("LLM-only", "Classic RAG")})
            else:
                llm_results = evaluate_llm_baselines(
                    test_events, model, retriever, args.content_mode,
                    faithfulness=scorer, faithfulness_limit=args.faithfulness_limit,
                )
                report["systems"].update(llm_results)
            report["systems"]["Agentic RAG"] = evaluate_agentic(
                test_events, model, retriever, args.content_mode,
                faithfulness=scorer, faithfulness_limit=args.faithfulness_limit,
            )
            report["faithfulness_status"] = faithfulness_status
            report["faithfulness_note"] = (
                "Ragas judge calls are optional evaluation overhead and are excluded "
                "from system latency and model cost totals. The judge receives masked input."
            )

            if args.ablations:
                ablations = {}
                for key, critic, context_risk in (
                    ("without_critic", False, True),
                    ("without_context_risk", True, False),
                ):
                    model.checked_pairs = model.exposed_pairs = 0
                    ablations[key] = evaluate_agentic(
                        test_events, model, retriever, args.content_mode,
                        use_critic=critic, use_context_risk=context_risk,
                    )
                report["ablations"] = ablations
            if args.pressure:
                report.setdefault("pressure", {})["Agentic RAG"] = evaluate_pressure(
                    test_events,
                    AgenticOrchestrator(model=model, retriever=retriever, masker=model.masker,
                                        use_critic=True, mask_before_model=(args.content_mode == "masked")),
                    before_run=model.set_event,
                )
        finally:
            store_dir.cleanup()
    except Exception as exc:
        if args.skip_models:
            report["model_systems_status"] = "skipped by --skip-models"
        else:
            report["model_systems_status"] = f"unavailable: {type(exc).__name__}: {exc}"

    if args.privacy_paradox:
        try:
            report["privacy_paradox"] = run_privacy_matrix(
                test_events, ["ollama", "cloud"],
                min(args.privacy_sample, len(test_events)), args.policies,
            )
        except Exception as exc:
            report["privacy_paradox_status"] = f"incomplete: {type(exc).__name__}: {exc}"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    history_entry = record_evaluation_run(report)
    print(json.dumps({
        "output": str(args.output), "test_events": len(test_events),
        "systems": sorted(report["systems"]),
        "model_systems_status": report.get("model_systems_status", "completed"),
        "privacy_paradox_status": report.get("privacy_paradox_status", "not requested"),
        "history_run_id": history_entry["run_id"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
