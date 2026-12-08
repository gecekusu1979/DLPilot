"""GenAI prompt and agent tool-call screening as a LiteLLM proxy guardrail.

Employees' prompts to external LLMs (and the tool results an agent feeds
back in) go through DLPilot before they leave. Register it in the LiteLLM
proxy ``config.yaml``::

    guardrails:
      - guardrail_name: "dlpilot"
        litellm_params:
          guardrail: dlpilot_litellm.DLPilotGuardrail
          mode: "pre_call"

where ``dlpilot_litellm.py`` next to the config contains
``from dlpilot.integrations.litellm_guardrail import DLPilotGuardrail``.

Per message (user, system, tool results and assistant tool-call arguments):

* ``allow``: sent unchanged.
* ``mask``: the text is replaced by DLPilot's masked text.
* ``escalate``: blocked by default (``DLPILOT_GUARD_ESCALATE=mask`` masks instead).
* ``quarantine`` / ``block``: the request is refused with the policy reason.

The LLM is treated as an external recipient unless ``DLPILOT_LLM_INTERNAL=1``
(an on-premises model). Placeholders are not restored in the model's answer.
The screening logic (``screen_messages``) does not need LiteLLM installed.
"""
from __future__ import annotations

import copy
import json
import os

from .client import default_inspector, strictest

try:  # LiteLLM is optional; the class still works as a plain object for tests.
    from litellm.integrations.custom_guardrail import CustomGuardrail as _Base
except Exception:  # pragma: no cover - depends on the environment
    _Base = object

SCREENED_ROLES = {"user", "system", "tool", "function", "developer"}


class GuardrailBlocked(ValueError):
    def __init__(self, decision: str, event_ids: list[str], reasons: list[str]):
        self.decision = decision
        self.event_ids = event_ids
        self.reasons = reasons
        super().__init__(
            f"DLPilot: istem politika gereği gönderilmedi ({decision}). "
            f"Olay: {', '.join(event_ids) or '-'}. {' '.join(reasons)}".strip()
        )


def _texts(message: dict):
    """Yield (setter, text) pairs for every screened text inside one chat message."""
    role = message.get("role")
    content = message.get("content")
    if role in SCREENED_ROLES:
        if isinstance(content, str):
            yield (lambda value, m=message: m.__setitem__("content", value)), content
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    yield (lambda value, p=part: p.__setitem__("text", value)), part["text"]
    for call in message.get("tool_calls") or []:
        fn = call.get("function") if isinstance(call, dict) else None
        if isinstance(fn, dict) and isinstance(fn.get("arguments"), str):
            yield (lambda value, f=fn: f.__setitem__("arguments", value)), fn["arguments"]


def screen_messages(messages: list[dict], inspector=None, *, model: str = "", sender: str = "llm-user",
                    sender_role: str = "general", mode: str | None = None) -> tuple[list[dict], dict]:
    """Return (possibly masked copy of messages, verdict). Raises ``GuardrailBlocked``."""
    inspector = inspector or default_inspector()
    mode = mode or os.getenv("DLPILOT_GUARD_MODE", "enforce")
    escalate_as = os.getenv("DLPILOT_GUARD_ESCALATE", "block").strip().lower()
    external = os.getenv("DLPILOT_LLM_INTERNAL", "").strip().lower() not in {"1", "true", "yes"}
    out = copy.deepcopy(messages)
    decisions, event_ids, reasons, masked = [], [], [], 0
    for message in out:
        if not isinstance(message, dict):
            continue
        for setter, text in list(_texts(message)):
            if not text.strip():
                continue
            res = inspector.inspect({
                "content": text[:200_000], "channel": "paste", "sender": sender[:256],
                "sender_role": sender_role, "recipient": f"llm:{model}"[:256],
                "recipient_external": external, "mode": mode,
            })
            decision = res["decision"]
            event_ids.append(res["event_id"])
            if decision == "escalate" and escalate_as in {"mask", "allow"}:
                decision = escalate_as
            if decision == "mask":
                setter(res.get("masked_content") or text)
                masked += 1
            elif decision != "allow":
                reasons.append(res.get("rationale", ""))
            decisions.append(decision)
    verdict = {"decision": strictest(decisions), "event_ids": event_ids, "masked_texts": masked}
    if verdict["decision"] not in {"allow", "mask"}:
        raise GuardrailBlocked(verdict["decision"], event_ids, [r for r in reasons if r][:1])
    return out, verdict


class DLPilotGuardrail(_Base):
    """LiteLLM ``pre_call`` guardrail; see the module docstring for registration."""

    def __init__(self, inspector=None, **kwargs):
        if _Base is not object:
            super().__init__(**kwargs)
        self.inspector = inspector

    async def async_pre_call_hook(self, user_api_key_dict, cache, data: dict, call_type):
        import asyncio
        messages = data.get("messages")
        if not isinstance(messages, list):
            return data
        user = getattr(user_api_key_dict, "user_id", None) or "llm-user"
        new_messages, verdict = await asyncio.to_thread(
            screen_messages, messages, self.inspector or default_inspector(),
            model=str(data.get("model", "")), sender=str(user),
        )
        data["messages"] = new_messages
        metadata = data.setdefault("metadata", {})
        if isinstance(metadata, dict):
            metadata["dlpilot"] = json.loads(json.dumps(verdict))
        return data
