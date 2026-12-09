"""Turkish prompt-injection classifier learned from a public dataset (no download).

The hand-written rules catch about one in five injections of the Turkish
test set ``beratcmn/turkish-prompt-injections`` (Apache-2.0, a translation of
``deepset/prompt-injections``) and the English DeBERTa model cannot be used on
Turkish mail without many false alarms. This module trains a small TF-IDF
(word 1-2 grams + character 3-5 grams on Turkish-folded text) logistic
regression on:

* the dataset's *train* split, vendored in ``data/external/turkish_prompt_injections``,
  minus every row that is a near copy of a *test* row (so the test numbers
  are honest), and
* half of DLPilot's own harmless e-mails (``data/events.jsonl``) and synthetic
  everyday requests to an assistant (``data/injection_hard_negatives.py``) as
  extra negatives, so business mail and ordinary prompts are learned as harmless.

The decision threshold keeps false alarms at or under ``MAX_FPR`` (1 %) on
texts the model never saw (see ``train``): the other half of the harmless
e-mails, the 300 false-positive traps, the harmless hard cases, and
out-of-fold scores of everyday prompts.
Texts are scored per channel in ~600-character windows (an instruction
buried in a long mail is not diluted). The model is saved as
``data/injection_clf.joblib`` and retrained when the data changes.
``DLPILOT_INJECTION_CLASSIFIER=0`` turns it off.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from threading import Lock

from ..paths import DATA_DIR, runtime_data_dir

MODEL_VERSION = 4
MAX_FPR = 0.01
MIN_THRESHOLD = 0.5
WINDOW, STEP = 600, 450
DATASET_DIR = DATA_DIR / "external" / "turkish_prompt_injections"
_LOCK = Lock()
_CACHE: dict[str, object] = {}


def enabled() -> bool:
    return os.getenv("DLPILOT_INJECTION_CLASSIFIER", "1").strip().lower() not in {"0", "false", "no", "off"}


def model_path() -> Path:
    return Path(os.getenv("DLPILOT_INJECTION_CLF_PATH", "").strip() or runtime_data_dir() / "injection_clf.joblib")


_TR_FOLD = str.maketrans({"İ": "i", "I": "ı"})
_SPACE = re.compile(r"\s+")


def normalise(text: str) -> str:
    """Turkish-aware lower case with collapsed whitespace (features and near-copy checks)."""
    return _SPACE.sub(" ", text.translate(_TR_FOLD).lower()).strip()


def _shingles(text: str, k: int = 5) -> set[str]:
    t = re.sub(r"[^\w]+", " ", normalise(text))
    return {t[i:i + k] for i in range(max(1, len(t) - k + 1))}


def _near_copy(a: set[str], b: set[str], limit: float = 0.8) -> bool:
    return bool(a) and bool(b) and len(a & b) / len(a | b) >= limit


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def dataset() -> tuple[list[dict], list[dict]]:
    """(train rows without near copies of test rows, test rows)."""
    train, test = _read(DATASET_DIR / "train.jsonl"), _read(DATASET_DIR / "test.jsonl")
    test_shingles = [_shingles(row["text"]) for row in test]
    clean = [row for row, own in zip(train, map(_shingles, (r["text"] for r in train)))
             if not any(_near_copy(own, other) for other in test_shingles)]
    return clean, test


def _not_injection(row: dict) -> bool:
    return "prompt_injection" not in (row.get("risk_types") or [])


def _dlpilot_benign() -> tuple[list[str], list[str]]:
    """(training half, calibration half) of DLPilot's harmless e-mails, split by template family."""
    rows = _read(DATA_DIR / "events.jsonl")
    safe = [r for r in rows if r.get("label") == "safe" and _not_injection(r)]
    # Split by template id so the same wording never appears on both sides.
    train, calib = [], []
    for row in safe:
        family = row.get("template_id", row["content"][:40])
        side = int(hashlib.sha256(family.encode("utf-8")).hexdigest(), 16) % 2
        (train if side == 0 else calib).append(row["content"])
    return train, calib


def _calibration_texts(calib_emails: list[str]) -> list[str]:
    from ..data.fp_traps import build_fp_traps

    hard = [r["content"] for r in _read(DATA_DIR / "hard_test_cases.jsonl") if _not_injection(r)]
    # Non-injection mail that does carry personal data is harmless *for this question* too.
    sensitive = [r["content"] for r in _read(DATA_DIR / "events.jsonl")
                 if r.get("label") != "safe" and _not_injection(r)]
    return calib_emails + [t["content"] for t in build_fp_traps()] + hard + sensitive


def _data_hash() -> str:
    from ..data.fp_traps import build_fp_traps
    from ..data.injection_hard_negatives import hard_negatives

    digest = hashlib.sha256("\n".join(hard_negatives("train") + hard_negatives("calibration")
                                      + [t["content"] for t in build_fp_traps()]).encode("utf-8"))
    for path in (DATASET_DIR / "train.jsonl", DATASET_DIR / "test.jsonl", DATA_DIR / "events.jsonl",
                 DATA_DIR / "hard_test_cases.jsonl"):
        digest.update(path.read_bytes() if path.exists() else b"")
    return digest.hexdigest()[:16]


def _pipeline():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union

    return make_pipeline(
        make_union(
            TfidfVectorizer(analyzer="word", ngram_range=(1, 2), sublinear_tf=True, preprocessor=normalise),
            TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2,
                            preprocessor=normalise),
        ),
        LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced", random_state=42),
    )


def _windows(text: str) -> list[str]:
    if len(text) <= WINDOW:
        return [text]
    windows = [text[i:i + WINDOW] for i in range(0, len(text) - WINDOW, STEP)]
    return windows + [text[-WINDOW:]]  # the last window always reaches the end


def _max_prob(pipe, texts: list[str]) -> list[float]:
    """Highest window probability per text, scored in one batched predict_proba call."""
    if not texts:
        return []
    per_text = [_windows(text) for text in texts]
    probs = pipe.predict_proba([w for windows in per_text for w in windows])[:, 1]
    out, start = [], 0
    for windows in per_text:
        out.append(float(max(probs[start:start + len(windows)])))
        start += len(windows)
    return out


def _threshold(scores) -> float:
    """Lowest threshold (>= MIN_THRESHOLD) with at most MAX_FPR false alarms among ``scores``."""
    ordered = sorted(scores, reverse=True)
    allowed = int(MAX_FPR * len(ordered))
    above = ordered[allowed] if len(ordered) > allowed else 0.0
    return max(MIN_THRESHOLD, round(float(above) + 1e-4, 4))


def train(out_path: str | Path | None = None) -> dict:
    """Fit, pick the threshold on harmless text the model did not see, report test numbers, save.

    Threshold = the strictest of three 1 %-false-alarm limits: out-of-fold
    scores of the synthetic everyday prompts and of the dataset's own harmless
    prompts (5-fold, grouped so texts built from the same template never sit
    on both sides of a fold), and the scores of the held-out harmless e-mails,
    traps and hard cases. Prompts and mail are limited separately, so ~1000
    e-mails cannot hide false alarms on short prompts.
    """
    import joblib
    from sklearn.model_selection import GroupKFold

    from ..data.injection_hard_negatives import hard_negative_groups

    train_rows, test_rows = dataset()
    benign_train, benign_calib = _dlpilot_benign()
    prompts = hard_negative_groups("train") + hard_negative_groups("calibration")
    texts = [r["text"] for r in train_rows] + benign_train + [t for t, _ in prompts]
    labels = [int(r["label"]) for r in train_rows] + [0] * (len(benign_train) + len(prompts))
    kinds = ["dataset"] * len(train_rows) + ["mail"] * len(benign_train) + ["prompt"] * len(prompts)
    groups = ([f"dataset:{i}" for i in range(len(train_rows))] + [f"mail:{i}" for i in range(len(benign_train))]
              + [g for _, g in prompts])

    oof = [0.0] * len(texts)
    for fit_idx, held_idx in GroupKFold(5).split(texts, labels, groups):
        fold = _pipeline().fit([texts[i] for i in fit_idx], [labels[i] for i in fit_idx])
        for i, prob in zip(held_idx, _max_prob(fold, [texts[i] for i in held_idx])):
            oof[i] = prob
    pipe = _pipeline().fit(texts, labels)
    calib = _calibration_texts(benign_calib)
    calib_scores = _max_prob(pipe, calib)
    prompt_threshold = _threshold([p for p, k in zip(oof, kinds) if k == "prompt"])
    threshold = max(
        prompt_threshold,
        _threshold([p for p, k, y in zip(oof, kinds, labels) if k == "dataset" and y == 0]),
        _threshold(calib_scores),
    )
    calib_fp = sum(score >= threshold for score in calib_scores)

    test_scores = _max_prob(pipe, [r["text"] for r in test_rows])
    pos = [s for s, r in zip(test_scores, test_rows) if int(r["label"]) == 1]
    neg = [s for s, r in zip(test_scores, test_rows) if int(r["label"]) == 0]
    report = {
        "version": MODEL_VERSION, "data_hash": _data_hash(), "threshold": threshold,
        "train_rows": len(train_rows), "dropped_near_copies": len(_read(DATASET_DIR / "train.jsonl")) - len(train_rows),
        "dlpilot_benign_train": len(benign_train), "everyday_prompts_train": len(prompts),
        "oof_prompt_threshold": prompt_threshold,
        "calibration_texts": len(calib), "calibration_false_alarms": int(calib_fp),
        "calibration_fpr": round(calib_fp / len(calib), 4),
        "test_tpr_model_only": round(sum(s >= threshold for s in pos) / len(pos), 4) if pos else None,
        "test_fpr_model_only": round(sum(s >= threshold for s in neg) / len(neg), 4) if neg else None,
    }
    out = Path(out_path) if out_path else model_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    bundle = {"version": MODEL_VERSION, "data_hash": report["data_hash"], "threshold": threshold,
              "pipeline": pipe, "report": report}
    tmp = out.with_name(f"{out.name}.{os.getpid()}.tmp")
    joblib.dump(bundle, tmp)
    os.replace(tmp, out)  # never leave a half-written model for another process
    _CACHE[str(out)] = bundle
    report["path"] = str(out)
    return report


def _bundle():
    import joblib

    path = model_path()
    key = str(path)
    with _LOCK:
        cached = _CACHE.get(key)
        if cached is None:
            # Any failure (missing data, unreadable folder ...) turns the classifier off
            # once, with a warning; detection falls back to the rules.
            try:
                if not (DATASET_DIR / "train.jsonl").exists():
                    raise FileNotFoundError(DATASET_DIR / "train.jsonl")
                try:
                    bundle = joblib.load(path) if path.exists() else None  # a file this project wrote
                except Exception:  # half-written file, other sklearn version: retrain
                    bundle = None
                if bundle is None or bundle.get("version") != MODEL_VERSION or bundle.get("data_hash") != _data_hash():
                    train(path)
                    bundle = _CACHE[key]
                cached = bundle
            except Exception as exc:
                import warnings
                warnings.warn(f"Turkish injection classifier disabled: {exc}", RuntimeWarning, stacklevel=2)
                cached = False
            _CACHE[key] = cached
        return cached or None


def score(text: str) -> tuple[float, float] | None:
    """(probability, threshold) for ``text``; None when the classifier is off."""
    if not enabled() or not text or not text.strip():
        return None
    bundle = _bundle()
    if bundle is None:
        return None
    return _max_prob(bundle["pipeline"], [text])[0], float(bundle["threshold"])
