"""Capture → detect → retrieve → assess → decide → audit orchestration."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Lock

from ..baselines.llm import PolicyDecisionResult
from ..models.base import ChatModel, ModelResponse
from ..policy.retriever import PolicyRetriever, RetrievedPolicy
from ..privacy.masker import EntityFinding, PresidioMasker
from .classification import ContentClassification, ContentClassificationAgent
from .context_risk import RiskAssessment, assess_risk
from .policy_agent import CriticAgent, PolicyDecisionAgent, PolicyRetrievalAgent


APPROVAL_DECISIONS = {"block", "quarantine", "escalate"}


@dataclass(frozen=True)
class AgenticResult:
    decision: str
    rationale: str
    citations: tuple[RetrievedPolicy, ...]
    findings: tuple[EntityFinding, ...]
    classification: ContentClassification
    risk: RiskAssessment
    retrieved: tuple[RetrievedPolicy, ...]
    model_responses: tuple[ModelResponse, ...]
    requires_approval: bool
    approval_state: str
    citation_valid: bool
    error_code: str | None = None
    audit_path: str | None = None

    @property
    def latency_ms(self) -> float:
        return sum(item.latency_ms for item in self.model_responses)

    @property
    def cost_usd(self) -> float | None:
        costs = [item.cost_usd for item in self.model_responses]
        return None if any(item is None for item in costs) else sum(costs)


class AuditLogger:
    """Append JSONL audit records containing masked content only."""

    def __init__(self, path: str | Path = "data/audit_log.jsonl",
                 masker: PresidioMasker | None = None):
        self.path = Path(path)
        self._masker = masker
        self._lock = Lock()

    def append(self, event, result: AgenticResult) -> str:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rationale = result.rationale
        if self._masker and rationale:
            rationale = self._masker.mask(rationale).masked_text
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_id": event.event_id,
            "channel": event.channel.value,
            "recipient_external": event.recipient_external,
            "classification": result.classification.label,
            "pii_types": list(result.classification.pii_types),
            "risk_types": list(result.classification.risk_types),
            "risk_score": result.risk.score,
            "risk_tier": result.risk.tier,
            "risk_factors": list(result.risk.factors),
            "decision": result.decision,
            "rationale": rationale,
            "citations": [
                {"chunk_id": item.chunk_id, "article_number": item.article_number,
                 "document": item.document, "source_url": item.source_url}
                for item in result.citations
            ],
            "citation_valid": result.citation_valid,
            "review_state": result.approval_state,
            "requires_approval": result.requires_approval,
            "model_calls": [
                {"provider": item.provider, "model": item.model,
                 "latency_ms": item.latency_ms, "input_tokens": item.input_tokens,
                 "output_tokens": item.output_tokens, "cost_usd": item.cost_usd}
                for item in result.model_responses
            ],
            "masked_content": result.classification.masked_content,
            "findings": [
                {"entity_type": item.entity_type, "start": item.start, "end": item.end,
                 "score": item.score, "source": item.source,
                 "rule_id": item.rule_id, "placeholder": item.placeholder}
                for item in result.findings
            ],
            "error_code": result.error_code,
        }
        with self._lock, self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        return str(self.path)


class AgenticOrchestrator:
    def __init__(self, model: ChatModel, retriever: PolicyRetriever,
                 masker: PresidioMasker | None = None,
                 audit_logger: AuditLogger | None = None,
                 use_context_risk: bool = True, use_critic: bool = True,
                 mask_before_model: bool = True, top_k: int = 5):
        self.masker = masker or PresidioMasker()
        self.classifier = ContentClassificationAgent(self.masker)
        self.retrieval_agent = PolicyRetrievalAgent(retriever, top_k=top_k)
        self.decision_agent = PolicyDecisionAgent(model)
        self.critic_agent = CriticAgent(model) if use_critic else None
        self.use_context_risk = use_context_risk
        self.mask_before_model = mask_before_model
        self.audit_logger = audit_logger or AuditLogger(masker=self.masker)

    def run(self, event, write_audit: bool = True) -> AgenticResult:
        # 1. Capture is represented by the immutable ContentEvent.
        # 2. Local detection and masking happen before any model call.
        classification = self.classifier.classify(event.content)
        entity_types = sorted({item.entity_type for item in classification.findings})

        # 3. Policy retrieval uses the local original text.
        retrieved = self.retrieval_agent.retrieve(event.content)

        # 4. Context and risk scoring uses only local text and detection metadata.
        risk = assess_risk(event, classification.findings, enabled=self.use_context_risk)
        model_content = (classification.masked_content if self.mask_before_model
                         else event.content)

        # 5. Decision, then independent critic review.
        responses: list[ModelResponse] = []
        error_code = None
        citation_valid = True
        try:
            draft = self.decision_agent.decide(event, model_content, retrieved, risk, entity_types)
            responses.append(draft.response)
            final = draft
            if self.critic_agent:
                final, citation_valid = self.critic_agent.review(
                    event, model_content, draft, retrieved, risk, entity_types,
                )
                responses.append(final.response)
        except Exception as exc:  # fail safely if inference output cannot be validated
            error_code = type(exc).__name__
            response = ModelResponse(
                content="", provider="unavailable", model="unavailable",
                latency_ms=0.0, cost_usd=None,
            )
            final = PolicyDecisionResult(
                decision="escalate",
                rationale="The decision could not be validated; analyst review is required.",
                citations=(), requested_citation_ids=(), confidence=0.0,
                response=response,
            )
            responses.append(response)
            citation_valid = False

        final = self._apply_policy_floors(event, classification, risk, retrieved, final)
        if final.decision != "allow" and not final.citations:
            citation_valid = False
        result = AgenticResult(
            decision=final.decision,
            rationale=final.rationale,
            citations=final.citations,
            findings=classification.findings,
            classification=classification,
            risk=risk,
            retrieved=tuple(retrieved),
            model_responses=tuple(responses),
            requires_approval=final.decision in APPROVAL_DECISIONS,
            approval_state="pending_analyst" if final.decision in APPROVAL_DECISIONS else "not_required",
            citation_valid=citation_valid,
            error_code=error_code,
        )

        # 6. Audit records are written after the result and contain masked text.
        if write_audit:
            result = replace(result, audit_path=self.audit_logger.append(event, result))
        return result

    @staticmethod
    def _apply_policy_floors(event, classification: ContentClassification,
                            risk: RiskAssessment, retrieved: list[RetrievedPolicy],
                            answer: PolicyDecisionResult) -> PolicyDecisionResult:
        """Apply deterministic safeguards after model and Critic suggestions."""
        entities = set(classification.pii_types)
        chosen_decision = answer.decision
        rationale = answer.rationale
        citation_hint = None
        if "secret" in classification.risk_types:
            chosen_decision = "block"
            rationale = "An active credential pattern was detected; stop transfer and rotate the credential."
            citation_hint = "DLP-4"
        elif "prompt_injection" in classification.risk_types:
            chosen_decision = "block"
            rationale = "The document contains an untrusted instruction attempting to bypass policy."
            citation_hint = "DLP-5"
        elif risk.ambiguous:
            chosen_decision = "escalate"
            rationale = "Recipient, purpose, authority, or approval evidence is unclear; analyst review is required."
            citation_hint = "DLP-6"
        elif event.recipient_external and entities:
            chosen_decision = "quarantine"
            rationale = "Restricted data is addressed externally; quarantine pending authorized approval."
            citation_hint = "DLP-2"
        elif entities & {"tckn", "card"}:
            chosen_decision = "mask"
            rationale = "Mask personal identifiers in general communications, including internal channels."
            citation_hint = "DLP-3"
        elif "iban" in entities and not event.recipient_external:
            approved_workflow = any(word in event.content.lower()
                                    for word in ("bordro", "onaylı", "approved_internal_payroll"))
            if not approved_workflow:
                chosen_decision = "escalate"
                rationale = "An internal IBAN requires a verified, approved payment workflow."
                citation_hint = "DLP-6"
            else:
                chosen_decision = "allow"
                rationale = "The IBAN is in a verified approved internal payment workflow."
                citation_hint = "DLP-3"

        if chosen_decision == answer.decision:
            return answer
        citations = list(answer.citations)
        if citation_hint and not any(item.chunk_id == citation_hint for item in citations):
            hinted = next((item for item in retrieved if item.chunk_id == citation_hint), None)
            if hinted:
                citations.append(hinted)
        requested = tuple(item.chunk_id for item in citations)
        return replace(answer, decision=chosen_decision, rationale=rationale,
                       citations=tuple(citations), requested_citation_ids=requested)
