"""Analyst accounts, sign-in tokens and case states (Forcepoint / Purview triage style).

* Accounts live in ``DLPILOT_ANALYSTS_FILE`` (default ``data/analysts.json``),
  created with ``dlpilot analyst add <name> --role analyst``. Passwords are
  PBKDF2-SHA256 hashes (600,000 iterations); no password is stored in clear.
* Roles: ``viewer`` (read cases), ``analyst`` (assign / close / review),
  ``admin`` (also reveal a sender's identity with a written reason).
* Sign-in returns a signed bearer token (HMAC-SHA256 with
  ``DLPILOT_SESSION_SECRET``, 8 hours by default, ``DLPILOT_SESSION_HOURS``).
* Case states are derived from append-only ``case_update`` audit rows:
  ``new`` -> ``assigned`` -> ``closed`` (with a resolution). Nothing is edited
  in place, so the hash chain keeps every step.
* Senders appear as pseudonyms (``sender_ref``). When ``DLPILOT_MAP_KEY`` is set
  the audit row also keeps the sender sealed with AES-GCM; an admin can open
  it, and the reveal itself is written to the audit log.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import warnings

ROLES = ("viewer", "analyst", "admin")
RANK = {role: i for i, role in enumerate(ROLES)}
CASE_STATES = ("new", "assigned", "closed")
RESOLUTIONS = ("true_positive", "false_positive", "benign", "policy_exception")
CASE_DECISIONS = {"mask", "escalate", "quarantine", "block"}
_ITERATIONS = 600_000
_EPHEMERAL = secrets.token_bytes(32)
_DUMMY: list[str] = []  # same-cost hash for unknown names, made on first use


class AuthError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def analysts_path() -> Path:
    return Path(os.getenv("DLPILOT_ANALYSTS_FILE", "data/analysts.json"))


def hash_password(password: str, salt: bytes | None = None, iterations: int = _ITERATIONS) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    probe = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(probe.hex(), digest)


def load_users(path: Path | None = None) -> dict[str, dict]:
    path = path or analysts_path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("users", {})


def add_user(name: str, password: str, role: str, path: Path | None = None) -> None:
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if len(password) < 10:
        raise ValueError("password must be at least 10 characters")
    path = path or analysts_path()
    users = load_users(path)
    users[name.strip().lower()] = {"role": role, "password": hash_password(password)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"users": users}, ensure_ascii=False, indent=2), encoding="utf-8")


def _secret() -> bytes:
    value = os.getenv("DLPILOT_SESSION_SECRET", "")
    if not value:
        warnings.warn("DLPILOT_SESSION_SECRET is not set; sign-in tokens end when the API restarts",
                      RuntimeWarning, stacklevel=3)
        return _EPHEMERAL
    return value.encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(name: str, role: str, now: datetime | None = None) -> tuple[str, str]:
    now = now or datetime.now(timezone.utc)
    try:
        hours = float(os.getenv("DLPILOT_SESSION_HOURS", "8"))
    except ValueError:
        hours = 8.0
    expires = now + timedelta(hours=hours)
    payload = _b64(json.dumps({"sub": name, "role": role, "exp": int(expires.timestamp())}).encode())
    sig = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}", expires.isoformat()


def login(name: str, password: str, path: Path | None = None) -> dict:
    user = load_users(path).get((name or "").strip().lower())
    # Hash even for unknown users, at the same cost, so timing does not reveal valid names.
    if not user and not _DUMMY:
        _DUMMY.append(hash_password(secrets.token_hex(8)))
    stored = user["password"] if user else _DUMMY[0]
    if not check_password(password or "", stored) or not user:
        raise AuthError(401, "Kullanıcı adı veya parola hatalı")
    token, expires = issue_token(name.strip().lower(), user["role"])
    return {"token": token, "role": user["role"], "expires_at": expires}


def verify_token(token: str, now: datetime | None = None) -> dict:
    try:
        payload, sig = token.split(".")
    except (ValueError, AttributeError) as exc:
        raise AuthError(401, "Geçersiz oturum") from exc
    expected = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        raise AuthError(401, "Geçersiz oturum")
    claims = json.loads(_unb64(payload))
    now = now or datetime.now(timezone.utc)
    if claims.get("exp", 0) < now.timestamp():
        raise AuthError(401, "Oturum süresi doldu")
    if claims.get("role") not in ROLES:
        raise AuthError(403, "Bilinmeyen rol")
    return claims


def require(claims: dict, role: str) -> None:
    if RANK.get(claims.get("role"), -1) < RANK[role]:
        raise AuthError(403, f"Bu işlem için '{role}' yetkisi gerekiyor")


# ---- sender pseudonyms ---------------------------------------------------

def sender_fields(event_id: str, sender: str) -> dict:
    """Audit-row fields for the sender: a pseudonym, plus a sealed copy if a key is set."""
    from .feedback import user_reference

    out = {"sender_ref": user_reference(sender)}
    if sender and os.getenv("DLPILOT_MAP_KEY", "").strip():
        try:
            from .privacy.pseudonymize import seal_mapping
            out["sender_sealed"] = seal_mapping({"sender": sender}, context=f"sender|{event_id}")
        except (RuntimeError, ValueError, ImportError):
            pass
    return out


def reveal_sender(row: dict) -> str:
    from .privacy.pseudonymize import open_mapping

    sealed = row.get("sender_sealed")
    if not sealed:
        raise AuthError(409, "Bu olay için mühürlü gönderen kaydı yok (DLPILOT_MAP_KEY ayarlı değildi)")
    return open_mapping(sealed, context=f"sender|{row['event_id']}")["sender"]


# ---- cases ---------------------------------------------------------------

def is_case(row: dict) -> bool:
    return (not row.get("record_type") and row.get("decision") in CASE_DECISIONS
            and row.get("review_state") != "monitor_only")


def case_update_row(original: dict, actor: str, state: str, *, assignee: str = "",
                    resolution: str = "", note: str = "") -> dict:
    if state not in CASE_STATES:
        raise AuthError(422, f"state must be one of {CASE_STATES}")
    if state == "closed" and resolution not in RESOLUTIONS:
        raise AuthError(422, f"resolution must be one of {RESOLUTIONS}")
    return {
        "event_id": f"{original['event_id']}:case-{secrets.token_hex(4)}",
        "record_type": "case_update",
        "parent_event_id": original["event_id"],
        "case_state": state,
        "assignee": assignee or None,
        "resolution": resolution or None,
        "actor": actor,
        "analyst_note": note,
        "decision": original.get("decision"),
    }


def build_cases(records) -> list[dict]:
    """Current state of every case, newest first, without content or identities."""
    cases: dict[str, dict] = {}
    for row in records:
        if is_case(row):
            cases[row["event_id"]] = {
                "event_id": row["event_id"], "timestamp": row.get("timestamp"),
                "decision": row.get("decision"), "channel": row.get("channel"),
                "sender_ref": row.get("sender_ref", "unspecified"),
                "sender_role": row.get("sender_role"), "recipient_external": row.get("recipient_external"),
                "pii_types": row.get("pii_types", []), "risk_types": row.get("risk_types", []),
                "risk_tier": row.get("risk_tier"), "review_state": row.get("review_state"),
                "case_state": "new", "assignee": None, "resolution": None, "updated_at": row.get("timestamp"),
                "identity_sealed": bool(row.get("sender_sealed")),
            }
        elif row.get("record_type") == "case_update" and row.get("parent_event_id") in cases:
            case = cases[row["parent_event_id"]]
            case["case_state"] = row.get("case_state", case["case_state"])
            if row.get("assignee"):
                case["assignee"] = row["assignee"]
            if row.get("resolution"):
                case["resolution"] = row["resolution"]
            case["updated_at"] = row.get("timestamp")
    return sorted(cases.values(), key=lambda c: str(c.get("timestamp") or ""), reverse=True)
