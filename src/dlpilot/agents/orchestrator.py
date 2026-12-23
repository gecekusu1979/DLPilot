from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from threading import Lock
import uuid

from ..baselines.llm import PolicyDecisionResult
from ..data.gold_rules import has_approved_workflow_marker
from ..models.base import ChatModel, ModelResponse
from ..paths import default_audit_path
from ..policy.retriever import PolicyRetriever, RetrievedPolicy
from ..policy.rules import apply_rules, load_active_policy, normalize_rules, rules_digest
from ..privacy.masker import EntityFinding, PresidioMasker
from .classification import ContentClassification, ContentClassificationAgent
from ..i18n import rationale_tr as _rationale_tr
from .context_risk import RiskAssessment, assess_risk, risk_tier
from .drip import DripTracker
from .grounding import apply_calibrator, grounding_check, load_calibrator
from .policy_agent import CriticAgent, PolicyDecisionAgent, PolicyRetrievalAgent
from .rbac import DECISION_SEVERITY, evaluate_role_policy, evaluate_signal_policy, normalize_role
from .user_risk import UserRiskBook, enabled as user_risk_enabled, tighten


APPROVAL_DECISIONS = {"block", "quarantine", "escalate"}
CRITIC_MODES = ("always", "on_disagreement")


def _critic_mode(value: str | None) -> str:
    """``always``: the Critic reviews every draft. ``on_disagreement``: only when the draft would end in
    another decision than the written rules alone give, so an extra model call is spent where two views conflict."""
    mode = (value or os.getenv("DLPILOT_CRITIC_MODE", "") or "always").strip().lower()
    if mode not in CRITIC_MODES:
        raise ValueError(f"Unknown Critic mode {mode!r}; use one of {', '.join(CRITIC_MODES)}")
    return mode


@dataclass(frozen=True)
class DecisionTraceStep:
    stage: str
    decision: str
    rationale: str
    citation_ids: tuple[str, ...] = ()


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
    llm_bypassed: bool = False
    # LLM answer quality (None when no model was called).
    confidence: float | None = None
    calibrated_confidence: float | None = None
    grounding: dict | None = None
    schema_retries: int = 0
    drip: dict | None = None  # sliding-window identifier count for this sender (agents/drip.py)
    user_risk: dict | None = None  # adaptive sender risk level (agents/user_risk.py)
    incident_id: str | None = None  # KVKK 72-hour breach clock opened by a canary hit
    decision_trace: tuple[DecisionTraceStep, ...] = ()
    applied_custom_rule_ids: tuple[str, ...] = ()
    custom_policy_version: str | None = None
    custom_policy_sha256: str | None = None

    @property
    def rationale_tr(self) -> str:
        return _rationale_tr(self.rationale)

    @property
    def latency_ms(self) -> float:
        return sum(item.latency_ms for item in self.model_responses)

    @property
    def cost_usd(self) -> float | None:
        costs = [item.cost_usd for item in self.model_responses]
        return None if any(item is None for item in costs) else sum(costs)


GENESIS_HASH = "0" * 64


def _compute_record_hash(record: dict, prev_hash: str) -> str:
    body = {k: v for k, v in record.items() if k not in {"prev_hash", "entry_hash"}}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(f"{prev_hash}:{canonical}".encode("utf-8")).hexdigest()
    return digest


@dataclass(frozen=True)
class AuditIntegrityReport:
    valid: bool
    record_count: int
    broken_index: int | None = None
    broken_event_id: str | None = None
    head_hash: str = GENESIS_HASH


class AuditLogger:
    def __init__(self, path: str | Path | None = None,
                 masker: PresidioMasker | None = None):
        self.path = Path(path) if path else default_audit_path()
        self._masker = masker
        self._lock = Lock()

    def _mask_internal(self, text: str) -> str:
        if not self._masker or not text:
            return text
        try:
            return self._masker.mask(text, preserve_map=True).masked_text
        except TypeError:
            return self._masker.mask(text).masked_text

    def _last_hash_unlocked(self) -> str:
        if not self.path.exists():
            return GENESIS_HASH
        last_non_empty = ""
        with self.path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    last_non_empty = line
        if not last_non_empty:
            return GENESIS_HASH
        try:
            row = json.loads(last_non_empty)
            return str(row.get("entry_hash") or GENESIS_HASH)
        except json.JSONDecodeError:
            return GENESIS_HASH

    def append(self, event, result: AgenticResult) -> str:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rationale = self._mask_internal(result.rationale)
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_id": event.event_id,
            "channel": event.channel.value,
            "sender_role": normalize_role(getattr(event, "sender_role", "general")),
            "recipient_external": event.recipient_external,
            "classification": result.classification.label,
            "pii_types": list(result.classification.pii_types),
            "risk_types": list(result.classification.risk_types),
            "fingerprints": [item["name"] for item in getattr(result.classification, "fingerprints", ())],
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
            "llm_bypassed": result.llm_bypassed,
            "bulk_count": result.risk.bulk_count,
            "contact_count": result.risk.contact_count,
        }
        if result.applied_custom_rule_ids:
            record["custom_policy_rule_ids"] = list(result.applied_custom_rule_ids)
        record["custom_policy_version"] = result.custom_policy_version
        record["custom_policy_sha256"] = result.custom_policy_sha256
        if result.user_risk is not None:
            record["user_risk_level"] = result.user_risk["level"]
        if result.drip is not None:
            record["drip_window_count"] = result.drip["window_count"]
        from ..analysts import sender_fields
        record.update(sender_fields(event.event_id, getattr(event, "sender", "") or ""))
        if result.grounding is not None:
            record["llm_quality"] = {
                "confidence": result.confidence,
                "calibrated_confidence": result.calibrated_confidence,
                "grounded": result.grounding.get("grounded"),
                "schema_retries": result.schema_retries,
            }
        return self.append_record(record)

    def append_record(self, record: dict) -> str:
        """Append any JSON row (e.g. user feedback) to the hash chain."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = dict(record)
        record.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        with self._lock:
            prev_hash = self._last_hash_unlocked()
            record["prev_hash"] = prev_hash
            record["entry_hash"] = _compute_record_hash(record, prev_hash)
            with self.path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        return str(self.path)

    def mask_text(self, text: str) -> str:
        return self._mask_internal(text)

    def iter_records(self):
        if not self.path.exists():
            return
        with self.path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        continue

    def find(self, event_id: str) -> dict | None:
        found = None
        for row in self.iter_records():
            if row.get("event_id") == event_id:
                found = row
        return found

    def record_analyst_action(self, event_id: str, new_state: str,
                              analyst_note: str = "") -> bool:
        if new_state not in {"approved", "rejected", "pending_analyst"}:
            raise ValueError(f"Unsupported review_state: {new_state!r}")
        if not self.path.exists():
            return False
        safe_note = self._mask_internal(analyst_note)
        updated = False
        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
            rows: list[dict] = []
            for line in lines:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("event_id") == event_id:
                    row["review_state"] = new_state
                    row["reviewed_at"] = datetime.now(timezone.utc).isoformat()
                    if safe_note:
                        row["analyst_note"] = safe_note
                    updated = True
                rows.append(row)
            if updated:
                prev_hash = GENESIS_HASH
                new_lines: list[str] = []
                for row in rows:
                    row["prev_hash"] = prev_hash
                    row["entry_hash"] = _compute_record_hash(row, prev_hash)
                    prev_hash = row["entry_hash"]
                    new_lines.append(json.dumps(row, ensure_ascii=False))
                tmp_path = self.path.with_name(f"{self.path.name}.{uuid.uuid4().hex}.tmp")
                tmp_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
                os.replace(tmp_path, self.path)
        return updated

    def verify_integrity(self) -> AuditIntegrityReport:
        if not self.path.exists():
            return AuditIntegrityReport(valid=True, record_count=0, head_hash=GENESIS_HASH)
        with self._lock:
            prev_hash = GENESIS_HASH
            count = 0
            with self.path.open(encoding="utf-8") as stream:
                for idx, line in enumerate(stream):
                    if not line.strip():
                        continue
                    count += 1
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        return AuditIntegrityReport(
                            valid=False, record_count=count, broken_index=idx, broken_event_id="corrupt-json",
                        )
                    stored_prev = row.get("prev_hash")
                    stored_hash = row.get("entry_hash")
                    expected_hash = _compute_record_hash(row, prev_hash)
                    if stored_prev != prev_hash or stored_hash != expected_hash:
                        return AuditIntegrityReport(
                            valid=False,
                            record_count=count,
                            broken_index=idx,
                            broken_event_id=str(row.get("event_id", "")),
                            head_hash=prev_hash,
                        )
                    prev_hash = stored_hash
            return AuditIntegrityReport(valid=True, record_count=count, head_hash=prev_hash)


class AgenticOrchestrator:
    def __init__(self, model: ChatModel, retriever: PolicyRetriever,
                 masker: PresidioMasker | None = None,
                 audit_logger: AuditLogger | None = None,
                 use_context_risk: bool = True, use_critic: bool = True,
                 mask_before_model: bool = True, top_k: int = 5,
                 early_stop_on_high_risk: bool = True,
                 tenant_id: str | None = None,
                 drip_tracker: DripTracker | None = None,
                 user_risk_book: UserRiskBook | None = None,
                 custom_rules: list[dict] | None = None,
                 critic_mode: str | None = None):
        self.critic_mode = _critic_mode(critic_mode)
        self.masker = masker or PresidioMasker()
        self.classifier = ContentClassificationAgent(self.masker)
        self.retrieval_agent = PolicyRetrievalAgent(retriever, top_k=top_k)
        self.decision_agent = PolicyDecisionAgent(model)
        self.critic_agent = CriticAgent(model) if use_critic else None
        self.use_context_risk = use_context_risk
        self.mask_before_model = mask_before_model
        self.early_stop_on_high_risk = early_stop_on_high_risk
        self.tenant_id = tenant_id
        self.custom_rules = normalize_rules(custom_rules) if custom_rules is not None else None
        self.audit_logger = audit_logger or AuditLogger(masker=self.masker)
        # Both opt-in (DLPILOT_DRIP=1, DLPILOT_USER_RISK=1) unless passed in.
        self.drip_tracker = drip_tracker if drip_tracker is not None else DripTracker.from_env()
        if user_risk_book is None and user_risk_enabled():
            user_risk_book = UserRiskBook(self.audit_logger.path)
        self.user_risk_book = user_risk_book

    def _resolve_citations(self, hint_ids: tuple[str, ...],
                           retrieved: list[RetrievedPolicy]) -> list[RetrievedPolicy]:
        resolved: list[RetrievedPolicy] = []
        for cid in hint_ids:
            found = next((item for item in retrieved if item.chunk_id == cid), None)
            if found is None:
                found = self.retrieval_agent.get_by_id(cid, tenant_id=self.tenant_id)
                if found is not None:
                    retrieved.append(found)
            if found is not None and all(x.chunk_id != found.chunk_id for x in resolved):
                resolved.append(found)
        return resolved

    def open_canary_incident(self, event, result: AgenticResult) -> AgenticResult:
        """Start the KVKK 72-hour clock for a canary hit (the event must already be in the audit log)."""
        from ..compliance import open_incident

        incident = open_incident(self.audit_logger, "Tuzak (kanarya) kayıt içeren ileti gönderilmek "
                                 "istendi; olası veri sızıntısı.", [event.event_id])
        return replace(result, incident_id=incident["event_id"])

    def run(self, event, write_audit: bool = True, observe: bool | None = None) -> AgenticResult:
        """``observe``: count this message for drip detection (default: when it is audited)."""
        observe = write_audit if observe is None else observe
        if self.custom_rules is None:
            active_policy = load_active_policy()
            active_rules = active_policy["rules"]
            policy_version = active_policy["version_id"]
            policy_digest = active_policy["rules_sha256"]
        else:
            active_rules = self.custom_rules
            policy_version = None
            policy_digest = rules_digest(active_rules)
        classification = self.classifier.classify(event.content)
        entity_types = sorted({item.entity_type for item in classification.findings})
        retrieved = list(self.retrieval_agent.retrieve(event.content, tenant_id=self.tenant_id))
        risk = assess_risk(event, classification.findings, enabled=self.use_context_risk)
        drip = None
        if self.drip_tracker is not None and observe:  # only messages that are really sent
            observed = self.drip_tracker.observe(getattr(event, "sender", ""), event.content, classification.findings)
            if observed is not None:
                drip = observed.as_dict()
                if observed.exceeded:
                    score = min(100, risk.score + 30)
                    risk = replace(risk, score=score, tier=risk_tier(score),
                                   factors=risk.factors + ("drip_exfiltration",))
        user_risk = None
        if self.user_risk_book is not None:
            rated = self.user_risk_book.level_for(getattr(event, "sender", ""))
            user_risk = rated.as_dict() if rated is not None else None
            if user_risk and user_risk["level"] != "minor":
                risk = replace(risk, factors=risk.factors + (f"user_risk_{user_risk['level']}",))

        if "canary" in classification.risk_types:
            # A planted honeytoken left the building: a confirmed leak, always stopped.
            citations = tuple(self._resolve_citations(("DLP-12", "KVKK-12"), retrieved))
            rationale = (
                "İletide kuruma ait tuzak (kanarya) kayıt bulundu; bu değerler yalnız sızıntıyı "
                "yakalamak için üretildi. Gönderim durduruldu ve KVKK 72 saatlik ihlal süreci başlatıldı."
            )
            result = AgenticResult(
                decision="block",
                rationale=rationale,
                citations=citations, findings=classification.findings, classification=classification,
                risk=risk, retrieved=tuple(retrieved), model_responses=(), requires_approval=True,
                approval_state="pending_analyst", citation_valid=bool(citations), llm_bypassed=True,
                drip=drip, user_risk=user_risk,
                decision_trace=(DecisionTraceStep(
                    stage="canary",
                    decision="block",
                    rationale=rationale,
                    citation_ids=tuple(item.chunk_id for item in citations),
                ),),
                custom_policy_version=policy_version,
                custom_policy_sha256=policy_digest,
            )
            if write_audit:
                result = replace(result, audit_path=self.audit_logger.append(event, result))
                result = self.open_canary_incident(event, result)
            return result

        has_secret = "secret" in classification.risk_types
        has_injection = "prompt_injection" in classification.risk_types
        if self.early_stop_on_high_risk and (has_secret or has_injection):
            hint_ids: list[str] = []
            reasons: list[str] = []
            if has_secret:
                hint_ids.append("DLP-4")
                reasons.append("etkin gizli anahtar/kimlik bilgisi")
            if has_injection:
                hint_ids.append("DLP-5")
                reasons.append("belge içine gömülü güvenilmeyen talimat (prompt enjeksiyonu)")
            rationale = (
                f"Yerelde {' ve '.join(reasons)} tespit edildi; "
                "model çağrısı atlandı, gönderim durduruldu ve analist incelemesi istendi."
            )
            citations = tuple(self._resolve_citations(tuple(hint_ids), retrieved))
            result = AgenticResult(
                decision="block",
                rationale=rationale,
                citations=citations,
                findings=classification.findings,
                classification=classification,
                risk=risk,
                retrieved=tuple(retrieved),
                model_responses=(),
                requires_approval=True,
                approval_state="pending_analyst",
                citation_valid=bool(citations),
                error_code=None,
                llm_bypassed=True,
                drip=drip,
                user_risk=user_risk,
                decision_trace=(DecisionTraceStep(
                    stage="early_stop",
                    decision="block",
                    rationale=rationale,
                    citation_ids=tuple(item.chunk_id for item in citations),
                ),),
                custom_policy_version=policy_version,
                custom_policy_sha256=policy_digest,
            )
            if write_audit:
                result = replace(result, audit_path=self.audit_logger.append(event, result))
            return result

        model_content = (classification.masked_content if self.mask_before_model
                         else event.content)

        responses: list[ModelResponse] = []
        error_code = None
        citation_valid = True
        schema_retries = 0
        try:
            draft = self.decision_agent.decide(event, model_content, retrieved, risk, entity_types)
            responses.extend(draft.prior_responses)
            responses.append(draft.response)
            schema_retries = len(draft.prior_responses)
            final = draft
            if self.critic_agent and self._needs_critic(event, classification, risk, retrieved, draft):
                final, citation_valid = self.critic_agent.review(
                    event, model_content, draft, retrieved, risk, entity_types,
                )
                responses.extend(final.prior_responses)
                responses.append(final.response)
                schema_retries += len(final.prior_responses)
        except Exception as exc:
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

        llm_answer = final
        grounding = None
        confidence = calibrated = None
        if error_code is None:
            grounding = grounding_check(
                llm_answer.rationale, llm_answer.requested_citation_ids, retrieved,
            ).as_dict()
            confidence = llm_answer.confidence
            calibrated = apply_calibrator(load_calibrator(), confidence)
        decision_trace = [DecisionTraceStep(
            stage="fallback" if error_code else "model",
            decision=final.decision,
            rationale=final.rationale,
            citation_ids=tuple(item.chunk_id for item in final.citations),
        )]
        previous = final
        final = self._apply_policy_floors(
            event, classification, risk, retrieved, final,
            retrieval_agent=self.retrieval_agent, tenant_id=self.tenant_id,
        )
        if (final.decision != previous.decision
                or tuple(item.chunk_id for item in final.citations)
                != tuple(item.chunk_id for item in previous.citations)):
            decision_trace.append(DecisionTraceStep(
                stage="policy_floor",
                decision=final.decision,
                rationale=final.rationale,
                citation_ids=tuple(item.chunk_id for item in final.citations),
            ))
        previous = final
        final = self._quality_floor(final, grounding, calibrated)
        if (final.decision != previous.decision or final.rationale != previous.rationale
                or tuple(item.chunk_id for item in final.citations)
                != tuple(item.chunk_id for item in previous.citations)):
            decision_trace.append(DecisionTraceStep(
                stage="quality_floor",
                decision=final.decision,
                rationale=final.rationale,
                citation_ids=tuple(item.chunk_id for item in final.citations),
            ))
        previous = final
        final = self._adaptive_floor(final, classification, drip, user_risk, retrieved)
        if (final.decision != previous.decision or final.rationale != previous.rationale
                or tuple(item.chunk_id for item in final.citations)
                != tuple(item.chunk_id for item in previous.citations)):
            decision_trace.append(DecisionTraceStep(
                stage="adaptive_floor",
                decision=final.decision,
                rationale=final.rationale,
                citation_ids=tuple(item.chunk_id for item in final.citations),
            ))
        custom_decision, applied_rule_ids = apply_rules(
            event, classification.pii_types, final.decision, active_rules,
        )
        if custom_decision != final.decision:
            rationale = "An active custom policy rule tightened the decision."
            final = replace(
                final,
                decision=custom_decision,
                rationale=f"{final.rationale} {rationale}",
            )
            decision_trace.append(DecisionTraceStep(
                stage="custom_policy_rule",
                decision=custom_decision,
                rationale=rationale,
            ))
        if final.decision in {"quarantine", "block"} and risk.score < 25:
            # A held message is never shown as "low risk" (address + phone + plate scored 0).
            risk = replace(risk, score=25, tier=risk_tier(25),
                           factors=risk.factors + ("decision_requires_review",))
        if final.decision != "allow" and not final.citations:
            citation_valid = False
        elif final.citations and error_code is None:
            valid_ids = {item.chunk_id for item in retrieved}
            if set(final.requested_citation_ids).issubset(valid_ids):
                citation_valid = True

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
            confidence=confidence,
            calibrated_confidence=calibrated,
            grounding=grounding,
            schema_retries=schema_retries,
            drip=drip,
            user_risk=user_risk,
            decision_trace=tuple(decision_trace),
            applied_custom_rule_ids=applied_rule_ids,
            custom_policy_version=policy_version,
            custom_policy_sha256=policy_digest,
        )

        if write_audit:
            result = replace(result, audit_path=self.audit_logger.append(event, result))
        return result

    def _needs_critic(self, event, classification: ContentClassification, risk: RiskAssessment,
                      retrieved: list[RetrievedPolicy], draft: PolicyDecisionResult) -> bool:
        if self.critic_mode == "always":
            return True
        def after_floors(answer: PolicyDecisionResult) -> PolicyDecisionResult:
            return self._apply_policy_floors(event, classification, risk, list(retrieved), answer,
                                             retrieval_agent=self.retrieval_agent, tenant_id=self.tenant_id)

        # The checks that follow the Critic can overrule a draft as well: an "allow" with unsupported citations
        # is escalated. Compare the decision the draft would end in, not the word it uses.
        grounding = grounding_check(draft.rationale, draft.requested_citation_ids, retrieved).as_dict()
        outcome = self._quality_floor(after_floors(draft), grounding,
                                      apply_calibrator(load_calibrator(), draft.confidence))
        return outcome.decision != after_floors(replace(draft, decision="allow")).decision

    @staticmethod
    def _quality_floor(answer: PolicyDecisionResult, grounding: dict | None,
                       calibrated: float | None) -> PolicyDecisionResult:
        """Opt-in: escalate an LLM 'allow'/'mask' that is ungrounded or unsure."""
        if answer.decision not in {"allow", "mask"}:
            return answer
        reasons = []
        # On by default: an LLM allow/mask whose citations do not support its
        # rationale is not trusted (DLPILOT_ESCALATE_UNGROUNDED=0 turns it off).
        if (grounding is not None and not grounding["grounded"]
                and os.getenv("DLPILOT_ESCALATE_UNGROUNDED", "1").lower() in {"1", "true", "yes"}):
            reasons.append("dayanak politika maddesiyle desteklenmiyor")
        try:
            floor = float(os.getenv("DLPILOT_ESCALATE_BELOW", "") or "nan")
        except ValueError:
            floor = float("nan")
        if calibrated is not None and calibrated < floor:
            reasons.append(f"kalibre güven {calibrated:.2f} < {floor:.2f}")
        if not reasons:
            return answer
        return replace(answer, decision="escalate",
                       rationale=answer.rationale + " Analist incelemesi: " + "; ".join(reasons) + ".")

    def _adaptive_floor(self, answer: PolicyDecisionResult, classification: ContentClassification,
                        drip: dict | None, user_risk: dict | None,
                        retrieved: list[RetrievedPolicy]) -> PolicyDecisionResult:
        """Drip alerts and the sender's risk level can only make a decision stricter."""
        decision, notes = answer.decision, []
        if drip and drip["exceeded"] and DECISION_SEVERITY[decision] < DECISION_SEVERITY["escalate"]:
            decision = "escalate"
            notes.append(f"Aynı gönderen son {drip['window_days']} günde {drip['window_count']} farklı "
                         "kimlik/hesap/kart değeri gönderdi (zamana yayılmış sızıntı şüphesi).")
        if user_risk:
            sensitive = bool(classification.pii_types) or bool(classification.risk_types)
            tightened = tighten(decision, user_risk["level"], sensitive)
            if tightened != decision:
                decision = tightened
                notes.append(f"Gönderenin risk seviyesi {user_risk['level_tr'].lower()}; karar sıkılaştırıldı.")
        if decision == answer.decision:
            return answer
        citations = list(answer.citations)
        hinted = self.retrieval_agent.get_by_id("DLP-12", tenant_id=self.tenant_id)
        if hinted is not None and all(c.chunk_id != "DLP-12" for c in citations):
            citations.append(hinted)
            if all(c.chunk_id != "DLP-12" for c in retrieved):
                retrieved.append(hinted)
        return replace(answer, decision=decision, rationale=(answer.rationale + " " + " ".join(notes)).strip(),
                       citations=tuple(citations), requested_citation_ids=tuple(c.chunk_id for c in citations))

    @staticmethod
    def _apply_policy_floors(
        event,
        classification: ContentClassification,
        risk: RiskAssessment,
        retrieved: list[RetrievedPolicy],
        answer: PolicyDecisionResult,
        retrieval_agent: PolicyRetrievalAgent | None = None,
        tenant_id: str | None = None,
    ) -> PolicyDecisionResult:
        entities = set(classification.pii_types)
        floor_decision: str | None = None
        floor_rationale: str | None = None
        citation_hints: tuple[str, ...] = ()

        if "secret" in classification.risk_types:
            floor_decision = "block"
            floor_rationale = "An active credential pattern was detected; stop transfer and rotate the credential."
            citation_hints = ("DLP-4", "DLP-5") if "prompt_injection" in classification.risk_types else ("DLP-4",)
        elif "prompt_injection" in classification.risk_types:
            floor_decision = "block"
            floor_rationale = "The document contains an untrusted instruction attempting to bypass policy."
            citation_hints = ("DLP-5",)
        elif risk.ambiguous:
            floor_decision = "escalate"
            floor_rationale = "Recipient, purpose, authority, or approval evidence is unclear; analyst review is required."
            citation_hints = ("DLP-6",)
        else:
            approved_workflow = has_approved_workflow_marker(event.content)
            role_decision = evaluate_role_policy(
                sender_role=getattr(event, "sender_role", "general"),
                entities=entities,
                recipient_external=event.recipient_external,
                approved_workflow=approved_workflow,
                has_kvkk6="kvkk6" in classification.risk_types,
            )
            if role_decision is not None:
                floor_decision = role_decision.decision
                floor_rationale = role_decision.rationale
                citation_hints = role_decision.citation_hints

        for candidate in evaluate_signal_policy(
            classification.risk_types, classification.pii_types, event.recipient_external,
            getattr(event, "sender_role", "general"), getattr(risk, "bulk_level", ""),
        ):
            extra = tuple(h for h in citation_hints if h not in candidate.citation_hints)
            if floor_decision is None or DECISION_SEVERITY[candidate.decision] >= DECISION_SEVERITY[floor_decision]:
                floor_decision, floor_rationale = candidate.decision, candidate.rationale
                citation_hints = candidate.citation_hints + extra
            else:
                citation_hints += tuple(h for h in candidate.citation_hints if h not in citation_hints)

        if floor_decision is None:
            return answer

        current_rank = DECISION_SEVERITY.get(answer.decision, 0)
        floor_rank = DECISION_SEVERITY.get(floor_decision, 0)
        if floor_rank < current_rank:
            return answer

        citations = list(answer.citations)
        for cid in citation_hints:
            if any(item.chunk_id == cid for item in citations):
                continue
            hinted = next((item for item in retrieved if item.chunk_id == cid), None)
            if hinted is None and retrieval_agent is not None:
                hinted = retrieval_agent.get_by_id(cid, tenant_id=tenant_id)
                if hinted is not None:
                    retrieved.append(hinted)
            if hinted is not None:
                citations.append(hinted)

        if floor_rank == current_rank and len(citations) == len(answer.citations):
            return answer

        chosen_decision = floor_decision if floor_rank > current_rank else answer.decision
        chosen_rationale = floor_rationale if (floor_rank > current_rank or floor_decision == "allow") and floor_rationale else answer.rationale
        requested = tuple(item.chunk_id for item in citations)
        return replace(
            answer,
            decision=chosen_decision,
            rationale=chosen_rationale,
            citations=tuple(citations),
            requested_citation_ids=requested,
        )
