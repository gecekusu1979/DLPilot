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
    context: str | None = None

    @property
    def confidence(self) -> str:
        """Purview-style tier: high (>=0.85), medium (>=0.75) or low."""
        if self.score >= 0.85:
            return "high"
        if self.score >= 0.75:
            return "medium"
        return "low"


EntityFinding = Finding


# Findings that describe the message rather than a value in it (an attachment
# that could not be opened, a sensitivity label, business-secret wording).
# They take part in the decision but are never replaced in the text.
SIGNAL_TYPES = frozenset({"UNSCANNABLE_ATTACHMENT", "SENSITIVITY_LABEL", "CONFIDENTIAL_BUSINESS"})
