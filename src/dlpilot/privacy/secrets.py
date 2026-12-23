"""Local credential scanner adapted from GitLeak Radar 1.5.5 rules.

The rules and bounded anti-evasion checks are translated for DLPilot's
in-memory email scanning path; this module does not install or invoke the
GitLeak Radar scanner, verify keys with providers, or transmit scanned text.
Upstream rules: https://github.com/gecekusu1979/gitleak-radar/blob/v1.5.5/src/detectors/rules.ts
The upstream project is GPL-3.0-or-later; see THIRD_PARTY_NOTICES.md.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 gecekusu1979 (upstream rule catalogue)
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import base64
import binascii
import math
import os
import re
from collections import Counter
import unicodedata


UPSTREAM_VERSION = "1.5.5"


MAX_LINE_LENGTH = 8192


# "şifre", "parolası", "password", with at most two linking words before the value.
_BARE_PASSWORD_WORD = (
    r"(?:(?<![\wçğıöşü])(?:[şs]ifre(?:si|niz|miz|m)?|parola(?:s[ıi]|n[ıi]z|m[ıi]z|m)?|password|passwd|pwd)"
    r"(?:\s+(?:is|was|ise|olarak|yeni|[şs]u|bu|da|de)){0,2}\s+[\"'“]?)"
)


@dataclass(frozen=True)
class SecretRule:
    rule_id: str
    regex: str
    severity: str
    capture_group: int = 0
    flags: int = 0
    min_entropy: float = 0.0


@dataclass(frozen=True)
class SecretFinding:
    rule_id: str
    severity: str
    start: int
    end: int
    confidence: float


_I = re.IGNORECASE
SECRET_RULES: tuple[SecretRule, ...] = (
    SecretRule("aws-access-key", r"\bAKIA[0-9A-Z]{16}\b", "critical"),
    SecretRule("aws-secret-key", r"(?:aws[-_]?secret[-_]?access[-_]?key|aws[-_]?secret[-_]?key|secret[-_]?access[-_]?key|secret[-_]?key)\s*[:=]\s*[\"']?([A-Za-z0-9/+=]{40})", "critical", 1),
    SecretRule("github-pat", r"\b(?:gh[opusr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{82})\b", "critical"),
    SecretRule("gitlab-pat", r"\bglpat-[0-9A-Za-z_-]{20,32}\b", "critical"),
    SecretRule("stripe-api-key", r"\b(?:sk|rk)_live_[0-9A-Za-z]{24,34}\b", "critical"),
    SecretRule("openai-api-key", r"\bsk-(?:proj-)?[A-Za-z0-9_-]{48,64}\b", "critical"),
    SecretRule("slack-webhook", r"https://hooks\.slack\.com/services/T[A-Za-z0-9_]{8,}/B[A-Za-z0-9_]{8,}/[A-Za-z0-9_]{24}", "high", flags=_I),
    SecretRule("gcp-api-key", r"\bAIza[0-9A-Za-z_-]{35}\b", "high"),
    SecretRule("azure-ad-client-secret", r"(?:client_secret|clientsecret)\s*[:=]\s*[\"']?([A-Za-z0-9~._-]{30,45})", "critical", 1, _I, 3.0),
    SecretRule("heroku-api-key", r"(?:heroku[-_]?api[-_]?key|heroku[-_]?key)\s*[:=]\s*[\"']?([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})", "high", 1, _I),
    SecretRule("npm-access-token", r"\bnpm_[A-Za-z0-9]{36}\b", "critical"),
    SecretRule("azure-storage-key", r"(?:AccountKey|SharedAccessKey)\s*[:=]\s*[\"']?([A-Za-z0-9+/=]{86,88})", "critical", 1, _I),
    SecretRule("jwt", r"\bey[A-Za-z0-9_-]+\.ey[A-Za-z0-9_-]+\.[A-Za-z0-9_.+/=-]+\b", "high", min_entropy=3.0),
    SecretRule("private-key", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----[\s\S]{1,20000}?-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", "critical"),
    SecretRule("slack-token", r"\bxox[baprs]-[0-9]{10,13}-[0-9]{10,13}[A-Za-z0-9-]*\b", "high"),
    SecretRule("google-api-key", r"\bAIza[0-9A-Za-z_-]{35}\b", "high"),
    SecretRule("db-connection-string", r"\b(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql)://[^\s:@]+:([^\s@]+)@[^\s]+", "high", 1, _I),
    SecretRule("twilio-api-key", r"\bSK[0-9a-fA-F]{32}\b", "critical"),
    SecretRule("sendgrid-api-key", r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b", "critical"),
    SecretRule("pypi-token", r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}\b", "critical", flags=_I),
    SecretRule("digitalocean-token", r"\bdop_v1_[a-f0-9]{64}\b", "critical", flags=_I),
    SecretRule("discord-webhook", r"https://discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+", "high", flags=_I),
    SecretRule("generic-api-key", r"(?:api[-_]?key|secret|api[-_]?token)\s*[:=]\s*[\"']?([A-Za-z0-9_-]{20,64})", "medium", 1, _I, 3.0),
    SecretRule("generic-bearer-token", r"\bbearer\s+([A-Za-z0-9._~+/=-]{20,})", "high", 1, _I, 3.0),
    # "#" is allowed inside the value ("Xk9#mQ2v..."); a comment needs a space before it.
    SecretRule("generic-password", r"(?:p[a4@][s5$]{2}w[o0]rd|p[a4@][s5$]{2}wd|pwd)\s*[:=]\s*[\"']?([^\"'\s]{8,64})", "medium", 1, _I, 3.0),
    # Turkish: "şifre: ...", "parolası = ..."; the value must hold a digit or symbol
    # so that "şifre: değiştirildi" is not a finding.
    SecretRule("generic-password-tr", r"(?:[şs][i1]fr[e3]|p[a4]r[o0]l[a4])(?:si|sı|niz|m)?\s*[:=]\s*[\"']?"
               r"((?=[^\"'\s]*[0-9!@#$%^&*?])[^\"'\s]{8,64})", "medium", 1, _I, 3.0),
    # Turkish credential named in running text: "geçici şifre DemoPass-2026! olarak atandı",
    # "API anahtarı alanında api_x_392911", "OTP kodu OTP-906351". The value must mix
    # letters and digits (not a date, an order number or a plain word).
    SecretRule("generic-credential-tr",
               r"(?<![\wçğıöşü])(?:ge[çc]ici\s+[şs]ifre|tek\s+kullan[ıi]ml[ıi]k\s+[şs]ifre|[şs]ifre(?:si)?|parola(?:s[ıi])?"
               r"|(?:api|test|eri[şs]im|oturum|gizli)\s+anahtar[ıi]|eri[şs]im\s+(?:kodu|token[ıi])|(?:reset|access)\s+token"
               r"|recovery\s+code"
               r"|(?:sistem\s+)?token[ıi]?|kurtarma\s+kodu|do[ğg]rulama\s+kodu|g[üu]venlik\s+kodu|otp\s+kodu"
               r"|s[ıi]f[ıi]rlama\s+kodu)"
               # Bound to the value by a field word, by ":"/"=", or by a recording verb after it
               # ("... X olarak atandı"); "Şifre ISO27001 uyumlu", "token gpt4o-mini modeline" are not.
               r"(?:(?:\s+(?:alan[ıi]nda|alan[ıi]na|hanesinde|sat[ıi]r[ıi]nda|k[ıi]sm[ıi]nda|b[öo]l[üu]m[üu]ne"
               r"|i[çc]in|olarak|de[ğg]eri|parametresi)){1,2}\s*[:=]?\s+|\s*[:=]\s*"
               r"|\s+(?=\S{6,64}[\s,;.!?]+(?:olarak|[şs]eklinde|kaydedildi|girildi|atand[ıi]|olu[şs]turuldu"
               r"|[üu]retildi|yaz[ıi]yor|mevcut|bulunuyor|ge[çc]iyor|g[öo]r[üu]n[üu]yor|eklen|yer\s+al)))"
               # the value: letters and digits, not an e-mail address or a path
               r"[\"']?((?=[^\"'\s]*\d)(?=[^\"'\s]*[A-Za-z])[A-Za-z0-9][^\"'\s,;@/]{5,63}?)[\"']?"
               r"(?=[\s,;.!?]*(?:\s|$))", "medium", 1, _I),
    # No colon and no recording verb: "kullanıcı admin, şifre Kis2026!Ankara#7",
    # "password is Winter#2026x". Without that binding the value itself must look
    # like a password: letters, digits and a symbol that identifiers do not use
    # ("-", ".", "_" and "+" do not count: "şifre ISO-27001 uyumlu", "parola AES256+HMAC").
    SecretRule("generic-password-bare",
               _BARE_PASSWORD_WORD
               + r"((?=\S*[A-Za-zçğıöşüÇĞİÖŞÜ])(?=\S*\d)(?=\S{0,63}[!@#$%^&*?])(?!\S*://)(?!\S+@[\w\-]+\.[\w.\-]+)"
               r"[^\s\"'<>(){}\[\],;/\\]{8,64})(?<![.?])(?!\s+(?:olarak|[şs]eklinde)\b)", "medium", 1, _I),
    # Same, letters and digits only ("şifre Ankara2026"): needs mixed case, a login
    # word shortly before, and the clause to end after the value. Product and
    # standard names ("parola Windows11") are not values.
    SecretRule("generic-password-bare-login",
               r"(?<![\wçğıöşü])(?i:kullan[ıi]c[ıi](?:\s+ad[ıi])?|user(?:name)?|login|hesap|admin|wi-?fi|giri[şs])[^\r\n]{0,40}?"
               + _BARE_PASSWORD_WORD.replace("(?:", "(?i:", 1)
               + r"(?!(?i:windows|office|outlook|android|iso|sha|aes|tls|kvkk|sprint|q\d))"
               r"((?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{8,64})(?=\s*(?:[.,;]|$|[\r\n]))",
               "medium", 1),
)

_PLACEHOLDERS = (
    "YOUR_", "REPLACE_ME", "REPLACE-WITH", "EXAMPLE_", "EXAMPLE-",
    "NOT_A_REAL", "CHANGEME", "REDACTED", "<SECRET>", "${",
)
MAX_SCAN_CHARS = 1_000_000
MAX_DECODED_CANDIDATES = 256
MAX_ENCODED_TOKEN_LENGTH = 4096
MAX_MULTILINE_WINDOW_LINES = 3

_ESCAPE_RE = re.compile(
    r"\\u\{([0-9a-fA-F]{1,6})\}|\\u([0-9a-fA-F]{4})|"
    r"\\U([0-9a-fA-F]{8})|\\x([0-9a-fA-F]{2})|\\([0-7]{1,3})"
)
_ENCODED_MARKER_RE = re.compile(
    r"(?i)\b(base64url|base64|b64|base58|b58|base85|b85|ascii85|hex)"
    r"\b\s*[:=]\s*([^\s\r\n]{16,4096})"
)
_BARE_BASE64_RE = re.compile(r"(?<![A-Za-z0-9+/=_-])([A-Za-z0-9+/_-]{24,4096}={0,2})(?![A-Za-z0-9+/=_-])")
_BARE_HEX_RE = re.compile(r"(?<![A-Za-z0-9])(?:0x)?([0-9a-fA-F]{32,4096})(?![A-Za-z0-9])")
_HIGH_ENTROPY_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9_+/=-]{32,128})(?![A-Za-z0-9])")
_MULTILINE_HINT_RE = re.compile(
    r"(?i)(AKIA|gh[pousr]_|github_pat_|glpat-|sk_live_|sk-proj-|"
    r"api[-_]?key|api[-_]?token|client_secret|password|passwd|bearer|"
    r"private[-_ ]key|secret[-_ ]key|SG\.)"
)


@dataclass(frozen=True)
class _DecodedView:
    text: str
    source_starts: tuple[int, ...]
    source_ends: tuple[int, ...]


def _decode_escapes(text: str) -> _DecodedView | None:
    """Decode Unicode, hex and octal escapes while retaining source spans."""
    pieces: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    cursor = 0
    changed = False
    for match in _ESCAPE_RE.finditer(text):
        for index in range(cursor, match.start()):
            pieces.append(text[index])
            starts.append(index)
            ends.append(index + 1)
        raw_number = next(group for group in match.groups() if group is not None)
        base = 8 if match.group(5) is not None else 16
        try:
            codepoint = int(raw_number, base)
            decoded = chr(codepoint) if codepoint <= 0x10FFFF and not 0xD800 <= codepoint <= 0xDFFF else ""
        except (ValueError, OverflowError):
            decoded = ""
        if decoded:
            pieces.append(decoded)
            starts.append(match.start())
            ends.append(match.end())
            changed = True
        else:
            literal = match.group(0)
            for offset, char in enumerate(literal, match.start()):
                pieces.append(char)
                starts.append(offset)
                ends.append(offset + 1)
        cursor = match.end()
    for index in range(cursor, len(text)):
        pieces.append(text[index])
        starts.append(index)
        ends.append(index + 1)
    if not changed:
        return None
    return _DecodedView("".join(pieces), tuple(starts), tuple(ends))


def _normalized_view(text: str) -> _DecodedView | None:
    """Apply NFKC and remove invisible format characters with offset mapping."""
    output: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    changed = False
    for index, char in enumerate(text):
        if unicodedata.category(char) == "Cf":
            changed = True
            continue
        normalized = unicodedata.normalize("NFKC", char)
        if normalized != char:
            changed = True
        output.extend(normalized)
        starts.extend([index] * len(normalized))
        ends.extend([index + 1] * len(normalized))
    if not changed:
        return None
    return _DecodedView("".join(output), tuple(starts), tuple(ends))


def _mapped_findings(view: _DecodedView, findings: list[SecretFinding]) -> list[SecretFinding]:
    translated = []
    for finding in findings:
        if finding.start >= len(view.source_starts) or finding.end <= finding.start:
            continue
        translated.append(SecretFinding(
            rule_id=finding.rule_id,
            severity=finding.severity,
            start=view.source_starts[finding.start],
            end=view.source_ends[finding.end - 1],
            confidence=finding.confidence,
        ))
    return translated


def _base58_decode(value: str) -> bytes:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    number = 0
    for char in value:
        number = number * 58 + alphabet.index(char)
    body = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    return b"\x00" * (len(value) - len(value.lstrip("1"))) + body


def _decode_candidate(value: str, encoding: str) -> str | None:
    try:
        if encoding in {"base64", "base64url", "b64"}:
            padded = value + "=" * ((-len(value)) % 4)
            raw = (base64.urlsafe_b64decode(padded) if encoding == "base64url"
                   else base64.b64decode(padded, validate=True))
        elif encoding == "hex":
            raw = bytes.fromhex(value.removeprefix("0x"))
        elif encoding in {"base85", "b85"}:
            raw = base64.b85decode(value)
        elif encoding in {"ascii85"}:
            raw = base64.a85decode(value, adobe=value.startswith("<~") and value.endswith("~>"))
        elif encoding in {"base58", "b58"}:
            raw = _base58_decode(value)
        else:
            return None
        decoded = raw.decode("utf-8")
        if not decoded or sum(char.isprintable() or char in "\r\n\t" for char in decoded) / len(decoded) < 0.85:
            return None
        return decoded
    except (ValueError, UnicodeDecodeError, binascii.Error, OverflowError):
        return None


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    size = len(value)
    return -sum((n / size) * math.log2(n / size) for n in counts.values())


def _is_placeholder(value: str) -> bool:
    normalized = value.upper()
    if any(token in normalized for token in _PLACEHOLDERS):
        return True
    body = re.sub(r"^(?:AKIA|GH[PUSOR]_|GLPAT-|SK_LIVE_|NPM_|XOX[BAPRS]-)", "", normalized)
    return len(body) >= 16 and shannon_entropy(body) < 1.0


@lru_cache(maxsize=len(SECRET_RULES))
def _compiled(rule: SecretRule):
    return re.compile(rule.regex, rule.flags)


def _scan_visible(text: str) -> list[SecretFinding]:
    """Run the rule catalogue on readable text, including bounded line windows."""
    findings: list[SecretFinding] = []
    if len(text) <= MAX_SCAN_CHARS:
        private_key_rule = next(rule for rule in SECRET_RULES if rule.rule_id == "private-key")
        for match in _compiled(private_key_rule).finditer(text):
            findings.append(SecretFinding(
                rule_id=private_key_rule.rule_id,
                severity=private_key_rule.severity,
                start=match.start(),
                end=match.end(),
                confidence=0.99,
            ))

    def scan_line(line: str, offset: int) -> None:
        searchable = line[:MAX_LINE_LENGTH]
        for rule in SECRET_RULES:
            if rule.rule_id == "private-key":
                continue
            for match in _compiled(rule).finditer(searchable):
                try:
                    start, end = match.span(rule.capture_group)
                    value = match.group(rule.capture_group)
                except IndexError:
                    start, end = match.span(0)
                    value = match.group(0)
                if not value or _is_placeholder(value):
                    continue
                if rule.min_entropy and shannon_entropy(value) < rule.min_entropy:
                    continue
                findings.append(SecretFinding(
                    rule_id=rule.rule_id,
                    severity=rule.severity,
                    start=offset + start,
                    end=offset + end,
                    confidence=0.99 if rule.severity == "critical" else 0.9,
                ))

    offset = 0
    for line in text.splitlines(keepends=True):
        scan_line(line, offset)
        offset += len(line)

    # A moving buffer recovers provider tokens deliberately split at line
    # boundaries while preserving source coordinates for deterministic masking.
    lines: list[tuple[str, int]] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        lines.append((line, offset))
        offset += len(line)
    for first in range(max(0, len(lines) - 1)):
        for line_count in range(2, min(MAX_MULTILINE_WINDOW_LINES, len(lines) - first) + 1):
            selected = lines[first:first + line_count]
            raw_window = "".join(line for line, _ in selected)
            if len(raw_window) > MAX_LINE_LENGTH:
                break
            compact: list[str] = []
            source_positions: list[int] = []
            in_newline = False
            for raw_offset, char in enumerate(raw_window):
                if char in "\r\n":
                    in_newline = True
                    continue
                if in_newline and char in " \t":
                    continue
                in_newline = False
                compact.append(char)
                source_positions.append(selected[0][1] + raw_offset)
            compact_text = "".join(compact)
            if not _MULTILINE_HINT_RE.search(compact_text):
                continue
            for finding in _scan_single_line(compact_text):
                findings.append(SecretFinding(
                    rule_id=finding.rule_id,
                    severity=finding.severity,
                    start=source_positions[finding.start],
                    end=source_positions[finding.end - 1] + 1,
                    confidence=finding.confidence,
                ))
    return findings


def _scan_single_line(text: str) -> list[SecretFinding]:
    """Run patterns without recursively constructing more moving windows."""
    findings = []
    for rule in SECRET_RULES:
        if rule.rule_id == "private-key":
            continue
        for match in _compiled(rule).finditer(text[:MAX_LINE_LENGTH]):
            try:
                start, end = match.span(rule.capture_group)
                value = match.group(rule.capture_group)
            except IndexError:
                start, end = match.span(0)
                value = match.group(0)
            if not value or _is_placeholder(value):
                continue
            if rule.min_entropy and shannon_entropy(value) < rule.min_entropy:
                continue
            findings.append(SecretFinding(
                rule_id=rule.rule_id,
                severity=rule.severity,
                start=start,
                end=end,
                confidence=0.99 if rule.severity == "critical" else 0.9,
            ))
    return findings


def _find_encoded_candidates(text: str) -> list[tuple[int, int, str, str]]:
    candidates: dict[tuple[int, int, str], str] = {}
    for match in _ENCODED_MARKER_RE.finditer(text[:MAX_SCAN_CHARS]):
        encoding = match.group(1).lower()
        start, end = match.span(2)
        value = match.group(2)
        if len(value) > 2 and value[0] == value[-1] and value[0] in "\"'`":
            start += 1
            end -= 1
            value = value[1:-1]
        candidates[(start, end, encoding)] = value
    for match in _BARE_BASE64_RE.finditer(text[:MAX_SCAN_CHARS]):
        start, end = match.span(1)
        token = match.group(1)
        if shannon_entropy(token) >= 3.2:
            candidates.setdefault((start, end, "base64"), token)
            candidates.setdefault((start, end, "base64url"), token)
    for match in _BARE_HEX_RE.finditer(text[:MAX_SCAN_CHARS]):
        start, end = match.span(1)
        token = match.group(1)
        if len(token) % 2 == 0 and shannon_entropy(token) >= 3.2:
            candidates.setdefault((start, end, "hex"), token)
    return [(start, end, encoding, value)
            for (start, end, encoding), value in list(candidates.items())[:MAX_DECODED_CANDIDATES]]


def _scan_with_text_views(text: str) -> list[SecretFinding]:
    findings = _scan_visible(text)
    escaped = _decode_escapes(text)
    if escaped:
        findings.extend(_mapped_findings(escaped, _scan_visible(escaped.text)))
    normalized = _normalized_view(text)
    if normalized:
        findings.extend(_mapped_findings(normalized, _scan_visible(normalized.text)))
    return findings


def scan_secrets(text: str) -> list[SecretFinding]:
    """Return coordinates and rule IDs only; never return matched secret text.

    Readable rules also run over bounded multiline buffers, escaped/Unicode
    views, and a small number of labeled or high-entropy encoded candidates.
    Encoded findings point to the source payload so the entire hidden token is
    replaced by the caller's anonymizer.
    """
    findings = _scan_with_text_views(text)
    if len(text) <= MAX_SCAN_CHARS:
        for start, end, encoding, value in _find_encoded_candidates(text):
            decoded = value
            detected: SecretFinding | None = None
            for _ in range(2):  # bounded nested encoding depth
                decoded = _decode_candidate(decoded, encoding)
                if decoded is None:
                    break
                nested_findings = _scan_with_text_views(decoded)
                if nested_findings:
                    rule = max(nested_findings, key=lambda item: {
                        "low": 0, "medium": 1, "high": 2, "critical": 3,
                    }.get(item.severity, 0))
                    detected = SecretFinding(
                        rule_id=rule.rule_id,
                        severity=rule.severity,
                        start=start,
                        end=end,
                        confidence=rule.confidence,
                    )
                    break
            if detected:
                findings.append(detected)

        # Catch unlabeled token-like values which do not match a provider
        # prefix. The length and entropy thresholds avoid flagging ordinary
        # short identifiers and low-entropy repeated characters.
        for match in _HIGH_ENTROPY_RE.finditer(text):
            value = match.group(1)
            if shannon_entropy(value) >= 4.0 and not _is_placeholder(value):
                findings.append(SecretFinding(
                    rule_id="high-entropy-string",
                    severity="medium",
                    start=match.start(1),
                    end=match.end(1),
                    confidence=0.72,
                ))

    # gitleaks default rules (MIT, ~220 providers) on the readable text.
    if os.getenv("DLPILOT_GITLEAKS_RULES", "1") != "0":
        from .gitleaks_rules import scan_gitleaks

        for item in scan_gitleaks(text, max_chars=MAX_SCAN_CHARS):
            value = text[item.start:item.end]
            if _is_placeholder(value):
                continue
            findings.append(SecretFinding(
                rule_id=item.rule_id, severity="high",
                start=item.start, end=item.end, confidence=0.9,
            ))

    # Organisation allow list (known test keys, documented samples).
    from .gitleaks_rules import org_allowlist

    allow = org_allowlist()
    if allow:
        findings = [item for item in findings
                    if not any(rx.search(text[item.start:item.end]) for rx in allow)]

    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    findings.sort(key=lambda item: (item.start, item.end, item.severity))
    merged: list[SecretFinding] = []
    for current in findings:
        if merged and current.start < merged[-1].end:
            previous = merged[-1]
            winner = previous if severity_rank.get(previous.severity, 0) >= severity_rank.get(current.severity, 0) else current
            merged[-1] = SecretFinding(
                rule_id=winner.rule_id,
                severity=winner.severity,
                start=min(previous.start, current.start),
                end=max(previous.end, current.end),
                confidence=max(previous.confidence, current.confidence),
            )
        else:
            merged.append(current)
    return merged
