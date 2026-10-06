"""Unified, local detection interface for regex, Presidio and secret rules."""
from __future__ import annotations

from functools import lru_cache

from ..baselines.regex_dlp import find_spans
from .finding import Finding
from .secrets import scan_secrets


_PRIORITY = {
    "SECRET": 100,
    "TCKN": 80,
    "TR_IBAN": 80,
    "CREDIT_CARD": 80,
    "PERSON": 40,
    "EMAIL_ADDRESS": 40,
    "PHONE_NUMBER": 40,
}


@lru_cache(maxsize=1)
def _default_masker():
    from .masker import PresidioMasker

    # Keep detect(text) usable in lightweight/offline installs. When Presidio
    # is installed this still initializes its analyzer; otherwise the masker
    # reports pattern-only mode and regex/secret findings remain available.
    return PresidioMasker(allow_fallback=True)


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
        ))
    return merged


def detect(text: str, *, masker=None, include_presidio: bool = True) -> list[Finding]:
    """Detect PII and credentials without returning matched values.

    ``include_presidio=False`` is intended for constrained test environments
    and explicitly labels those findings as regex/secret-only.
    """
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
    return _merge_findings(candidates)
