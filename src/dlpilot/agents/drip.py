"""Slow ("drip") exfiltration: many identifiers sent a few at a time.

A sender who mails two TCKNs a day looks harmless message by message; over
a week that is a customer list. ``DripTracker`` keeps, per sender, which
distinct TCKN / IBAN / card values were sent inside a sliding window
(default 7 days). Neither the values nor the sender are stored: both are
HMAC-SHA256 digests keyed with ``DLPILOT_PSEUDONYM_KEY`` (the key behind
``--mode hmac``), so the state file is useless without the key.

When the window total reaches the threshold (default 20) the message that
crosses it is escalated with the risk factor ``drip_exfiltration``.

Opt-in: ``DLPILOT_DRIP=1`` (state ``data/drip_state.json`` or
``DLPILOT_DRIP_STATE``), ``DLPILOT_DRIP_DAYS``, ``DLPILOT_DRIP_THRESHOLD``.
The clock is injectable for tests.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from threading import Lock
from typing import Callable
import uuid

from ..paths import env_int, runtime_data_dir
from ..privacy.pseudonymize import _pseudonym_key

TRACKED_TYPES = frozenset({"TCKN", "TR_IBAN", "CREDIT_CARD"})
# Default labels the CLI/API/integrations use when no real sender is known.
# Pooling everyone under one of them would mix unrelated people, so they are
# never tracked (drip) nor rated (user risk).
GENERIC_SENDERS = frozenset({"", "unspecified", "api-client", "file-upload", "cli", "mcp-agent", "ui-input",
                             "llm-user", "outlook-user", "study", "anonymous"})


def is_generic_sender(sender: str | None) -> bool:
    return (sender or "").strip().lower() in GENERIC_SENDERS


@dataclass(frozen=True)
class DripResult:
    window_count: int  # distinct values from this sender inside the window, this message included
    new_values: int
    threshold: int
    window_days: int

    @property
    def exceeded(self) -> bool:
        return self.window_count >= self.threshold

    def as_dict(self) -> dict:
        return {"window_count": self.window_count, "new_values": self.new_values,
                "threshold": self.threshold, "window_days": self.window_days, "exceeded": self.exceeded}


class DripTracker:
    def __init__(self, path: str | Path | None = None, window_days: int | None = None,
                 threshold: int | None = None, clock: Callable[[], datetime] | None = None,
                 key: bytes | None = None):
        self.path = Path(path or os.getenv("DLPILOT_DRIP_STATE", "") or runtime_data_dir() / "drip_state.json")
        self.window_days = window_days or env_int("DLPILOT_DRIP_DAYS", 7, 1, 90)
        self.threshold = threshold or env_int("DLPILOT_DRIP_THRESHOLD", 20, 2, 100_000)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._key = key
        self._lock = Lock()

    @classmethod
    def from_env(cls) -> "DripTracker | None":
        if os.getenv("DLPILOT_DRIP", "").strip().lower() not in {"1", "true", "yes"}:
            return None
        if not os.getenv("DLPILOT_PSEUDONYM_KEY", "").strip():
            # A per-process random key would orphan the state on every restart.
            import warnings
            warnings.warn("DLPILOT_DRIP is on but DLPILOT_PSEUDONYM_KEY is not set; drip detection disabled.",
                          RuntimeWarning, stacklevel=2)
            return None
        return cls()

    def _digest(self, label: str, value: str) -> str:
        key = self._key if self._key is not None else _pseudonym_key()
        return hmac.new(key, f"drip\x1f{label}\x1f{value}".encode("utf-8"), hashlib.sha256).hexdigest()[:24]

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def observe(self, sender: str, text: str, findings) -> DripResult | None:
        """Record this message's identifiers; None when there are none or the sender is generic."""
        if is_generic_sender(sender):
            return None
        values = {
            self._digest(f.entity_type, re.sub(r"[^0-9A-Za-z]", "", text[f.start:f.end]).upper())
            for f in findings if f.entity_type in TRACKED_TYPES
        }
        if not values:
            return None
        now = self.clock()
        cutoff = (now - timedelta(days=self.window_days)).isoformat()
        who = self._digest("sender", (sender or "unspecified").strip().lower())
        with self._lock:
            state = self._load()
            seen = {d: ts for d, ts in state.get(who, {}).items() if ts >= cutoff}
            new = len(values - seen.keys())
            for digest in values:
                seen[digest] = now.isoformat()  # refresh: a value sent again stays in the window
            state = {k: v for k, v in state.items() if k != who and any(ts >= cutoff for ts in v.values())}
            state[who] = seen
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f"{self.path.name}.{uuid.uuid4().hex}.tmp")
            tmp.write_text(json.dumps(state), encoding="utf-8")
            os.replace(tmp, self.path)
        return DripResult(len(seen), new, self.threshold, self.window_days)
