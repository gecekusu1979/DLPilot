"""Pseudonymisation styles beyond ``<TYPE_n>`` placeholders, and a sealed map.

* ``hmac``: keyed, deterministic tokens such as ``<PERSON_3f9a1c2e>``. The
  same value gets the same token across messages and days (useful for
  analytics, de-duplication and an LLM that must track "the same customer"),
  but it cannot be reversed without the map. Key: ``DLPILOT_PSEUDONYM_KEY``.
* ``partial``: keeps what a human needs to recognise the record
  (last 4 digits of a TCKN/IBAN/card, first letter of a name, the e-mail
  domain); secrets and KVKK Art. 6 data are never partially shown.
* ``seal_mapping`` / ``open_mapping``: AES-256-GCM encryption of the
  placeholder -> value map so a gateway can mask, call the LLM, and restore
  later without keeping PII in clear text. Key: ``DLPILOT_MAP_KEY``
  (``dlpilot keygen``). Needs the ``cryptography`` package.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
from typing import Sequence
import warnings

from .finding import SIGNAL_TYPES, Finding


STYLES = ("placeholder", "hmac", "partial")
_SHORT_TYPES = {
    "TR_IBAN": "IBAN", "CREDIT_CARD": "CARD", "HEALTH_DATA": "HEALTH", "BIOMETRIC_DATA": "BIOMETRIC",
    "SENSITIVE_PERSONAL": "KVKK6", "TR_ADDRESS": "ADDRESS", "TR_PERSON_CONTEXT": "PERSON",
    "TR_PERSON": "PERSON", "TR_VKN": "VKN", "TR_MERSIS": "MERSIS", "TR_PASSPORT": "PASSPORT",
    "TR_PLATE": "PLATE", "EDM_RECORD": "EDM", "CARD_CVV": "CVV", "CARD_EXPIRY": "EXPIRY",
    "EMPLOYEE_RECORD": "EMPLOYEE", "PROJECT_CODENAME": "CODENAME",
}
NEVER_PARTIAL = frozenset({"SECRET", "CARD_CVV", "CARD_EXPIRY", "EMPLOYEE_RECORD", "PROJECT_CODENAME", "HEALTH_DATA", "BIOMETRIC_DATA", "SENSITIVE_PERSONAL", "TR_ADDRESS"})
_NUMERIC_TYPES = frozenset({"TCKN", "TR_IBAN", "CREDIT_CARD", "PHONE_NUMBER", "TR_VKN", "TR_MERSIS"})
_EPHEMERAL_KEY: bytes | None = None


def short_type(entity_type: str) -> str:
    return _SHORT_TYPES.get(entity_type, entity_type)


def _pseudonym_key() -> bytes:
    global _EPHEMERAL_KEY
    raw = os.getenv("DLPILOT_PSEUDONYM_KEY", "").strip()
    if raw:
        return raw.encode("utf-8")
    if _EPHEMERAL_KEY is None:
        _EPHEMERAL_KEY = secrets.token_bytes(32)
        warnings.warn(
            "DLPILOT_PSEUDONYM_KEY is not set; HMAC pseudonyms are stable only within this process.",
            RuntimeWarning, stacklevel=3,
        )
    return _EPHEMERAL_KEY


def _normalize(entity_type: str, value: str) -> str:
    if entity_type in _NUMERIC_TYPES:
        return re.sub(r"[^0-9A-Za-z]", "", value).upper()
    return " ".join(value.replace("I", "ı").replace("İ", "i").lower().split())


def hmac_token(entity_type: str, value: str, key: bytes | None = None) -> str:
    key = key if key is not None else _pseudonym_key()
    msg = f"{entity_type}\x1f{_normalize(entity_type, value)}".encode("utf-8")
    return f"<{short_type(entity_type)}_{hmac.new(key, msg, hashlib.sha256).hexdigest()[:8]}>"


def _mask_chars(value: str, keep_head: int, keep_tail: int) -> str:
    """Replace letters/digits with '*' except the first/last few, keeping separators."""
    positions = [i for i, ch in enumerate(value) if ch.isalnum()]
    keep = set(positions[:keep_head]) | set(positions[len(positions) - keep_tail:] if keep_tail else [])
    return "".join(ch if (not ch.isalnum() or i in keep) else "*" for i, ch in enumerate(value))


def partial_mask(entity_type: str, value: str) -> str | None:
    """Partially masked value, or ``None`` when the type must be fully masked."""
    if entity_type in NEVER_PARTIAL:
        return None
    if entity_type in {"TCKN", "CREDIT_CARD", "TR_VKN", "TR_PASSPORT"}:
        return _mask_chars(value, 0, 4)
    if entity_type == "TR_IBAN":
        return _mask_chars(value, 2, 4)
    if entity_type in {"PHONE_NUMBER", "TR_MERSIS"}:
        return _mask_chars(value, 0, 2)
    if entity_type == "EMAIL_ADDRESS" and "@" in value:
        local, domain = value.split("@", 1)
        return (local[:1] + "***@" + domain) if local else None
    if entity_type in {"PERSON", "TR_PERSON", "TR_PERSON_CONTEXT"}:
        return " ".join(word[:1] + "***" for word in value.split())
    if entity_type == "TR_PLATE":
        return _mask_chars(value, 2, 0)
    return None


def pseudonymize(text: str, findings: Sequence[Finding], style: str = "hmac",
                 key: bytes | None = None) -> tuple[str, dict[str, str]]:
    """Replace findings in ``text``; returns (text, token -> original value)."""
    if style not in STYLES:
        raise ValueError(f"Unknown pseudonymisation style: {style!r}")
    ordered = sorted((f for f in findings if f.entity_type not in SIGNAL_TYPES), key=lambda f: (f.start, f.end))
    mapping: dict[str, str] = {}
    counts: dict[str, int] = {}
    pieces: list[str] = []
    cursor = 0
    for item in ordered:
        if item.start < cursor:
            continue  # overlapping finding already replaced
        value = text[item.start:item.end]
        kind = short_type(item.entity_type)
        replacement = None
        if style == "partial":
            replacement = partial_mask(item.entity_type, value)
        elif style == "hmac":
            replacement = hmac_token(item.entity_type, value, key)
        if replacement is None:  # placeholder style, or partial not allowed for this type
            counts[kind] = counts.get(kind, 0) + 1
            replacement = f"<{kind}_{counts[kind]}>"
        if replacement.startswith("<"):
            mapping[replacement] = value
        pieces.append(text[cursor:item.start])
        pieces.append(replacement)
        cursor = item.end
    pieces.append(text[cursor:])
    return "".join(pieces), mapping


# --- sealed (encrypted) placeholder map -----------------------------------

_SEAL_PREFIX = "dlpmap1."


def generate_map_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


def _map_key(key: str | bytes | None) -> bytes:
    raw = key if key is not None else os.getenv("DLPILOT_MAP_KEY", "").strip()
    if not raw:
        raise ValueError("DLPILOT_MAP_KEY is not set (create one with `dlpilot keygen`)")
    if isinstance(raw, bytes) and len(raw) == 32:
        return raw
    try:
        decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except (ValueError, TypeError) as exc:
        raise ValueError("DLPILOT_MAP_KEY must be 32 bytes, url-safe base64") from exc
    if len(decoded) != 32:
        raise ValueError("DLPILOT_MAP_KEY must decode to 32 bytes")
    return decoded


def _aesgcm(key: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:  # optional dependency
        raise RuntimeError('Sealed maps need `pip install -e ".[crypto]"`') from exc
    return AESGCM(key)


def seal_mapping(mapping: dict[str, str], key: str | bytes | None = None, context: str = "",
                 suffixes: dict[str, list[str]] | None = None) -> str:
    """Encrypt a placeholder map. ``context`` (e.g. an event id) is bound as AAD.

    ``suffixes`` (the case suffixes the original text had after each value)
    travel with the map so a later restore keeps them as written.
    """
    nonce = secrets.token_bytes(12)
    payload = {"m": mapping, "s": {k: list(v) for k, v in (suffixes or {}).items()}}
    plain = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    sealed = _aesgcm(_map_key(key)).encrypt(nonce, plain, b"dlpilot-map-v1|" + context.encode("utf-8"))
    return _SEAL_PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode("ascii")


def open_mapping(token: str, key: str | bytes | None = None, context: str = "") -> dict[str, str]:
    return open_sealed(token, key, context)[0]


def open_sealed(token: str, key: str | bytes | None = None,
                context: str = "") -> tuple[dict[str, str], dict[str, list[str]]]:
    if not token.startswith(_SEAL_PREFIX):
        raise ValueError("Not a DLPilot sealed map")
    blob = base64.urlsafe_b64decode(token[len(_SEAL_PREFIX):])
    try:
        plain = _aesgcm(_map_key(key)).decrypt(blob[:12], blob[12:], b"dlpilot-map-v1|" + context.encode("utf-8"))
    except Exception as exc:  # InvalidTag: wrong key, context or tampered token
        raise ValueError("Sealed map could not be opened (wrong key/context or tampered)") from exc
    data = json.loads(plain)
    if not isinstance(data, dict) or not isinstance(data.get("m"), dict):
        raise ValueError("Sealed map payload is not a mapping")
    mapping = {str(k): str(v) for k, v in data["m"].items()}
    suffixes = {str(k): [str(x) for x in v] for k, v in (data.get("s") or {}).items()}
    return mapping, suffixes
