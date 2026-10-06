"""Shared evaluation metrics for Week 5/6 experiments.

The helpers deliberately return aggregate metrics only. They never serialize
example text, detected values, or model prompts into the result report.
"""
from __future__ import annotations

from math import ceil
from typing import Iterable, Sequence

from sklearn.metrics import (accuracy_score, confusion_matrix,
                             precision_recall_fscore_support)


DECISIONS = ("allow", "mask", "quarantine", "block", "escalate")


def classification_metrics(gold: Sequence[str], predicted: Sequence[str]) -> dict:
    """Binary safe/sensitive P/R/F1 and false-positive rate."""
    y_true = [int(item == "sensitive") for item in gold]
    y_pred = [int(item == "sensitive") for item in predicted]
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="binary", zero_division=0,
    )
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "precision": float(precision), "recall": float(recall), "f1": float(f1),
        "false_positive_rate": float(fp / (fp + tn)) if fp + tn else 0.0,
        "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]],
    }


def decision_metrics(gold: Sequence[str], predicted: Sequence[str]) -> dict:
    """Exact policy-decision accuracy, macro F1 and fixed-label confusion matrix."""
    _, _, macro_f1, _ = precision_recall_fscore_support(
        gold, predicted, labels=DECISIONS, average="macro", zero_division=0,
    )
    return {
        "accuracy": float(accuracy_score(gold, predicted)) if gold else 0.0,
        "macro_f1": float(macro_f1),
        "labels": list(DECISIONS),
        "confusion_matrix": confusion_matrix(gold, predicted, labels=DECISIONS).tolist(),
    }


def citation_metrics(expected: Iterable[Sequence[str]],
                     predicted: Iterable[Sequence[str]]) -> dict:
    """Report gold citation coverage and precision over all examples."""
    expected = list(expected)
    predicted = list(predicted)
    if len(expected) != len(predicted):
        raise ValueError("expected and predicted citations must have the same length")
    hits = predicted_count = expected_count = 0
    exact_examples = 0
    for wanted_items, cited_items in zip(expected, predicted):
        wanted, cited = set(wanted_items), set(cited_items)
        hits += len(wanted & cited)
        predicted_count += len(cited)
        expected_count += len(wanted)
        exact_examples += wanted == cited
    return {
        "precision": hits / predicted_count if predicted_count else 0.0,
        "recall": hits / expected_count if expected_count else 0.0,
        "exact_match_rate": exact_examples / len(expected) if expected else 0.0,
        "examples_with_gold_citations": sum(bool(row) for row in expected),
    }


def aggregate_runtime(latencies_ms: Sequence[float], costs_usd: Sequence[float | None],
                      errors: int = 0) -> dict:
    ordered = sorted(latencies_ms)
    p95_index = max(0, min(len(ordered) - 1, ceil(0.95 * len(ordered)) - 1)) if ordered else 0
    known_costs = [value for value in costs_usd if value is not None]
    return {
        "latency_ms_mean": sum(ordered) / len(ordered) if ordered else 0.0,
        "latency_ms_p95": ordered[p95_index] if ordered else 0.0,
        "cost_usd_total": sum(known_costs) if known_costs else None,
        "cost_usd_per_example": sum(known_costs) / len(known_costs) if known_costs else None,
        "cost_examples_known": len(known_costs),
        "errors": int(errors),
    }


def policy_decision_from_regex(event, detected_types: Sequence[str]) -> str:
    """Deterministic rule mapping for the regex-only decision baseline."""
    from .agents.context_risk import AMBIGUITY_PATTERNS, has_prompt_injection

    kinds = set(detected_types)
    if "secret" in kinds:
        return "block"
    if has_prompt_injection(event.content):
        return "block"
    if any(pattern.search(event.content) for pattern in AMBIGUITY_PATTERNS):
        return "escalate"
    if kinds and event.recipient_external:
        return "quarantine"
    if kinds & {"tckn", "card"}:
        return "mask"
    if "iban" in kinds:
        if event.recipient_external:
            return "quarantine"
        approved = any(token in event.content.lower()
                       for token in ("bordro", "onaylı", "approved_internal_payroll"))
        return "allow" if approved else "escalate"
    return "allow"


def make_ragas_faithfulness(provider: str):
    """Build Ragas' current collections API over the selected model endpoint.

    Ragas uses an OpenAI-compatible client for its judge. For Ollama, its
    OpenAI-compatible local endpoint keeps that judge on-device.
    """
    try:
        from openai import AsyncOpenAI
        from ragas.llms import llm_factory
        from ragas.metrics.collections import Faithfulness
    except ImportError as exc:
        raise RuntimeError("Install the evaluation extra: pip install -e .[evaluation]") from exc

    import os

    if provider == "ollama":
        client = AsyncOpenAI(
            base_url=os.getenv("DLPILOT_OLLAMA_OPENAI_URL", "http://localhost:11434/v1"),
            api_key="ollama",
        )
        model_name = os.getenv("DLPILOT_OLLAMA_JUDGE_MODEL",
                               os.getenv("DLPILOT_OLLAMA_MODEL", "gemma4"))
    else:
        client = AsyncOpenAI(
            base_url=os.getenv("DLPILOT_CLOUD_BASE_URL", "https://api.openai.com/v1"),
            api_key=os.getenv("DLPILOT_CLOUD_API_KEY", ""),
        )
        model_name = os.getenv("DLPILOT_CLOUD_JUDGE_MODEL",
                               os.getenv("DLPILOT_CLOUD_MODEL", ""))
        if not model_name:
            raise RuntimeError("Set DLPILOT_CLOUD_JUDGE_MODEL or DLPILOT_CLOUD_MODEL.")
    return Faithfulness(llm=llm_factory(model_name, client=client))
