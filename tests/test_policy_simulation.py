from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from dlpilot.policy.simulation import (
    _apply_candidate_rule, candidate_rule_digest, candidate_rule_spec,
    serialize_candidate_rule, simulate_policy_change,
)
from dlpilot.schema import Channel, ContentEvent, Decision, Label


def test_candidate_rule_is_validated_and_exported_as_simulation_only():
    spec = candidate_rule_spec(["tckn", "card"], "external", "quarantine")
    serialized = json.loads(serialize_candidate_rule(["card", "tckn"], "external", "quarantine"))

    assert spec == serialized
    assert spec["simulation_only"] is True
    assert len(candidate_rule_digest(["tckn", "card"], "external", "quarantine")) == 64


def test_simulation_measures_candidate_regression_without_exposing_content():
    event = ContentEvent(
        event_id="synthetic-safe-case",
        content="TC Kimlik No: 10000000146 kurum içi işlem için.",
        channel=Channel.EMAIL,
        sender="tester",
        recipient="internal",
        label=Label.SENSITIVE,
        pii_types=["tckn"],
        recipient_external=False,
        expected_decision=Decision.MASK,
        template_id="tckn-internal",
    )

    result = simulate_policy_change(
        [event], ["tckn"], "internal", "block",
    )

    assert result["evaluated"] == 1
    assert result["decision_changes"] == 1
    assert result["regressed"] == 1
    assert result["baseline_false_stops"] == 0
    assert result["candidate_false_stops"] == 1
    assert "10000000146" not in json.dumps(result)


def test_candidate_rule_rejects_empty_or_unsupported_conditions():
    with pytest.raises(ValueError, match="one or more supported"):
        candidate_rule_spec([], "any", "block")
    with pytest.raises(ValueError, match="Unknown recipient scope"):
        candidate_rule_spec(["tckn"], "unknown", "block")
    with pytest.raises(ValueError, match="Unknown decision"):
        candidate_rule_spec(["tckn"], "any", "unknown")


def test_candidate_rule_cannot_weaken_hard_blocks():
    event = ContentEvent(
        event_id="protected-case",
        content="synthetic",
        channel=Channel.EMAIL,
        sender="tester",
        recipient="external",
        label=Label.SENSITIVE,
        pii_types=["tckn"],
        recipient_external=True,
        expected_decision=Decision.BLOCK,
        template_id="protected",
    )
    classification = SimpleNamespace(pii_types=["tckn"], risk_types=["secret"])
    rule = candidate_rule_spec(["tckn"], "any", "allow")

    assert _apply_candidate_rule("block", event, classification, rule) == "block"
