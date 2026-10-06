"""Provider-neutral chat model interface and local/cloud adapters."""

from .base import ChatMessage, ChatModel, ModelResponse
from .factory import build_chat_model

__all__ = ["ChatMessage", "ChatModel", "ModelResponse", "build_chat_model"]
