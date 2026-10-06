from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str


@dataclass(frozen=True)
class ModelResponse:
    content: str
    provider: str
    model: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None


class ChatModel(Protocol):
    provider: str
    model: str

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700,
                 json_mode: bool = True) -> ModelResponse: ...
