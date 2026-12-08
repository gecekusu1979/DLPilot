"""Document fingerprinting for company forms (Purview / Symantec IDM style).

Recognises messages and attachments derived from the organisation's own
template documents (payroll slips, contracts, KVKK consent forms) even when
the variable fields differ. Each template is reduced to a MinHash signature
over normalised word shingles; only the signatures are stored, never the text.

* ``build_fingerprints(folder, out)``: one signature per .txt/.md/.docx/.pdf/.eml file
  (the file name, minus extension, is the template name; an optional
  ``labels.json`` in the folder maps names to a classification label).
* ``match_fingerprints(text)``: templates whose estimated containment in
  ``text`` is at or above ``DLPILOT_FINGERPRINT_THRESHOLD`` (default 0.5).

Opt-in: set ``DLPILOT_FINGERPRINT_INDEX`` to the JSON written by
``dlpilot fingerprint-build``. A matched template adds the ``fingerprint``
data type, which the role policy treats as restricted (quarantine when sent
outside the organisation).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import warnings

NUM_PERM = 128
SHINGLE = 4
_MASK64 = (1 << 64) - 1
_WORD = re.compile(r"[0-9a-zçğıöşü]+")
_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")
DEFAULT_THRESHOLD = 0.5


def normalise(text: str) -> list[str]:
    """Lower-case, fold Turkish letters, collapse every number to ``0``."""
    low = text.replace("İ", "i").replace("I", "ı").lower()
    words = _WORD.findall(low)
    return ["0" if w.isdigit() or any(ch.isdigit() for ch in w) else w.translate(_FOLD) for w in words]


def shingles(text: str, k: int = SHINGLE) -> set[int]:
    words = normalise(text)
    if len(words) < k:
        return {_h(" ".join(words))} if words else set()
    return {_h(" ".join(words[i:i + k])) for i in range(len(words) - k + 1)}


def _h(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "big")


def _seeds(n: int = NUM_PERM) -> list[tuple[int, int]]:
    out = []
    for i in range(n):
        d = hashlib.blake2b(f"dlpilot-minhash-{i}".encode(), digest_size=16).digest()
        out.append((int.from_bytes(d[:8], "big") | 1, int.from_bytes(d[8:], "big")))
    return out


_SEEDS = _seeds()


def minhash(items: set[int]) -> list[int]:
    if not items:
        return [_MASK64] * NUM_PERM
    return [min(((a * x + b) & _MASK64) for x in items) for a, b in _SEEDS]


@dataclass(frozen=True)
class Fingerprint:
    name: str
    label: str
    signature: tuple[int, ...]
    size: int  # number of distinct shingles in the template


@dataclass(frozen=True)
class FingerprintMatch:
    name: str
    label: str
    score: float  # estimated fraction of the template's shingles found in the text

    def as_dict(self) -> dict:
        return {"name": self.name, "label": self.label, "score": round(self.score, 3)}


def _containment(template: Fingerprint, sig: list[int], text_size: int) -> float:
    """Containment of the template in the text, estimated from MinHash Jaccard.

    J = |A∩B| / |A∪B| and |A∪B| = |A| + |B| - |A∩B|, so
    |A∩B| = J (|A| + |B|) / (1 + J) and containment = |A∩B| / |A|.
    """
    if not template.size or not text_size:
        return 0.0
    jac = sum(1 for a, b in zip(template.signature, sig) if a == b) / NUM_PERM
    inter = jac * (template.size + text_size) / (1 + jac)
    return max(0.0, min(1.0, inter / template.size))


def _read_document(path: Path) -> str:
    if path.suffix.lower() in {".txt", ".md", ".csv"}:
        return path.read_text(encoding="utf-8", errors="replace")
    from ..io.extractor import extract_bytes
    return extract_bytes(path.read_bytes(), path.name).text


def build_fingerprints(folder: str | Path, out_path: str | Path) -> dict:
    folder = Path(folder)
    labels = {}
    if (folder / "labels.json").exists():
        labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    entries = []
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.name == "labels.json" or path.suffix.lower() not in {
            ".txt", ".md", ".csv", ".docx", ".pdf", ".eml", ".html", ".htm",
        }:
            continue
        items = shingles(_read_document(path))
        if len(items) < 5:
            warnings.warn(f"fingerprint: {path.name} is too short to fingerprint", RuntimeWarning, stacklevel=2)
            continue
        entries.append({"name": path.stem, "label": labels.get(path.stem, "confidential"),
                        "size": len(items), "signature": [format(v, "x") for v in minhash(items)]})
    payload = {"version": 1, "num_perm": NUM_PERM, "shingle": SHINGLE, "templates": entries}
    Path(out_path).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return {"templates": len(entries), "path": str(out_path)}


_CACHE: dict[tuple[str, float], list[Fingerprint]] = {}


def load_fingerprints(path: str | None = None) -> list[Fingerprint]:
    path = path or os.getenv("DLPILOT_FINGERPRINT_INDEX", "").strip()
    if not path:
        return []
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        warnings.warn(f"fingerprint index not found: {path}; fingerprinting disabled", RuntimeWarning, stacklevel=2)
        _CACHE[(path, -1.0)] = []
        return []
    if (path, mtime) in _CACHE:
        return _CACHE[(path, mtime)]
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("num_perm") != NUM_PERM or data.get("shingle") != SHINGLE:
            raise ValueError("index built with different parameters")
        prints = [Fingerprint(e["name"], e.get("label", "confidential"),
                              tuple(int(v, 16) for v in e["signature"]), int(e["size"]))
                  for e in data.get("templates", [])]
    except (ValueError, KeyError, TypeError) as exc:
        warnings.warn(f"fingerprint index unreadable ({exc}); fingerprinting disabled", RuntimeWarning, stacklevel=2)
        prints = []
    _CACHE[(path, mtime)] = prints
    return prints


def match_fingerprints(text: str, prints: list[Fingerprint] | None = None,
                       threshold: float | None = None) -> list[FingerprintMatch]:
    prints = load_fingerprints() if prints is None else prints
    if not prints or not text:
        return []
    if threshold is None:
        try:
            threshold = float(os.getenv("DLPILOT_FINGERPRINT_THRESHOLD", DEFAULT_THRESHOLD))
        except ValueError:
            threshold = DEFAULT_THRESHOLD
    items = shingles(text)
    sig = minhash(items)
    hits = [FingerprintMatch(p.name, p.label, _containment(p, sig, len(items))) for p in prints]
    return sorted((h for h in hits if h.score >= threshold), key=lambda h: h.score, reverse=True)
