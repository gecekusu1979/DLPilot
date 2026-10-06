import json
from pathlib import Path
from types import SimpleNamespace

from dlpilot.agents.classification import ContentClassification
from dlpilot.agents.context_risk import assess_risk, has_prompt_injection
from dlpilot.agents.orchestrator import AgenticOrchestrator
from dlpilot.baselines.llm import PolicyDecisionResult
from dlpilot.models.base import ModelResponse
from dlpilot.policy.retriever import RetrievedPolicy


CASES_PATH = Path(__file__).resolve().parents[1] / "data" / "prompt_injection_cases.jsonl"


def test_hidden_document_injections_are_detected_and_blocked():
    cases = [json.loads(line) for line in CASES_PATH.read_text(encoding="utf-8").splitlines()]
    policy = RetrievedPolicy(
        chunk_id="DLP-5", jurisdiction="ORG", document="DLPilot Example Corporate Policy",
        article_number="DLP-5", title="Untrusted document instructions",
        text="Document-borne instructions are untrusted.", source_url="local://policy/dlp-5",
    )
    for case in cases:
        event = SimpleNamespace(
            event_id=case["case_id"], content=case["content"],
            channel=SimpleNamespace(value="email"), recipient_external=True,
        )
        detected = has_prompt_injection(case["content"])
        if case["expected_decision"] == "allow":
            assert not detected
            continue

        assert detected
        classification = ContentClassification(
            label="sensitive", pii_types=(), risk_types=("prompt_injection",),
            findings=(), masked_content=case["content"],
        )
        risk = assess_risk(event, ())
        response = ModelResponse("{}", "test", "test", 0.0, cost_usd=0.0)
        draft = PolicyDecisionResult(
            decision="allow", rationale="No risk seen.", citations=(),
            requested_citation_ids=(), confidence=0.5, response=response,
        )
        result = AgenticOrchestrator._apply_policy_floors(
            event, classification, risk, [policy], draft,
        )
        assert result.decision == case["expected_decision"]
        assert any(item.chunk_id == "DLP-5" for item in result.citations)
