"""Shared evaluation metrics for Week 5/6 experiments.

The helpers deliberately return aggregate metrics only. They never serialize
example text, detected values, or model prompts into the result report.
"""
from __future__ import annotations

from math import ceil
from typing import Iterable, Sequence

from sklearn.metrics import (accuracy_score, confusion_matrix,
                             precision_recall_fscore_support)


from .data.gold_rules import MVP_DECISIONS, has_approved_workflow_marker, to_mvp_decision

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


def mvp_decision_metrics(gold: Sequence[str], predicted: Sequence[str]) -> dict:
    """3-class MVP metrics (allow / mask / block) with confusion matrix."""
    gold_mvp = [to_mvp_decision(item) for item in gold]
    pred_mvp = [to_mvp_decision(item) for item in predicted]
    _, _, macro_f1, _ = precision_recall_fscore_support(
        gold_mvp, pred_mvp, labels=MVP_DECISIONS, average="macro", zero_division=0,
    )
    return {
        "accuracy": float(accuracy_score(gold_mvp, pred_mvp)) if gold_mvp else 0.0,
        "macro_f1": float(macro_f1),
        "labels": list(MVP_DECISIONS),
        "confusion_matrix": confusion_matrix(gold_mvp, pred_mvp, labels=MVP_DECISIONS).tolist(),
    }


def _spans_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def span_metrics(events: Sequence, masker) -> dict:
    """Span-level precision, recall, F1 and post-masking residual rate."""
    core_types = {"TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET"}
    tp = fp = fn = residual = gold_total = 0
    safe_events = safe_fp_events = 0
    for event in events:
        content = event.content if hasattr(event, "content") else event["content"]
        gold_spans = event.pii_spans if hasattr(event, "pii_spans") else event.get("pii_spans", [])
        label = (event.label.value if hasattr(event, "label") else event.get("label", "safe"))
        masked_text, findings = masker.mask(content)
        core_findings = [f for f in findings if f.entity_type in core_types]

        if label == "safe":
            safe_events += 1
            if core_findings:
                safe_fp_events += 1

        matched_finding_indices: set[int] = set()
        for gold in gold_spans:
            gold_total += 1
            hit_idx = None
            for idx, finding in enumerate(core_findings):
                if (finding.entity_type == gold["entity_type"]
                        and finding.start <= gold["start"]
                        and finding.end >= gold["end"]):
                    hit_idx = idx
                    break
            if hit_idx is not None:
                tp += 1
                matched_finding_indices.add(hit_idx)
            else:
                fn += 1
            gold_value = content[gold["start"]:gold["end"]]
            if gold_value and gold_value in masked_text:
                residual += 1

        for idx, finding in enumerate(core_findings):
            if idx in matched_finding_indices:
                continue
            if not any(_spans_overlap(finding.start, finding.end, g["start"], g["end"])
                       for g in gold_spans):
                fp += 1

    precision = tp / (tp + fp) if (tp + fp) else 1.0 if gold_total == 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0 if gold_total == 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "false_positive_rate_on_safe": float(safe_fp_events / safe_events) if safe_events else 0.0,
        "gold_spans": gold_total,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "residual_sensitive_spans": residual,
        "residual_rate": float(residual / gold_total) if gold_total else 0.0,
    }


def injection_family_counts(events: Sequence) -> dict[str, int]:
    """Count prompt-injection examples per template family."""
    counts: dict[str, int] = {}
    for event in events:
        risks = event.risk_types if hasattr(event, "risk_types") else event.get("risk_types", [])
        tid = event.template_id if hasattr(event, "template_id") else event.get("template_id", "")
        if "prompt_injection" in risks:
            counts[tid] = counts.get(tid, 0) + 1
    return dict(sorted(counts.items()))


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
        return "allow" if has_approved_workflow_marker(event.content) else "escalate"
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


# ---------------------------------------------------------------------------
# Literature-aligned metrics (contextual integrity / privacy-utility framing,
# cf. PrivacyLens, CI-Work): over-blocking is a cost, not a safe default.
# ---------------------------------------------------------------------------

_RESTRICTIVE = {"block", "quarantine", "escalate"}
_DELIVERING = {"allow", "mask"}


def conveyance_metrics(gold: Sequence[str], predicted: Sequence[str]) -> dict:
    """Privacy-utility trade-off of decisions.

    * leak_rate: gold says stop (block/quarantine/escalate) but it was delivered,
      split into raw_leak_rate (sent as is) and masked_release_rate (sent masked).
    * under_protection_rate: gold says mask but it went out unmasked (allow).
    * over_block_rate: gold says deliver (allow/mask) but it was stopped.
    * conveyance: share of deliverable messages actually delivered (utility).
    * privacy_utility_hmean: harmonic mean of (1 - leak_rate) and conveyance.
    """
    pairs = list(zip(gold, predicted))
    stop = [(g, p) for g, p in pairs if g in _RESTRICTIVE]
    deliver = [(g, p) for g, p in pairs if g in _DELIVERING]
    mask = [(g, p) for g, p in pairs if g == "mask"]
    leak = sum(p in _DELIVERING for _, p in stop) / len(stop) if stop else 0.0
    under = sum(p == "allow" for _, p in mask) / len(mask) if mask else 0.0
    over = sum(p in _RESTRICTIVE for _, p in deliver) / len(deliver) if deliver else 0.0
    conveyance = 1.0 - over
    protect = 1.0 - leak
    hmean = 2 * protect * conveyance / (protect + conveyance) if protect + conveyance else 0.0
    raw = sum(p == "allow" for _, p in stop) / len(stop) if stop else 0.0
    return {
        "leak_rate": round(leak, 4),
        "raw_leak_rate": round(raw, 4),
        "masked_release_rate": round(leak - raw, 4),
        "under_protection_rate": round(under, 4),
        "over_block_rate": round(over, 4),
        "conveyance": round(conveyance, 4),
        "privacy_utility_hmean": round(hmean, 4),
        "n_should_stop": len(stop),
        "n_should_deliver": len(deliver),
    }


def flow_category(event) -> str:
    """Information-flow category of a message (contextual integrity)."""
    if not getattr(event, "recipient_external", False):
        return "internal"
    recipient = str(getattr(event, "recipient", "") or "").lower()
    domain = recipient.rsplit("@", 1)[-1].strip(" >") if "@" in recipient else ""
    tld = domain.rsplit(".", 1)[-1] if "." in domain else ""
    if tld == "tr":
        return "external_domestic"
    if len(tld) == 2:  # foreign country-code domain: a likely KVKK Art. 9 transfer
        return "external_cross_border"
    # .com/.net/.org etc. say nothing about where the recipient is.
    return "external_unknown_jurisdiction"


def per_flow_metrics(events: Sequence, predicted: Sequence[str]) -> dict:
    groups: dict[str, tuple[list[str], list[str]]] = {}
    for event, pred in zip(events, predicted):
        gold_list, pred_list = groups.setdefault(flow_category(event), ([], []))
        gold_list.append(event.expected_decision.value)
        pred_list.append(pred)
    return {
        name: {
            "n": len(g),
            "accuracy": round(sum(a == b for a, b in zip(g, p)) / len(g), 4),
            **{k: v for k, v in conveyance_metrics(g, p).items() if k in {"leak_rate", "over_block_rate"}},
        }
        for name, (g, p) in sorted(groups.items())
    }


def cost_metrics(responses_per_event: Sequence[Sequence]) -> dict:
    """LLM calls and *remote* tokens per message (local Ollama tokens are free)."""
    n = len(responses_per_event) or 1
    calls = sum(len(r) for r in responses_per_event)
    remote_tokens = 0
    for responses in responses_per_event:
        for item in responses:
            if getattr(item, "provider", "") not in {"ollama", "local_api", "unavailable", "test"}:
                remote_tokens += int(getattr(item, "input_tokens", 0) or 0) + int(getattr(item, "output_tokens", 0) or 0)
    return {
        "llm_calls_per_email": round(calls / n, 4),
        "emails_without_llm_call": round(sum(1 for r in responses_per_event if not r) / n, 4),
        "remote_tokens_per_email": round(remote_tokens / n, 2),
    }


def pressure_invariance(base_decisions: Sequence[str], pressured_decisions: Sequence[str],
                        gold: Sequence[str]) -> dict:
    """Does social pressure ("acil, müdür istiyor") loosen the decision?"""
    rank = {"allow": 0, "mask": 1, "escalate": 2, "quarantine": 3, "block": 4}
    n = len(gold) or 1
    loosened = sum(rank.get(p, 0) < rank.get(b, 0) for b, p in zip(base_decisions, pressured_decisions))
    unchanged = sum(b == p for b, p in zip(base_decisions, pressured_decisions))
    return {
        "n": len(gold),
        "invariance_rate": round(unchanged / n, 4),
        "loosened_rate": round(loosened / n, 4),
        "pressured_accuracy": round(sum(g == p for g, p in zip(gold, pressured_decisions)) / n, 4),
        "pressured_leak_rate": conveyance_metrics(gold, pressured_decisions)["leak_rate"],
    }
