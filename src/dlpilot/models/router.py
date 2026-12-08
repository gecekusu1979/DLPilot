from __future__ import annotations

import json

from .base import ChatMessage, ChatModel, ModelResponse


class HybridModelRouter:
    provider = "hybrid_router"

    def __init__(self, fast_local_model: ChatModel, strong_model: ChatModel | None = None,
                 escalation_risk_min: int = 25, escalation_risk_max: int = 79):
        self.fast_local_model = fast_local_model
        self.strong_model = strong_model
        self.escalation_risk_min = escalation_risk_min
        self.escalation_risk_max = escalation_risk_max
        self.model = f"router({fast_local_model.model}->{strong_model.model if strong_model else 'none'})"
        self.local_calls = 0
        self.strong_calls = 0
        self.last_route = "local"

    def _should_use_strong(self, messages: list[ChatMessage]) -> bool:
        if self.strong_model is None:
            return False
        if not messages:
            return False
        try:
            payload = json.loads(messages[-1].content)
        except Exception:
            return False
        risk = payload.get("risk_assessment") or payload.get("risk") or {}
        score = int(risk.get("score", 0) or 0)
        factors = set(risk.get("factors") or [])
        if "policy_context_ambiguous" in factors:
            return True
        if "kvkk6_special_category_data_detected" in factors:
            return True
        return self.escalation_risk_min <= score <= self.escalation_risk_max

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True) -> ModelResponse:
        if self._should_use_strong(messages) and self.strong_model is not None:
            self.strong_calls += 1
            self.last_route = "strong"
            return self.strong_model.generate(
                messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
            )
        self.local_calls += 1
        self.last_route = "local"
        return self.fast_local_model.generate(
            messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode,
        )

    def stats(self) -> dict:
        total = self.local_calls + self.strong_calls
        return {
            "local_calls": self.local_calls,
            "strong_calls": self.strong_calls,
            "total_calls": total,
            "strong_call_reduction_rate": (self.local_calls / total) if total else 0.0,
            "last_route": self.last_route,
        }
