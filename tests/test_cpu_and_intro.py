"""CPU decision engines (no Ollama) and the opening animation layer."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from dlpilot.agents.orchestrator import AgenticOrchestrator, AuditLogger
from dlpilot.api.server import DeterministicAPIDraftModel
from dlpilot.models.base import ChatMessage
from dlpilot.models.cpu_llm import CpuLLMChatModel, CpuModelUnavailable, FallbackChatModel, resolve_model
from dlpilot.policy.retriever import HybridPolicyRetriever
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Decision, Label

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def masker():
    return PresidioMasker(allow_fallback=True)


def _event(text, external=True):
    return ContentEvent(event_id="c-1", content=text, channel=Channel.EMAIL, sender="a@kurum.local",
                        recipient="b@disari.com", label=Label.SAFE, recipient_external=external,
                        expected_decision=Decision.ESCALATE)


def _orch(model, masker, tmp_path):
    return AgenticOrchestrator(model, HybridPolicyRetriever(), masker=masker,
                               audit_logger=AuditLogger(tmp_path / "a.jsonl", masker=masker), use_critic=False)


def test_cpu_sklearn_model_trains_and_decides(masker, tmp_path):
    from dlpilot.models.cpu_model import CpuDecisionModel, train

    rows = [json.loads(line) for line in (ROOT / "data" / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    small = [r for r in rows if r["split"] == "train"][:120] + [r for r in rows if r["split"] == "test"][:30]
    data = tmp_path / "events.jsonl"
    data.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in small), encoding="utf-8")
    report = train(data, tmp_path / "m.joblib", masker=masker)
    assert report["train"] == 120 and 0 <= report["test_accuracy"] <= 1
    model = CpuDecisionModel(tmp_path / "m.joblib", masker=masker)
    res = _orch(model, masker, tmp_path).run(_event("Müşteri TCKN: 10000000146"), write_audit=False)
    assert res.model_responses[0].provider == "cpu"
    assert res.decision == "quarantine"  # rule floors still apply on top of the learned draft
    out = json.loads(res.model_responses[0].content)
    assert set(out) == {"decision", "rationale", "citations", "confidence"} and 0 <= out["confidence"] <= 1


def test_cpu_llm_mock_backend_and_schema(masker, tmp_path):
    reply = {"decision": "mask", "rationale": "Kimlik numarası maskelenmeli. Dayanak: DLP-3.",
             "citations": ["DLP-3"], "confidence": 0.8}
    seen = []

    def fake(chat):
        seen.append(chat[-1]["content"])
        return json.dumps(reply, ensure_ascii=False)

    model = FallbackChatModel(CpuLLMChatModel(loader=lambda: ("fake", fake)), DeterministicAPIDraftModel())
    res = _orch(model, masker, tmp_path).run(_event("Müşteri TCKN: 10000000146", external=False), write_audit=False)
    assert res.decision == "mask" and res.model_responses[0].provider == "cpu_llm"
    assert "10000000146" not in seen[0]  # only the masked text reaches the model


def test_cpu_llm_falls_back_to_rules(masker, tmp_path, monkeypatch):
    broken = FallbackChatModel(CpuLLMChatModel(loader=lambda: ("fake", lambda chat: "bu json değil")),
                               DeterministicAPIDraftModel())
    resp = broken.generate([ChatMessage("user", json.dumps({"policy_chunks": []}))])
    assert "yerel kural motoru" in json.loads(resp.content)["rationale"] and "fallback" in resp.provider

    def missing():
        raise CpuModelUnavailable("model yok")

    absent = FallbackChatModel(CpuLLMChatModel(loader=missing), DeterministicAPIDraftModel())
    res = _orch(absent, masker, tmp_path).run(_event("Merhaba, toplantı yarın."), write_audit=False)
    assert res.decision == "allow" and res.error_code is None

    monkeypatch.setenv("DLPILOT_CPU_MODEL_PATH", str(tmp_path / "yok.gguf"))
    with pytest.raises(CpuModelUnavailable):
        resolve_model()


def test_factory_knows_cpu_providers():
    from dlpilot.models.factory import build_chat_model

    assert build_chat_model("cpu").provider == "cpu"
    assert build_chat_model("cpu-llm").provider == "cpu_llm"


def test_intro_layer_plays_once_with_skip():
    import base64
    import re

    from dlpilot.ui.intro import INTRO_FILE, _layer_html, intro_script

    assert INTRO_FILE.exists()
    html = _layer_html()
    assert "%T," not in html and "pointerdown" not in html  # one round, click does not restart
    assert "dpIntroClose" in html and "Geç'e" in html
    script = intro_script("n1")
    assert "Geç ⏭" in script and "Escape" in script and "16600" in script
    b64 = re.search(r'dpIntro\.toString\(\) \+ "\)\(" \+ JSON\.stringify\("([A-Za-z0-9+/=]+)"\)', script).group(1)
    assert base64.b64decode(b64).decode("utf-8") == html
    assert intro_script("a") != intro_script("b")  # replay remounts the component


def test_intro_can_be_turned_off(monkeypatch):
    from dlpilot.ui.intro import intro_enabled

    monkeypatch.setenv("DLPILOT_INTRO", "0")
    assert intro_enabled() is False
    monkeypatch.delenv("DLPILOT_INTRO")
    assert intro_enabled() is True


def test_fallback_on_wrong_schema_uses_the_event_payload():
    bad = FallbackChatModel(CpuLLMChatModel(loader=lambda: ("fake", lambda chat: '{"decision": "deny"}')),
                            DeterministicAPIDraftModel())
    payload = json.dumps({"detected_entity_types": ["TCKN"], "policy_chunks": [{"chunk_id": "DLP-2"}]})
    msgs = [ChatMessage("system", "s"), ChatMessage("user", payload), ChatMessage("assistant", "x"),
            ChatMessage("user", "Your previous answer was rejected: ...")]
    data = json.loads(bad.generate(msgs).content)
    assert "geçersiz karar" in data["rationale"] and data["citations"] == ["DLP-2"]  # saw the real payload


def test_cpu_model_missing_data_is_a_clear_error(tmp_path, monkeypatch):
    from dlpilot.models.cpu_model import CpuModelError, load

    monkeypatch.setenv("DLPILOT_CPU_TRAIN_DATA", str(tmp_path / "yok.jsonl"))
    with pytest.raises(CpuModelError):
        load(tmp_path / "m.joblib")
    with pytest.raises(CpuModelError):  # remembered, not retried
        load(tmp_path / "m.joblib")
