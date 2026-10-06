from __future__ import annotations

import os

from .base import ChatModel
from .providers import OllamaChatModel, OpenAICompatibleChatModel


def build_chat_model(provider: str | None = None) -> ChatModel:
    selected = (provider or os.getenv("DLPILOT_MODEL_PROVIDER", "ollama")).lower()
    if selected == "ollama":
        return OllamaChatModel()
    if selected in {"cloud", "openai", "openai_compatible"}:
        input_price = os.getenv("DLPILOT_CLOUD_INPUT_PER_1K")
        output_price = os.getenv("DLPILOT_CLOUD_OUTPUT_PER_1K")
        return OpenAICompatibleChatModel(
            input_price_per_1k=float(input_price) if input_price else None,
            output_price_per_1k=float(output_price) if output_price else None,
        )
    raise ValueError("DLPILOT_MODEL_PROVIDER must be 'ollama' or 'cloud'.")
