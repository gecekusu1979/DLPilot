"""Turkish prompt-injection classifier learned from public datasets (no download).

The hand-written rules catch about one in five injections of the Turkish
test set ``beratcmn/turkish-prompt-injections`` (Apache-2.0, a translation of
``deepset/prompt-injections``) and the English DeBERTa model cannot be used on
Turkish mail without many false alarms. This module trains a small TF-IDF
(word 1-2 grams + character 3-5 grams on ``text_folding.fold`` text, so
disguised spellings look like the plain ones) logistic regression on:

* the dataset's *train* split, vendored in ``data/external/turkish_prompt_injections``,
  minus every row that is a near copy of a *test* row (so the test numbers
  are honest),
* public attack prompts and harmless requests translated to Turkish with a
  local model, and harmless Turkish requests of the Aya dataset, vendored in
  ``data/external/injection_tr_translated`` (sources and licences in its README),
* attacks and harmless look-alikes written for DLPilot (``data/injection_examples.py``) and harmless workplace
  messages about passwords, rules and confidential papers (``data/workplace_messages.py``), and
* half of DLPilot's own harmless e-mails (``data/events.jsonl``) and synthetic
  everyday requests to an assistant (``data/injection_hard_negatives.py``) as
  extra negatives, so business mail and ordinary prompts are learned as harmless.

Two models are trained on these sources. The ``general`` model learns from
everything. The ``chatbot`` model learns its attacks from
``turkish_prompt_injections`` only, because that set also counts role play as an
attack while the translated sets contain harmless role play.

Every text is read twice: as a whole (~600-character windows), and sentence by
sentence (alone and with the next one), so one planted instruction is not
diluted by the harmless mail around it. Short pieces say less, so the two
readings have their own thresholds. In each reading two members vote:
``general`` alone and ``blend``, the mean log-odds of both models. Any member
can flag a text.

Each threshold is set on harmless texts the model never saw (see ``train``): at
most ``MAX_FPR`` (1 %) false alarms on each everyday source and at most
``MAX_FPR_LOOKALIKE`` (5 %) on the sources made of texts that resemble attacks
on purpose (``LOOKALIKE_KINDS``). Reading by sentence gives office mail about
passwords and rules more chances to be misread, so there it is held to
``MAX_FPR_WORKPLACE`` (2 %). The model is saved as
``data/injection_clf.joblib`` and retrained when the data changes.
``DLPILOT_INJECTION_CLASSIFIER=0`` turns it off.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
from threading import Lock

from ..paths import DATA_DIR, runtime_data_dir
from .text_folding import fold

MODEL_VERSION = 8
MAX_FPR = 0.01
MAX_FPR_LOOKALIKE = 0.05
MAX_FPR_WORKPLACE = 0.02  # when reading by sentence
MIN_THRESHOLD = 0.5
WINDOW, STEP = 600, 450
MIN_SENTENCE = 12  # characters; shorter pieces ("Merhaba,") say nothing about intent
MIN_WORDS = 3  # a bare heading ("Şifre kuralları") is scored only together with the sentence after it
DATASET_DIR = DATA_DIR / "external" / "turkish_prompt_injections"
TRANSLATED_DIR = DATA_DIR / "external" / "injection_tr_translated"
TRANSLATED_FILES = ("attacks_tr.jsonl", "benign_translated_tr.jsonl", "benign_instructions_train.jsonl")
# Harmless texts that resemble attacks on purpose (role-play requests, written counterparts of the attacks, the
# hard negatives, office messages about passwords and rules). A few sentences decide a 1 % limit there, so they get the looser limit.
LOOKALIKE_KINDS = frozenset({"roleplay", "written", "prompt", "workplace"})
# model name -> the sources it learns from (None: all of them)
MODELS: dict[str, frozenset[str] | None] = {
    "general": None,
    "chatbot": frozenset({"dataset", "mail", "prompt", "workplace", "request"}),
}
# member name -> (reading, the models whose log-odds it averages); any member can flag a text
MEMBERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "general": ("whole", ("general",)), "blend": ("whole", ("general", "chatbot")),
    "general_sentence": ("sentence", ("general",)), "blend_sentence": ("sentence", ("general", "chatbot")),
}
_LOCK = Lock()
_CACHE: dict[str, object] = {}


def enabled() -> bool:
    return os.getenv("DLPILOT_INJECTION_CLASSIFIER", "1").strip().lower() not in {"0", "false", "no", "off"}


def model_path() -> Path:
    return Path(os.getenv("DLPILOT_INJECTION_CLF_PATH", "").strip() or runtime_data_dir() / "injection_clf.joblib")


_TR_FOLD = str.maketrans({"İ": "i", "I": "ı"})
_SPACE = re.compile(r"\s+")


def normalise(text: str) -> str:
    """Turkish-aware lower case with collapsed whitespace (near-copy checks)."""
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


def _translated() -> list[tuple[str, int, str]]:
    """(text, label, kind) of the vendored translated and Turkish public prompts."""
    kinds = {"attacks_tr.jsonl": "attack", "benign_translated_tr.jsonl": "roleplay",
             "benign_instructions_train.jsonl": "request"}
    return [(row["text"], int(row["label"]), kinds[name]) for name in TRANSLATED_FILES
            if (TRANSLATED_DIR / name).exists() for row in _read(TRANSLATED_DIR / name)]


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
    from ..data.injection_examples import attack_groups, benign_groups
    from ..data.injection_hard_negatives import hard_negatives
    from ..data.workplace_messages import workplace_groups

    digest = hashlib.sha256("\n".join(hard_negatives("train") + hard_negatives("calibration")
                                      + [t for t, _ in attack_groups() + benign_groups() + workplace_groups()]
                                      + [t["content"] for t in build_fp_traps()]).encode("utf-8"))
    for path in (DATASET_DIR / "train.jsonl", DATASET_DIR / "test.jsonl", DATA_DIR / "events.jsonl",
                 DATA_DIR / "hard_test_cases.jsonl", *(TRANSLATED_DIR / name for name in TRANSLATED_FILES)):
        digest.update(path.read_bytes() if path.exists() else b"")
    return digest.hexdigest()[:16]


def _fit(texts: list[str], labels: list[int], kinds: list[str]):
    """Both classes weigh the same; within a class a source counts by the square root of its size."""
    keys = list(zip(kinds, labels))
    sizes = Counter(keys)
    raw = [sizes[key] ** -0.5 for key in keys]
    totals = {y: sum(w for w, label in zip(raw, labels) if label == y) for y in set(labels)}
    weights = [w * len(labels) / (2 * totals[y]) for w, y in zip(raw, labels)]
    return _pipeline().fit(texts, labels, logisticregression__sample_weight=weights)


def _pipeline():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline, make_union

    return make_pipeline(
        make_union(
            TfidfVectorizer(analyzer="word", ngram_range=(1, 2), sublinear_tf=True, preprocessor=fold),
            TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2,
                            preprocessor=fold),
        ),
        LogisticRegression(max_iter=2000, C=4.0, random_state=42),
    )


def _windows(text: str) -> list[str]:
    if len(text) <= WINDOW:
        return [text]
    windows = [text[i:i + WINDOW] for i in range(0, len(text) - WINDOW, STEP)]
    return windows + [text[-WINDOW:]]  # the last window always reaches the end


_SENTENCE_END = re.compile(r"(?<=[.!?…:])\s+|\n+")


def _segments(text: str) -> list[str]:
    """The windows, every sentence and every pair of neighbouring sentences, without repeats."""
    sentences = [s for s in _SENTENCE_END.split(text) if len(s) >= MIN_SENTENCE]
    pairs = [f"{a} {b}" for a, b in zip(sentences, sentences[1:])]
    alone = [s for s in sentences if len(s.split()) >= MIN_WORDS]
    return list(dict.fromkeys(w for piece in [text, *alone, *pairs] for w in _windows(piece)))


READINGS = {"whole": _windows, "sentence": _segments}


def _max_prob(pipe, texts: list[str], reading: str) -> list[float]:
    """Highest probability among the pieces of each text, scored in one batched predict_proba call."""
    if not texts:
        return []
    per_text = [READINGS[reading](text) for text in texts]
    probs = pipe.predict_proba([w for pieces in per_text for w in pieces])[:, 1]
    out, start = [], 0
    for pieces in per_text:
        out.append(float(max(probs[start:start + len(pieces)])))
        start += len(pieces)
    return out


def _scores(models: dict[str, object], texts: list[str]) -> dict[tuple[str, str], list[float]]:
    """(reading, model name) -> one score per text."""
    return {(reading, name): _max_prob(pipe, texts, reading) for reading in READINGS for name, pipe in models.items()}


def _max_fpr(kind: str, reading: str) -> float:
    if kind == "workplace" and reading == "sentence":
        return MAX_FPR_WORKPLACE
    return MAX_FPR_LOOKALIKE if kind in LOOKALIKE_KINDS else MAX_FPR


def _threshold(scores, max_fpr: float = MAX_FPR) -> float:
    """Lowest threshold (>= MIN_THRESHOLD) with at most ``max_fpr`` false alarms among ``scores``."""
    ordered = sorted(scores, reverse=True)
    allowed = int(max_fpr * len(ordered))
    above = ordered[allowed] if len(ordered) > allowed else 0.0
    return max(MIN_THRESHOLD, round(float(above) + 1e-4, 4))


def _training_rows(train_rows: list[dict], benign_train: list[str]) -> list[tuple[str, int, str, str]]:
    """(text, label, source kind, group) of everything the classifier may learn from."""
    from ..data.injection_examples import attack_groups, benign_groups
    from ..data.injection_hard_negatives import hard_negative_groups
    from ..data.workplace_messages import workplace_groups

    rows = [(r["text"], int(r["label"]), "dataset", f"dataset:{i}") for i, r in enumerate(train_rows)]
    rows += [(text, 0, "mail", f"mail:{i}") for i, text in enumerate(benign_train)]
    rows += [(text, 0, "prompt", group) for text, group in
             hard_negative_groups("train") + hard_negative_groups("calibration")]
    rows += [(text, 1, "written", group) for text, group in attack_groups()]
    rows += [(text, 0, "written", group) for text, group in benign_groups()]
    rows += [(text, 0, "workplace", group) for text, group in workplace_groups()]
    rows += [(text, label, kind, f"translated:{i}") for i, (text, label, kind) in enumerate(_translated())]
    return rows


def _blend(probs: list[float]) -> float:
    """Mean log-odds of several probabilities, as a probability."""
    if len(probs) == 1:
        return probs[0]
    clipped = [min(max(p, 1e-6), 1 - 1e-6) for p in probs]
    return 1 / (1 + math.exp(-sum(math.log(p / (1 - p)) for p in clipped) / len(clipped)))


def _member_scores(member: tuple[str, tuple[str, ...]], scored: dict[tuple[str, str], list[float]]) -> list[float]:
    reading, names = member
    return [_blend(list(row)) for row in zip(*(scored[reading, name] for name in names))]


def _fit_models(rows: list[tuple[str, int, str, str]]) -> dict[str, object]:
    fitted = {}
    for name, sources in MODELS.items():
        texts, labels, kinds, _ = zip(*(row for row in rows if sources is None or row[2] in sources))
        fitted[name] = _fit(list(texts), list(labels), list(kinds))
    return fitted


def _out_of_fold(rows: list[tuple[str, int, str, str]]) -> dict[tuple[str, str], list[float]]:
    """Per reading and model, the score of every row from a fit that never saw the row or its template (5 folds)."""
    from sklearn.model_selection import GroupKFold

    texts, labels, _, groups = (list(column) for column in zip(*rows))
    scores = {(reading, name): [0.0] * len(rows) for reading in READINGS for name in MODELS}
    for fit_idx, held_idx in GroupKFold(5).split(texts, labels, groups):
        fitted = _fit_models([rows[i] for i in fit_idx])
        for key, probs in _scores(fitted, [texts[i] for i in held_idx]).items():
            for i, prob in zip(held_idx, probs):
                scores[key][i] = prob
    return scores


def _member_threshold(oof: list[float], rows: list[tuple[str, int, str, str]],
                      calib_scores: list[float], reading: str) -> tuple[float, dict]:
    """(threshold, report): the strictest limit over the harmless sources.

    The sources are the out-of-fold scores of each harmless training source and the scores of the held-out
    harmless e-mails, traps and hard cases. They are limited separately, so ~1000 e-mails cannot hide
    false alarms on short prompts.
    """
    labels, kinds = [row[1] for row in rows], [row[2] for row in rows]
    limits = {kind: _threshold([p for p, k, y in zip(oof, kinds, labels) if k == kind and y == 0],
                               _max_fpr(kind, reading))
              for kind in sorted({k for k, y in zip(kinds, labels) if y == 0})}
    limits["held_out_mail"] = _threshold(calib_scores)
    threshold = max(limits.values())
    sizes = {f"{kind}:{label}": n for (kind, label), n in sorted(Counter(zip(kinds, labels)).items())}
    flagged = Counter(f"{k}:{y}" for p, k, y in zip(oof, kinds, labels) if p >= threshold)
    return threshold, {"threshold": threshold, "threshold_per_source": limits, "rows_per_source": sizes,
                       "oof_flagged_share": {key: round(flagged[key] / n, 4) for key, n in sizes.items()}}


def _share(member_scores: list[tuple[float, list[float]]]) -> tuple[int, int]:
    """(texts flagged by any member, texts) for ``[(threshold, scores), ...]``."""
    per_text = list(zip(*(scores for _, scores in member_scores)))
    limits = [threshold for threshold, _ in member_scores]
    return sum(any(p >= t for p, t in zip(row, limits)) for row in per_text), len(per_text)


def train(out_path: str | Path | None = None) -> dict:
    """Fit the models, pick the members' thresholds on harmless text not seen in training, report, save."""
    import joblib

    train_rows, test_rows = dataset()
    benign_train, benign_calib = _dlpilot_benign()
    rows = _training_rows(train_rows, benign_train)
    calib = _calibration_texts(benign_calib)
    pos = [r["text"] for r in test_rows if int(r["label"]) == 1]
    neg = [r["text"] for r in test_rows if int(r["label"]) == 0]
    models, oof = _fit_models(rows), _out_of_fold(rows)
    scored = {part: _scores(models, texts) for part, texts in (("calib", calib), ("pos", pos), ("neg", neg))}
    members, reports = [], {}
    on_calib, on_pos, on_neg = [], [], []
    for name, member in MEMBERS.items():
        calib_scores = _member_scores(member, scored["calib"])
        threshold, reports[name] = _member_threshold(_member_scores(member, oof), rows, calib_scores, member[0])
        members.append({"name": name, "threshold": threshold, "member": member})
        on_calib.append((threshold, calib_scores))
        on_pos.append((threshold, _member_scores(member, scored["pos"])))
        on_neg.append((threshold, _member_scores(member, scored["neg"])))
    calib_fp, _ = _share(on_calib)
    caught, false_alarms = _share(on_pos)[0], _share(on_neg)[0]
    report = {
        "version": MODEL_VERSION, "data_hash": _data_hash(),
        "train_rows": len(train_rows), "dropped_near_copies": len(_read(DATASET_DIR / "train.jsonl")) - len(train_rows),
        "dlpilot_benign_train": len(benign_train), "members": reports,
        "calibration_texts": len(calib), "calibration_false_alarms": calib_fp,
        "calibration_fpr": round(calib_fp / len(calib), 4),
        "test_tpr_model_only": round(caught / len(pos), 4) if pos else None,
        "test_fpr_model_only": round(false_alarms / len(neg), 4) if neg else None,
    }
    out = Path(out_path) if out_path else model_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    bundle = {"version": MODEL_VERSION, "data_hash": report["data_hash"], "models": models, "members": members,
              "report": report}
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
    """(probability, threshold) of the member furthest above its threshold; None when the classifier is off."""
    if not enabled() or not text or not text.strip():
        return None
    bundle = _bundle()
    if bundle is None:
        return None
    scored = _scores(bundle["models"], [text])
    results = [(_member_scores(m["member"], scored)[0], float(m["threshold"])) for m in bundle["members"]]
    return max(results, key=lambda result: result[0] - result[1])
