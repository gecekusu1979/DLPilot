"""Live mail hook: a Postfix after-queue SMTP content filter.

Postfix hands every outgoing message to this filter (``content_filter``), the
filter asks DLPilot for a decision and then:

==============  ==================================================================
DLPilot         Mail action
==============  ==================================================================
allow           re-inject unchanged (``X-DLPilot-Decision: allow``)
mask            re-inject with the masked body; HTML alternatives are dropped
escalate        hold in the quarantine folder for an analyst (``250`` to Postfix)
quarantine      hold in the quarantine folder
block           reject with ``550 5.7.1`` (Postfix bounces it to the sender)
==============  ==================================================================

The body (with the subject) and each attachment are inspected separately and
the strictest decision wins. An attachment that must be masked cannot be
rewritten, so the message is held instead. Attachments DLPilot cannot read
(images, unknown formats) follow ``DLPILOT_SMTP_UNSCANNABLE`` (``allow`` by
default, with an ``X-DLPilot-Unscanned`` header; ``escalate`` to hold them).
If the DLPilot API is unreachable the filter answers ``451`` so Postfix
retries later (``DLPILOT_SMTP_FAIL=open`` delivers instead).

A pure-Python content filter was chosen over a libmilter milter so it runs on
Windows and needs no C library; Postfix setup is in KULLANIM.md.
Running the listener needs ``pip install aiosmtpd``.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage
import html
import os
from pathlib import Path
import re
import smtplib
import uuid

from .client import InspectorError, SEVERITY, strictest

ACTIONS = {"allow": "deliver", "mask": "deliver_masked", "escalate": "quarantine",
           "quarantine": "quarantine", "block": "reject"}
_TAG = re.compile(r"<[^>]+>")


@dataclass
class FilterResult:
    action: str  # deliver | deliver_masked | quarantine | reject | tempfail
    decision: str
    smtp_reply: str
    message: bytes | None = None  # what to re-inject (deliver / deliver_masked)
    event_ids: list[str] = field(default_factory=list)
    unscanned: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def _domains(env: str) -> set[str]:
    return {d.strip().lower().lstrip("@") for d in os.getenv(env, "").split(",") if d.strip()}


def is_external(recipients: list[str], internal: set[str] | None = None) -> bool:
    """True when any recipient is outside the internal domains (all external if none set)."""
    internal = _domains("DLPILOT_INTERNAL_DOMAINS") if internal is None else internal
    if not internal:
        return True
    for rcpt in recipients:
        domain = rcpt.rsplit("@", 1)[-1].strip(" >").lower()
        if domain not in internal and not any(domain.endswith("." + d) for d in internal):
            return True
    return False


def _body_text(msg) -> tuple[str, bool]:
    """Plain-text body; HTML is converted to text when there is no plain part."""
    plain, htmls = [], []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.is_multipart() or part.get_content_disposition() == "attachment" or part.get_filename():
            continue
        ctype = part.get_content_type()
        try:
            content = part.get_content()
        except (LookupError, ValueError):
            content = part.get_payload(decode=True).decode("utf-8", errors="replace")
        if ctype == "text/plain":
            plain.append(content)
        elif ctype == "text/html":
            htmls.append(html.unescape(_TAG.sub(" ", content)))
    has_html = bool(htmls)
    return ("\n".join(plain) if plain else "\n".join(htmls)), has_html


def _attachments(msg) -> list[tuple[str, bytes]]:
    out = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        name = part.get_filename()
        if name or part.get_content_disposition() == "attachment":
            out.append((name or "attachment.bin", part.get_payload(decode=True) or b""))
    return out


def _split_subject(masked: str, had_subject: bool) -> tuple[str, str]:
    if had_subject and masked.startswith("Konu: "):
        first, _, rest = masked.partition("\n")
        return first[len("Konu: "):], rest
    return "", masked


def _rebuild(msg, subject: str | None, body: str, decision: str, event_ids: list[str]) -> bytes:
    new = EmailMessage(policy=policy.SMTP)
    # A DKIM signature over the old body would fail; signing happens after re-injection.
    skip = {"content-type", "content-transfer-encoding", "mime-version", "subject", "dkim-signature"}
    for key, value in msg.items():
        if key.lower() not in skip:
            new[key] = value
    new["Subject"] = subject if subject is not None else (msg.get("Subject") or "")
    new.set_content(body)
    for part in msg.walk():
        if part.is_multipart() or not (part.get_filename() or part.get_content_disposition() == "attachment"):
            continue
        maintype, _, subtype = part.get_content_type().partition("/")
        new.add_attachment(part.get_payload(decode=True) or b"", maintype=maintype, subtype=subtype,
                           filename=part.get_filename() or "attachment.bin")
    _stamp(new, decision, event_ids)
    return new.as_bytes()


def _stamp(msg, decision: str, event_ids: list[str], unscanned: list[str] = ()) -> None:
    for name in ("X-DLPilot-Decision", "X-DLPilot-Event-Id", "X-DLPilot-Unscanned"):
        del msg[name]
    msg["X-DLPilot-Decision"] = decision
    if event_ids:
        msg["X-DLPilot-Event-Id"] = ",".join(event_ids)
    if unscanned:
        msg["X-DLPilot-Unscanned"] = ",".join(unscanned)


def filter_message(raw: bytes, mail_from: str, rcpt_tos: list[str], inspector, *,
                   internal_domains: set[str] | None = None, mode: str | None = None,
                   sender_role: str = "general") -> FilterResult:
    mode = mode or os.getenv("DLPILOT_SMTP_MODE", "enforce")
    unscannable = os.getenv("DLPILOT_SMTP_UNSCANNABLE", "allow").strip().lower()
    fail_open = os.getenv("DLPILOT_SMTP_FAIL", "tempfail").strip().lower() == "open"
    msg = message_from_bytes(raw, policy=policy.SMTP)
    subject = str(msg.get("Subject") or "")
    body, had_html = _body_text(msg)
    external = is_external(rcpt_tos, internal_domains)
    common = {"recipient": ", ".join(rcpt_tos)[:256], "recipient_external": external,
              "sender_role": sender_role, "mode": mode}
    decisions, event_ids, unscanned, reasons = [], [], [], []
    body_result = None
    try:
        content = (f"Konu: {subject}\n" if subject else "") + body
        if content.strip():
            body_result = inspector.inspect({**common, "content": content[:200_000], "channel": "email",
                                             "sender": mail_from[:256]})
            decisions.append(body_result["decision"])
            event_ids.append(body_result["event_id"])
        for name, data in _attachments(msg):
            try:
                res = inspector.inspect_file({**common, "filename": name[:255],
                                              "data_base64": base64.b64encode(data).decode("ascii")})
            except InspectorError as exc:
                if exc.status is None or exc.status >= 500:
                    raise
                unscanned.append(name)
                if unscannable != "allow":
                    decisions.append("escalate")
                    reasons.append(f"unscannable attachment: {name}")
                continue
            decision = res["decision"]
            if decision == "mask":  # attachments cannot be rewritten in place
                decision = "escalate"
                reasons.append(f"attachment needs masking: {name}")
            decisions.append(decision)
            event_ids.append(res["event_id"])
    except InspectorError as exc:
        if fail_open:
            _stamp(msg, "unscanned", [])
            return FilterResult("deliver", "unscanned", "250 2.0.0 Ok (DLPilot unavailable, fail-open)",
                                msg.as_bytes(), reasons=[str(exc)])
        return FilterResult("tempfail", "unscanned", "451 4.3.0 DLPilot unavailable, try again later",
                            reasons=[str(exc)])

    decision = strictest(decisions)
    action = ACTIONS.get(decision, "quarantine")
    if action == "deliver_masked" and body_result is not None:
        masked_subject, masked_body = _split_subject(body_result.get("masked_content") or "", bool(subject))
        out = _rebuild(msg, masked_subject if subject else None, masked_body, decision, event_ids)
        reasons.append("html alternative dropped" if had_html else "body masked")
        return FilterResult(action, decision, "250 2.0.0 Ok (masked)", out, event_ids, unscanned, reasons)
    if action in {"deliver", "deliver_masked"}:
        _stamp(msg, decision, event_ids, unscanned)
        return FilterResult("deliver", decision, "250 2.0.0 Ok", msg.as_bytes(), event_ids, unscanned, reasons)
    if action == "reject":
        return FilterResult(action, decision,
                            "550 5.7.1 Message blocked by DLP policy (DLPilot "
                            f"{event_ids[0] if event_ids else ''})".rstrip(),
                            None, event_ids, unscanned, reasons)
    return FilterResult(action, decision, "250 2.0.0 Ok (held for DLP review)", None, event_ids, unscanned,
                        reasons)


def quarantine_dir() -> Path:
    return Path(os.getenv("DLPILOT_QUARANTINE_DIR", "data/quarantine"))


def hold(raw: bytes, result: FilterResult, mail_from: str, rcpt_tos: list[str]) -> Path:
    """Store a held message for analyst release. The folder holds raw mail: restrict access."""
    folder = quarantine_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = (result.event_ids[0] if result.event_ids else f"smtp-{uuid.uuid4().hex[:12]}")
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    path = folder / f"{name}.eml"
    path.write_bytes(raw)
    meta = {"mail_from": mail_from, "rcpt_tos": rcpt_tos, "decision": result.decision,
            "event_ids": result.event_ids, "reasons": result.reasons}
    import json
    (folder / f"{name}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return path


def release(event_name: str, relay: tuple[str, int]) -> None:
    """Send a held message on after analyst approval."""
    import json
    folder = quarantine_dir()
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", event_name)
    meta = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    raw = (folder / f"{name}.eml").read_bytes()
    with smtplib.SMTP(*relay) as smtp:
        smtp.sendmail(meta["mail_from"], meta["rcpt_tos"], raw)
    (folder / f"{name}.eml").rename(folder / f"{name}.released")


class DLPilotHandler:
    """aiosmtpd handler: inspect, then relay / hold / reject."""

    def __init__(self, inspector, relay: tuple[str, int]):
        self.inspector = inspector
        self.relay = relay

    async def handle_DATA(self, server, session, envelope):  # noqa: N802 (aiosmtpd API)
        import asyncio
        raw = envelope.original_content or envelope.content
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        result = await asyncio.to_thread(filter_message, raw, envelope.mail_from or "",
                                         list(envelope.rcpt_tos), self.inspector)
        if result.action in {"deliver", "deliver_masked"}:
            try:
                await asyncio.to_thread(self._relay, envelope.mail_from or "", list(envelope.rcpt_tos),
                                        result.message)
            except (OSError, smtplib.SMTPException):
                return "451 4.3.0 Re-injection failed, try again later"
        elif result.action == "quarantine":
            await asyncio.to_thread(hold, raw, result, envelope.mail_from or "", list(envelope.rcpt_tos))
        return result.smtp_reply

    def _relay(self, mail_from: str, rcpt_tos: list[str], message: bytes) -> None:
        with smtplib.SMTP(*self.relay) as smtp:
            smtp.sendmail(mail_from, rcpt_tos, message)


def serve(listen: tuple[str, int], relay: tuple[str, int], inspector) -> None:
    try:
        from aiosmtpd.controller import Controller
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise SystemExit('The SMTP filter needs aiosmtpd: pip install -e ".[smtp]"') from exc
    import time

    controller = Controller(DLPilotHandler(inspector, relay), hostname=listen[0], port=listen[1])
    controller.start()
    print(f"DLPilot SMTP filter on {listen[0]}:{listen[1]} -> relay {relay[0]}:{relay[1]}")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()


__all__ = ["ACTIONS", "FilterResult", "filter_message", "hold", "release", "serve", "is_external",
           "DLPilotHandler", "SEVERITY"]
