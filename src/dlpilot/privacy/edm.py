"""Exact Data Match (EDM): detect *your* records, not just record-shaped strings.

Modelled on Purview EDM / Symantec EDM. The organisation exports the
sensitive table (customers, employees, ...) to CSV; ``dlpilot edm-build``
turns it into an index that holds only keyed hashes (HMAC-SHA256 with
``DLPILOT_EDM_KEY``, which is *not* stored in the index), so the index file
leaks nothing by itself and cannot be brute-forced without the key.

At scan time candidate values in the message are normalised, hashed and
looked up. A hit on a *primary* column (e.g. TCKN, customer number, e-mail)
is a finding; a value from another column of the same row nearby (name,
phone, IBAN) raises it to the highest confidence. A hit that overlaps an
existing finding (say a checksum-valid TCKN) upgrades that finding instead
of adding a second one. Set ``DLPILOT_EDM_INDEX`` to enable.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from functools import lru_cache
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from typing import Iterable
import warnings

from .finding import Finding


INDEX_VERSION = 1
PROXIMITY_CHARS = 300
# A "number-like" token: 10000000146, TR33, 0532, 123-45, AB1234 ...
_NUM_TOKEN = re.compile(r"(?<![\w@.])\+?[A-Za-z]{0,4}[-./]?\d[0-9A-Za-z\-./]*")
MAX_NUM_TOKENS = 9
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_WORD = re.compile(r"[A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû0-9]+(?:['’][a-zçğıöşü]+)?")


def _fold(text: str) -> str:
    return " ".join(text.replace("I", "ı").replace("İ", "i").lower().split())


def normalise(kind: str, value: str) -> str:
    value = value.strip()
    if kind == "digits":
        return re.sub(r"[^0-9A-Za-z]", "", value).upper()
    if kind == "email":
        return value.lower()
    return _fold(re.sub(r"['’][a-zçğıöşü]+$", "", value))


def infer_kind(values: Iterable[str]) -> str:
    sample = [v.strip() for v in values if v and v.strip()][:200]
    if not sample:
        return "text"
    if sum("@" in v for v in sample) > len(sample) / 2:
        return "email"
    if sum(sum(c.isdigit() for c in v) >= max(4, len(re.sub(r"\W", "", v)) * 0.6) for v in sample) > len(sample) / 2:
        return "digits"
    return "text"


def _key(key: str | bytes | None = None) -> bytes:
    raw = key if key is not None else os.getenv("DLPILOT_EDM_KEY", "").strip()
    if not raw:
        raise ValueError("DLPILOT_EDM_KEY is not set (create one with `dlpilot keygen`)")
    return raw if isinstance(raw, bytes) else raw.encode("utf-8")


def _digest(key: bytes, column: str, norm: str) -> str:
    return hmac.new(key, f"{column}\x1f{norm}".encode("utf-8"), hashlib.sha256).hexdigest()[:20]


def key_fingerprint(key: bytes) -> str:
    return hashlib.sha256(b"dlpilot-edm-fp|" + key).hexdigest()[:12]


def build_index(csv_path: str | Path, out_path: str | Path, primary: Iterable[str] = (),
                columns: Iterable[str] = (), key: str | bytes | None = None) -> dict:
    """Hash a CSV into an EDM index. Returns a summary (no values)."""
    secret = _key(key)
    raw = Path(csv_path).read_text(encoding="utf-8-sig")
    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.DictReader(raw.splitlines(), dialect=dialect))
    if not rows:
        raise ValueError("CSV has no data rows")
    wanted = [c for c in (columns or rows[0].keys()) if c]
    missing = [c for c in wanted if c not in rows[0]]
    if missing:
        raise ValueError(f"Columns not in CSV: {missing}")
    kinds = {c: infer_kind(r.get(c, "") for r in rows) for c in wanted}
    primary = [c for c in primary] or [
        c for c in wanted
        if kinds[c] in {"digits", "email"}
        and sum(len(normalise(kinds[c], r.get(c, ""))) for r in rows) / len(rows) >= 6
    ]
    if not primary:
        raise ValueError("No primary column: pass --primary (a unique identifier column)")
    hashes: dict[str, list[list]] = {}
    for row_no, row in enumerate(rows):
        for col in wanted:
            norm = normalise(kinds[col], row.get(col, "") or "")
            if len(norm) < (3 if kinds[col] == "text" else 5):
                continue
            hashes.setdefault(_digest(secret, col, norm), []).append([row_no, col])
    index = {
        "version": INDEX_VERSION,
        "key_fingerprint": key_fingerprint(secret),
        "columns": {c: kinds[c] for c in wanted},
        "primary": primary,
        "max_words": max(
            (len(normalise("text", r.get(c, "")).split()) for r in rows for c in wanted if kinds[c] == "text"),
            default=1,
        ),
        "rows": len(rows),
        "hashes": hashes,
    }
    Path(out_path).write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    return {"rows": len(rows), "columns": index["columns"], "primary": primary, "hashes": len(hashes)}


@dataclass(frozen=True)
class EdmIndex:
    columns: dict[str, str]
    primary: frozenset[str]
    hashes: dict[str, list]
    max_words: int
    key: bytes


_STATUS: dict[str, str] = {"state": "off"}


def edm_status() -> dict:
    """For /health: "off", "active" or "disabled: <reason>"."""
    load_index()
    return dict(_STATUS)


def _disable(reason: str) -> None:
    if _STATUS.get("state") != f"disabled: {reason}":
        warnings.warn(f"DLPilot EDM disabled: {reason}", RuntimeWarning, stacklevel=3)
    _STATUS["state"] = f"disabled: {reason}"


@lru_cache(maxsize=2)
def _load(path: str, key_fp_env: str) -> EdmIndex | None:
    # Misconfiguration is reported loudly once (warning + /health) instead of
    # failing every scan or being silently ignored.
    file = Path(path)
    if not file.exists():
        _disable(f"index file not found: {path}")
        return None
    if not key_fp_env:
        _disable("DLPILOT_EDM_KEY is not set")
        return None
    data = json.loads(file.read_text(encoding="utf-8"))
    secret = _key()
    if data.get("key_fingerprint") != key_fingerprint(secret):
        _disable("DLPILOT_EDM_KEY does not match the key the index was built with")
        return None
    _STATUS["state"] = "active"
    return EdmIndex(
        columns=dict(data["columns"]), primary=frozenset(data["primary"]),
        hashes=data["hashes"], max_words=min(int(data.get("max_words", 3)), 4), key=secret,
    )


def load_index(path: str | None = None) -> EdmIndex | None:
    path = path or os.getenv("DLPILOT_EDM_INDEX", "").strip()
    if not path:
        _STATUS["state"] = "off"
        return None
    return _load(path, os.getenv("DLPILOT_EDM_KEY", ""))


def _candidates(text: str, index: EdmIndex):
    """Yield (start, end, kind, normalised) spans worth hashing."""
    kinds = set(index.columns.values())
    if "digits" in kinds:
        # Values may be written with spaces ("0532 123 45 67", IBAN groups), so
        # every contiguous run of space-separated number tokens is a candidate.
        tokens = [m for m in _NUM_TOKEN.finditer(text)]
        groups: list[list[re.Match]] = []
        for tok in tokens:
            if groups and text[groups[-1][-1].end():tok.start()] in {" ", "-"}:
                groups[-1].append(tok)
            else:
                groups.append([tok])
        for group in groups:
            for i in range(len(group)):
                for j in range(i, min(len(group), i + MAX_NUM_TOKENS)):
                    start, end = group[i].start(), group[j].end()
                    norm = normalise("digits", text[start:end].rstrip(".-/"))
                    if len(norm) >= 5:
                        yield start, start + len(text[start:end].rstrip(".-/")), "digits", norm
    if "email" in kinds:
        for m in _EMAIL.finditer(text):
            yield m.start(), m.end(), "email", normalise("email", m.group(0))
    if "text" in kinds:
        words = list(_WORD.finditer(text))
        for i in range(len(words)):
            for n in range(1, index.max_words + 1):
                if i + n > len(words):
                    break
                gap = text[words[i].start():words[i + n - 1].end()]
                if "\n" in gap:
                    break
                yield words[i].start(), words[i + n - 1].end(), "text", normalise("text", gap)


def scan_edm(text: str, index: EdmIndex | None = None) -> list[tuple[int, int, int, str, bool]]:
    """Return (start, end, row, column, is_primary) hits. No values are returned."""
    index = index or load_index()
    if index is None or not text:
        return []
    hits = []
    for start, end, kind, norm in _candidates(text, index):
        for col, col_kind in index.columns.items():
            if col_kind != kind:
                continue
            for row, hit_col in index.hashes.get(_digest(index.key, col, norm), ()):
                if hit_col == col:
                    hits.append((start, end, row, col, col in index.primary))
    return hits


# Validated identifiers that keep their own type when an EDM hit lies inside them.
_STRONG_TYPES = frozenset({
    "SECRET", "TCKN", "TR_IBAN", "CREDIT_CARD", "TR_VKN", "TR_MERSIS", "TR_PASSPORT",
})


def apply_edm(text: str, findings: list[Finding], index: EdmIndex | None = None) -> list[Finding]:
    """Upgrade overlapping findings or add EDM_RECORD findings for primary hits."""
    hits = scan_edm(text, index)
    if not hits:
        return findings
    by_row: dict[int, list[tuple[int, int, str, bool]]] = {}
    for start, end, row, col, is_primary in hits:
        by_row.setdefault(row, []).append((start, end, col, is_primary))
    out = list(findings)
    for row, row_hits in by_row.items():
        for start, end, col, is_primary in row_hits:
            if not is_primary:
                continue
            support = sorted({
                c for s, e, c, _ in row_hits
                if c != col and abs(s - start) <= PROXIMITY_CHARS
            })
            score = 0.97 if support else 0.9
            context = "edm:" + "+".join([col] + support)
            overlapping = [i for i, f in enumerate(out) if f.start < end and start < f.end]
            same = next((i for i in overlapping if (out[i].start, out[i].end) == (start, end)), None)
            if same is not None:
                # Same span already detected (e.g. checksum-valid TCKN): upgrade it.
                f = out[same]
                if "edm" not in f.source.split("+"):
                    out[same] = replace(f, score=max(f.score, score), source=f.source + "+edm",
                                        context=f"{f.context}; {context}" if f.context else context,
                                        rule_id=f.rule_id or "edm")
                continue
            strong = [i for i in overlapping if out[i].entity_type in _STRONG_TYPES
                      and out[i].start <= start and end <= out[i].end]
            if strong:
                # The EDM value sits inside a validated identifier (an account
                # number inside an IBAN): upgrade it and keep its full span.
                f = out[strong[0]]
                if "edm" not in f.source.split("+"):
                    out[strong[0]] = replace(f, score=max(f.score, score), source=f.source + "+edm",
                                             context=f"{f.context}; {context}" if f.context else context)
                continue
            # Otherwise (spaCy PERSON over "Hesap MUS-104234", partial overlaps)
            # one EDM finding covers the union, so nothing is left unmasked.
            union_start = min([start] + [out[i].start for i in overlapping])
            union_end = max([end] + [out[i].end for i in overlapping])
            out = [f for i, f in enumerate(out) if i not in set(overlapping)]
            out.append(Finding(entity_type="EDM_RECORD", start=union_start, end=union_end, score=score,
                               source="edm", rule_id="edm", context=context))
    return sorted(out, key=lambda f: (f.start, f.end))


# --- canary (honeytoken) records -------------------------------------------
#
# Fake but checksum-valid TCKNs and IBANs that exist nowhere except in decoy
# documents the organisation plants (a "müşteri listesi" share, a test DB).
# Nobody has a business reason to send one, so a match is treated as a
# confirmed leak: BLOCK, risk 100 and a KVKK 72-hour breach clock. Only keyed
# digests are kept in the canary index (``DLPILOT_EDM_KEY``); the clear values
# go to a separate file for the person who plants them.
#
# A random checksum-valid TCKN may belong to a real citizen (the valid space
# is not much larger than the population), so a TCKN canary alone is never a
# hit: a hit needs an IBAN canary (16 random account digits: a collision is
# negligible) or two different canary values in the same message. Each fake
# record is a TCKN + IBAN pair; plant them together.

CANARY_TYPES = ("TCKN", "TR_IBAN")


def canary_index_path() -> Path:
    from ..paths import runtime_data_dir

    return Path(os.getenv("DLPILOT_CANARY_INDEX", "").strip() or runtime_data_dir() / "canary_index.json")


def _canary_digest(key: bytes, entity_type: str, norm: str) -> str:
    return hmac.new(key, f"canary\x1f{entity_type}\x1f{norm}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def _fake_tckn(rng) -> str:
    from ..validators import valid_tckn

    while True:
        d = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
        d.append(((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10)
        d.append(sum(d) % 10)
        value = "".join(map(str, d))
        if valid_tckn(value):
            return value


def _fake_iban(rng) -> str:
    bban = f"{rng.randint(1, 99999):05d}0" + "".join(str(rng.randint(0, 9)) for _ in range(16))
    check = 98 - int(bban + "2927" + "00") % 97  # "TR" -> 29 27
    return f"TR{check:02d}{bban}"


def generate_canaries(count: int, values_out: str | Path, index_path: str | Path | None = None,
                      key: str | bytes | None = None) -> dict:
    """Create ``count`` fake TCKNs and IBANs; append digests to the canary index."""
    import secrets as _secrets
    from datetime import datetime, timezone

    if not 1 <= count <= 1000:
        raise ValueError("count must be between 1 and 1000")
    secret = _key(key)
    rng = _secrets.SystemRandom()
    index_file = Path(index_path) if index_path else canary_index_path()
    index = {"version": 1, "key_fingerprint": key_fingerprint(secret), "hashes": {}}
    if index_file.exists():
        existing = json.loads(index_file.read_text(encoding="utf-8"))
        if existing.get("key_fingerprint") != index["key_fingerprint"]:
            raise ValueError("canary index was built with a different DLPILOT_EDM_KEY")
        index["hashes"] = dict(existing.get("hashes") or {})
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    pairs = [(_fake_tckn(rng), _fake_iban(rng)) for _ in range(count)]
    rows = [(kind, value, n) for n, pair in enumerate(pairs, 1) for kind, value in zip(CANARY_TYPES, pair)]
    for entity_type, value, _ in rows:
        index["hashes"][_canary_digest(secret, entity_type, normalise("digits", value))] = entity_type
    index_file.parent.mkdir(parents=True, exist_ok=True)
    index_file.write_text(json.dumps(index), encoding="utf-8")
    values_file = Path(values_out)
    values_file.parent.mkdir(parents=True, exist_ok=True)
    new_file = not values_file.exists()
    with values_file.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        if new_file:
            writer.writerow(["type", "value", "record", "created"])
        writer.writerows((t, v, f"{created}#{n}", created) for t, v, n in rows)
    return {"created": len(rows), "index": str(index_file), "values_file": str(values_file),
            "total_canaries": len(index["hashes"])}


@lru_cache(maxsize=2)
def _load_canaries(path: str, mtime: float, key_env: str) -> tuple[bytes, frozenset[str]] | None:
    if not key_env:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    secret = key_env.encode("utf-8")
    if data.get("key_fingerprint") != key_fingerprint(secret):
        warnings.warn("DLPilot canary index ignored: DLPILOT_EDM_KEY does not match", RuntimeWarning, stacklevel=3)
        return None
    return secret, frozenset(data.get("hashes") or {})


def apply_canaries(text: str, findings: list[Finding]) -> list[Finding]:
    """Mark TCKN/IBAN findings whose value is a planted canary (source ``+canary``)."""
    path = canary_index_path()
    if not path.exists():
        return findings
    loaded = _load_canaries(str(path), path.stat().st_mtime, os.getenv("DLPILOT_EDM_KEY", "").strip())
    if loaded is None:
        return findings
    secret, digests = loaded
    hits: dict[int, str] = {}  # finding index -> normalised value
    for i, f in enumerate(findings):
        if f.entity_type in CANARY_TYPES and "canary" not in f.source.split("+"):
            norm = normalise("digits", text[f.start:f.end])
            if _canary_digest(secret, f.entity_type, norm) in digests:
                hits[i] = norm
    confirmed = any(findings[i].entity_type == "TR_IBAN" for i in hits) or len(set(hits.values())) >= 2
    if not confirmed:
        return findings  # a lone TCKN canary may be a real person's number
    return [replace(f, score=1.0, source=f.source + "+canary", rule_id="canary", context="canary") if i in hits else f
            for i, f in enumerate(findings)]
