"""The Critic can be limited to drafts that differ from the written rules."""
import json

import pytest

from dlpilot.agents.orchestrator import AgenticOrchestrator
from dlpilot.models.base import ModelResponse
from dlpilot.paths import DATA_DIR
from dlpilot.policy.retriever import HybridPolicyRetriever
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Label


class FixedModel:
    provider, model = "test", "fixed"

    def __init__(self, decision):
        self.decision, self.calls = decision, 0

    def generate(self, messages, temperature=0.0, max_tokens=700, json_mode=True):
        self.calls += 1
        cited = [] if self.decision == "allow" else ["DLP-2"]
        return ModelResponse(content=json.dumps({"decision": self.decision, "rationale": "DLP-2", "citations": cited,
                                                 "confidence": 0.9}),
                             provider="test", model="fixed", latency_ms=1.0, cost_usd=0.0)


@pytest.fixture(autouse=True)
def _one_call_per_question(monkeypatch):
    monkeypatch.setenv("DLPILOT_SCHEMA_RETRIES", "0")


def _calls(decision, mode, text="Merhaba, toplantı yarın saat onda.", external=False):
    model = FixedModel(decision)
    orchestrator = AgenticOrchestrator(model=model, retriever=HybridPolicyRetriever(path=DATA_DIR / "policies.jsonl"),
                                       masker=PresidioMasker(allow_fallback=True), critic_mode=mode)
    event = ContentEvent(event_id="e", content=text, channel=Channel.EMAIL, sender="a@dlpilot.example",
                         recipient="b@dlpilot.example", label=Label.SAFE, recipient_external=external)
    orchestrator.run(event, write_audit=False)
    return model.calls


def test_every_draft_is_reviewed_by_default(monkeypatch):
    monkeypatch.delenv("DLPILOT_CRITIC_MODE", raising=False)
    assert _calls("allow", None) == 2


def test_agreement_with_the_rules_skips_the_critic():
    assert _calls("allow", "on_disagreement") == 1


def test_a_draft_looser_than_the_rules_is_overruled_without_the_critic():
    assert _calls("allow", "on_disagreement", "TCKN 10000000146 kaydı ektedir.", True) == 1


def test_a_draft_stricter_than_the_rules_goes_to_the_critic():
    assert _calls("escalate", "on_disagreement") == 2


def test_a_draft_that_the_grounding_check_would_overrule_goes_to_the_critic(monkeypatch):
    # The word "allow" agrees with the rules, but a citation that does not support it ends in "escalate".
    def cites_without_support(self, messages, **kwargs):
        self.calls += 1
        payload = json.loads(messages[1].content)
        chunk = (payload.get("policy_chunks") or payload["retrieved_policy_chunks"])[0]["chunk_id"]
        return ModelResponse(content=json.dumps({"decision": "allow", "rationale": "xyz", "citations": [chunk],
                                                 "confidence": 0.9}),
                             provider="test", model="fixed", latency_ms=1.0, cost_usd=0.0)

    monkeypatch.setattr(FixedModel, "generate", cites_without_support)
    assert _calls("allow", "on_disagreement") == 2


def test_environment_variable_and_unknown_mode(monkeypatch):
    monkeypatch.setenv("DLPILOT_CRITIC_MODE", "on_disagreement")
    assert _calls("allow", None) == 1
    monkeypatch.setenv("DLPILOT_CRITIC_MODE", "bazen")
    with pytest.raises(ValueError):
        _calls("allow", None)
