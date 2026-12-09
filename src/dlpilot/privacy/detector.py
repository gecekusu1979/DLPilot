"""Unified, local detection interface for regex, Presidio and secret rules."""
from __future__ import annotations

import base64
import binascii
from dataclasses import replace
from functools import lru_cache
import re

from ..baselines.regex_dlp import find_spans
from .finding import Finding
from .context import apply_context
from .edm import apply_canaries, apply_edm, load_index
from .secrets import scan_secrets
from .turkish_kvkk import scan_turkish_identifiers, scan_turkish_kvkk
from .turkish_names import scan_turkish_names
from .evasion import view_findings
from .special_categories import scan_special_categories
from .learned_ner import scan_learned_pii
from .business_secrets import scan_codenames
from .card_details import scan_card_details
from .employee_records import scan_employee_records


_PRIORITY = {
    "SECRET": 100,
    "EDM_RECORD": 85,
    "TCKN": 80,
    "TR_IBAN": 80,
    "CREDIT_CARD": 80,
    "CARD_CVV": 80,
    "CARD_EXPIRY": 60,
    "EMPLOYEE_RECORD": 60,
    "PROJECT_CODENAME": 55,
    "HEALTH_DATA": 75,
    "BIOMETRIC_DATA": 75,
    "SENSITIVE_PERSONAL": 75,
    "TR_PASSPORT": 70,
    "TR_VKN": 70,
    "TR_MERSIS": 70,
    "TR_ADDRESS": 50,
    "TR_PERSON_CONTEXT": 45,
    "TR_PERSON": 44,
    "TR_PLATE": 35,
    "PERSON": 40,
    # Above the person types: a NER model often tags the name inside
    # "ahmet.dogan@pm.me"; the address as a whole is the finding.
    "EMAIL_ADDRESS": 46,
    "PHONE_NUMBER": 46,
}


@lru_cache(maxsize=1)
def _default_masker():
    from .masker import PresidioMasker

    # Keep detect(text) usable in lightweight/offline installs. When Presidio
    # is installed this still initializes its analyzer; otherwise the masker
    # reports pattern-only mode and regex/secret findings remain available.
    return PresidioMasker(allow_fallback=True)


# Presidio validates the TLD, so test/internal addresses ("x@proton.invalid",
# "ad@intranet") were missed. Any local@domain is an address for DLP purposes.
_EMAIL = re.compile(r"(?<![\w.+\-@])[\w.+\-]{1,64}@(?=[\w\-.]*[^\W\d_])[^\W_][\w\-]{0,62}(?:\.[\w\-]{2,63})*(?<![.\-])(?![\w@\-])")


_ASSET = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|ico|bmp|pdf|js|css|ts|py|json|woff2?)$", re.I)  # logo@2x.png


def _email_findings(text: str) -> list[Finding]:
    return [Finding(entity_type="EMAIL_ADDRESS", start=m.start(), end=m.end(), score=0.85,
                    source="regex", rule_id="email")
            for m in _EMAIL.finditer(text)
            if not m.group(0).startswith((".", "-")) and not _ASSET.search(m.group(0))
            and not _not_an_address(m.group(0))]


def _not_an_address(value: str) -> bool:
    """A dot-less domain is allowed ("ad@intranet", "destek@sunucu1"), but "14@salon-3"
    (a time and a room) is not an address: digits-only local part and a digit in the domain."""
    local, _, domain = value.partition("@")
    return "." not in domain and local.isdigit() and any(c.isdigit() for c in domain)


def _merge_findings(findings: list[Finding]) -> list[Finding]:
    """Deduplicate identical spans and conservatively merge overlaps."""
    exact: dict[tuple[int, int, str], Finding] = {}
    for item in findings:
        key = (item.start, item.end, item.entity_type)
        previous = exact.get(key)
        if previous is None:
            exact[key] = item
        else:
            exact[key] = Finding(
                entity_type=item.entity_type,
                start=item.start,
                end=item.end,
                score=max(item.score, previous.score),
                source="+".join(sorted(set((item.source + "+" + previous.source).split("+")))),
                rule_id=previous.rule_id or item.rule_id,
                context=previous.context or item.context,
            )

    ordered = sorted(exact.values(), key=lambda item: (item.start, item.end, item.entity_type))
    merged: list[Finding] = []
    for current in ordered:
        if not merged or current.start >= merged[-1].end:
            merged.append(current)
            continue
        previous = merged.pop()
        winner = max((previous, current), key=lambda item: _PRIORITY.get(item.entity_type, 0))
        merged.append(Finding(
            entity_type=winner.entity_type,
            start=min(previous.start, current.start),
            end=max(previous.end, current.end),
            score=max(previous.score, current.score),
            source="+".join(sorted(set((previous.source + "+" + current.source).split("+")))),
            rule_id=winner.rule_id,
            context=winner.context,
        ))
    return merged


_INVISIBLE = frozenset("\u200b\u200c\u200d\u2060\ufeff\u00ad\u180e")
_B64_TOKEN = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{12,}={0,2}(?![A-Za-z0-9+/=])")
_B64_DECODE_CAP = 65_536  # characters of one blob decoded (a multiple of 4)
_DECODED_TYPES = frozenset({"TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET", "TR_PASSPORT", "HEALTH_DATA"})


def _strip_invisible(text: str) -> tuple[str, list[int]] | None:
    """Drop zero-width/soft-hyphen characters; returns (clean, index map) or None."""
    if not any(ch in _INVISIBLE for ch in text):
        return None
    clean, index = [], []
    for i, ch in enumerate(text):
        if ch not in _INVISIBLE:
            clean.append(ch)
            index.append(i)
    return "".join(clean), index


# "4 1 1 1 1 1 1 1 ..." / "T R 3 3 0 0 ...": ten or more single characters
# separated by single spaces (characters typed apart to dodge regexes).
_SPACED_RUN = re.compile(r"(?<!\S)[0-9A-Za-z]{1,4}(?: {1,2}[0-9A-Za-z]){9,}(?!\S)")


def _collapse_spaced(text: str) -> tuple[str, list[int]] | None:
    runs = list(_SPACED_RUN.finditer(text))
    if not runs:
        return None
    clean, index, cursor = [], [], 0
    for run in runs:
        for i in range(cursor, run.start()):
            clean.append(text[i])
            index.append(i)
        for i in range(run.start(), run.end()):
            if text[i] != " ":
                clean.append(text[i])
                index.append(i)
        cursor = run.end()
    for i in range(cursor, len(text)):
        clean.append(text[i])
        index.append(i)
    return "".join(clean), index


def _decoded_payload_findings(text: str, masker, include_presidio: bool, _depth: int = 0) -> list[Finding]:
    """Flag base64 blobs whose *decoded* text contains sensitive data."""
    out = []
    tried = 0
    for match in _B64_TOKEN.finditer(text[:200_000]):
        token = match.group(0)
        # Ordinary long words ("Mahallesinde") are not worth a decode and must
        # not use up the budget before the real blob.
        if not (any(c.isdigit() or c in "+/=" for c in token)
                or (sum(c.isupper() for c in token) >= 2 and sum(c.islower() for c in token) >= 2)):
            continue
        tried += 1
        if tried > 32:
            break
        if len(token) > _B64_DECODE_CAP:
            token = token[:_B64_DECODE_CAP]  # long blobs: scan the first 48 KB of payload
        try:
            raw = base64.b64decode(token + "=" * (-len(token) % 4), validate=True)
            decoded = raw.decode("utf-8", errors="ignore" if len(token) == _B64_DECODE_CAP else "strict")
        except (ValueError, UnicodeDecodeError, binascii.Error):
            continue
        if not decoded or sum(c.isprintable() or c in "\r\n\t" for c in decoded) / len(decoded) < 0.9:
            continue
        inner = [f for f in detect(decoded, masker=masker, include_presidio=include_presidio, _depth=_depth + 1)
                 if f.entity_type in _DECODED_TYPES]
        if inner:
            best = max(inner, key=lambda f: (_PRIORITY.get(f.entity_type, 0), f.score))
            out.append(Finding(entity_type=best.entity_type, start=match.start(), end=match.end(),
                               score=min(best.score, 0.8), source="decoded_base64",
                               rule_id=best.rule_id, context="base64"))
    return out


def detect(text: str, *, masker=None, include_presidio: bool = True, _depth: int = 0) -> list[Finding]:
    """Detect PII and credentials without returning matched values.

    ``include_presidio=False`` is intended for constrained test environments
    and explicitly labels those findings as regex/secret-only. Zero-width
    characters are ignored (offsets still refer to ``text``) and base64 blobs
    that decode to sensitive data are flagged as a whole.
    """
    stripped = _strip_invisible(text)
    if stripped is not None:
        clean, index = stripped
        inner = detect(clean, masker=masker, include_presidio=include_presidio, _depth=_depth)
        return [
            replace(f, start=index[f.start], end=index[f.end - 1] + 1, source=f.source + "+deobfuscated")
            for f in inner if f.end > f.start
        ]
    candidates = [
        Finding(entity_type=kind, start=start, end=end, score=score, source="regex")
        for kind, start, end, score in find_spans(text)
    ]
    if include_presidio:
        engine = masker or _default_masker()
        candidates.extend(engine._presidio_findings(text))
    candidates.extend(
        Finding(
            entity_type="SECRET", start=item.start, end=item.end,
            score=item.confidence, source="secret_scanner", rule_id=item.rule_id,
        )
        for item in scan_secrets(text)
    )
    if _depth < 2:  # depth 1 follows a value encoded twice (base64 of base64, hex of base64)
        candidates.extend(_decoded_payload_findings(text, masker, include_presidio, _depth))
    if _depth == 0:
        # hex / percent / HTML / full-width / separators / reversed / ROT13 / number words
        direct = [(c.entity_type, c.start, c.end) for c in candidates]
        candidates.extend(
            v for v in view_findings(text, deep_scan=lambda t: [
                f for f in detect(t, masker=masker, include_presidio=False, _depth=1)
                if f.entity_type in _DECODED_TYPES])
            # a value already visible as is keeps its plain source label
            # (a backwards card/TCKN inside a forward IBAN is not a second finding)
            if not any((k == v.entity_type or (v.context in ("reversed", "rot13")
                                               and v.entity_type in ("TCKN", "CREDIT_CARD", "TR_VKN")))
                       and s < v.end and v.start < e
                       for k, s, e in direct))
        collapsed = _collapse_spaced(text)
        if collapsed is not None:
            clean, index = collapsed
            for f in detect(clean, masker=masker, include_presidio=False, _depth=1):
                if f.entity_type in _DECODED_TYPES:
                    candidates.append(replace(f, start=index[f.start], end=index[f.end - 1] + 1,
                                              source=f.source + "+deobfuscated"))
    candidates.extend(_email_findings(text))
    candidates.extend(scan_turkish_kvkk(text))
    candidates.extend(scan_special_categories(text))  # KVKK md. 6 terms tied to a person
    candidates.extend(scan_turkish_identifiers(text))
    candidates.extend(scan_employee_records(text))  # salary, dismissal ... tied to a named person
    candidates.extend(scan_codenames(text))  # organisation's project code names (opt-in list)
    if include_presidio:
        candidates.extend(scan_turkish_names(text))
        candidates.extend(scan_learned_pii(text))  # opt-in: DLPILOT_PII_NER_MODEL
    merged = _merge_findings(candidates)
    card_details = scan_card_details(text, merged)  # CVV / expiry next to a card number
    if card_details:
        merged = _merge_findings(merged + card_details)
    # Purview-style confidence: checksum-valid identifiers are "medium" alone
    # and "high" with a supporting keyword nearby (context.py).
    contextual = apply_context(text, merged)
    # Exact Data Match against the organisation's own records (opt-in).
    index = load_index()
    matched = apply_edm(text, contextual, index) if index is not None else contextual
    return apply_canaries(text, matched)  # planted honeytoken values (opt-in index)
