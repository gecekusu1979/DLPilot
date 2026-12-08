"""Extra secret rules imported from the gitleaks default configuration.

``rules/gitleaks.toml`` is the unmodified default config of gitleaks
(https://github.com/gitleaks/gitleaks, MIT License, see
``rules/GITLEAKS_LICENSE``). This module translates its Go/RE2 regexes to
Python, keeps gitleaks' keyword pre-filter, entropy thresholds and allow
lists, and adds an organisation allow list (``DLPILOT_SECRET_ALLOWLIST``,
one Python regex per line) for known test keys and false positives.

Only offsets and rule IDs are returned; matched values never leave here.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import os
from pathlib import Path
import re
import warnings
from collections import Counter


RULES_PATH = Path(__file__).with_name("rules") / "gitleaks.toml"

# Rules already covered (with Turkish/e-mail tuning) by DLPilot's own
# catalogue, or path-only rules that cannot fire on an e-mail body.
SKIPPED_RULE_IDS = frozenset({"generic-api-key"})


@dataclass(frozen=True)
class _Allowlist:
    regexes: tuple[re.Pattern[str], ...]
    stopwords: tuple[str, ...]
    target: str  # "secret" | "match" | "line"


@dataclass(frozen=True)
class GitleaksRule:
    rule_id: str
    pattern: re.Pattern[str]
    secret_group: int
    entropy: float
    keywords: tuple[str, ...]
    allowlists: tuple[_Allowlist, ...]


@dataclass(frozen=True)
class GitleaksFinding:
    rule_id: str
    start: int
    end: int


def _scoped_flag_end(regex: str, pos: int) -> int:
    """Index of the ')' closing the group that contains ``pos`` (or len)."""
    depth = 0
    i = pos
    in_class = False
    while i < len(regex):
        ch = regex[i]
        if ch == "\\":
            i += 2
            continue
        if in_class:
            if ch == "]":
                in_class = False
        elif ch == "[":
            in_class = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                return i
            depth -= 1
        i += 1
    return len(regex)


def _to_python_regex(regex: str) -> str:
    """Translate the RE2 constructs gitleaks uses that Python rejects.

    RE2 lets ``(?i)`` appear mid-pattern, switching case-insensitivity on
    for the rest of the enclosing group. Python only accepts global flags at
    the very start, so ``abc(?i)def`` becomes the equivalent ``abc(?i:def)``.
    """
    regex = regex.replace(r"\z", r"\Z")
    while True:
        pos = regex.find("(?i)", 1)
        if pos == -1:
            break
        end = _scoped_flag_end(regex, pos + 4)
        regex = regex[:pos] + "(?i:" + regex[pos + 4:end] + ")" + regex[end:]
    return regex


def _entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    size = len(value)
    return -sum((n / size) * math.log2(n / size) for n in counts.values())


def _compile_allowlists(items) -> tuple[_Allowlist, ...]:
    out = []
    for item in items or ():
        if item.get("paths") and not item.get("regexes") and not item.get("stopwords"):
            continue  # path-only allow lists do not apply to message bodies
        if item.get("condition") == "AND" and item.get("paths"):
            continue
        regexes = []
        for rx in item.get("regexes", ()):
            try:
                regexes.append(re.compile(_to_python_regex(rx)))
            except re.error:
                continue
        out.append(_Allowlist(
            regexes=tuple(regexes),
            stopwords=tuple(w.lower() for w in item.get("stopwords", ())),
            target=item.get("regexTarget", "secret"),
        ))
    return tuple(out)


@lru_cache(maxsize=1)
def load_rules(path: str | None = None) -> tuple[tuple[GitleaksRule, ...], tuple[_Allowlist, ...]]:
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    rules_path = Path(path) if path else RULES_PATH
    if not rules_path.exists():
        return (), ()
    data = tomllib.loads(rules_path.read_text(encoding="utf-8"))
    rules: list[GitleaksRule] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)
        for raw in data.get("rules", ()):
            if "regex" not in raw or raw.get("path") or raw["id"] in SKIPPED_RULE_IDS:
                continue
            try:
                pattern = re.compile(_to_python_regex(raw["regex"]))
            except re.error:
                continue
            rules.append(GitleaksRule(
                rule_id=raw["id"],
                pattern=pattern,
                secret_group=int(raw.get("secretGroup", 0) or 0),
                entropy=float(raw.get("entropy", 0.0) or 0.0),
                keywords=tuple(k.lower() for k in raw.get("keywords", ())),
                allowlists=_compile_allowlists(raw.get("allowlists")),
            ))
        global_allow = _compile_allowlists([data.get("allowlist", {})])
    return tuple(rules), global_allow


@lru_cache(maxsize=4)
def _org_allowlist(path: str) -> tuple[re.Pattern[str], ...]:
    file = Path(path)
    if not path or not file.exists():
        return ()
    patterns = []
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                patterns.append(re.compile(line))
            except re.error:
                continue
    return tuple(patterns)


def org_allowlist() -> tuple[re.Pattern[str], ...]:
    return _org_allowlist(os.getenv("DLPILOT_SECRET_ALLOWLIST", "").strip())


def _allowed(allowlists, secret: str, match: str, line: str) -> bool:
    for allow in allowlists:
        target = {"match": match, "line": line}.get(allow.target, secret)
        if any(rx.search(target) for rx in allow.regexes):
            return True
        lowered = secret.lower()
        if any(word in lowered for word in allow.stopwords):
            return True
    return False


def rule_count() -> int:
    return len(load_rules()[0])


def scan_gitleaks(text: str, max_chars: int = 1_000_000) -> list[GitleaksFinding]:
    if not text:
        return []
    rules, global_allow = load_rules()
    text = text[:max_chars]
    lowered = text.lower()
    org = org_allowlist()
    findings: list[GitleaksFinding] = []
    for rule in rules:
        if rule.keywords and not any(k in lowered for k in rule.keywords):
            continue
        for m in rule.pattern.finditer(text):
            group = rule.secret_group
            if group == 0 and m.re.groups >= 1:
                # gitleaks uses the first non-empty group when none is set.
                group = next((i for i in range(1, m.re.groups + 1) if m.group(i)), 0)
            secret = m.group(group) or m.group(0)
            start, end = m.span(group) if m.group(group) else m.span(0)
            if rule.entropy and _entropy(secret) < rule.entropy:
                continue
            line_start = text.rfind("\n", 0, m.start()) + 1
            line_end = text.find("\n", m.end())
            line = text[line_start:line_end if line_end != -1 else len(text)]
            if _allowed(rule.allowlists, secret, m.group(0), line):
                continue
            if _allowed(global_allow, secret, m.group(0), line):
                continue
            if any(rx.search(secret) or rx.search(m.group(0)) for rx in org):
                continue
            findings.append(GitleaksFinding(rule_id=f"gitleaks:{rule.rule_id}", start=start, end=end))
    return findings
