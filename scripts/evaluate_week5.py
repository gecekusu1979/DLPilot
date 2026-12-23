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
import sys
import tempfile
from time import perf_counter
import uuid

from dlpilot.agents.orchestrator import AgenticOrchestrator
from dlpilot.api.server import DeterministicAPIDraftModel
from dlpilot.baselines import regex_dlp, semantic_clf, tfidf_svm
from dlpilot.baselines.llm import (VALID_DECISIONS, ClassicRAGBaseline, LLMOnlyBaseline,
                                    _strip_json_fence)
from dlpilot.data.generator import generate
from dlpilot.data.hard_cases import (ADDED_GROUPS, ADDED_ON, HARD_GROUPS, generate_added_cases,
                                     generate_hard_cases)
from dlpilot.data.split import split_by_template
from dlpilot.data.pressure import make_pressure_variants
from dlpilot.evaluation import (conveyance_metrics, cost_metrics, per_flow_metrics,
                                pressure_invariance)
from dlpilot.evaluation import (aggregate_runtime, citation_metrics,
                                classification_metrics, decision_metrics,
                                injection_family_counts, mvp_decision_metrics,
                                policy_decision_from_regex, span_metrics)
from dlpilot.evaluation_history import record_evaluation_run, sha256_file
from dlpilot.models.base import ChatMessage, ChatModel, ModelResponse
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


class ResumableModel:
    """Store each answer on disk so that a stopped run continues where it was.

    The key is a hash of model, options and prompt; at temperature 0 the same
    prompt is the same question. A replayed answer keeps its measured latency:
    ``replayed_ms`` is added to the wall time of the event, so a resumed run
    does not look faster than it was. Prompts are not stored.
    """

    def __init__(self, delegate: ChatModel, path: Path):
        self.delegate = delegate
        self.provider, self.model = delegate.provider, delegate.model
        self.path = path
        self.replayed_ms = 0.0
        self.last_content = ""
        self.replayed = self.called = 0
        self._answers: dict[str, dict] = {}
        if path.exists():
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # the line being written when the run was stopped
                    self._answers[row["key"]] = row["response"]

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True):
        key = hashlib.sha256(json.dumps([
            self.provider, self.model, getattr(self.delegate, "think", None), temperature, max_tokens, json_mode,
            [[item.role, item.content] for item in messages],
        ], ensure_ascii=False).encode("utf-8")).hexdigest()
        stored = self._answers.get(key)
        if stored is not None:
            self.replayed += 1
            self.replayed_ms += stored["latency_ms"]
            self.last_content = stored["content"]
            return ModelResponse(**stored)
        response = self.delegate.generate(messages, temperature=temperature,
                                          max_tokens=max_tokens, json_mode=json_mode)
        self.called += 1
        self.last_content = response.content
        row = {name: getattr(response, name) for name in (
            "content", "provider", "model", "latency_ms", "input_tokens", "output_tokens", "cost_usd")}
        self._answers[key] = row
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps({"key": key, "response": row}, ensure_ascii=False) + "\n")
        return response


class RecordingCritic:
    """Pass-through Critic that notes the decision before and after its review."""

    def __init__(self, delegate):
        self.delegate = delegate
        self.pairs: dict[int, tuple[str, str]] = {}
        self.index = -1

    def review(self, event, model_content, draft, retrieved, risk, entity_types):
        reviewed, valid = self.delegate.review(event, model_content, draft, retrieved, risk, entity_types)
        self.pairs[self.index] = (draft.decision, reviewed.decision)
        return reviewed, valid


def critic_effect(gold: list[str], pairs: dict[int, tuple[str, str]]) -> dict:
    """How often the Critic changed the model's own decision, and was it right (before rule floors)."""
    changed = {i: pair for i, pair in pairs.items() if pair[0] != pair[1]}
    return {
        "reviewed_events": len(pairs),
        "changed": len(changed),
        "changed_to_correct": sum(after == gold[i] for i, (_, after) in changed.items()),
        "changed_from_correct": sum(before == gold[i] for i, (before, _) in changed.items()),
        "changed_wrong_to_wrong": sum(gold[i] not in pair for i, pair in changed.items()),
        "draft_accuracy": sum(before == gold[i] for i, (before, _) in pairs.items()) / len(pairs) if pairs else None,
        "reviewed_accuracy": sum(after == gold[i] for i, (_, after) in pairs.items()) / len(pairs) if pairs else None,
        "changes": sorted(
            ({"from": before, "to": after, "expected": gold[i]} for i, (before, after) in changed.items()),
            key=lambda row: (row["from"], row["to"], row["expected"])),
    }


def final_decision_changes(gold: list[str], without: list[str], with_: list[str]) -> dict:
    """The same question on the final decision, after the deterministic rule floors."""
    changed = [(g, a, b) for g, a, b in zip(gold, without, with_) if a != b]
    return {
        "events": len(gold),
        "changed": len(changed),
        "changed_to_correct": sum(b == g for g, _, b in changed),
        "changed_from_correct": sum(a == g for g, a, _ in changed),
    }


def decision_only(content: str) -> str | None:
    """The decision of an answer whose other fields are malformed, or None.

    The strict parser rejects a whole answer when, for example, the citations are
    objects instead of ID strings, and the baseline then counts as "escalate".
    Reported next to the strict score so that the format rule is not mistaken
    for a wrong judgement of the model.
    """
    try:
        data = json.loads(_strip_json_fence(content))
    except (json.JSONDecodeError, TypeError):
        return None
    value = str(data.get("decision", "")).lower().strip() if isinstance(data, dict) else ""
    return value if value in VALID_DECISIONS else None


def _progress(name: str, done: int, total: int, started: float) -> None:
    if done % 10 == 0 or done == total:
        print(f"[{name}] {done}/{total} ({perf_counter() - started:.0f} s)", file=sys.stderr, flush=True)


def _replayed_ms(model) -> float:
    return getattr(getattr(model, "delegate", None), "replayed_ms", 0.0)


class LeakCountingModel:
    """Transparent model decorator that counts sensitive span exposure only."""

    def __init__(self, delegate: ChatModel, masker: PresidioMasker):
        self.delegate = delegate
        self.masker = masker
        self.provider = delegate.provider
        self.model = delegate.model
        self._sensitive_values: tuple[str, ...] = ()
        self._gold_values: tuple[str, ...] = ()
        self.reset()

    def reset(self) -> None:
        self.checked_pairs = self.exposed_pairs = 0
        self.gold_checked = self.gold_exposed = 0

    def set_event(self, content: str, gold_spans=()) -> None:
        """``gold_spans``: labelled spans, so that a value the detector missed is counted too."""
        self._sensitive_values = tuple(
            content[item.start:item.end] for item in self.masker.analyze(content)
        )
        self._gold_values = tuple(content[item["start"]:item["end"]] for item in gold_spans)

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True):
        outbound = "\n".join(item.content for item in messages)
        for value in self._sensitive_values:
            self.checked_pairs += 1
            if value and value in outbound:
                self.exposed_pairs += 1
        for value in self._gold_values:
            self.gold_checked += 1
            if value and value in outbound:
                self.gold_exposed += 1
        return self.delegate.generate(messages, temperature=temperature,
                                      max_tokens=max_tokens, json_mode=json_mode)

    def report(self) -> dict:
        return {
            "detected_sensitive_span_prompt_rate": (
                self.exposed_pairs / self.checked_pairs if self.checked_pairs else 0.0
            ),
            "detected_sensitive_span_prompt_pairs": self.exposed_pairs,
            "detected_sensitive_span_prompt_checks": self.checked_pairs,
            "gold_sensitive_span_prompt_rate": (
                self.gold_exposed / self.gold_checked if self.gold_checked else 0.0
            ),
            "gold_sensitive_span_prompt_pairs": self.gold_exposed,
            "gold_sensitive_span_prompt_checks": self.gold_checked,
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
        "event_decisions": _event_decisions(test_events, decisions),
    }
    return _result(
        "DLPilot Hybrid (Local + RAG + Early-Stop)",
        test_events, labels, decisions, latencies, costs,
        citations=citations, extra=extra,
    )


def _event_decisions(events, decisions) -> list[dict]:
    return [
        {
            "event_id": hashlib.sha256(event.event_id.encode("utf-8")).hexdigest()[:16],
            "expected": event.expected_decision.value,
            "predicted": decision,
        }
        for event, decision in zip(events, decisions)
    ]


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
        error_types: dict[str, int] = {}
        lenient: list[str] = []  # like ``decisions``, but a readable decision survives a format error
        run_started = perf_counter()
        for index, event in enumerate(test_events, 1):
            masked = masker.mask(event.content).masked_text
            content = masked if content_mode == "masked" else event.content
            model.set_event(event.content, event.pii_spans)
            _progress(name, index, len(test_events), run_started)
            replayed = _replayed_ms(model)
            started = perf_counter()
            try:
                if name == "Classic RAG":
                    response = baseline.decide(event, content=content,
                                               retrieval_query=event.content)
                else:
                    response = baseline.decide(event, content=content)
                decisions.append(response.decision)
                lenient.append(response.decision)
                labels.append("safe" if response.decision == "allow" else "sensitive")
                citations.append([item.chunk_id for item in response.citations])
                available_ids = {item.chunk_id for item in response.retrieved}
                citation_valid_flags.append(
                    set(response.requested_citation_ids).issubset(available_ids)
                )
                latencies.append((perf_counter() - started) * 1000 + _replayed_ms(model) - replayed)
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
            except Exception as exc:
                errors += 1
                error_types[type(exc).__name__] = error_types.get(type(exc).__name__, 0) + 1
                answer = getattr(model.delegate, "last_content", "") if isinstance(exc, ValueError) else ""
                lenient.append(decision_only(answer) or "escalate")
                decisions.append("escalate")
                labels.append("sensitive")
                citations.append([])
                citation_valid_flags.append(False)
                latencies.append((perf_counter() - started) * 1000 + _replayed_ms(model) - replayed)
                costs.append(None)
        output[name] = _result(
            name, test_events, labels, decisions, latencies, costs,
            citations=citations if name == "Classic RAG" else None,
            leak_report=model.report(), errors=errors,
            extra={"error_types": error_types,
                   "decision_only": {
                       **decision_metrics([e.expected_decision.value for e in test_events], lenient),
                       **conveyance_metrics([e.expected_decision.value for e in test_events], lenient),
                       "recovered": sum(a != b for a, b in zip(decisions, lenient)),
                   },
                   "event_decisions": _event_decisions(test_events, decisions)},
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
        model.reset()
    return output


def evaluate_agentic(test_events, model, retriever, content_mode,
                     use_critic=True, use_context_risk=True, faithfulness=None,
                     faithfulness_limit=0, critic_mode="always"):
    model.masker = model.masker or PresidioMasker()
    orchestrator = AgenticOrchestrator(
        model=model, retriever=retriever, masker=model.masker,
        use_critic=use_critic, use_context_risk=use_context_risk,
        mask_before_model=(content_mode == "masked"), critic_mode=critic_mode,
    )
    recorder = None
    if orchestrator.critic_agent is not None:
        recorder = orchestrator.critic_agent = RecordingCritic(orchestrator.critic_agent)
    name = (f"Agentic RAG {content_mode} critic={'on' if use_critic else 'off'} "
            f"context_risk={'on' if use_context_risk else 'off'}")
    run_started = perf_counter()
    error_types: dict[str, int] = {}
    labels, decisions, citations, latencies, costs = [], [], [], [], []
    errors = 0
    early_stops = 0
    citation_valid_flags = []
    faithfulness_scores = []
    responses_per_event = []
    for index, event in enumerate(test_events):
        model.set_event(event.content, event.pii_spans)
        _progress(name, index + 1, len(test_events), run_started)
        if recorder is not None:
            recorder.index = index
        replayed = _replayed_ms(model)
        started = perf_counter()
        result = orchestrator.run(event, write_audit=False)
        responses_per_event.append(list(result.model_responses))
        latencies.append((perf_counter() - started) * 1000 + _replayed_ms(model) - replayed)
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
        if result.error_code is not None:
            error_types[result.error_code] = error_types.get(result.error_code, 0) + 1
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
        "critic_mode": critic_mode if use_critic else None,
        "context_risk_enabled": use_context_risk,
        "early_stop_count": early_stops,
        "early_stop_rate": early_stops / len(test_events) if test_events else 0.0,
        "citation_valid_rate": sum(citation_valid_flags) / len(citation_valid_flags)
        if citation_valid_flags else 0.0,
        "error_types": error_types,
        "event_decisions": _event_decisions(test_events, decisions),
    }
    if recorder is not None:
        extra["critic_effect"] = critic_effect(
            [event.expected_decision.value for event in test_events], recorder.pairs)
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
    # Windows keeps the Chroma files open until the process ends.
    directory = tempfile.TemporaryDirectory(prefix="dlpilot-chroma-", ignore_cleanup_errors=True)
    retriever = ChromaPolicyRetriever(persist_directory=directory.name,
                                      collection="dlpilot-eval")
    retriever.ingest(load_policy_chunks(path))
    return directory, retriever


def _measured_model(provider: str, masker: PresidioMasker, cache: Path | None) -> LeakCountingModel:
    model = build_chat_model(provider)
    return LeakCountingModel(ResumableModel(model, cache) if cache else model, masker)


def run_privacy_matrix(events, provider_names, test_limit: int, policy_path: Path,
                       cache: Path | None = None):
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
            model = _measured_model(provider_name, masker, cache)
            probe_model(model)
            model.reset()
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
    return _evaluate_hard_rows(generate_hard_cases(seed=seed, per_template=2), HARD_GROUPS,
                               masker, seed, save_path)


def evaluate_added_hard_suite(masker: PresidioMasker, seed: int = 2026,
                              save_path: Path | None = None) -> dict:
    """The dated additions; kept apart because they were chosen from known misses."""
    report = _evaluate_hard_rows(generate_added_cases(seed=seed), ADDED_GROUPS, masker, seed, save_path)
    report["added_on"] = ADDED_ON
    report["note"] = ("Cases were added because the system missed them in the course review; "
                      "read this score together with the score before the fix.")
    return report


def _evaluate_hard_rows(rows: list[dict], groups, masker: PresidioMasker, seed: int,
                        save_path: Path | None) -> dict:
    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        with save_path.open("w", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_group: dict[str, list[tuple[ContentEvent, dict]]] = {g: [] for g in groups}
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
    for group_name in groups:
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
                        help="Also evaluate Agentic RAG without Critic, with the Critic only on disagreement, "
                             "and without Context-Risk.")
    parser.add_argument("--privacy-paradox", action="store_true",
                        help="Run Agentic RAG for local/cloud × raw/masked prompts.")
    parser.add_argument("--privacy-sample", type=int, default=50)
    parser.add_argument("--privacy-providers", default="ollama,cloud",
                        help="Comma-separated providers for --privacy-paradox (local only: ollama).")
    parser.add_argument("--cache", type=Path, default=None,
                        help="Keep model answers in this JSONL file; a stopped run continues from it.")
    parser.add_argument("--limit", type=int, default=0,
                        help="Trial run on N evenly spaced test events (0: all). Not a reportable result.")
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

    if args.limit and args.limit < len(test_events):
        step = len(test_events) / args.limit
        test_events = [test_events[int(i * step)] for i in range(args.limit)]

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
            "temperature": 0.0,
            "trial_limit": args.limit or None,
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
        report["hard_cases_added"] = evaluate_added_hard_suite(
            local_masker, seed=2026, save_path=DATA / "hard_test_cases_added.jsonl",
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
        model = _measured_model(args.provider, masker, args.cache)
        probe_model(model)
        inner = model.delegate.delegate if args.cache else model.delegate
        if hasattr(inner, "describe"):
            report["protocol"]["model_details"] = inner.describe()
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
                for key, critic, context_risk, critic_mode in (
                    ("without_critic", False, True, "always"),
                    ("critic_on_disagreement", True, True, "on_disagreement"),
                    ("without_context_risk", True, False, "always"),
                ):
                    model.reset()
                    ablations[key] = evaluate_agentic(
                        test_events, model, retriever, args.content_mode,
                        use_critic=critic, use_context_risk=context_risk, critic_mode=critic_mode,
                    )
                report["ablations"] = ablations
                full = report["systems"]["Agentic RAG"]["event_decisions"]
                report["critic_final_decision_changes"] = final_decision_changes(
                    [row["expected"] for row in full],
                    [row["predicted"] for row in ablations["without_critic"]["event_decisions"]],
                    [row["predicted"] for row in full],
                )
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
                test_events, [item.strip() for item in args.privacy_providers.split(",") if item.strip()],
                min(args.privacy_sample, len(test_events)), args.policies, args.cache,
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
