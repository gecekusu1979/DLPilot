"""Generate the week-one corpus and evaluate baselines on held-out templates."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
import time

from sklearn.metrics import (accuracy_score, confusion_matrix,
                             precision_recall_fscore_support)
from sklearn.model_selection import train_test_split

from dlpilot.baselines import regex_dlp, tfidf_svm
from dlpilot.data.generator import TEMPLATE_COUNT, generate


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DECISIONS = ("allow", "mask", "quarantine", "block", "escalate")


def split_by_template(events, test_size: float = 0.25, seed: int = 42):
    """Split whole template families, stratified by expected decision."""
    templates_by_decision = defaultdict(set)
    templates_by_pair = defaultdict(set)
    for event in events:
        templates_by_decision[event.expected_decision.value].add(event.template_id)
        if event.pair_id:
            templates_by_pair[event.pair_id].add(event.template_id)

    train_templates: set[str] = set()
    test_templates: set[str] = set()
    paired_groups = sorted({tuple(sorted(ids)) for ids in templates_by_pair.values()})
    paired_template_ids = {template_id for group in paired_groups for template_id in group}
    if len(paired_groups) >= 2:
        train_groups, test_groups = train_test_split(
            paired_groups, test_size=test_size, random_state=seed,
        )
    else:
        train_groups, test_groups = paired_groups, []
    for group in train_groups:
        train_templates.update(group)
    for group in test_groups:
        test_templates.update(group)

    for decision, template_ids in sorted(templates_by_decision.items()):
        ids = sorted(template_ids - paired_template_ids)
        if not ids:
            continue
        if len(ids) < 2:
            raise ValueError(f"Need at least two templates for decision {decision!r}")
        # Independent deterministic seed keeps every policy class in both sets.
        salt = sum((i + 1) * ord(char) for i, char in enumerate(decision))
        train_ids, test_ids = train_test_split(
            ids, test_size=test_size, random_state=seed + salt,
        )
        train_templates.update(train_ids)
        test_templates.update(test_ids)

    if train_templates & test_templates:
        raise AssertionError("Template leakage between train and test")
    train = [e for e in events if e.template_id in train_templates]
    test = [e for e in events if e.template_id in test_templates]
    return train, test, sorted(train_templates), sorted(test_templates)


def binary_report(name, y_true, y_pred, elapsed_ms):
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="binary", zero_division=0,
    )
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    print(f"{name:28s} P={precision:.3f} R={recall:.3f} F1={f1:.3f} "
          f"FPR={fpr:.3f} lat={elapsed_ms:.4f}ms/örnek")
    return {"name": name, "precision": precision, "recall": recall,
            "f1": f1, "fpr": fpr, "latency_ms": elapsed_ms}


def decision_features(events):
    """Text plus operational metadata available to a policy classifier."""
    return [
        f"{event.content}\n__channel_{event.channel.value} "
        f"__external_recipient_{int(event.recipient_external)}"
        for event in events
    ]


def main():
    DATA.mkdir(exist_ok=True)
    events = generate(n=1000, seed=42)
    train, test, train_templates, test_templates = split_by_template(events)
    overlap = sorted(set(train_templates) & set(test_templates))
    if overlap:
        raise AssertionError(f"Template leakage: {overlap}")

    split_by_id = {template_id: "train" for template_id in train_templates}
    split_by_id.update({template_id: "test" for template_id in test_templates})
    with (DATA / "events.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for event in events:
            row = event.to_dict()
            row["split"] = split_by_id[event.template_id]
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    label_counts = Counter(e.label.value for e in events)
    decision_counts = Counter(e.expected_decision.value for e in events)
    template_counts = Counter(e.template_id for e in events)
    manifest = {
        "schema_version": 4,
        "source": "synthetic_corporate_email",
        "source_note": "Enron-style tone and formats; no Enron messages or real personal data are used.",
        "seed": 42,
        "event_count": len(events),
        "template_count": TEMPLATE_COUNT,
        "templates_observed": len(template_counts),
        "split_method": "stratified by expected_decision; grouped by template_id",
        "train_event_count": len(train),
        "test_event_count": len(test),
        "train_template_count": len(train_templates),
        "test_template_count": len(test_templates),
        "train_test_template_overlap": overlap,
        "counterfactual_pair_count": len({e.pair_id for e in events if e.pair_id}),
        "gold_pii_span_count": sum(len(e.pii_spans) for e in events),
        "gold_pii_span_format": "entity_type plus start/end offsets; no duplicate matched values",
        "label_counts": dict(sorted(label_counts.items())),
        "decision_counts": dict(sorted(decision_counts.items())),
        "template_splits": {key: split_by_id[key] for key in sorted(split_by_id)},
        "template_event_counts": dict(sorted(template_counts.items())),
    }
    (DATA / "dataset_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )

    y_train = [int(e.label.value == "sensitive") for e in train]
    y_test = [int(e.label.value == "sensitive") for e in test]
    results = []
    for name, use_validators in [
        ("B1 regex (doğrulayıcısız)", False),
        ("B1 regex + doğrulayıcı", True),
    ]:
        start = time.perf_counter()
        predictions = [regex_dlp.predict(e.content, use_validators) for e in test]
        results.append(binary_report(
            name, y_test, predictions,
            (time.perf_counter() - start) / len(test) * 1000,
        ))

    classifier = tfidf_svm.build()
    classifier.fit([e.content for e in train], y_train)
    start = time.perf_counter()
    predictions = classifier.predict([e.content for e in test])
    results.append(binary_report(
        "B2 TF-IDF + LinearSVC", y_test, predictions,
        (time.perf_counter() - start) / len(test) * 1000,
    ))

    policy_model = tfidf_svm.build()
    policy_train = [e.expected_decision.value for e in train]
    policy_test = [e.expected_decision.value for e in test]
    policy_model.fit(decision_features(train), policy_train)
    policy_start = time.perf_counter()
    policy_predictions = policy_model.predict(decision_features(test))
    policy_latency = (time.perf_counter() - policy_start) / len(test) * 1000
    accuracy = accuracy_score(policy_test, policy_predictions)
    _, _, macro_f1, _ = precision_recall_fscore_support(
        policy_test, policy_predictions, labels=DECISIONS,
        average="macro", zero_division=0,
    )
    policy_result = {
        "name": "B2 policy: TF-IDF + LinearSVC",
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "latency_ms": policy_latency,
        "labels": list(DECISIONS),
        "confusion_matrix": confusion_matrix(
            policy_test, policy_predictions, labels=DECISIONS,
        ).tolist(),
    }
    print(f"{policy_result['name']:28s} accuracy={accuracy:.3f} "
          f"macro-F1={macro_f1:.3f} lat={policy_latency:.4f}ms/örnek")

    output = {
        "evaluation": {
            "protocol": "template_holdout",
            "train_events": len(train),
            "test_events": len(test),
            "train_templates": len(train_templates),
            "test_templates": len(test_templates),
            "template_overlap": overlap,
        },
        "classification_results": results,
        "policy_decision_result": policy_result,
    }
    (DATA / "week1_results.json").write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
