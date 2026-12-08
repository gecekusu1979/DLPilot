"""DLP gateway for MCP (Model Context Protocol) tool calls over stdio.

``dlpilot mcp-gateway -- <server command ...>`` starts the real MCP server as
a child process and sits between it and the MCP client (an agent host)::

    client  --stdin-->  gateway  --stdin-->  MCP server
    client  <--stdout-  gateway  <--stdout-  MCP server

Every ``tools/call`` request has its argument strings screened by DLPilot
before it is forwarded, and the text content of the matching result is
screened before it reaches the client (the same rules as the LiteLLM
guardrail):

* ``allow``: passed on unchanged;
* ``mask``: passed on with DLPilot's masked text;
* ``escalate``: refused by default (``DLPILOT_GUARD_ESCALATE=mask`` masks);
* ``quarantine`` / ``block``: the request is not forwarded (or the result is
  withheld) and the client gets a JSON-RPC error with the Turkish reason.

Every screened call is written to the audit log without content (tool name,
direction, decision, DLPilot event ids). Other messages (initialize,
tools/list, notifications) pass through untouched. The server command is
run without a shell; nothing from a message is ever executed. stdlib only.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from typing import Any, BinaryIO, Callable

from .client import default_inspector, strictest

BLOCK_ERROR_CODE = -32001
MIN_SCREEN_CHARS = 5  # shorter strings cannot hold an identifier worth a round trip
MAX_SCREEN_CHARS = 200_000  # the /v1/inspect limit
MAX_LINE_BYTES = 16 * 1024 * 1024


def _screen(value: Any, inspect: Callable[[str], dict], found: dict) -> Any:
    """Return ``value`` with masked strings; collects decisions in ``found``."""
    if isinstance(value, str):
        if len(value.strip()) < MIN_SCREEN_CHARS:
            return value
        if len(value) > MAX_SCREEN_CHARS:  # the rest could not be screened: fail closed
            found["decisions"].append("block")
            found["reason"] = found["reason"] or f"Metin {MAX_SCREEN_CHARS} karakterden uzun; taranamadı."
            return value
        cache = found.setdefault("cache", {})  # content[].text and structuredContent often repeat
        res = cache.get(value) or cache.setdefault(value, inspect(value))
        decision = res.get("decision", "escalate")
        if decision == "escalate" and found["escalate_as"] in {"mask", "allow"}:
            decision = found["escalate_as"]
        found["decisions"].append(decision)
        found["event_ids"].append(res.get("event_id", ""))
        if decision not in {"allow", "mask"} and not found["reason"]:
            found["reason"] = res.get("rationale_tr") or res.get("rationale") or ""
        if decision == "mask":
            return res.get("masked_content") or value
        return value
    if isinstance(value, list):
        return [_screen(item, inspect, found) for item in value]
    if isinstance(value, dict):
        return {key: _screen(item, inspect, found) for key, item in value.items()}
    return value


class McpGateway:
    def __init__(self, inspector=None, *, sender: str = "mcp-agent", sender_role: str = "general",
                 external: bool = True, audit_logger=None):
        self.inspector = inspector or default_inspector()
        self.sender = sender
        self.sender_role = sender_role
        self.external = external
        if audit_logger is None:
            from ..agents.orchestrator import AuditLogger
            audit_logger = AuditLogger()
        self.audit = audit_logger
        self.escalate_as = os.getenv("DLPILOT_GUARD_ESCALATE", "block").strip().lower()
        self._pending: dict[str, str] = {}  # request id -> tool name
        self._lock = threading.Lock()

    def _inspect(self, text: str, tool: str) -> dict:
        return self.inspector.inspect({
            "content": text, "channel": "paste", "sender": self.sender[:256], "sender_role": self.sender_role,
            "recipient": f"mcp:{tool}"[:256], "recipient_external": self.external, "write_audit": False,
        })

    def _verdict(self, value: Any, tool: str) -> tuple[Any, dict]:
        found = {"decisions": [], "event_ids": [], "reason": "", "escalate_as": self.escalate_as}
        screened = _screen(value, lambda text: self._inspect(text, tool), found)
        found["decision"] = strictest(found["decisions"])
        return screened, found

    def _log(self, direction: str, tool: str, verdict: dict) -> None:
        self.audit.append_record({
            "event_id": f"mcp-{uuid.uuid4().hex[:12]}", "record_type": "mcp_call", "direction": direction,
            "tool": tool[:128], "decision": verdict["decision"], "screened_texts": len(verdict["decisions"]),
            "inspect_event_ids": [e for e in verdict["event_ids"] if e],
        })

    @staticmethod
    def _error(msg_id, decision: str, reason: str, where: str) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {
            "code": BLOCK_ERROR_CODE,
            "message": f"DLPilot: araç {where} politika gereği durduruldu ({decision}). {reason}".strip(),
            "data": {"decision": decision},
        }}

    def from_client(self, message: Any) -> tuple[Any | None, Any | None]:
        """(message to forward to the server, reply to send straight back to the client)."""
        if isinstance(message, list):
            # JSON-RPC batches (dropped from MCP in 2025-06-18) are refused rather than screened piecemeal.
            return None, self._error(None, "block", "Toplu (batch) JSON-RPC iletisi desteklenmiyor.", "çağrısı")
        if not isinstance(message, dict) or message.get("method") != "tools/call":
            return message, None
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        tool = str(params.get("name", "?"))
        arguments, verdict = self._verdict(params.get("arguments", {}), tool)
        self._log("request", tool, verdict)
        if verdict["decision"] not in {"allow", "mask"}:
            return None, self._error(message.get("id"), verdict["decision"], verdict["reason"], "çağrısı")
        if "id" in message:
            with self._lock:
                self._pending[json.dumps(message["id"])] = tool
        if verdict["decision"] == "mask":
            message = dict(message, params=dict(params, arguments=arguments))
        return message, None

    def from_server(self, message: Any) -> Any:
        if isinstance(message, list):
            return [self.from_server(item) for item in message]
        if not isinstance(message, dict) or "id" not in message or "method" in message:
            return message
        with self._lock:
            tool = self._pending.pop(json.dumps(message["id"]), None)
        if tool is None or not isinstance(message.get("result"), dict):
            return message
        result = message["result"]
        screened_result = dict(result)
        verdicts = []
        content = result.get("content")
        if isinstance(content, list):
            new_content = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                    text, verdict = self._verdict(item["text"], tool)
                    verdicts.append(verdict)
                    item = dict(item, text=text)
                new_content.append(item)
            screened_result["content"] = new_content
        if "structuredContent" in result:
            structured, verdict = self._verdict(result["structuredContent"], tool)
            verdicts.append(verdict)
            screened_result["structuredContent"] = structured
        merged = {"decisions": [d for v in verdicts for d in v["decisions"]],
                  "event_ids": [e for v in verdicts for e in v["event_ids"]]}
        merged["decision"] = strictest(merged["decisions"])
        reason = next((v["reason"] for v in verdicts if v["reason"]), "")
        self._log("response", tool, merged)
        if merged["decision"] not in {"allow", "mask"}:
            return self._error(message["id"], merged["decision"], reason, "sonucu")
        return dict(message, result=screened_result) if merged["decision"] == "mask" else message


def _write(stream: BinaryIO, lock: threading.Lock, message: Any) -> None:
    data = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    with lock:
        stream.write(data)
        stream.flush()


def _parse(line: bytes) -> Any | None:
    try:
        return json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None


def run_gateway(command: list[str], inspector=None, *, sender: str = "mcp-agent", sender_role: str = "general",
                external: bool = True, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None,
                audit_logger=None) -> int:
    """Run ``command`` as the MCP server and proxy stdio until the client closes stdin."""
    client_in = stdin or sys.stdin.buffer
    client_out = stdout or sys.stdout.buffer
    gateway = McpGateway(inspector, sender=sender, sender_role=sender_role, external=external,
                         audit_logger=audit_logger)
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, shell=False)  # noqa: S603
    out_lock = threading.Lock()

    def pump_server() -> None:
        for line in child.stdout:  # type: ignore[union-attr]
            if not line.strip():
                continue
            message = _parse(line)
            if message is None:  # not JSON-RPC (or not UTF-8): never pass unscreened bytes on
                print("dlpilot mcp-gateway: sunucudan JSON olmayan satır atlandı", file=sys.stderr)
                continue
            try:
                reply = gateway.from_server(message)
            except Exception as exc:  # fail closed
                reply = McpGateway._error(message.get("id") if isinstance(message, dict) else None,
                                          "block", f"DLPilot denetimi yapılamadı ({type(exc).__name__}).", "sonucu")
            _write(client_out, out_lock, reply)

    reader = threading.Thread(target=pump_server, daemon=True)
    reader.start()
    try:
        while True:
            line = client_in.readline(MAX_LINE_BYTES)
            if not line:
                break
            if not line.strip():
                continue
            message = _parse(line)
            if message is None:
                continue
            try:
                forward, reply = gateway.from_client(message)
            except Exception as exc:  # fail closed: an unscreened call is not forwarded
                forward, reply = None, McpGateway._error(
                    message.get("id") if isinstance(message, dict) else None, "block",
                    f"DLPilot denetimi yapılamadı ({type(exc).__name__}).", "çağrısı")
            if reply is not None:
                _write(client_out, out_lock, reply)
            if forward is not None:
                _write(child.stdin, threading.Lock(), forward)  # type: ignore[arg-type]
    finally:
        try:
            child.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass
        code = child.wait()
        reader.join(timeout=5)
    return code
