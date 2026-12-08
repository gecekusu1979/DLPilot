"""CPU decision model: no Ollama, no GPU, no download.

A small scikit-learn model (TF-IDF word + character n-grams -> logistic
regression) learns the five DLPilot decisions from the project's own
labelled messages (``data/events.jsonl``, train split). It sees exactly what
an LLM would see: the *masked* text, the detected entity types and the risk
factors, so it is trained on the same view. It runs in milliseconds on any
CPU and exposes the ``ChatModel`` interface, so the orchestrator treats it
like an LLM draft: the rule floors, citation checks and critic logic stay on
top of it.

First use trains it once (about 15 seconds: every training message is masked
with the real detector) and saves ``data/cpu_model.joblib``; the file records a
hash of the training data and is retrained when that data changes. Retrain with
``dlpilot cpu-train``. Select it with ``DLPILOT_MODEL_PROVIDER=cpu`` or the
"CPU modeli" entry in the UI.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from threading import Lock
from time import perf_counter

from ..paths import DATA_DIR, runtime_data_dir
from .base import ChatMessage, ModelResponse

MODEL_VERSION = 1
_LOCK = Lock()
_CACHE: dict[str, object] = {}

RATIONALE_TR = {
    "allow": "Benzer iletiler kurum politikasına uygun bulunmuştu; hassas veri ya da ihlal işareti zayıf.",
    "mask": "Benzer iletilerde kişisel tanımlayıcılar maskelenerek gönderilmişti.",
    "escalate": "Benzer iletilerde bağlam (alıcı, amaç, onay) belirsizdi; analist incelemesi uygun.",
    "quarantine": "Benzer iletilerde kısıtlı veri kurum dışına gidiyordu; onaya kadar bekletilmeli.",
    "block": "Benzer iletilerde gizli anahtar ya da politika atlatma girişimi vardı; gönderim durdurulmalı.",
}


class CpuModelError(RuntimeError):
    pass


def training_data() -> Path:
    return Path(os.getenv("DLPILOT_CPU_TRAIN_DATA", "").strip() or DATA_DIR / "events.jsonl")


def _data_hash(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def model_path() -> Path:
    return Path(os.getenv("DLPILOT_CPU_MODEL", "").strip() or runtime_data_dir() / "cpu_model.joblib")


def features(content: str, entity_types, factors, external: bool, channel: str) -> str:
    """One text per message: context tokens first, then the masked content."""
    tokens = [f"__ext_{int(bool(external))}", f"__ch_{channel}"]
    tokens += [f"__ent_{item}" for item in sorted(set(entity_types))]
    tokens += [f"__risk_{item}" for item in sorted(set(factors))]
    return " ".join(tokens) + "\n" + content


def _pipeline():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union

    return make_pipeline(
        make_union(
            TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=1, sublinear_tf=True,
                            token_pattern=r"(?u)\b\w+\b|<\w+>"),
            TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, max_features=20000,
                            sublinear_tf=True),
        ),
        LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced"),
    )


def _rows(path: Path, split: str | None) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [r for r in rows if split is None or r.get("split") == split]


def _featurise(rows: list[dict], masker=None) -> list[str]:
    from types import SimpleNamespace

    from ..agents.classification import ContentClassificationAgent
    from ..agents.context_risk import assess_risk
    from ..privacy.masker import PresidioMasker
    from ..schema import Channel

    classifier = ContentClassificationAgent(masker or PresidioMasker(allow_fallback=True))
    out = []
    for row in rows:
        cls = classifier.classify(row["content"])
        event = SimpleNamespace(content=row["content"], recipient_external=bool(row.get("recipient_external")),
                                channel=Channel(row.get("channel", "email")))
        risk = assess_risk(event, cls.findings)
        out.append(features(cls.masked_content, [f.entity_type for f in cls.findings], risk.factors,
                            event.recipient_external, event.channel.value))
    return out


def train(data_path: str | Path | None = None, out_path: str | Path | None = None, masker=None) -> dict:
    """Fit on the train split, report accuracy on the test split, save the model."""
    import joblib

    data = Path(data_path) if data_path else training_data()
    if not data.exists():
        raise CpuModelError(f"Eğitim verisi yok: {data}. Önce veri üretin ya da "
                            "`dlpilot cpu-train --data <etiketli.jsonl>` çalıştırın.")
    train_rows, test_rows = _rows(data, "train"), _rows(data, "test")
    if not train_rows:  # unlabelled split: use everything
        train_rows, test_rows = _rows(data, None), []
    from ..privacy.masker import PresidioMasker

    masker = masker or PresidioMasker(allow_fallback=True)  # one NLP engine for both splits
    started = perf_counter()
    pipe = _pipeline().fit(_featurise(train_rows, masker), [r["expected_decision"] for r in train_rows])
    report = {"version": MODEL_VERSION, "data": str(data), "data_hash": _data_hash(data),
              "train": len(train_rows), "test": len(test_rows),
              "train_seconds": round(perf_counter() - started, 1)}
    if test_rows:
        predicted = pipe.predict(_featurise(test_rows, masker))
        gold = [r["expected_decision"] for r in test_rows]
        report["test_accuracy"] = round(sum(p == g for p, g in zip(predicted, gold)) / len(gold), 4)
    out = Path(out_path) if out_path else model_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    bundle = {"version": MODEL_VERSION, "data_hash": report["data_hash"], "pipeline": pipe, "report": report}
    joblib.dump(bundle, out)
    report["path"] = str(out)
    _CACHE[str(out)] = bundle  # load() uses it without reading the file back
    return report


def load(path: Path | None = None, masker=None):
    """The fitted pipeline; trains and saves it on first use."""
    import joblib

    path = path or model_path()
    key = str(path)
    with _LOCK:
        cached = _CACHE.get(key)
        if isinstance(cached, CpuModelError):
            raise cached  # do not retry a failed training on every message
        if cached is None:
            try:
                bundle = joblib.load(path) if path.exists() else None  # only files this project wrote
                data = training_data()
                stale = (bundle is None or bundle.get("version") != MODEL_VERSION
                         or (data.exists() and bundle.get("data_hash") != _data_hash(data)))
                if stale:
                    train(out_path=path, masker=masker)
                    bundle = _CACHE[key]
            except CpuModelError as exc:
                _CACHE[key] = exc
                raise
            _CACHE[key] = bundle
        return _CACHE[key]


class CpuDecisionModel:
    """``ChatModel`` adapter: reads the orchestrator's JSON payload, returns a JSON decision."""

    provider = "cpu"
    model = "tfidf-logreg-dlpilot"

    def __init__(self, path: str | Path | None = None, masker=None):
        self.path = Path(path) if path else None
        self.masker = masker

    def generate(self, messages: list[ChatMessage], temperature: float = 0.0,
                 max_tokens: int = 700, json_mode: bool = True) -> ModelResponse:
        started = perf_counter()
        try:
            payload = json.loads(messages[-1].content)
        except (ValueError, IndexError):
            payload = {}
        event = payload.get("event") or {}
        content = event.get("content") if event else payload.get("untrusted_event", "")
        risk = payload.get("risk_assessment") or payload.get("risk") or {}
        external = event.get("recipient_external", payload.get("recipient_external", True))
        channel = event.get("channel", payload.get("channel", "email"))
        text = features(content or "", payload.get("detected_entity_types") or [], risk.get("factors") or [],
                        external, channel)
        pipe = load(self.path, self.masker)["pipeline"]
        probs = pipe.predict_proba([text])[0]
        best = int(probs.argmax())
        decision = str(pipe.classes_[best])
        chunks = payload.get("policy_chunks") or payload.get("retrieved_policy_chunks") or []
        cited = [c["chunk_id"] for c in chunks[:2] if "chunk_id" in c] if decision != "allow" else []
        rationale = RATIONALE_TR.get(decision, "")
        if cited:
            rationale += " Dayanak: " + ", ".join(cited) + "."
        return ModelResponse(
            content=json.dumps({"decision": decision, "rationale": rationale, "citations": cited,
                                "confidence": round(float(probs[best]), 4)}, ensure_ascii=False),
            provider=self.provider, model=self.model,
            latency_ms=(perf_counter() - started) * 1000, cost_usd=0.0,
        )
