"""Value-free detection records shared by all local privacy tools."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    entity_type: str
    start: int
    end: int
    score: float
    source: str
    rule_id: str | None = None
    placeholder: str | None = None


EntityFinding = Finding
