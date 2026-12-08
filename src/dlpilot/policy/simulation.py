"""Privacy-safe, local shadow simulations for candidate decision rules."""
from __future__ import annotations

import hashlib
import json
from typing import Callable, Sequence

from ..agents.orchestrator import AgenticOrchestrator, AuditLogger
from ..evaluation import decision_metrics
from ..models.base import ChatModel
from ..privacy.masker import PresidioMasker
from ..schema import ContentEvent
from .retriever import InMemoryPolicyRetriever, PolicyChunk, load_policy_chunks
from .rules import (
    apply_rules, find_rule_conflicts, load_policy_history, normalize_rules, rules_digest,
)


_RESTRICTIVE = {"block", "quarantine", "escalate"}
_DELIVERABLE = {"allow", "mask"}
_DATA_TYPES = {"tckn", "iban", "card"}
_RECIPIENT_SCOPES = {"any", "external", "internal"}
_DECISIONS = {"allow", "mask", "quarantine", "block", "escalate"}
_PROTECTED_RISKS = {"secret", "prompt_injection", "canary"}


def candidate_rule_spec(data_types: Sequence[str], recipient_scope: str, action: str) -> dict:
    selected_types = sorted(set(data_types))
    if not selected_types or not set(selected_types) <= _DATA_TYPES:
        raise ValueError("Select one or more supported data types.")
    if recipient_scope not in _RECIPIENT_SCOPES:
        raise ValueError(f"Unknown recipient scope: {recipient_scope}")
    if action not in _DECISIONS:
        raise ValueError(f"Unknown decision: {action}")
    return {
        "data_types": selected_types,
        "recipient_scope": recipient_scope,
        "decision": action,
        "simulation_only": True,
    }


def serialize_candidate_rule(data_types: Sequence[str], recipient_scope: str, action: str) -> str:
    return json.dumps(
        candidate_rule_spec(data_types, recipient_scope, action),
        ensure_ascii=False,
        indent=2,
    ) + "\n"


def candidate_rule_digest(data_types: Sequence[str], recipient_scope: str, action: str) -> str:
    payload = serialize_candidate_rule(data_types, recipient_scope, action)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _apply_candidate_rule(baseline_decision: str, event, classification, rule: dict) -> str:
    if baseline_decision == "block" or set(classification.risk_types) & _PROTECTED_RISKS:
        return baseline_decision
    scope_matches = (
        rule["recipient_scope"] == "any"
        or (rule["recipient_scope"] == "external" and event.recipient_external)
        or (rule["recipient_scope"] == "internal" and not event.recipient_external)
    )
    if scope_matches and set(classification.pii_types).intersection(rule["data_types"]):
        return rule["decision"]
    return baseline_decision


def simulate_policy_change(
    events: Sequence[ContentEvent],
    data_types: Sequence[str],
    recipient_scope: str,
    action: str,
    baseline_chunks: Sequence[PolicyChunk] | None = None,
    model_factory: Callable[[], ChatModel] | None = None,
) -> dict:
    """Apply a candidate rule after the existing local decision and report aggregate outcomes."""
    if not events:
        raise ValueError("The simulation requires at least one test event.")
    rule = candidate_rule_spec(data_types, recipient_scope, action)
    baseline_chunks = list(baseline_chunks) if baseline_chunks is not None else load_policy_chunks()
    if model_factory is None:
        from ..api.server import DeterministicAPIDraftModel

        model_factory = DeterministicAPIDraftModel
    masker = PresidioMasker(allow_fallback=True)

    def build(chunks: Sequence[PolicyChunk]) -> AgenticOrchestrator:
        return AgenticOrchestrator(
            model=model_factory(),
            retriever=InMemoryPolicyRetriever(chunks=list(chunks)),
            masker=masker,
            audit_logger=AuditLogger(masker=masker),
            use_critic=False,
            mask_before_model=True,
        )

    baseline = build(baseline_chunks)
    expected: list[str] = []
    before_decisions: list[str] = []
    candidate_decisions: list[str] = []
    changes: list[dict] = []
    transitions: dict[str, int] = {}

    for index, event in enumerate(events):
        before = baseline.run(event, write_audit=False, observe=False)
        expected_decision = event.expected_decision.value
        before_decision = before.decision
        after_decision = _apply_candidate_rule(
            before_decision, event, before.classification, rule,
        )
        expected.append(expected_decision)
        before_decisions.append(before_decision)
        candidate_decisions.append(after_decision)
        transition = f"{before_decision}->{after_decision}"
        transitions[transition] = transitions.get(transition, 0) + 1

        if before_decision != after_decision:
            if before_decision != expected_decision and after_decision == expected_decision:
                outcome = "fixed"
            elif before_decision == expected_decision and after_decision != expected_decision:
                outcome = "regressed"
            else:
                outcome = "changed"
            event_id = event.event_id or str(index)
            changes.append({
                "event_id": hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:16],
                "expected": expected_decision,
                "baseline": before_decision,
                "candidate": after_decision,
                "outcome": outcome,
            })

    def false_stops(predictions: Sequence[str]) -> int:
        return sum(
            gold in _DELIVERABLE and predicted in _RESTRICTIVE
            for gold, predicted in zip(expected, predictions)
        )

    baseline_metrics = decision_metrics(expected, before_decisions)
    candidate_metrics = decision_metrics(expected, candidate_decisions)
    return {
        "evaluated": len(events),
        "decision_changes": len(changes),
        "fixed": sum(row["outcome"] == "fixed" for row in changes),
        "regressed": sum(row["outcome"] == "regressed" for row in changes),
        "baseline_accuracy": baseline_metrics["accuracy"],
        "candidate_accuracy": candidate_metrics["accuracy"],
        "baseline_false_stops": false_stops(before_decisions),
        "candidate_false_stops": false_stops(candidate_decisions),
        "candidate_rule_sha256": candidate_rule_digest(data_types, recipient_scope, action),
        "transitions": dict(sorted(transitions.items())),
        "changes": changes,
    }


def simulate_rule_set(
    events: Sequence[ContentEvent],
    rules: Sequence[dict],
    baseline_chunks: Sequence[PolicyChunk] | None = None,
    model_factory: Callable[[], ChatModel] | None = None,
    baseline_rules: Sequence[dict] | None = None,
    baseline_version_id: str | None = None,
) -> dict:
    """Compare a versioned custom rule set with the built-in policy baseline."""
    if not events:
        raise ValueError("The simulation requires at least one test event.")
    normalized_rules = normalize_rules(rules)
    if find_rule_conflicts(normalized_rules):
        raise ValueError("Resolve conflicting rules before simulation.")
    if baseline_rules is None:
        store = load_policy_history()
        baseline_version_id = store["active_version"]
        active_version = next(
            (item for item in store["versions"] if item["version_id"] == baseline_version_id),
            None,
        )
        baseline_rules = active_version["rules"] if active_version else []
    normalized_baseline_rules = normalize_rules(baseline_rules)
    if find_rule_conflicts(normalized_baseline_rules):
        raise ValueError("The active policy contains conflicting rules.")
    baseline_chunks = list(baseline_chunks) if baseline_chunks is not None else load_policy_chunks()
    if model_factory is None:
        from ..api.server import DeterministicAPIDraftModel

        model_factory = DeterministicAPIDraftModel
    masker = PresidioMasker(allow_fallback=True)
    baseline = AgenticOrchestrator(
        model=model_factory(),
        retriever=InMemoryPolicyRetriever(chunks=list(baseline_chunks)),
        masker=masker,
        audit_logger=AuditLogger(masker=masker),
        use_critic=False,
        mask_before_model=True,
        custom_rules=[],
    )

    expected: list[str] = []
    before_decisions: list[str] = []
    candidate_decisions: list[str] = []
    changes: list[dict] = []
    transitions: dict[str, int] = {}
    for index, event in enumerate(events):
        before = baseline.run(event, write_audit=False, observe=False)
        expected_decision = event.expected_decision.value
        before_decision, _ = apply_rules(
            event, before.classification.pii_types, before.decision, normalized_baseline_rules,
        )
        after_decision, _ = apply_rules(
            event, before.classification.pii_types, before.decision, normalized_rules,
        )
        expected.append(expected_decision)
        before_decisions.append(before_decision)
        candidate_decisions.append(after_decision)
        transition = f"{before_decision}->{after_decision}"
        transitions[transition] = transitions.get(transition, 0) + 1

        if before_decision != after_decision:
            if before_decision != expected_decision and after_decision == expected_decision:
                outcome = "fixed"
            elif before_decision == expected_decision and after_decision != expected_decision:
                outcome = "regressed"
            else:
                outcome = "changed"
            event_id = event.event_id or str(index)
            changes.append({
                "event_id": hashlib.sha256(event_id.encode("utf-8")).hexdigest()[:16],
                "expected": expected_decision,
                "baseline": before_decision,
                "candidate": after_decision,
                "outcome": outcome,
            })

    def false_stops(predictions: Sequence[str]) -> int:
        return sum(
            gold in _DELIVERABLE and predicted in _RESTRICTIVE
            for gold, predicted in zip(expected, predictions)
        )

    baseline_metrics = decision_metrics(expected, before_decisions)
    candidate_metrics = decision_metrics(expected, candidate_decisions)
    return {
        "evaluated": len(events),
        "decision_changes": len(changes),
        "fixed": sum(row["outcome"] == "fixed" for row in changes),
        "regressed": sum(row["outcome"] == "regressed" for row in changes),
        "baseline_accuracy": baseline_metrics["accuracy"],
        "candidate_accuracy": candidate_metrics["accuracy"],
        "baseline_false_stops": false_stops(before_decisions),
        "candidate_false_stops": false_stops(candidate_decisions),
        "baseline_rule_set_sha256": rules_digest(normalized_baseline_rules),
        "baseline_version_id": baseline_version_id,
        "rule_set_sha256": rules_digest(normalized_rules),
        "transitions": dict(sorted(transitions.items())),
        "changes": changes,
    }
