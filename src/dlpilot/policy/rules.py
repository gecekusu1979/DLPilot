"""Validated, versioned local rules that can only tighten DLP decisions."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Lock
import uuid

from ..decision import DECISION_SEVERITY, VALID_ROLES
from ..paths import runtime_data_dir


DATA_TYPES = frozenset({"tckn", "iban", "card"})
RECIPIENT_SCOPES = frozenset({"any", "external", "internal"})
CHANNELS = frozenset({"email", "file", "paste", "code"})
RULE_ACTIONS = frozenset({"escalate", "quarantine", "block"})
STORE_SCHEMA_VERSION = 1
_STORE_LOCK = Lock()


def new_rule_id() -> str:
    return uuid.uuid4().hex[:12]


def normalize_rule(rule: dict) -> dict:
    if not isinstance(rule, dict):
        raise ValueError("Each policy rule must be an object.")
    rule_id = str(rule.get("id", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", rule_id):
        raise ValueError("Rule ID must contain 1-64 letters, numbers, dots, underscores or hyphens.")
    name = str(rule.get("name", "")).strip()
    if not name or len(name) > 80:
        raise ValueError("Rule name must contain 1-80 characters.")

    def selected(field: str, allowed: frozenset[str], *, required: bool = False) -> list[str]:
        value = rule.get(field, [])
        if not isinstance(value, (list, tuple, set, frozenset)):
            raise ValueError(f"{field} must be a list.")
        values = sorted({str(item).strip().lower() for item in value})
        if required and not values:
            raise ValueError(f"Select at least one {field.replace('_', ' ')}.")
        if not set(values) <= allowed:
            raise ValueError(f"Unsupported {field.replace('_', ' ')} value.")
        return values

    data_types = selected("data_types", DATA_TYPES, required=True)
    recipient_scope = str(rule.get("recipient_scope", "any")).strip().lower()
    if recipient_scope not in RECIPIENT_SCOPES:
        raise ValueError("Unsupported recipient scope.")
    sender_roles = selected("sender_roles", frozenset(VALID_ROLES))
    channels = selected("channels", CHANNELS)
    action = str(rule.get("action", "")).strip().lower()
    if action not in RULE_ACTIONS:
        raise ValueError("Custom rules may only escalate, quarantine or block.")
    return {
        "id": rule_id,
        "name": name,
        "data_types": data_types,
        "recipient_scope": recipient_scope,
        "sender_roles": sender_roles,
        "channels": channels,
        "action": action,
    }


def normalize_rules(rules) -> list[dict]:
    if not isinstance(rules, (list, tuple)):
        raise ValueError("Policy rules must be a list.")
    if len(rules) > 100:
        raise ValueError("A policy version may contain at most 100 rules.")
    normalized = [normalize_rule(rule) for rule in rules]
    ids = [rule["id"] for rule in normalized]
    if len(set(ids)) != len(ids):
        raise ValueError("Rule IDs must be unique within a policy version.")
    return normalized


def rules_digest(rules) -> str:
    normalized = normalize_rules(rules)
    canonical = json.dumps(
        sorted(normalized, key=lambda rule: rule["id"]),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _dimensions_overlap(left: dict, right: dict) -> bool:
    if not set(left["data_types"]) & set(right["data_types"]):
        return False
    if left["recipient_scope"] != "any" and right["recipient_scope"] != "any":
        if left["recipient_scope"] != right["recipient_scope"]:
            return False
    for field in ("sender_roles", "channels"):
        if left[field] and right[field] and not set(left[field]) & set(right[field]):
            return False
    return True


def find_rule_conflicts(rules) -> list[dict]:
    normalized = normalize_rules(rules)
    conflicts = []
    for index, left in enumerate(normalized):
        for right in normalized[index + 1:]:
            if left["action"] != right["action"] and _dimensions_overlap(left, right):
                conflicts.append({
                    "rule_ids": [left["id"], right["id"]],
                    "rule_names": [left["name"], right["name"]],
                    "decisions": [left["action"], right["action"]],
                })
    return conflicts


def matching_rules(event, data_types, rules) -> list[dict]:
    detected = set(data_types)
    matches = []
    for rule in normalize_rules(rules):
        if not detected.intersection(rule["data_types"]):
            continue
        if rule["recipient_scope"] == "external" and not event.recipient_external:
            continue
        if rule["recipient_scope"] == "internal" and event.recipient_external:
            continue
        if rule["sender_roles"] and str(getattr(event, "sender_role", "general")).lower() not in rule["sender_roles"]:
            continue
        channel = getattr(event, "channel", "email")
        channel = getattr(channel, "value", channel)
        if rule["channels"] and str(channel).lower() not in rule["channels"]:
            continue
        matches.append(rule)
    return matches


def apply_rules(event, data_types, decision: str, rules) -> tuple[str, tuple[str, ...]]:
    """Return a stricter decision and the rules that caused that change."""
    current_severity = DECISION_SEVERITY.get(decision, 0)
    candidates = [
        rule for rule in matching_rules(event, data_types, rules)
        if DECISION_SEVERITY[rule["action"]] > current_severity
    ]
    if not candidates:
        return decision, ()
    strongest = max(DECISION_SEVERITY[rule["action"]] for rule in candidates)
    applied = [rule for rule in candidates if DECISION_SEVERITY[rule["action"]] == strongest]
    return applied[0]["action"], tuple(sorted(rule["id"] for rule in applied))


def policy_store_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    configured = os.getenv("DLPILOT_POLICY_STORE")
    return Path(configured).expanduser() if configured else runtime_data_dir() / "policy_rules.json"


def _empty_store() -> dict:
    return {"schema_version": STORE_SCHEMA_VERSION, "active_version": None, "versions": []}


def load_policy_history(path: str | Path | None = None) -> dict:
    store_path = policy_store_path(path)
    if not store_path.exists():
        return _empty_store()
    try:
        store = json.loads(store_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read policy version store {store_path}: {exc}") from exc
    if not isinstance(store, dict) or store.get("schema_version") != STORE_SCHEMA_VERSION:
        raise ValueError(f"Unsupported policy version store schema in {store_path}.")
    versions = store.get("versions")
    if not isinstance(versions, list):
        raise ValueError(f"Invalid policy version history in {store_path}.")
    seen = set()
    validated = []
    for version in versions:
        if not isinstance(version, dict):
            raise ValueError(f"Invalid policy version entry in {store_path}.")
        version_id = version.get("version_id")
        if not isinstance(version_id, str) or version_id in seen:
            raise ValueError(f"Invalid or duplicate policy version ID in {store_path}.")
        seen.add(version_id)
        rules = normalize_rules(version.get("rules"))
        if find_rule_conflicts(rules):
            raise ValueError(f"Policy version {version_id} contains conflicting rules.")
        digest = rules_digest(rules)
        if version.get("rules_sha256") != digest:
            raise ValueError(f"Policy version {version_id} failed its content hash check.")
        validated.append({**version, "rules": rules})
    active = store.get("active_version")
    if active is not None and active not in seen:
        raise ValueError(f"Active policy version {active!r} is missing from history.")
    return {"schema_version": STORE_SCHEMA_VERSION, "active_version": active, "versions": validated}


def load_active_policy(path: str | Path | None = None) -> dict:
    store = load_policy_history(path)
    active_id = store["active_version"]
    if active_id is None:
        return {
            "version_id": None,
            "rules": [],
            "rules_sha256": rules_digest([]),
        }
    active = next(version for version in store["versions"] if version["version_id"] == active_id)
    return {
        "version_id": active_id,
        "rules": active["rules"],
        "rules_sha256": active["rules_sha256"],
    }


def load_active_rules(path: str | Path | None = None) -> list[dict]:
    return load_active_policy(path)["rules"]


def _write_store(store: dict, path: str | Path | None = None) -> None:
    store_path = policy_store_path(path)
    store_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = store_path.with_name(f"{store_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(store, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, store_path)
    finally:
        if temporary.exists():
            temporary.unlink()


def save_policy_version(
    rules,
    simulation: dict,
    *,
    note: str = "",
    actor: str = "local-user",
    rollback_of: str | None = None,
    acknowledge_regressions: bool = False,
    path: str | Path | None = None,
) -> dict:
    normalized = normalize_rules(rules)
    conflicts = find_rule_conflicts(normalized)
    if conflicts:
        raise ValueError("Resolve conflicting rules before publishing a policy version.")
    digest = rules_digest(normalized)
    if not isinstance(simulation, dict) or simulation.get("rule_set_sha256") != digest:
        raise ValueError("Run the regression simulation for these exact rules before publishing.")
    if simulation.get("evaluated", 0) <= 0:
        raise ValueError("The policy simulation did not evaluate any test messages.")
    regressed = (
        simulation.get("regressed", 0) > 0
        or simulation.get("candidate_false_stops", 0) > simulation.get("baseline_false_stops", 0)
        or simulation.get("candidate_accuracy", 0) < simulation.get("baseline_accuracy", 0)
    )
    if regressed and not acknowledge_regressions:
        raise ValueError("Acknowledge the reported regression before publishing this policy.")

    store_path = policy_store_path(path)
    with _STORE_LOCK:
        store = load_policy_history(store_path)
        if simulation.get("baseline_version_id") != store["active_version"]:
            raise ValueError("The active policy changed after simulation; rerun the regression check.")
        active_version = next(
            (item for item in store["versions"] if item["version_id"] == store["active_version"]),
            None,
        )
        baseline_digest = active_version["rules_sha256"] if active_version else rules_digest([])
        if simulation.get("baseline_rule_set_sha256") != baseline_digest:
            raise ValueError("The active policy content changed after simulation; rerun the regression check.")
        version_number = len(store["versions"]) + 1
        version = {
            "version_id": f"v{version_number}",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "actor": str(actor or "local-user")[:80],
            "note": str(note or "")[:500],
            "action": "rollback" if rollback_of else "publish",
            "rollback_of": rollback_of,
            "rules_sha256": digest,
            "rules": normalized,
            "simulation": {
                "evaluated": int(simulation["evaluated"]),
                "regressed": int(simulation.get("regressed", 0)),
                "fixed": int(simulation.get("fixed", 0)),
                "baseline_accuracy": float(simulation.get("baseline_accuracy", 0)),
                "candidate_accuracy": float(simulation.get("candidate_accuracy", 0)),
                "baseline_false_stops": int(simulation.get("baseline_false_stops", 0)),
                "candidate_false_stops": int(simulation.get("candidate_false_stops", 0)),
                "baseline_rule_set_sha256": simulation.get("baseline_rule_set_sha256"),
                "baseline_version_id": simulation.get("baseline_version_id"),
            },
        }
        store["versions"].append(version)
        store["active_version"] = version["version_id"]
        _write_store(store, store_path)
    return version


def rollback_policy_version(
    version_id: str,
    simulation: dict,
    *,
    actor: str = "local-user",
    acknowledge_regressions: bool = False,
    path: str | Path | None = None,
) -> dict:
    store = load_policy_history(path)
    target = next((version for version in store["versions"] if version["version_id"] == version_id), None)
    if target is None:
        raise ValueError(f"Unknown policy version: {version_id}")
    return save_policy_version(
        target["rules"],
        simulation,
        note=f"Rollback to {version_id}",
        actor=actor,
        rollback_of=version_id,
        acknowledge_regressions=acknowledge_regressions,
        path=path,
    )
