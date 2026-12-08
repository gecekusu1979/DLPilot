"""Template-family train/test splitting shared by every experiment script.

Whole template families are assigned to one side only, so sibling messages
rendered from the same template never appear in both train and test. IBAN
counterfactual pairs are kept together on one side for the same reason.
"""
from __future__ import annotations

from collections import defaultdict

from sklearn.model_selection import train_test_split


def split_by_template(events, test_size: float = 0.25, seed: int = 42):
    """Split whole template families, stratified by expected decision.

    Returns ``(train_events, test_events, train_template_ids, test_template_ids)``.
    """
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
