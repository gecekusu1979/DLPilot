import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from dlpilot import cli, compliance
from dlpilot.api.server import create_app
from dlpilot.compliance import assess_transfer, incident_status

REGISTRY = {
    "domains": {
        "partner.de": {"country": "DE", "basis": "standard_contract",
                       "scc_signed": "2026-03-02", "scc_notified": "2026-03-05"},
        "late.de": {"country": "DE", "basis": "standard_contract",
                    "scc_signed": "2026-03-02", "scc_notified": "2026-03-20"},
        "vendor.com": {"country": "US", "basis": "none"},
        "istanbul-ofis.com": {"country": "TR"},
    },
    "domestic_domains": ["sirketim.com"],
}
# Name + e-mail to an external recipient: allowed, but a cross-border transfer.
NAME_TEXT = "Toplantı notu: Ahmet Yılmaz ile görüşüldü, e-posta ahmet@ornek.com."


@pytest.fixture
def registry(tmp_path, monkeypatch):
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(REGISTRY), encoding="utf-8")
    monkeypatch.setenv("DLPILOT_TRANSFER_REGISTRY", str(path))
    compliance._registry.cache_clear()
    yield path
    compliance._registry.cache_clear()


@pytest.mark.parametrize("recipient,applies,compliant,reason", [
    ("a@partner.de", True, True, "valid_basis"),
    ("a@mail.partner.de", True, True, "valid_basis"),
    ("a@late.de", True, False, "standard_contract_notified_late"),
    ("a@vendor.com", True, False, "no_art9_basis"),
    ("a@bilinmeyen.io", True, False, "recipient_not_in_transfer_registry"),
    ("a@banka.com.tr", False, True, "domestic_recipient"),
    ("a@sirketim.com", False, True, "domestic_recipient"),
    ("a@istanbul-ofis.com", False, True, "domestic_recipient"),
])
def test_assess_transfer(registry, recipient, applies, compliant, reason):
    result = assess_transfer(recipient, True, ("tckn",))
    assert (result.applies, result.compliant, result.reason) == (applies, compliant, reason)


def test_no_personal_data_is_not_a_transfer(registry):
    assert assess_transfer("a@vendor.com", True, ()).applies is False
    assert assess_transfer("a@vendor.com", False, ("tckn",)).applies is False


def _client(tmp_path):
    return TestClient(create_app(audit_path=tmp_path / "audit.jsonl", api_key=""))


def test_register_and_enforcement(tmp_path, registry, monkeypatch):
    client = _client(tmp_path)
    res = client.post("/v1/inspect", json={"content": NAME_TEXT, "recipient": "x@vendor.com",
                                           "recipient_external": True}).json()
    assert res["kvkk_transfer"]["applies"] is True and res["kvkk_transfer"]["compliant"] is False
    assert res["decision"] == "allow"
    reg = client.get("/v1/kvkk/transfers").json()
    assert reg["total"] == 1 and reg["non_compliant"] == 1
    assert reg["transfers"][0]["country"] == "US"

    monkeypatch.setenv("DLPILOT_ENFORCE_TRANSFER", "1")
    enforced = client.post("/v1/inspect", json={"content": NAME_TEXT, "recipient": "x@vendor.com",
                                                "recipient_external": True}).json()
    assert enforced["decision"] == "escalate" and enforced["requires_approval"] is True
    ok = client.post("/v1/inspect", json={"content": NAME_TEXT, "recipient": "x@partner.de",
                                          "recipient_external": True}).json()
    assert ok["decision"] == "allow" and ok["kvkk_transfer"]["compliant"] is True
    assert client.get("/v1/audit/verify").json()["valid"] is True
    assert cli.main(["kvkk", "transfers", "--csv", "--path", str(tmp_path / "audit.jsonl")]) == 0


def test_breach_clock(tmp_path, registry):
    client = _client(tmp_path)
    evt = client.post("/v1/inspect", json={"content": "TC Kimlik No: 10000000146 dış danışmana",
                                           "recipient_external": True}).json()["event_id"]
    discovered = (datetime.now(timezone.utc) - timedelta(hours=10)).isoformat()
    inc = client.post("/v1/kvkk/incidents", json={
        "description": "Yanlış alıcıya 10000000146 gönderildi", "event_ids": [evt], "discovered_at": discovered,
    }).json()
    assert "tckn" in inc["categories"]
    rows = client.get("/v1/kvkk/incidents").json()["incidents"]
    assert rows[0]["status"] == "open" and 61 < rows[0]["hours_left"] <= 62
    raw = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "Yanlış alıcıya 10000000146" not in raw

    old = client.post("/v1/kvkk/incidents", json={
        "description": "Eski olay", "discovered_at": "2026-01-01T09:00:00+00:00"}).json()
    assert cli.main(["kvkk", "incidents", "--path", str(tmp_path / "audit.jsonl")]) == 1
    done = client.post(f"/v1/kvkk/incidents/{old['incident_id']}/notified",
                       json={"notified_at": "2026-01-05T09:00:00+00:00", "reference": "VERBIS-123"}).json()
    assert done["status"] == "notified_late"
    assert client.post("/v1/kvkk/incidents", json={"description": "olay x",
                                                    "event_ids": ["nope"]}).status_code == 422
    assert client.post("/v1/kvkk/incidents/inc-nope/notified", json={}).status_code == 404
    assert client.get("/v1/audit/verify").json()["valid"] is True


def test_incident_status_on_time():
    rows = [
        {"event_id": "inc-1", "record_type": "breach_incident", "discovered_at": "2026-01-01T00:00:00+00:00",
         "deadline": "2026-01-04T00:00:00+00:00"},
        {"event_id": "inc-1:n", "record_type": "breach_notified", "parent_event_id": "inc-1",
         "notified_at": "2026-01-02T00:00:00+00:00"},
    ]
    assert incident_status(rows)[0]["status"] == "notified_on_time"


def test_multiple_recipients_are_all_assessed(registry):
    r = assess_transfer("a@banka.com.tr, b@vendor.com", True, ("tckn",))
    assert r.applies and not r.compliant and r.domain == "vendor.com"
    assert assess_transfer("a@banka.com.tr; b@sirketim.com", True, ("tckn",)).applies is False


def test_enforced_transfer_is_audited_and_not_overridable(tmp_path, registry, monkeypatch):
    monkeypatch.setenv("DLPILOT_ENFORCE_TRANSFER", "1")
    client = _client(tmp_path)
    res = client.post("/v1/inspect", json={"content": NAME_TEXT, "recipient": "x@vendor.com",
                                           "recipient_external": True}).json()
    assert res["decision"] == "escalate"
    rows = [json.loads(l) for l in (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    main = next(r for r in rows if r["event_id"] == res["event_id"])
    assert main["decision"] == "escalate" and main["review_state"] == "pending_analyst"
    assert not any(r.get("record_type") == "kvkk9_transfer" for r in rows)  # held, so not transferred
    over = client.post(f"/v1/events/{res['event_id']}/override",
                       json={"justification": "Müşteri talebi, sözleşme gereği gönderilmeli."})
    assert over.status_code == 403


def test_incidents_sort_by_real_time(tmp_path, registry):
    client = _client(tmp_path)
    a = client.post("/v1/kvkk/incidents", json={"description": "olay A",
                                                "discovered_at": "2026-12-01T10:00:00+03:00"}).json()
    client.post("/v1/kvkk/incidents", json={"description": "olay B",
                                            "discovered_at": "2026-12-01T08:00:00+00:00"})
    first = client.get("/v1/kvkk/incidents").json()["incidents"][0]
    assert first["incident_id"] == a["incident_id"] and first["deadline"].endswith("+00:00")
