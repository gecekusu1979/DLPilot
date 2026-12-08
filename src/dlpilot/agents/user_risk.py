"""Adaptive user risk (after Microsoft Purview Adaptive Protection).

The audit log already says what each sender did recently. Each sender
(``sender_ref``, the keyed pseudonym in every audit row) gets a level from
the events inside a sliding window, so a level falls back by itself once
the window has passed (default 7 days, ``DLPILOT_USER_RISK_DAYS`` 5–30):

* ``elevated``: a canary hit or drip alert, 3+ blocks, or 5+ blocks and
  quarantines together;
* ``moderate``: a block, 2+ quarantines (not reported as false positive)
  or 2+ user overrides;
* ``minor``: anything else.

The level tightens decisions (``tighten``): elevated turns MASK into
QUARANTINE and ALLOW-with-sensitive-data into ESCALATE; moderate turns
ALLOW-with-sensitive-data into MASK. Opt-in: ``DLPILOT_USER_RISK=1``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from typing import Iterable

LEVEL_TR = {"minor": "Düşük", "moderate": "Orta", "elevated": "Yüksek"}


def enabled() -> bool:
    return os.getenv("DLPILOT_USER_RISK", "").strip().lower() in {"1", "true", "yes"}


def window_days() -> int:
    from ..paths import env_int

    return env_int("DLPILOT_USER_RISK_DAYS", 7, 5, 30)


@dataclass(frozen=True)
class UserRisk:
    level: str
    blocks: int = 0
    quarantines: int = 0
    overrides: int = 0
    alerts: int = 0
    window_days: int = 7

    def as_dict(self) -> dict:
        return {"level": self.level, "level_tr": LEVEL_TR[self.level], "blocks": self.blocks,
                "quarantines": self.quarantines, "overrides": self.overrides, "alerts": self.alerts,
                "window_days": self.window_days}


def _time(row: dict) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(row.get("timestamp", "")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def assess_user_risk(records: Iterable[dict], sender_ref: str, now: datetime | None = None,
                     days: int | None = None) -> UserRisk:
    days = days or window_days()
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    rows = [r for r in records if (_time(r) or cutoff) > cutoff]
    false_positive = {r.get("parent_event_id") for r in rows if r.get("record_type") == "false_positive_report"}
    # Monitor-mode rows record what *would* have happened; nothing was enforced.
    own = [r for r in rows if not r.get("record_type") and r.get("sender_ref") == sender_ref
           and r.get("review_state") != "monitor_only"]
    own_ids = {r.get("event_id") for r in own}
    blocks = sum(r.get("decision") == "block" for r in own)
    quarantines = sum(r.get("decision") == "quarantine" and r.get("event_id") not in false_positive for r in own)
    alerts = sum(bool({"canary_hit", "drip_exfiltration"} & set(r.get("risk_factors") or ())) for r in own)
    overrides = sum(r.get("record_type") == "user_override"
                    and (r.get("user_ref") == sender_ref or r.get("parent_event_id") in own_ids) for r in rows)
    if alerts or blocks >= 3 or blocks + quarantines >= 5:
        level = "elevated"
    elif blocks or quarantines >= 2 or overrides >= 2:
        level = "moderate"
    else:
        level = "minor"
    return UserRisk(level, blocks, quarantines, overrides, alerts, days)


class UserRiskBook:
    """Reads the audit log once per change (size + mtime) instead of on every message."""

    def __init__(self, audit_path: str | Path):
        self.path = Path(audit_path)
        self._offset = 0
        self._head = b""
        self._rows: list[dict] = []

    def _records(self) -> list[dict]:
        """Rows of the last 30 days; only the newly appended part of the log is parsed."""
        import json

        if not self.path.exists():
            self._offset, self._rows = 0, []
            return []
        with self.path.open("rb") as stream:
            head = stream.read(256)
            size = stream.seek(0, 2)
            if size < self._offset or head != self._head:
                self._offset, self._rows = 0, []  # rewritten (analyst action) or replaced: read again
            stream.seek(self._offset)
            chunk = stream.read()
        complete = chunk[:chunk.rfind(b"\n") + 1]  # leave a half-written last line for next time
        self._offset += len(complete)
        self._head = head
        for line in complete.splitlines():
            try:
                self._rows.append(json.loads(line))
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)  # 30 days is the longest window
        self._rows = [r for r in self._rows if (_time(r) or cutoff) > cutoff]
        return self._rows

    def level_for(self, sender: str, now: datetime | None = None) -> UserRisk | None:
        """None for a generic/default sender label (see drip.GENERIC_SENDERS)."""
        from ..feedback import user_reference
        from .drip import is_generic_sender

        if is_generic_sender(sender):
            return None
        return assess_user_risk(self._records(), user_reference(sender or ""), now=now)


def tighten(decision: str, level: str, sensitive: bool) -> str:
    """Decision after the user-risk adjustment (never looser than ``decision``)."""
    if level == "elevated":
        if decision == "mask":
            return "quarantine"
        if decision == "allow" and sensitive:
            return "escalate"
    if level == "moderate" and decision == "allow" and sensitive:
        return "mask"
    return decision
