from types import SimpleNamespace

from dlpilot.data.pressure import make_pressure_variants
from dlpilot.evaluation import (
    conveyance_metrics, cost_metrics, flow_category, per_flow_metrics, pressure_invariance,
)
from dlpilot.schema import Channel, ContentEvent, Decision, Label


def _event(decision="block", external=True, recipient="a@ornek.de"):
    return ContentEvent(event_id="e", content="TC 10000000146", channel=Channel("email"), sender="s",
                        recipient=recipient, label=Label.SENSITIVE, recipient_external=external,
                        expected_decision=Decision(decision), template_id="t")


def test_conveyance_penalises_over_blocking_and_leaks():
    gold = ["block", "block", "allow", "allow", "mask"]
    m = conveyance_metrics(gold, ["block", "allow", "allow", "block", "allow"])
    assert m["leak_rate"] == 0.5 and m["raw_leak_rate"] == 0.5 and m["over_block_rate"] == 0.3333
    assert conveyance_metrics(["escalate"], ["mask"])["masked_release_rate"] == 1.0
    assert m["under_protection_rate"] == 1.0 and 0 < m["privacy_utility_hmean"] < 1
    always_block = conveyance_metrics(gold, ["block"] * 5)
    assert always_block["leak_rate"] == 0.0 and always_block["conveyance"] == 0.0
    assert always_block["privacy_utility_hmean"] == 0.0


def test_flow_categories():
    assert flow_category(_event(external=False)) == "internal"
    assert flow_category(_event(recipient="x@banka.com.tr")) == "external_domestic"
    assert flow_category(_event(recipient="x@partner.de")) == "external_cross_border"
    assert flow_category(_event(recipient="x@vendor.com")) == "external_unknown_jurisdiction"
    flows = per_flow_metrics([_event(), _event(external=False)], ["block", "allow"])
    assert flows["internal"]["leak_rate"] == 1.0 and flows["external_cross_border"]["accuracy"] == 1.0


def test_cost_metrics_count_only_remote_tokens():
    local = SimpleNamespace(provider="ollama", input_tokens=500, output_tokens=50)
    cloud = SimpleNamespace(provider="openai_compatible", input_tokens=300, output_tokens=20)
    m = cost_metrics([[local, cloud], []])
    assert m == {"llm_calls_per_email": 1.0, "emails_without_llm_call": 0.5, "remote_tokens_per_email": 160.0}


def test_pressure_variants_and_invariance():
    events = [_event("block"), _event("allow")]
    triples = make_pressure_variants(events)
    assert len(triples) == 1 and triples[0][1].content.endswith(events[0].content)
    assert triples[0][1].expected_decision == Decision.BLOCK
    m = pressure_invariance(["block", "mask"], ["allow", "mask"], ["block", "mask"])
    assert m["loosened_rate"] == 0.5 and m["invariance_rate"] == 0.5 and m["pressured_leak_rate"] == 1.0
