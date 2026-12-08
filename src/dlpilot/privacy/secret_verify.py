"""Optional, analyst-triggered secret liveness check through TruffleHog.

Off by default. Checking whether a key is live means sending it to the
provider it belongs to (AWS, GitHub...), so the DLP itself becomes a channel
for the secret. Only enable it when that is acceptable, and only an admin can
trigger it for one escalated item.

* ``DLPILOT_SECRET_VERIFY=1`` turns it on.
* ``DLPILOT_TRUFFLEHOG`` is the path of the ``trufflehog`` binary (default:
  found on PATH). TruffleHog is AGPL-3.0, so it is run as a separate process
  and none of its code is included in DLPilot.

The text is written to a private temporary file, scanned with
``trufflehog filesystem <file> --json --no-update``, and deleted. The result
lists only the detector name, whether the key was verified live, and the
line; the secret value never leaves this function.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


@dataclass(frozen=True)
class VerificationResult:
    status: str  # disabled | unavailable | checked | error
    findings: tuple[dict, ...] = ()
    detail: str = ""

    def as_dict(self) -> dict:
        return {"status": self.status, "findings": list(self.findings), "detail": self.detail,
                "verified_live": any(f.get("verified") for f in self.findings)}


def enabled() -> bool:
    return os.getenv("DLPILOT_SECRET_VERIFY", "").strip().lower() in {"1", "true", "yes", "on"}


def trufflehog_path() -> str | None:
    configured = os.getenv("DLPILOT_TRUFFLEHOG", "").strip()
    if configured:
        return configured if Path(configured).is_file() else None
    return shutil.which("trufflehog")


def parse_output(stdout: str) -> tuple[dict, ...]:
    out = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "DetectorName" not in item and "DetectorType" not in item:
            continue
        data = ((item.get("SourceMetadata") or {}).get("Data") or {}).get("Filesystem") or {}
        out.append({
            "detector": str(item.get("DetectorName") or item.get("DetectorType")),
            "verified": bool(item.get("Verified")),
            "line": data.get("line"),
            # VerificationError says why a live check could not finish (network...).
            "verification_error": bool(item.get("VerificationError")),
        })
    return tuple(out)


def verify_secrets(text: str, timeout: float = 60.0, runner=subprocess.run) -> VerificationResult:
    if not enabled():
        return VerificationResult("disabled", detail="DLPILOT_SECRET_VERIFY is off")
    binary = trufflehog_path()
    if not binary:
        return VerificationResult("unavailable", detail="trufflehog binary not found (DLPILOT_TRUFFLEHOG)")
    fd, name = tempfile.mkstemp(prefix="dlpilot-verify-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
        try:
            proc = runner([binary, "filesystem", name, "--json", "--no-update"],
                          capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return VerificationResult("error", detail=type(exc).__name__)
        if proc.returncode not in (0, 183):  # 183 = results found with --fail
            return VerificationResult("error", detail=f"trufflehog exit {proc.returncode}")
        return VerificationResult("checked", parse_output(proc.stdout))
    finally:
        try:
            os.remove(name)
        except OSError:
            pass
