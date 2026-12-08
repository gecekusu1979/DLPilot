import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from dlpilot import cli, compliance
from dlpilot.agents.recipient_check import check_recipients
from dlpilot.api.server import create_app
from dlpilot.export import sign, to_cef, to_ecs


@pytest.fixture(autouse=True)
def known(monkeypatch):
    monkeypatch.setenv("DLPILOT_KNOWN_DOMAINS", "sirketim.com,partner.de")
    monkeypatch.setenv("DLPILOT_INTERNAL_DOMAINS", "sirketim.com")
    monkeypatch.delenv("DLPILOT_TRANSFER_REGISTRY", raising=False)
    compliance._registry.cache_clear()


def _codes(*args):
    return [w.code for w in check_recipients(*args)]


def test_lookalike_and_webmail():
    assert _codes("ali@sirketlm.com", "Merhaba", ()) == ["lookalike_domain"]
    assert _codes("ali@gmial.com", "Merhaba", ()) == ["lookalike_domain"]
    assert _codes("ali@sirketim.com", "Merhaba", ("tckn",)) == []
    assert _codes("ali@gmail.com", "Merhaba", ("tckn",)) == ["personal_webmail"]
    assert _codes("ali@gmail.com", "Merhaba", ()) == []


def test_greeting_mismatch():
    assert _codes("mehmet.kaya@partner.de", "Merhaba Ayşe Hanım,\nEkte dosya.", ()) == ["greeting_name_mismatch"]
    assert _codes("ayse.kaya@partner.de", "Merhaba Ayşe Hanım,", ()) == []
    assert _codes("satis@partner.de", "Merhaba Ayşe Hanım,", ()) == []  # role mailbox


def test_mixed_recipients():
    codes = _codes("a@sirketim.com, b@partner.de; c@vendor.io", "Merhaba", ("tckn",))
    assert "mixed_recipients" in codes


def _row():
    return {
        "timestamp": "2026-12-03T10:00:00+00:00", "event_id": "api-1", "channel": "email",
        "decision": "quarantine", "risk_score": 80, "risk_tier": "high", "pii_types": ["tckn"],
        "masked_content": "TC <TCKN_1>", "rationale": "gizli gerekçe",
        "findings": [{"entity_type": "TCKN", "rule_id": None, "start": 3, "end": 14}],
    }


def test_cef_and_ecs_carry_no_content():
    cef = to_cef(_row())
    assert cef.startswith("CEF:0|DLPilot|DLPilot|0.3|dlp_decision:quarantine|") and "|7|" in cef
    assert "cs1=TCKN" in cef and "TCKN_1" not in cef and "gerekçe" not in cef
    ecs = to_ecs(_row())
    assert ecs["event"]["type"] == ["denied"] and ecs["dlpilot"]["entity_types"] == ["TCKN"]
    assert "masked_content" not in json.dumps(ecs) and "rationale" not in json.dumps(ecs)


def test_webhook_is_signed_and_has_no_content(tmp_path, monkeypatch):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.headers.get("X-DLPilot-Signature"), body))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("DLPILOT_WEBHOOK_URL", f"http://127.0.0.1:{server.server_port}/hook")
    monkeypatch.setenv("DLPILOT_WEBHOOK_SECRET", "s3cret")
    from dlpilot import export

    monkeypatch.setattr(export.threading, "Thread", _SyncThread)
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key=""))
    client.post("/v1/inspect", json={"content": "Yarın toplantı var.", "recipient_external": True})
    res = client.post("/v1/inspect", json={"content": "TC Kimlik No: 10000000146 dış danışmana",
                                           "recipient": "x@gmail.com", "recipient_external": True}).json()
    server.shutdown()
    assert len(received) == 1  # the "allow" event is below the threshold
    signature, body = received[0]
    assert signature == sign(body, "s3cret")
    doc = json.loads(body)
    assert doc["event"]["id"] == res["event_id"] and "10000000146" not in body.decode()
    assert doc["dlpilot"]["recipient_domain"] == "gmail.com"
    assert "personal_webmail" in doc["dlpilot"]["recipient_warnings"]
    assert any(w["code"] == "personal_webmail" for w in res["recipient_warnings"])


class _SyncThread:
    def __init__(self, target, args=(), daemon=None):
        self._target, self._args = target, args

    def start(self):
        self._target(*self._args)


def test_cli_export(tmp_path, capsys):
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key=""))
    client.post("/v1/inspect", json={"content": "TC Kimlik No: 10000000146 dış danışmana",
                                     "recipient_external": True})
    assert cli.main(["export", "--format", "cef", "--path", str(tmp_path / "a.jsonl")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("CEF:0|DLPilot") and "10000000146" not in out
