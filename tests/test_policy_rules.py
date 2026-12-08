import json
from types import SimpleNamespace

import pytest

from dlpilot.agents.orchestrator import AgenticOrchestrator, AuditLogger
from dlpilot.api.server import DeterministicAPIDraftModel
from dlpilot.policy.retriever import InMemoryPolicyRetriever, load_policy_chunks
from dlpilot.policy.simulation import simulate_rule_set
from dlpilot.policy.rules import (
    apply_rules,
    find_rule_conflicts,
    load_active_rules,
    load_policy_history,
    normalize_rule,
    rollback_policy_version,
    rules_digest,
    save_policy_version,
)
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Decision, Label


def _rule(rule_id="tckn-review", action="block", **overrides):
    return {
        "id": rule_id,
        "name": "External TCKN review",
        "data_types": ["tckn"],
        "recipient_scope": "external",
        "sender_roles": [],
        "channels": [],
        "action": action,
        **overrides,
    }


def _simulation(rules, baseline_version_id=None, baseline_rules=None, **overrides):
    baseline_rules = baseline_rules or []
    return {
        "evaluated": 10,
        "rule_set_sha256": rules_digest(rules),
        "baseline_version_id": baseline_version_id,
        "baseline_rule_set_sha256": rules_digest(baseline_rules),
        "regressed": 0,
        "fixed": 0,
        "baseline_accuracy": 0.9,
        "candidate_accuracy": 0.9,
        "baseline_false_stops": 1,
        "candidate_false_stops": 1,
        **overrides,
    }


def test_rule_conditions_validate_and_only_tighten_decisions():
    rule = normalize_rule(_rule(sender_roles=["HR"], channels=["EMAIL"]))
    event = SimpleNamespace(
        recipient_external=True,
        sender_role="hr",
        channel=Channel.EMAIL,
    )

    assert apply_rules(event, ["tckn"], "mask", [rule]) == ("block", ("tckn-review",))
    assert apply_rules(event, ["tckn"], "block", [rule]) == ("block", ())
    assert apply_rules(event, ["iban"], "allow", [rule]) == ("allow", ())
    with pytest.raises(ValueError, match="only escalate, quarantine or block"):
        normalize_rule(_rule(action="allow"))


def test_conflict_detector_reports_only_overlapping_different_actions():
    rules = [
        _rule(action="block"),
        _rule("same-scope", action="quarantine", recipient_scope="any"),
        _rule("internal-only", action="quarantine", recipient_scope="internal"),
        _rule("different-type", action="quarantine", data_types=["iban"]),
    ]

    conflicts = find_rule_conflicts(rules)

    assert [item["rule_ids"] for item in conflicts] == [
        ["tckn-review", "same-scope"],
    ]


def test_policy_versions_require_matching_simulation_and_support_rollback(tmp_path):
    store_path = tmp_path / "policy.json"
    first_rules = [_rule()]
    second_rules = [_rule(action="quarantine")]

    first = save_policy_version(first_rules, _simulation(first_rules), path=store_path)
    with pytest.raises(ValueError, match="active policy changed"):
        save_policy_version(
            second_rules,
            _simulation(second_rules, baseline_version_id="stale"),
            path=store_path,
        )
    with pytest.raises(ValueError, match="active policy content changed"):
        save_policy_version(
            second_rules,
            _simulation(second_rules, baseline_version_id="v1"),
            path=store_path,
        )
    second = save_policy_version(
        second_rules,
        _simulation(second_rules, baseline_version_id="v1", baseline_rules=first_rules),
        path=store_path,
    )
    with pytest.raises(ValueError, match="exact rules"):
        save_policy_version(first_rules, _simulation(second_rules), path=store_path)

    rolled_back = rollback_policy_version(
        first["version_id"],
        _simulation(first_rules, baseline_version_id="v2", baseline_rules=second_rules),
        actor="analyst",
        path=store_path,
    )
    history = load_policy_history(store_path)

    assert second["version_id"] == "v2"
    assert rolled_back["version_id"] == "v3"
    assert rolled_back["action"] == "rollback"
    assert rolled_back["rollback_of"] == "v1"
    assert history["active_version"] == "v3"
    assert load_active_rules(store_path) == first_rules


def test_policy_publish_requires_acknowledgement_for_regressions(tmp_path):
    rules = [_rule()]
    simulation = _simulation(
        rules,
        regressed=1,
        candidate_accuracy=0.8,
        candidate_false_stops=2,
    )

    with pytest.raises(ValueError, match="Acknowledge"):
        save_policy_version(rules, simulation, path=tmp_path / "policy.json")

    saved = save_policy_version(
        rules,
        simulation,
        acknowledge_regressions=True,
        path=tmp_path / "policy.json",
    )
    assert saved["simulation"]["regressed"] == 1


def test_rule_set_simulation_uses_conditions_and_returns_a_content_free_summary():
    event = ContentEvent(
        event_id="synthetic-rule-case",
        content="TC Kimlik No: 10000000146 kurum içi işlem için.",
        channel=Channel.EMAIL,
        sender="tester",
        recipient="internal",
        label=Label.SENSITIVE,
        pii_types=["tckn"],
        recipient_external=False,
        expected_decision=Decision.MASK,
        template_id="internal-tckn",
    )
    rules = [_rule(recipient_scope="internal")]

    result = simulate_rule_set([event], rules)

    assert result["rule_set_sha256"] == rules_digest(rules)
    assert result["regressed"] == 1
    assert "10000000146" not in json.dumps(result)
    comparison = simulate_rule_set(
        [event],
        [],
        baseline_rules=rules,
        baseline_version_id="v1",
    )
    assert comparison["baseline_version_id"] == "v1"
    assert comparison["fixed"] == 1
    assert comparison["candidate_false_stops"] == 0
    with pytest.raises(ValueError, match="Resolve conflicting"):
        simulate_rule_set([event], [*rules, _rule("conflict", action="quarantine", recipient_scope="any")])


def test_orchestrator_applies_and_audits_active_custom_rule(tmp_path, monkeypatch):
    rule = _rule(recipient_scope="internal")
    monkeypatch.setenv("DLPILOT_POLICY_STORE", str(tmp_path / "policy.json"))
    save_policy_version([rule], _simulation([rule]))
    masker = PresidioMasker(allow_fallback=True)
    audit_path = tmp_path / "audit.jsonl"
    orchestrator = AgenticOrchestrator(
        model=DeterministicAPIDraftModel(),
        retriever=InMemoryPolicyRetriever(chunks=load_policy_chunks()),
        masker=masker,
        audit_logger=AuditLogger(path=audit_path, masker=masker),
        use_critic=False,
    )
    event = ContentEvent(
        event_id="custom-rule-event",
        content="TC Kimlik No: 10000000146",
        channel=Channel.EMAIL,
        sender="tester",
        recipient="internal",
        label=Label.SENSITIVE,
        pii_types=["tckn"],
        recipient_external=False,
        expected_decision=Decision.MASK,
    )

    result = orchestrator.run(event)
    audit_row = json.loads(audit_path.read_text(encoding="utf-8").splitlines()[0])

    assert result.decision == "block"
    assert result.applied_custom_rule_ids == ("tckn-review",)
    assert result.custom_policy_version == "v1"
    assert result.custom_policy_sha256 == rules_digest([rule])
    assert any(step.stage == "custom_policy_rule" for step in result.decision_trace)
    assert audit_row["custom_policy_rule_ids"] == ["tckn-review"]
    assert audit_row["custom_policy_version"] == "v1"
