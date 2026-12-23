from __future__ import annotations

import json
import os
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .base import ChatMessage, ModelResponse


def _validate_http_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Unsupported or unsafe model endpoint URL: {url!r}")
    return cleaned


class OllamaChatModel:
    provider = "ollama"

    def __init__(self, model: str | None = None, base_url: str | None = None,
                 timeout_s: float | None = None):
        self.model = model or os.getenv("DLPILOT_OLLAMA_MODEL", "gemma4")
        self.base_url = _validate_http_url(
            # 127.0.0.1, not localhost: Windows tries IPv6 first and loses about two seconds per call.
            base_url or os.getenv("DLPILOT_OLLAMA_URL", "http://127.0.0.1:11434")
        )
        self.timeout_s = timeout_s if timeout_s is not None else float(
            os.getenv("DLPILOT_OLLAMA_TIMEOUT_S", "120"))
        # Reasoning models spend num_predict on hidden thinking and may return an
        # empty answer; DLPILOT_OLLAMA_THINK=0 turns thinking off, unset sends nothing.
        think = os.getenv("DLPILOT_OLLAMA_THINK", "").strip().lower()
        self.think = None if not think else think in {"1", "true", "yes"}

    def describe(self) -> dict:
        """Version facts for a result file: server version, model digest, quantisation."""
        info: dict = {"model": self.model, "think": self.think}
        try:
            with urlopen(_validate_http_url(f"{self.base_url}/api/version"), timeout=10) as response:
                info["ollama_version"] = json.loads(response.read().decode("utf-8")).get("version")
            with urlopen(_validate_http_url(f"{self.base_url}/api/tags"), timeout=10) as response:
                tags = json.loads(response.read().decode("utf-8")).get("models", [])
        except (HTTPError, URLError, TimeoutError, ValueError):
            return info
        wanted = {self.model, f"{self.model}:latest"}
        found = next((item for item in tags if item.get("name") in wanted), None)
        if found:
            details = found.get("details") or {}
            info.update({"digest": found.get("digest"), "size_bytes": found.get("size"),
                         "parameter_size": details.get("parameter_size"),
                         "quantization": details.get("quantization_level")})
        return info

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True) -> ModelResponse:
        body = {
            "model": self.model,
            "messages": [{"role": msg.role, "content": msg.content} for msg in messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if self.think is not None:
            body["think"] = self.think
        if json_mode:
            body["format"] = "json"
        return self._post(body)

    def _post(self, body: dict) -> ModelResponse:
        endpoint = _validate_http_url(f"{self.base_url}/api/chat")
        payload = json.dumps(body).encode("utf-8")
        request = Request(
            endpoint, data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        started = perf_counter()
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as exc:
            code = getattr(exc, "code", "unavailable")
            raise RuntimeError(f"Ollama request failed ({code}); verify the local server and model.") from None
        latency_ms = (perf_counter() - started) * 1000
        return ModelResponse(
            content=str(result.get("message", {}).get("content", "")),
            provider=self.provider,
            model=str(result.get("model", self.model)),
            latency_ms=latency_ms,
            input_tokens=result.get("prompt_eval_count"),
            output_tokens=result.get("eval_count"),
            cost_usd=0.0,
        )


class OpenAICompatibleChatModel:
    provider = "openai_compatible"

    def __init__(self, api_key: str | None = None, model: str | None = None,
                 base_url: str | None = None, timeout_s: float = 120.0,
                 input_price_per_1k: float | None = None,
                 output_price_per_1k: float | None = None):
        self.api_key = api_key or os.getenv("DLPILOT_CLOUD_API_KEY", "")
        self.model = model or os.getenv("DLPILOT_CLOUD_MODEL", "")
        self.base_url = _validate_http_url(
            base_url or os.getenv("DLPILOT_CLOUD_BASE_URL", "https://api.openai.com/v1")
        )
        self.timeout_s = timeout_s
        self.input_price_per_1k = input_price_per_1k
        self.output_price_per_1k = output_price_per_1k
        if not self.api_key or not self.model:
            raise RuntimeError(
                "Set DLPILOT_CLOUD_API_KEY and DLPILOT_CLOUD_MODEL to enable cloud inference."
            )

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True) -> ModelResponse:
        endpoint = _validate_http_url(f"{self.base_url}/chat/completions")
        body = {
            "model": self.model,
            "messages": [{"role": msg.role, "content": msg.content} for msg in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        request = Request(
            endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        started = perf_counter()
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as exc:
            code = getattr(exc, "code", "unavailable")
            raise RuntimeError(f"Cloud model request failed ({code}).") from None
        latency_ms = (perf_counter() - started) * 1000
        usage = result.get("usage") or {}
        input_tokens = usage.get("prompt_tokens")
        output_tokens = usage.get("completion_tokens")
        cost_usd = None
        if (input_tokens is not None and output_tokens is not None
                and self.input_price_per_1k is not None
                and self.output_price_per_1k is not None):
            cost_usd = (input_tokens * self.input_price_per_1k
                        + output_tokens * self.output_price_per_1k) / 1000
        choices = result.get("choices") or []
        content = choices[0].get("message", {}).get("content", "") if choices else ""
        return ModelResponse(
            content=str(content), provider=self.provider,
            model=str(result.get("model", self.model)), latency_ms=latency_ms,
            input_tokens=input_tokens, output_tokens=output_tokens,
            cost_usd=cost_usd,
        )
