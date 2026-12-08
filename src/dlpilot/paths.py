"""Project-root anchored paths, so commands work from any working directory.

DLPILOT_DATA_DIR overrides where runtime data (audit log, Chroma stores) lives,
e.g. a folder outside OneDrive to avoid SQLite lock errors during sync.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"


def env_int(name: str, default: int, low: int, high: int) -> int:
    """Integer setting from the environment, clamped to [low, high]; default if unset or invalid."""
    try:
        return max(low, min(high, int(os.getenv(name, "") or default)))
    except ValueError:
        return default


def runtime_data_dir() -> Path:
    override = os.getenv("DLPILOT_DATA_DIR")
    return Path(override).expanduser() if override else DATA_DIR


def default_audit_path() -> Path:
    return runtime_data_dir() / "audit_log.jsonl"


def default_chroma_dir(name: str = "chroma") -> Path:
    return runtime_data_dir() / name
