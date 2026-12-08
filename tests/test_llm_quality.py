import json

from dlpilot.agents.grounding import (
    apply_calibrator, brier_score, expected_calibration_error, fit_calibrator, grounding_check,
)
from dlpilot.agents.orchestrator import AgenticOrchestrator
from dlpilot.models.base import ModelResponse
from dlpilot.policy.retriever import InMemoryPolicyRetriever
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Decision, Label


class ScriptedModel:
    provider, model = "test", "scripted"

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def generate(self, messages, temperature=0.0, max_tokens=700, json_mode=True):
        self.calls.append(messages)
        out = self.outputs.pop(0) if self.outputs else self.outputs_last
        self.outputs_last = out
        payload = json.loads(messages[-1].content) if messages[-1].role == "user" and messages[-1].content.startswith("{") else {}
        chunks = payload.get("policy_chunks") or payload.get("retrieved_policy_chunks") or []
        self.last_ids = [c["chunk_id"] for c in chunks] or getattr(self, "last_ids", [])
        text = out(self.last_ids) if callable(out) else out
        return ModelResponse(content=text, provider="test", model="scripted", latency_ms=1.0, cost_usd=0.0)


def _event(text="Yarınki toplantı gündemini paylaşıyorum."):
    return ContentEvent(
        event_id="e1", content=text, channel=Channel("email"), sender="a", recipient="b",
        label=Label.SAFE, recipient_external=False, expected_decision=Decision.ALLOW, template_id="t",
    )


def _run(model, critic=False):
    orch = AgenticOrchestrator(model=model, retriever=InMemoryPolicyRetriever(),
                               masker=PresidioMasker(allow_fallback=True), use_critic=critic,
                               mask_before_model=True, early_stop_on_high_risk=False)
    return orch.run(_event(), write_audit=False)


def test_invalid_json_is_reasked_once():
    good = lambda ids: json.dumps({"decision": "allow", "rationale": "Hassas veri yok.",
                                   "citations": [], "confidence": 0.9})
    model = ScriptedModel(["bu json değil", good])
    result = _run(model)
    assert result.decision == "allow" and result.error_code is None
    assert result.schema_retries == 1 and len(result.model_responses) == 2
    reask = model.calls[1][-1].content
    assert "rejected" in reask and model.calls[1][-2].role == "assistant"


def test_unknown_citation_is_reasked_then_escalates():
    bad = json.dumps({"decision": "allow", "rationale": "x", "citations": ["UYDURMA-1"], "confidence": 0.9})
    result = _run(ScriptedModel([bad, bad]))
    assert result.schema_retries == 1
    assert result.grounding["unknown_citations"] == ["UYDURMA-1"] and result.grounding["grounded"] is False


def test_invalid_twice_escalates():
    result = _run(ScriptedModel(["x", "y"]))
    assert result.decision == "escalate" and result.error_code == "ValueError"


def test_grounding_check_uses_chunk_words():
    retriever = InMemoryPolicyRetriever()
    chunks = retriever.search("kişisel verilerin yurt dışına aktarılması", k=3)
    target = chunks[0]
    words = " ".join(w for w in target.text.split() if len(w) > 6)[:200]
    ok = grounding_check(f"Gerekçe: {words}", [target.chunk_id], chunks)
    assert ok.grounded and ok.supported_citations == (target.chunk_id,)
    off = grounding_check("Hava bugün güneşli ve sıcak.", [target.chunk_id], chunks)
    assert not off.grounded and off.unsupported_citations == (target.chunk_id,)


def test_calibration_reduces_overconfidence(tmp_path, monkeypatch):
    pairs = [(0.95, i % 2 == 0) for i in range(40)] + [(0.6, i % 10 < 3) for i in range(20)]
    assert expected_calibration_error(pairs) > 0.3
    cal = fit_calibrator(pairs)
    assert cal["ece_after"] < cal["ece_before"] and cal["brier_after"] <= cal["brier_before"]
    assert abs(apply_calibrator(cal, 0.95) - 0.5) < 0.05
    assert brier_score([(1.0, True), (0.0, False)]) == 0.0

    path = tmp_path / "cal.json"
    path.write_text(json.dumps(cal), encoding="utf-8")
    monkeypatch.setenv("DLPILOT_CALIBRATION", str(path))
    monkeypatch.setenv("DLPILOT_ESCALATE_BELOW", "0.7")
    from dlpilot.agents import grounding

    grounding._load.cache_clear()
    out = json.dumps({"decision": "allow", "rationale": "Hassas veri yok.", "citations": [], "confidence": 0.95})
    result = _run(ScriptedModel([out]))
    grounding._load.cache_clear()
    assert result.calibrated_confidence < 0.7 and result.decision == "escalate"
    assert "kalibre güven" in result.rationale
