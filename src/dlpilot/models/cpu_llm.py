"""Small instruct LLM on the CPU, inside the Python process (no Ollama).

Two back ends, tried in this order:

* ``llama-cpp-python`` with a GGUF file (fastest on a CPU). Install:
  ``pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu``
* ``transformers`` + CPU ``torch`` (already an optional extra of DLPilot).

Where the model comes from:

* ``DLPILOT_CPU_MODEL_PATH``: a local ``.gguf`` file or a Hugging Face model
  folder (for machines without internet);
* otherwise ``DLPILOT_CPU_LLM_REPO`` (default ``Qwen/Qwen2.5-0.5B-Instruct-GGUF``,
  file ``DLPILOT_CPU_LLM_FILE``, default ``qwen2.5-0.5b-instruct-q4_k_m.gguf``,
  about 0.4 GB) from the Hugging Face cache. Downloading it is **opt-in**
  (``DLPILOT_CPU_LLM_DOWNLOAD=1``): by default nothing is downloaded and a
  missing model is a clear error.

Like the other providers it only ever receives the masked prompt the
orchestrator builds. ``FallbackChatModel`` wraps it so a model that cannot
be loaded, or answers with broken JSON, falls back to the deterministic
rule engine and says so in the rationale.
"""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from threading import Lock
from time import perf_counter

from ..baselines.llm import _strip_json_fence
from .base import ChatMessage, ModelResponse

DEFAULT_REPO = "Qwen/Qwen2.5-0.5B-Instruct-GGUF"
DEFAULT_FILE = "qwen2.5-0.5b-instruct-q4_k_m.gguf"
_LOCK = Lock()
_LOADED: dict[str, tuple[str, object]] = {}


class CpuModelUnavailable(RuntimeError):
    pass


def _allow_download() -> bool:
    return os.getenv("DLPILOT_CPU_LLM_DOWNLOAD", "").strip().lower() in {"1", "true", "yes"}


def resolve_model(download: bool | None = None) -> str:
    """Local path of the model; downloads only when allowed (DLPILOT_CPU_LLM_DOWNLOAD=1)."""
    download = _allow_download() if download is None else download
    local = os.getenv("DLPILOT_CPU_MODEL_PATH", "").strip()
    if local:
        if not Path(local).exists():
            raise CpuModelUnavailable(f"DLPILOT_CPU_MODEL_PATH bulunamadı: {local}")
        return local
    repo = os.getenv("DLPILOT_CPU_LLM_REPO", DEFAULT_REPO)
    filename = os.getenv("DLPILOT_CPU_LLM_FILE", DEFAULT_FILE)
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise CpuModelUnavailable("huggingface_hub kurulu değil; DLPILOT_CPU_MODEL_PATH verin") from exc
    try:
        return hf_hub_download(repo, filename, local_files_only=not download)
    except Exception as exc:  # not cached (and downloads not allowed), or offline
        raise CpuModelUnavailable(
            f"{repo}/{filename} önbellekte yok. İndirmek için DLPILOT_CPU_LLM_DOWNLOAD=1 ayarlayın "
            "(yaklaşık 0,4 GB) ya da DLPILOT_CPU_MODEL_PATH ile yerel dosya verin.") from exc


def _load(path: str):
    with _LOCK:
        if path in _LOADED:
            return _LOADED[path]
        if path.lower().endswith(".gguf"):
            try:
                from llama_cpp import Llama
            except ImportError as exc:
                raise CpuModelUnavailable("GGUF için llama-cpp-python gerekli (pip install dlpilot[cpu-llm])") from exc
            threads = max(1, (os.cpu_count() or 2) - 1)
            from ..paths import env_int
            # Decision + critic prompts carry up to five policy chunks: 4k tokens is too tight.
            n_ctx = env_int("DLPILOT_CPU_LLM_CTX", 8192, 2048, 32768)
            loaded = ("llama_cpp", Llama(model_path=path, n_ctx=n_ctx, n_threads=threads, verbose=False))
        else:
            try:
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as exc:
                raise CpuModelUnavailable("transformers kurulu değil") from exc
            tok = AutoTokenizer.from_pretrained(path)
            model = AutoModelForCausalLM.from_pretrained(path, torch_dtype="auto")
            loaded = ("transformers", (tok, model))
        _LOADED[path] = loaded
        return loaded


class CpuLLMChatModel:
    provider = "cpu_llm"

    def __init__(self, loader=None):
        # ``loader`` returns (backend, handle); tests pass a fake one.
        self._loader = loader or self._default_loader
        self._path: str | None = None
        self._failure: CpuModelUnavailable | None = None  # remembered: no download retry per message
        self.model = os.getenv("DLPILOT_CPU_MODEL_PATH", "").strip() or os.getenv("DLPILOT_CPU_LLM_REPO", DEFAULT_REPO)

    def _default_loader(self):
        if self._path is None:
            self._path = resolve_model()  # once per instance, not an HF cache walk per call
        return _load(self._path)

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 400, json_mode: bool = True) -> ModelResponse:
        if self._failure is not None:
            raise self._failure
        try:
            backend, handle = self._loader()
        except CpuModelUnavailable as exc:
            self._failure = exc
            raise
        chat = [{"role": m.role, "content": m.content} for m in messages]
        started = perf_counter()
        prompt_tokens = completion_tokens = None
        if backend == "llama_cpp":
            kwargs = {"messages": chat, "temperature": temperature, "max_tokens": max_tokens}
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            out = handle.create_chat_completion(**kwargs)
            text = out["choices"][0]["message"]["content"] or ""
            usage = out.get("usage") or {}
            prompt_tokens, completion_tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
        elif backend == "transformers":
            tok, model = handle
            enc = tok.apply_chat_template(chat, add_generation_prompt=True, return_tensors="pt", return_dict=True)
            ids = enc["input_ids"]
            gen = model.generate(input_ids=ids, attention_mask=enc["attention_mask"], max_new_tokens=max_tokens,
                                 do_sample=False)
            text = tok.decode(gen[0][ids.shape[-1]:], skip_special_tokens=True)
            prompt_tokens, completion_tokens = int(ids.shape[-1]), int(gen.shape[-1] - ids.shape[-1])
        else:  # a test double: handle(chat) -> text
            text = handle(chat)
        return ModelResponse(content=text, provider=self.provider, model=self.model,
                             latency_ms=(perf_counter() - started) * 1000, input_tokens=prompt_tokens,
                             output_tokens=completion_tokens, cost_usd=0.0)


class FallbackChatModel:
    """Use ``primary``; on an error or non-JSON answer use ``fallback`` and say so."""

    def __init__(self, primary, fallback):
        self.primary, self.fallback = primary, fallback
        self.provider, self.model = primary.provider, primary.model

    def generate(self, messages: list[ChatMessage], **kwargs) -> ModelResponse:
        try:
            response = self.primary.generate(messages, **kwargs)
            text = response.content.strip()
            text = _strip_json_fence(text)
            data = json.loads(text)
            reason = _schema_problem(data)
            if reason is None:
                return replace(response, content=text)
        except CpuModelUnavailable as exc:
            reason = str(exc)
        except Exception as exc:  # broken JSON, runtime error in the model
            reason = type(exc).__name__
        response = self.fallback.generate(_payload_messages(messages), **kwargs)
        try:
            data = json.loads(response.content)
            data["rationale"] = (f"CPU modeli kullanılamadı ({reason[:160]}); yerel kural motoru kullanıldı. "
                                 + str(data.get("rationale", "")))
            content = json.dumps(data, ensure_ascii=False)
        except ValueError:
            content = response.content
        return ModelResponse(content=content, provider=f"{self.provider}->fallback:{response.provider}",
                             model=response.model, latency_ms=response.latency_ms, cost_usd=response.cost_usd)


def _schema_problem(data) -> str | None:
    from ..baselines.llm import VALID_DECISIONS

    if not isinstance(data, dict):
        return "JSON nesnesi dönmedi"
    if str(data.get("decision", "")).lower().strip() not in VALID_DECISIONS:
        return "geçersiz karar alanı"
    citations = data.get("citations", [])
    if not isinstance(citations, list) or not all(isinstance(c, str) for c in citations):
        return "geçersiz atıf alanı"
    return None


def _payload_messages(messages: list[ChatMessage]) -> list[ChatMessage]:
    """Messages up to the last JSON payload (a schema re-ask appends a plain-text turn)."""
    for i in range(len(messages) - 1, -1, -1):
        try:
            if isinstance(json.loads(messages[i].content), dict):
                return messages[:i + 1]
        except (ValueError, TypeError):
            continue
    return messages


def build_cpu_llm():
    from ..api.server import DeterministicAPIDraftModel

    return FallbackChatModel(CpuLLMChatModel(), DeterministicAPIDraftModel())
