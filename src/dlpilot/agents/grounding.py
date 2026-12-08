"""Evidence checks and confidence calibration for LLM policy decisions.

* ``grounding_check``: a rationale is *grounded* when it shares content words
  with (or names the article of) at least one cited policy chunk, and cites
  nothing outside the retrieved set. Ungrounded non-allow decisions are
  flagged for the analyst; they are not silently trusted.
* Calibration: LLM self-reported confidence is usually over-confident.
  ``fit_calibrator`` learns an isotonic mapping from (confidence, correct)
  pairs collected on labelled data (``scripts/calibrate_confidence.py``),
  ``expected_calibration_error`` / ``brier_score`` measure it, and
  ``DLPILOT_CALIBRATION`` makes the orchestrator report calibrated values.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from typing import Iterable, Sequence

_WORD = re.compile(r"[a-zçğıöşü0-9]{4,}")
_STOP = frozenset({
    "veri", "verinin", "verileri", "kişisel", "olarak", "için", "gerekir", "gerekiyor", "nedeniyle",
    "this", "that", "with", "data", "policy", "must", "should", "personal", "content", "decision",
    "karar", "politika", "madde", "maddesi", "içerik", "içerikte", "uygun", "durumda",
})


def _words(text: str) -> set[str]:
    folded = (text or "").replace("İ", "i").replace("I", "ı").lower()
    return {w[:6] for w in _WORD.findall(folded) if w not in _STOP}  # 6-char stems tolerate suffixes


@dataclass(frozen=True)
class GroundingReport:
    grounded: bool
    supported_citations: tuple[str, ...]
    unsupported_citations: tuple[str, ...]
    unknown_citations: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "grounded": self.grounded,
            "supported_citations": list(self.supported_citations),
            "unsupported_citations": list(self.unsupported_citations),
            "unknown_citations": list(self.unknown_citations),
        }


def grounding_check(rationale: str, requested_ids: Sequence[str], retrieved, min_overlap: int = 2) -> GroundingReport:
    by_id = {item.chunk_id: item for item in retrieved}
    rationale_words = _words(rationale)
    folded = (rationale or "").lower()
    supported, unsupported, unknown = [], [], []
    for cid in requested_ids:
        chunk = by_id.get(cid)
        if chunk is None:
            unknown.append(cid)
            continue
        chunk_words = _words(f"{chunk.title} {chunk.text}")
        article = str(getattr(chunk, "article_number", "") or "").lower()
        names_article = bool(article) and (cid.lower() in folded or f"md. {article}" in folded
                                           or f"madde {article}" in folded)
        if names_article or len(rationale_words & chunk_words) >= min_overlap:
            supported.append(cid)
        else:
            unsupported.append(cid)
    grounded = not unknown and (bool(supported) or not requested_ids)
    return GroundingReport(grounded, tuple(supported), tuple(unsupported), tuple(unknown))


# --- calibration -----------------------------------------------------------

def brier_score(pairs: Iterable[tuple[float, bool]]) -> float:
    pairs = list(pairs)
    return round(sum((c - float(ok)) ** 2 for c, ok in pairs) / len(pairs), 4) if pairs else 0.0


def expected_calibration_error(pairs: Iterable[tuple[float, bool]], bins: int = 10) -> float:
    pairs = list(pairs)
    if not pairs:
        return 0.0
    total, ece = len(pairs), 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        bucket = [(c, ok) for c, ok in pairs if (lo <= c < hi) or (b == bins - 1 and c == 1.0)]
        if bucket:
            conf = sum(c for c, _ in bucket) / len(bucket)
            acc = sum(ok for _, ok in bucket) / len(bucket)
            ece += len(bucket) / total * abs(conf - acc)
    return round(ece, 4)


def fit_calibrator(pairs: Iterable[tuple[float, bool]]) -> dict:
    """Isotonic regression from raw confidence to observed accuracy."""
    from sklearn.isotonic import IsotonicRegression

    pairs = [(float(c), bool(ok)) for c, ok in pairs if c is not None]
    if len(pairs) < 10:
        raise ValueError("Need at least 10 labelled (confidence, correct) pairs to calibrate")
    xs, ys = [c for c, _ in pairs], [float(ok) for _, ok in pairs]
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(xs, ys)
    grid = [round(i / 100, 2) for i in range(101)]
    mapped = [round(float(v), 4) for v in iso.predict(grid)]
    calibrated = [(float(iso.predict([c])[0]), ok) for c, ok in pairs]
    return {
        "method": "isotonic",
        "grid": grid,
        "values": mapped,
        "n": len(pairs),
        "ece_before": expected_calibration_error(pairs),
        "ece_after": expected_calibration_error(calibrated),
        "brier_before": brier_score(pairs),
        "brier_after": brier_score(calibrated),
    }


def apply_calibrator(calibrator: dict, confidence: float | None) -> float | None:
    if confidence is None or not calibrator:
        return confidence
    grid, values = calibrator["grid"], calibrator["values"]
    c = min(max(float(confidence), 0.0), 1.0)
    idx = min(range(len(grid)), key=lambda i: abs(grid[i] - c))
    return values[idx]


@lru_cache(maxsize=2)
def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8")) if path and Path(path).exists() else {}


def load_calibrator() -> dict:
    return _load(os.getenv("DLPILOT_CALIBRATION", "").strip())
