from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum

class Channel(str, Enum):
    EMAIL = "email"
    FILE = "file"
    PASTE = "paste"
    CODE = "code"

class Label(str, Enum):
    SAFE = "safe"
    SENSITIVE = "sensitive"

class Decision(str, Enum):
    ALLOW = "allow"
    MASK = "mask"
    QUARANTINE = "quarantine"
    BLOCK = "block"
    ESCALATE = "escalate"

@dataclass
class ContentEvent:
    event_id: str
    content: str
    channel: Channel
    sender: str
    recipient: str
    label: Label
    pii_types: list[str] = field(default_factory=list)  # tckn, iban, card, secret
    recipient_external: bool = False
    expected_decision: Decision = Decision.ALLOW
    template_id: str = ""
    risk_types: list[str] = field(default_factory=list)  # e.g. prompt_injection
    pair_id: str | None = None  # matched counterfactual examples, when present
    expected_policy_chunks: list[str] = field(default_factory=list)
    pii_spans: list[dict[str, int | str]] = field(default_factory=list)
    sender_role: str = "general"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["channel"] = self.channel.value
        d["label"] = self.label.value
        d["expected_decision"] = self.expected_decision.value
        return d
