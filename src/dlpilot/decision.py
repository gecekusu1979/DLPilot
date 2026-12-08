"""Shared decision and role constants used across policy layers."""

VALID_ROLES = ("general", "hr", "finance", "legal", "it", "security")
DECISION_SEVERITY: dict[str, int] = {
    "allow": 0,
    "mask": 1,
    "escalate": 2,
    "quarantine": 3,
    "block": 4,
}
