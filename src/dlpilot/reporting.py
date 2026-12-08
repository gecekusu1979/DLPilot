"""Value-free finding summaries and SARIF 2.1.0 export.

SARIF lets CI systems (GitHub code scanning, Azure DevOps, GitLab) show
DLPilot findings the same way gitleaks/detect-secrets results are shown.
Neither function ever includes the matched value.
"""
from __future__ import annotations

from typing import Iterable

from .privacy.finding import Finding


SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"

_LEVEL_BY_DECISION = {
    "block": "error", "quarantine": "error", "escalate": "warning",
    "mask": "warning", "allow": "note",
}


def finding_summary(findings: Iterable[Finding]) -> list[dict]:
    return [
        {
            "entity_type": item.entity_type,
            "start": item.start,
            "end": item.end,
            "score": round(float(item.score), 4),
            "confidence": item.confidence,
            "context_keyword": item.context,
            "source": item.source,
            "rule_id": item.rule_id,
            "placeholder": item.placeholder,
        }
        for item in findings
    ]


def _line_col(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    col = offset - (text.rfind("\n", 0, offset) + 1) + 1
    return line, col


def to_sarif(scans: Iterable[dict], tool_version: str = "0.1.0") -> dict:
    """``scans`` items: {"source", "content", "decision", "findings"}."""
    rules: dict[str, dict] = {}
    results: list[dict] = []
    for scan in scans:
        content = scan.get("content", "")
        decision = scan.get("decision", "escalate")
        for item in scan.get("findings", ()):
            rule_id = item.rule_id or item.entity_type
            rules.setdefault(rule_id, {
                "id": rule_id,
                "name": item.entity_type,
                "shortDescription": {"text": f"{item.entity_type} detected"},
            })
            start_line, start_col = _line_col(content, item.start)
            end_line, end_col = _line_col(content, item.end)
            results.append({
                "ruleId": rule_id,
                "level": _LEVEL_BY_DECISION.get(decision, "warning"),
                "message": {"text": (
                    f"{item.entity_type} ({item.confidence} confidence); "
                    f"message decision: {decision}"
                )},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": str(scan.get("source", "stdin")).replace("\\", "/")},
                    "region": {
                        "startLine": start_line, "startColumn": start_col,
                        "endLine": end_line, "endColumn": end_col,
                    },
                }}],
                "properties": {"confidence": item.confidence, "source": item.source,
                               "contextKeyword": item.context},
            })
    return {
        "$schema": SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "DLPilot",
                "version": tool_version,
                "informationUri": "https://github.com/BerkayKya/DLPilot",
                "rules": list(rules.values()),
            }},
            "results": results,
        }],
    }
