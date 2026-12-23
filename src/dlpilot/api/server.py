from __future__ import annotations

import base64
import binascii
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from ..agents.injection_detector import analyze_prompt_injection
from ..analysts import (
    AuthError, build_cases, case_update_row, login as analyst_login, require, reveal_sender, verify_token,
)
from ..agents.orchestrator import AgenticOrchestrator, AuditLogger
from ..agents.rbac import VALID_ROLES, normalize_role
from ..data.gold_rules import to_mvp_decision
from ..agents.recipient_check import check_recipients
from ..compliance import (
    assess_transfer, enforce_transfer, recipient_domain, incident_status, mark_notified, open_incident,
    register_transfer, transfer_register,
)
from ..export import send_webhook
from ..i18n import factors_tr, rationale_tr
from ..feedback import (
    FeedbackError, feedback_options, feedback_stats, record_false_positive, record_override,
)
from ..io.extractor import MAX_INPUT_BYTES, extract_bytes
from ..models.base import ChatMessage, ChatModel, ModelResponse
from ..models.factory import build_chat_model
from ..paths import default_audit_path
from ..policy.retriever import InMemoryPolicyRetriever, PolicyRetriever
from ..privacy.edm import edm_status
from ..privacy.masker import PresidioMasker
from ..privacy.pseudonymize import open_sealed, pseudonymize, seal_mapping
from ..privacy.secret_verify import verify_secrets
from ..privacy.rewriter import rewrite_for_privacy
from ..reporting import finding_summary
from ..schema import Channel, ContentEvent, Decision, Label


MAX_TEXT_CHARS = 200_000


class DeterministicAPIDraftModel:
    provider = "local_api"
    model = "deterministic-policy-engine"

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True) -> ModelResponse:
        try:
            payload = json.loads(messages[-1].content)
        except Exception:
            payload = {}
        chunks = payload.get("policy_chunks") or payload.get("retrieved_policy_chunks") or []
        top_ids = [item["chunk_id"] for item in chunks[:2] if "chunk_id" in item]
        entities = payload.get("detected_entity_types") or []
        risk = payload.get("risk_assessment") or payload.get("risk") or {}
        factors = set(risk.get("factors") or [])
        restricted = set(entities) & {
            "TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET",
            "HEALTH_DATA", "BIOMETRIC_DATA", "SENSITIVE_PERSONAL", "TR_ADDRESS",
        }
        decision = "escalate" if "policy_context_ambiguous" in factors else "allow"
        rationale = (
            "Hassas veri veya politika ihlali saptanmadı."
            if not restricted and decision == "allow"
            else "Yerel tespit, rol politikası ve getirilen mevzuat parçalarına göre karar üretildi."
        )
        cited = top_ids if (restricted or decision != "allow") else []
        if cited:
            # Name the chunks the decision rests on, so the grounding check can verify it.
            rationale += " Dayanak: " + ", ".join(cited) + "."
        return ModelResponse(
            content=json.dumps({
                "decision": decision,
                "rationale": rationale,
                "citations": top_ids if (restricted or decision != "allow") else [],
                "confidence": 0.9 if not restricted else 0.8,
            }, ensure_ascii=False),
            provider=self.provider,
            model=self.model,
            latency_ms=0.2,
            cost_usd=0.0,
        )


class MaskRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=MAX_TEXT_CHARS)
    mode: str = Field(default="placeholder", pattern="^(placeholder|abstract|hmac|partial)$")
    # Return the placeholder map encrypted (AES-GCM, DLPILOT_MAP_KEY) for /v1/unmask.
    seal_map: bool = Field(default=False)
    context: str = Field(default="", max_length=128)


class UnmaskRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=MAX_TEXT_CHARS)
    sealed_map: str = Field(..., min_length=10, max_length=MAX_TEXT_CHARS)
    context: str = Field(default="", max_length=128)
    repair_suffixes: bool = Field(default=True)


class InspectRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=MAX_TEXT_CHARS)
    channel: str = Field(default="email", max_length=32)
    sender: str = Field(default="api-client", max_length=256)
    sender_role: str = Field(default="general", max_length=32)
    recipient: str = Field(default="unspecified", max_length=256)
    recipient_external: bool = Field(default=True)
    tenant_id: str | None = Field(default=None, max_length=64)
    early_stop: bool = Field(default=True)
    write_audit: bool = Field(default=True)
    # "monitor" = shadow/simulation mode: the decision is computed and logged
    # but not enforced (enforced_decision is always "allow").
    mode: str = Field(default="enforce", pattern="^(enforce|monitor)$")


class InspectFileRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    data_base64: str = Field(..., min_length=1, max_length=MAX_INPUT_BYTES * 2)
    sender_role: str = Field(default="general", max_length=32)
    recipient: str = Field(default="", max_length=256)
    recipient_external: bool | None = Field(default=None)
    tenant_id: str | None = Field(default=None, max_length=64)
    early_stop: bool = Field(default=True)
    write_audit: bool = Field(default=True)
    mode: str = Field(default="enforce", pattern="^(enforce|monitor)$")


class ReviewRequest(BaseModel):
    review_state: str = Field(..., pattern="^(approved|rejected)$")
    analyst_note: str = Field(default="", max_length=2_000)


class OverrideRequest(BaseModel):
    justification: str = Field(..., min_length=1, max_length=2_000)
    user: str = Field(default="", max_length=256)


class FalsePositiveRequest(BaseModel):
    comment: str = Field(default="", max_length=2_000)
    user: str = Field(default="", max_length=256)
    entity_types: list[str] = Field(default_factory=list, max_length=50)
    rule_ids: list[str] = Field(default_factory=list, max_length=50)


class IncidentRequest(BaseModel):
    description: str = Field(..., min_length=5, max_length=2_000)
    event_ids: list[str] = Field(default_factory=list, max_length=500)
    discovered_at: str | None = Field(default=None, max_length=40)
    data_subjects: int | None = Field(default=None, ge=0)


class NotifyRequest(BaseModel):
    notified_at: str | None = Field(default=None, max_length=40)
    reference: str = Field(default="", max_length=256)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class AssignRequest(BaseModel):
    assignee: str = Field(default="", max_length=128)
    note: str = Field(default="", max_length=2_000)


class CloseRequest(BaseModel):
    resolution: str = Field(..., max_length=32)
    note: str = Field(default="", max_length=2_000)


class RevealRequest(BaseModel):
    reason: str = Field(..., min_length=15, max_length=2_000)


class SecretVerifyRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=MAX_TEXT_CHARS)
    event_id: str = Field(default="", max_length=128)


class BatchInspectRequest(BaseModel):
    items: list[InspectRequest] = Field(..., min_length=1, max_length=50)


def _detector_breakdown(result) -> dict:
    """Per-detector view of why a decision was taken (Lakera-style breakdown)."""
    findings = finding_summary(result.findings)
    by_source: Counter[str] = Counter()
    for item in result.findings:
        for source in item.source.split("+"):
            by_source[source] += 1
    return {
        "findings": findings,
        "by_detector": dict(sorted(by_source.items())),
        "by_confidence": dict(Counter(item["confidence"] for item in findings)),
        "prompt_injection": {
            "detected": result.risk.prompt_injection,
            "score": result.risk.injection_score,
            "classifier_score": result.risk.injection_classifier_score,
            "signals": list(result.risk.injection_signals),
            "channels": list(result.risk.injection_channels),
            "indirect": bool(result.risk.injection_channels)
            and "author" not in result.risk.injection_channels,
        },
        "llm_called": not result.llm_bypassed and bool(result.model_responses),
        "llm_quality": None if result.grounding is None else {
            "confidence": result.confidence,
            "calibrated_confidence": result.calibrated_confidence,
            "schema_retries": result.schema_retries,
            **result.grounding,
        },
    }


def create_app(
    audit_path: str | Path | None = None,
    retriever: PolicyRetriever | None = None,
    masker: PresidioMasker | None = None,
    model: ChatModel | None = None,
    api_key: str | None = None,
) -> FastAPI:
    configured_key = api_key if api_key is not None else os.getenv("DLPILOT_API_KEY", "")

    def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
        if not configured_key:
            return
        if not x_api_key or not hmac.compare_digest(x_api_key, configured_key):
            raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key header")

    api = FastAPI(title="DLPilot API", version="0.4.0")
    cors_origins = [o.strip() for o in os.getenv("DLPILOT_CORS_ORIGINS", "").split(",") if o.strip()]
    if cors_origins:
        # Opt-in, explicit origins only (e.g. the Outlook add-in host https://localhost:3000).
        # "*" is refused: the API returns masked content and accepts an API key header.
        from fastapi.middleware.cors import CORSMiddleware

        api.add_middleware(
            CORSMiddleware, allow_origins=[o for o in cors_origins if o != "*"], allow_credentials=False,
            allow_methods=["GET", "POST"], allow_headers=["Content-Type", "X-API-Key", "Authorization"],
        )

    def principal(authorization: str | None = Header(default=None),
                  x_api_key: str | None = Header(default=None)) -> dict:
        """Who is calling: a signed-in analyst (Bearer token) or the API key (service, admin)."""
        if authorization and authorization.lower().startswith("bearer "):
            try:
                return verify_token(authorization[7:].strip())
            except AuthError as exc:
                raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        if configured_key:
            if x_api_key and hmac.compare_digest(x_api_key, configured_key):
                return {"sub": "api-key", "role": "admin"}
            raise HTTPException(status_code=401, detail="Sign in or send X-API-Key")
        # Open development mode: readable and workable, but never admin.
        return {"sub": "anonymous", "role": "analyst"}

    def need(claims: dict, role: str) -> None:
        try:
            require(claims, role)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    local_masker = masker or PresidioMasker(allow_fallback=True)
    local_retriever = retriever or InMemoryPolicyRetriever()
    audit_path = Path(audit_path) if audit_path else default_audit_path()
    # Explicit model wins; else DLPILOT_MODEL_PROVIDER (ollama/cloud) enables a real
    # LLM with the critic; unset keeps the offline deterministic engine.
    env_provider = os.getenv("DLPILOT_MODEL_PROVIDER", "").strip()
    use_critic = model is None and bool(env_provider)
    if model is not None:
        local_model = model
    elif env_provider:
        local_model = build_chat_model(env_provider)
    else:
        local_model = DeterministicAPIDraftModel()
    audit_logger = AuditLogger(audit_path, masker=local_masker)
    from ..agents.drip import DripTracker
    from ..agents.user_risk import UserRiskBook, enabled as user_risk_enabled
    drip_tracker = DripTracker.from_env()  # opt-in: DLPILOT_DRIP=1
    user_risk_book = UserRiskBook(audit_path) if user_risk_enabled() else None  # DLPILOT_USER_RISK=1

    def _run_inspection(
        content: str,
        channel: Channel,
        sender: str,
        sender_role: str,
        recipient: str,
        recipient_external: bool,
        tenant_id: str | None,
        early_stop: bool,
        write_audit: bool,
        mode: str = "enforce",
    ) -> dict:
        event_id = f"api-{uuid.uuid4().hex[:12]}"
        role = normalize_role(sender_role)
        event = ContentEvent(
            event_id=event_id,
            content=content,
            channel=channel,
            sender=sender,
            recipient=recipient,
            label=Label.SAFE,
            recipient_external=recipient_external,
            expected_decision=Decision.ESCALATE,
            template_id="rest-api",
            sender_role=role,
        )
        orchestrator = AgenticOrchestrator(
            model=local_model,
            retriever=local_retriever,
            masker=local_masker,
            audit_logger=audit_logger,
            use_critic=use_critic,
            mask_before_model=True,
            early_stop_on_high_risk=early_stop,
            tenant_id=tenant_id,
            drip_tracker=drip_tracker,
            user_risk_book=user_risk_book,
        )
        monitor = mode == "monitor"
        # The audit row is written here, after every API-level check, so it
        # always records the decision that was actually returned.
        result = orchestrator.run(event, write_audit=False, observe=write_audit)
        transfer = assess_transfer(recipient, recipient_external, result.classification.pii_types)
        if (transfer.applies and not transfer.compliant and enforce_transfer()
                and result.decision in {"allow", "mask"}):
            # KVKK Art. 9: no valid basis for this cross-border transfer.
            result = replace(
                result, decision="escalate", requires_approval=True, approval_state="pending_analyst",
                rationale=result.rationale + f" KVKK md. 9: yurt dışı aktarım dayanağı yok ({transfer.reason}).",
            )
        if write_audit:
            logged = (replace(result, requires_approval=False, approval_state="monitor_only")
                      if monitor else result)  # monitor: logged for tuning, kept out of the queue
            result = replace(result, audit_path=audit_logger.append(event, logged))
            enforced = "allow" if monitor else result.decision
            register_transfer(audit_logger, event_id, enforced, transfer, monitor=monitor)
            if "canary" in result.classification.risk_types:
                result = orchestrator.open_canary_incident(event, result)  # a leak even in monitor mode
        safe_rationale = local_masker.mask(result.rationale, preserve_map=True).masked_text
        unverified = set()
        if result.grounding:
            unverified = set(result.grounding.get("unsupported_citations") or ()) | set(
                result.grounding.get("unknown_citations") or ())
        recipient_warnings = [
            item.as_dict() for item in check_recipients(recipient, content, result.classification.pii_types)
        ]
        send_webhook({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_id": event_id,
            "channel": channel.value,
            "sender_role": role,
            "recipient_external": recipient_external,
            "recipient_domain": recipient_domain(recipient),
            "recipient_warnings": [item["code"] for item in recipient_warnings],
            "classification": result.classification.label,
            "pii_types": list(result.classification.pii_types),
            "risk_types": list(result.classification.risk_types),
            "risk_score": result.risk.score,
            "risk_tier": result.risk.tier,
            "risk_factors": list(result.risk.factors),
            "decision": result.decision,
            "enforced_decision": "allow" if monitor else result.decision,
            "review_state": "monitor_only" if monitor else result.approval_state,
            "llm_bypassed": result.llm_bypassed,
            "custom_policy_version": result.custom_policy_version,
            "custom_policy_sha256": result.custom_policy_sha256,
            "findings": [{"entity_type": f.entity_type, "rule_id": f.rule_id} for f in result.findings],
            "custom_policy_rule_ids": list(result.applied_custom_rule_ids),
            "citations": [{"chunk_id": c.chunk_id} for c in result.citations],
        })
        return {
            "event_id": event_id,
            "sender_role": role,
            "mode": mode,
            # In monitor mode nothing is enforced: every field a gateway may act
            # on says "allow"; the would-be decision is only under "shadow".
            "decision": "allow" if monitor else result.decision,
            "enforced_decision": "allow" if monitor else result.decision,
            "mvp_decision": "allow" if monitor else to_mvp_decision(result.decision),
            "shadow": {
                "decision": result.decision,
                "mvp_decision": to_mvp_decision(result.decision),
            } if monitor else None,
            "llm_bypassed": result.llm_bypassed,
            "requires_approval": False if monitor else result.requires_approval,
            "approval_state": "monitor_only" if monitor else result.approval_state,
            "rationale": safe_rationale,
            "rationale_tr": rationale_tr(safe_rationale),
            "masked_content": result.classification.masked_content,
            "rewritten_content": rewrite_for_privacy(content, result.findings, mode="abstract"),
            "risk": {
                "score": result.risk.score,
                "tier": result.risk.tier,
                "factors": list(result.risk.factors),
                "factors_tr": factors_tr(result.risk.factors),
                "prompt_injection": result.risk.prompt_injection,
                "injection_signals": list(result.risk.injection_signals),
                "ambiguous": result.risk.ambiguous,
                "bulk_count": result.risk.bulk_count,
                "contact_count": result.risk.contact_count,
            },
            "user_risk": result.user_risk,
            "drip": result.drip,
            "incident_id": result.incident_id,
            "custom_policy_rule_ids": list(result.applied_custom_rule_ids),
            "custom_policy_version": result.custom_policy_version,
            "custom_policy_sha256": result.custom_policy_sha256,
            "citations": [
                {
                    "chunk_id": item.chunk_id,
                    "article_number": item.article_number,
                    "document": item.document,
                    "title": item.title,
                    "source_url": item.source_url,
                    "text_tr": item.text_tr or None,
                    # False when the LLM cited it but its rationale does not rest on it (grounding check).
                    "verified": item.chunk_id not in unverified,
                }
                for item in result.citations
            ],
            "citation_valid": result.citation_valid,
            "latency_ms": result.latency_ms,
            "detectors": _detector_breakdown(result),
            # Policy tip: what the end user may do about this decision.
            "kvkk_transfer": transfer.as_dict(),
            "recipient_warnings": recipient_warnings,
            "user_actions": feedback_options(
                result.decision, result.classification.risk_types, monitor=monitor,
            ).as_dict(),
        }

    @api.get("/health")
    def health():
        return {
            "status": "ok",
            "auth_required": bool(configured_key),
            "presidio_available": local_masker.presidio_available,
            "person_recognition_enabled": local_masker.person_recognition_enabled,
            "supported_roles": list(VALID_ROLES),
            "supported_channels": [item.value for item in Channel],
            "edm": edm_status()["state"],
        }

    @api.post("/v1/mask", dependencies=[Depends(verify_api_key)])
    def mask_endpoint(req: MaskRequest):
        masked = local_masker.mask(req.content, preserve_map=True)
        mapping = masked.mapping
        suffixes = masked.original_suffixes
        if req.mode == "abstract":
            output_text, mapping = rewrite_for_privacy(req.content, masked.findings, mode="abstract"), {}
        elif req.mode in {"hmac", "partial"}:
            output_text, mapping = pseudonymize(req.content, masked.findings, style=req.mode)
        else:
            output_text = masked.masked_text
        sealed = None
        if req.seal_map:
            try:
                sealed = seal_mapping(mapping, context=req.context,
                                      suffixes=suffixes if req.mode == "placeholder" else None)
            except (ValueError, RuntimeError) as exc:
                raise HTTPException(status_code=501, detail=str(exc)) from exc
        injection = analyze_prompt_injection(req.content)
        return {
            "mode": req.mode,
            "masked_content": output_text,
            "sealed_map": sealed,
            "findings": finding_summary(masked.findings),
            "prompt_injection": {
                "detected": injection.detected,
                "score": injection.score,
                "signals": list(injection.matched_signals),
                "channels": list(injection.channels),
                "indirect": injection.indirect,
            },
        }

    @api.post("/v1/unmask", dependencies=[Depends(verify_api_key)])
    def unmask_endpoint(req: UnmaskRequest):
        """Restore placeholders (e.g. in an LLM answer) from a sealed map."""
        if not configured_key:
            # Returns raw PII: never on an unauthenticated server.
            raise HTTPException(status_code=403, detail="/v1/unmask requires DLPILOT_API_KEY to be set")
        try:
            mapping, suffixes = open_sealed(req.sealed_map, context=req.context)
        except RuntimeError as exc:
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        restored = local_masker.restore(req.content, mapping, repair_suffixes=req.repair_suffixes,
                                        original_suffixes=suffixes)
        return {"content": restored, "restored": sum(1 for key in mapping if key in req.content)}

    @api.post("/v1/inspect", dependencies=[Depends(verify_api_key)])
    def inspect_endpoint(req: InspectRequest):
        try:
            channel = Channel(req.channel)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Unsupported channel: {req.channel}") from exc

        return _run_inspection(
            content=req.content,
            channel=channel,
            sender=req.sender,
            sender_role=req.sender_role,
            recipient=req.recipient,
            recipient_external=req.recipient_external,
            tenant_id=req.tenant_id,
            early_stop=req.early_stop,
            write_audit=req.write_audit,
            mode=req.mode,
        )

    @api.post("/v1/inspect-file", dependencies=[Depends(verify_api_key)])
    def inspect_file_endpoint(req: InspectFileRequest):
        try:
            raw_bytes = base64.b64decode(req.data_base64, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(status_code=422, detail="Invalid base64 payload") from exc
        try:
            doc = extract_bytes(raw_bytes, req.filename)
        except ValueError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        if not doc.text.strip():
            raise HTTPException(status_code=422, detail="Extracted document text is empty")
        # (An encrypted/unreadable file is not empty: the extractor writes an
        # UNSCANNABLE_ATTACHMENT marker, so it is decided on, not rejected.)
        external = (
            req.recipient_external
            if req.recipient_external is not None
            else (doc.recipient_external if doc.recipient_external is not None else True)
        )
        res = _run_inspection(
            content=doc.text[:MAX_TEXT_CHARS],
            channel=doc.channel,
            sender=doc.sender or "file-upload",
            sender_role=req.sender_role,
            recipient=req.recipient or doc.recipient or "unspecified",
            recipient_external=external,
            tenant_id=req.tenant_id,
            early_stop=req.early_stop,
            write_audit=req.write_audit,
            mode=req.mode,
        )
        res["filename"] = doc.filename
        res["attachments"] = list(doc.attachments)
        res["sensitivity_label"] = doc.sensitivity_label
        res["unscannable"] = list(doc.unscannable)
        return res

    @api.get("/v1/queue", dependencies=[Depends(verify_api_key)])
    def queue_endpoint(limit: int = Query(default=50, ge=1, le=500)):
        effective_limit = limit if isinstance(limit, int) else 50
        log_file = Path(audit_path)
        if not log_file.exists():
            return {"pending": [], "total_pending": 0}
        pending = []
        with log_file.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("review_state") == "pending_analyst":
                    pending.append(row)
        total = len(pending)
        return {"pending": list(reversed(pending[-effective_limit:])), "total_pending": total}

    @api.post("/v1/queue/{event_id}/review", dependencies=[Depends(verify_api_key)])
    def review_endpoint(event_id: str, req: ReviewRequest):
        ok = audit_logger.record_analyst_action(event_id, req.review_state, req.analyst_note)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Event {event_id} not found in audit log")
        return {"event_id": event_id, "review_state": req.review_state, "updated": True}

    @api.post("/v1/events/{event_id}/override", dependencies=[Depends(verify_api_key)])
    def override_endpoint(event_id: str, req: OverrideRequest):
        try:
            row = record_override(audit_logger, event_id, req.justification, req.user)
        except FeedbackError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"event_id": event_id, "override_id": row["event_id"],
                "enforced_decision": "allow", "review_state": row["review_state"]}

    @api.post("/v1/events/{event_id}/false-positive", dependencies=[Depends(verify_api_key)])
    def false_positive_endpoint(event_id: str, req: FalsePositiveRequest):
        try:
            row = record_false_positive(audit_logger, event_id, req.comment, req.user,
                                        req.entity_types, req.rule_ids)
        except FeedbackError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {"event_id": event_id, "report_id": row["event_id"],
                "reported_findings": row["reported_findings"], "review_state": row["review_state"]}

    @api.get("/v1/kvkk/transfers", dependencies=[Depends(verify_api_key)])
    def transfers_endpoint(since: str | None = Query(default=None, max_length=40)):
        rows = transfer_register(audit_logger.iter_records(), since)
        return {"transfers": rows, "total": len(rows),
                "non_compliant": sum(1 for row in rows if not row["compliant"])}

    @api.post("/v1/kvkk/incidents", dependencies=[Depends(verify_api_key)])
    def open_incident_endpoint(req: IncidentRequest):
        try:
            row = open_incident(audit_logger, req.description, req.event_ids, req.discovered_at, req.data_subjects)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"incident_id": row["event_id"], "deadline": row["deadline"], "categories": row["categories"]}

    @api.post("/v1/kvkk/incidents/{incident_id}/notified", dependencies=[Depends(verify_api_key)])
    def notify_incident_endpoint(incident_id: str, req: NotifyRequest):
        try:
            mark_notified(audit_logger, incident_id, req.notified_at, req.reference)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return next(item for item in incident_status(audit_logger.iter_records())
                    if item["incident_id"] == incident_id)

    @api.get("/v1/kvkk/incidents", dependencies=[Depends(verify_api_key)])
    def incidents_endpoint():
        return {"incidents": incident_status(audit_logger.iter_records())}

    @api.get("/v1/feedback/stats", dependencies=[Depends(verify_api_key)])
    def feedback_stats_endpoint():
        return feedback_stats(audit_logger.iter_records())

    @api.post("/v1/inspect-batch", dependencies=[Depends(verify_api_key)])
    def inspect_batch_endpoint(req: BatchInspectRequest):
        results = []
        counts = {"allow": 0, "mask": 0, "block": 0, "early_stopped": 0}
        for item in req.items:
            try:
                channel = Channel(item.channel)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=f"Unsupported channel: {item.channel}") from exc
            out = _run_inspection(
                content=item.content,
                channel=channel,
                sender=item.sender,
                sender_role=item.sender_role,
                recipient=item.recipient,
                recipient_external=item.recipient_external,
                tenant_id=item.tenant_id,
                early_stop=item.early_stop,
                write_audit=item.write_audit,
                mode=item.mode,
            )
            results.append(out)
            counts[out["mvp_decision"]] = counts.get(out["mvp_decision"], 0) + 1
            if out["llm_bypassed"]:
                counts["early_stopped"] += 1
        return {"summary": counts, "results": results}

    @api.post("/v1/auth/login")
    def login_endpoint(req: LoginRequest):
        try:
            return analyst_login(req.username, req.password)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    def _case_or_404(event_id: str) -> dict:
        row = audit_logger.find(event_id)
        if row is None or row.get("record_type"):
            raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
        return row

    @api.get("/v1/cases")
    def cases_endpoint(state: str | None = Query(default=None, pattern="^(new|assigned|closed)$"),
                       limit: int = Query(default=100, ge=1, le=1000), claims: dict = Depends(principal)):
        need(claims, "viewer")
        all_cases = build_cases(audit_logger.iter_records())
        counts = Counter(c["case_state"] for c in all_cases)
        cases = [c for c in all_cases if c["case_state"] == state] if state else all_cases
        return {"cases": cases[:limit], "counts": dict(counts), "viewer": claims["sub"]}

    @api.post("/v1/cases/{event_id}/assign")
    def assign_endpoint(event_id: str, req: AssignRequest, claims: dict = Depends(principal)):
        need(claims, "analyst")
        row = _case_or_404(event_id)
        update = case_update_row(row, claims["sub"], "assigned", assignee=req.assignee or claims["sub"],
                                 note=audit_logger.mask_text(req.note) if req.note else "")
        audit_logger.append_record(update)
        return {"event_id": event_id, "case_state": "assigned", "assignee": update["assignee"]}

    @api.post("/v1/cases/{event_id}/close")
    def close_endpoint(event_id: str, req: CloseRequest, claims: dict = Depends(principal)):
        need(claims, "analyst")
        row = _case_or_404(event_id)
        try:
            update = case_update_row(row, claims["sub"], "closed", resolution=req.resolution,
                                     note=audit_logger.mask_text(req.note) if req.note else "")
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        audit_logger.append_record(update)
        return {"event_id": event_id, "case_state": "closed", "resolution": req.resolution}

    @api.post("/v1/cases/{event_id}/reveal")
    def reveal_endpoint(event_id: str, req: RevealRequest, claims: dict = Depends(principal)):
        need(claims, "admin")
        row = _case_or_404(event_id)
        try:
            sender = reveal_sender(row)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=409, detail="Gönderen kaydı açılamadı (anahtar değişmiş olabilir)") from exc
        audit_logger.append_record({
            "event_id": f"{event_id}:reveal-{uuid.uuid4().hex[:8]}", "record_type": "identity_reveal",
            "parent_event_id": event_id, "actor": claims["sub"], "reason": audit_logger.mask_text(req.reason),
            "decision": row.get("decision"),
        })
        return {"event_id": event_id, "sender": sender}

    @api.post("/v1/secrets/verify")
    def secret_verify_endpoint(req: SecretVerifyRequest, claims: dict = Depends(principal)):
        need(claims, "admin")
        result = verify_secrets(req.content).as_dict()
        if result["status"] == "checked":
            audit_logger.append_record({
                "event_id": f"{req.event_id or 'adhoc'}:verify-{uuid.uuid4().hex[:8]}",
                "record_type": "secret_verification", "parent_event_id": req.event_id or None,
                "actor": claims["sub"], "verified_live": result["verified_live"],
                "detectors": sorted({f["detector"] for f in result["findings"]}),
            })
        return result

    @api.get("/v1/audit/verify", dependencies=[Depends(verify_api_key)])
    def verify_audit_endpoint():
        report = audit_logger.verify_integrity()
        return {
            "valid": report.valid,
            "record_count": report.record_count,
            "broken_index": report.broken_index,
            "broken_event_id": report.broken_event_id,
            "head_hash": report.head_hash,
        }

    return api


_app: FastAPI | None = None


def __getattr__(name: str):
    # Build the ASGI app lazily so importing helpers from this module (e.g. the CLI)
    # does not load Presidio/spaCy. `uvicorn dlpilot.api.server:app` still works.
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
