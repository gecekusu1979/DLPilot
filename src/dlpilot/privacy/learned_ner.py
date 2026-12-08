"""Optional learned PII recogniser for what regex handles poorly: addresses and
KVKK Art. 6 special-category data (health, religion, union membership...).

Runs a Hugging Face token-classification model next to the rule-based
detectors; it never replaces them. Set ``DLPILOT_PII_NER_MODEL`` to, for
example, ``ytu-ce-cosmos/modernbert-tr-pii-ner`` (Apache-2.0, 25 KVKK-oriented
types) or ``ersanbil/kvkk-pii-ner`` (Apache-2.0). Needs
``pip install -e ".[transformers]"`` and downloads the model on first use.

Model label sets differ, so labels are mapped by keyword (``ADDRESS``/``ADRES``
-> ``TR_ADDRESS``, ``HEALTH``/``SAGLIK`` -> ``HEALTH_DATA``, ``KVKK_SPECIAL``,
``RELIGION``, ``UNION``... -> ``SENSITIVE_PERSONAL``). Labels that do not map
(organisation, date, tax office) are ignored. ``python scripts/evaluate_learned_ner.py
--labels`` prints the model's own labels and how each one is mapped.

``DLPILOT_PII_NER_MIN_SCORE`` (default 0.6) drops low-confidence spans.
``DLPILOT_PII_NER_TYPES`` limits which mapped types are kept (comma separated;
default ``TR_ADDRESS,HEALTH_DATA,BIOMETRIC_DATA,SENSITIVE_PERSONAL,TR_PERSON``).
"""
from __future__ import annotations

from functools import lru_cache
import os
import re
import warnings

from .finding import Finding

# (keyword regex over the upper-cased label, DLPilot entity type). First match wins.
LABEL_RULES: tuple[tuple[re.Pattern[str], str], ...] = tuple((re.compile(p), t) for p, t in (
    (r"BIOMETRIC|BIYOMETRIK|GENETIC|GENETIK", "BIOMETRIC_DATA"),
    (r"HEALTH|SAGLIK|SAĞLIK|MEDICAL|DISEASE|HASTALIK|DIAGNOS", "HEALTH_DATA"),
    (r"KVKK_?SPECIAL|SPECIAL_CATEGORY|RELIGIO|DIN\b|ETHNIC|IRK|POLITIC|SIYASI|UNION|SENDIKA"
     r"|CRIMINAL|SABIKA|SEX|PHILOSOPH|BELIEF|INANC|INANÇ", "SENSITIVE_PERSONAL"),
    (r"ADDRESS|ADRES|STREET|SOKAK|NEIGHBO|MAHALLE", "TR_ADDRESS"),
    (r"TCKN|TC_?KIMLIK|NATIONAL_?ID|KIMLIK_?NO", "TCKN"),
    (r"IBAN", "TR_IBAN"),
    (r"CREDIT|CARD|KART", "CREDIT_CARD"),
    (r"PHONE|TELEFON|GSM", "PHONE_NUMBER"),
    (r"E_?MAIL|EPOSTA|E-POSTA", "EMAIL_ADDRESS"),
    (r"PASSPORT|PASAPORT", "TR_PASSPORT"),
    (r"^(PER|PERSON|NAME|AD_?SOYAD|FULL_?NAME|AD|SOYAD|FIRST_?NAME|LAST_?NAME|SURNAME)$", "TR_PERSON"),
))
DEFAULT_TYPES = "TR_ADDRESS,HEALTH_DATA,BIOMETRIC_DATA,SENSITIVE_PERSONAL,TR_PERSON"

_FAILED: set[str] = set()


def map_label(label: str) -> str | None:
    clean = re.sub(r"^[BIES]-", "", str(label).upper()).replace("-", "_").replace(" ", "_")
    if not clean or clean == "O":
        return None
    for pattern, entity in LABEL_RULES:
        if pattern.search(clean):
            return entity
    return None


@lru_cache(maxsize=2)
def _pipeline(model_name: str):
    from transformers import pipeline  # optional dependency

    return pipeline("token-classification", model=model_name, aggregation_strategy="first")


def model_labels(model_name: str) -> dict[str, str | None]:
    """The model's raw labels (without B-/I-) and the DLPilot type each maps to."""
    ner = _pipeline(model_name)
    raw = sorted({re.sub(r"^[BIES]-", "", v) for v in ner.model.config.id2label.values()} - {"O"})
    return {label: map_label(label) for label in raw}


def _settings() -> tuple[float, set[str]]:
    try:
        min_score = float(os.getenv("DLPILOT_PII_NER_MIN_SCORE", "0.6"))
    except ValueError:
        min_score = 0.6
    keep = {t.strip().upper() for t in os.getenv("DLPILOT_PII_NER_TYPES", DEFAULT_TYPES).split(",") if t.strip()}
    return min_score, keep


def scan_learned_pii(text: str, model_name: str | None = None, ner=None) -> list[Finding]:
    """Findings from the optional model; ``ner`` lets tests inject a fake pipeline."""
    model_name = model_name or os.getenv("DLPILOT_PII_NER_MODEL", "").strip()
    if not text or (ner is None and (not model_name or model_name in _FAILED)):
        return []
    if ner is None:
        try:
            ner = _pipeline(model_name)
        except Exception as exc:  # ImportError, OSError (offline), ValueError
            _FAILED.add(model_name)
            warnings.warn(f"PII NER model {model_name!r} unavailable: {exc}", RuntimeWarning, stacklevel=2)
            return []
    min_score, keep = _settings()
    findings: list[Finding] = []
    seen: set[tuple[int, int, str]] = set()
    window, step = 1000, 800  # ModernBERT handles long context; overlap keeps boundary spans
    for offset in range(0, max(len(text), 1), step):
        chunk = text[offset:offset + window]
        try:
            entities = ner(chunk)
        except Exception as exc:  # the optional model must never break detection
            warnings.warn(f"PII NER failed on a window: {exc}", RuntimeWarning, stacklevel=2)
            entities = []
        for entity in entities:
            label = entity.get("entity_group") or entity.get("entity") or ""
            kind = map_label(label)
            score = float(entity.get("score", 0.0))
            if kind is None or kind not in keep or score < min_score:
                continue
            start, end = offset + int(entity["start"]), offset + int(entity["end"])
            while start < end and text[start].isspace():
                start += 1
            if kind in {"TR_PERSON", "TR_ADDRESS"}:  # keep the case suffix out: "Ankara'ya"
                for mark in ("'", "’"):
                    idx = text.rfind(mark, start, end)
                    if idx > start and end - idx <= 6:
                        end = idx
            if end - start < 2 or (start, end, kind) in seen:
                continue
            seen.add((start, end, kind))
            findings.append(Finding(
                entity_type=kind, start=start, end=end, score=round(min(score, 0.9), 4),
                source="learned_ner", rule_id=f"ner:{model_name or 'injected'}:{str(label).upper()}",
            ))
        if offset + window >= len(text):
            break
    return findings
