import json

from fastapi.testclient import TestClient

from dlpilot import cli
from dlpilot.api.server import create_app
from dlpilot.feedback import feedback_options, user_reference


MASK_TEXT = "İç not: müşterinin TC Kimlik No: 10000000146, kaydı güncelleyelim."
SECRET_TEXT = "Prod anahtarı: AKIAIOSFODNN7EXAMPLQ ve şifre=Sup3rGizli!2026"
TCKN_TEXT = "TC Kimlik No: 10000000146 dış danışmana"


def _client(tmp_path):
    return TestClient(create_app(audit_path=tmp_path / "audit.jsonl", api_key=""))


def _rows(tmp_path):
    return [json.loads(l) for l in (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()]


def _inspect(client, content, **extra):
    body = {"content": content, "recipient_external": True, **extra}
    return client.post("/v1/inspect", json=body).json()


def test_policy_tip_options():
    assert feedback_options("mask").can_override
    assert not feedback_options("mask", ("secret",)).can_override
    assert not feedback_options("block").can_override
    assert feedback_options("block").can_report_false_positive
    assert not feedback_options("allow").can_report_false_positive
    monitor = feedback_options("block", monitor=True)
    assert not monitor.can_override and monitor.can_report_false_positive


def test_override_with_justification_is_appended_and_chain_stays_valid(tmp_path):
    client = _client(tmp_path)
    res = _inspect(client, MASK_TEXT, recipient_external=False)  # internal TCKN -> mask
    assert res["decision"] == "mask", res["decision"]
    assert res["user_actions"]["can_override"] is True

    short = client.post(f"/v1/events/{res['event_id']}/override", json={"justification": "lazım"})
    assert short.status_code == 422

    ok = client.post(f"/v1/events/{res['event_id']}/override", json={
        "justification": "Müşteri 0532 123 45 67 numarasından geri dönüş istedi, sözleşme gereği.",
        "user": "ali.veli@ornek.com.tr",
    })
    assert ok.status_code == 200 and ok.json()["enforced_decision"] == "allow"
    rows = _rows(tmp_path)
    override = rows[-1]
    assert override["record_type"] == "user_override"
    assert override["parent_event_id"] == res["event_id"]
    assert "0532 123 45 67" not in override["justification"]
    assert "ali.veli" not in json.dumps(override)
    assert override["user_ref"] == user_reference("Ali.Veli@ornek.com.tr")
    assert rows[0]["decision"] == "mask"  # original decision untouched
    assert client.get("/v1/audit/verify").json()["valid"] is True
    pending = client.get("/v1/queue").json()["pending"]
    assert any(item.get("record_type") == "user_override" for item in pending)


def test_secret_and_blocked_decisions_cannot_be_overridden(tmp_path):
    client = _client(tmp_path)
    for text in (SECRET_TEXT, TCKN_TEXT):
        res = _inspect(client, text)
        assert res["decision"] != "allow"
        assert res["user_actions"]["can_override"] is False
        r = client.post(f"/v1/events/{res['event_id']}/override",
                        json={"justification": "Bu gerçekten iş gereği gönderilmeli, onaylı."})
        assert r.status_code == 403


def test_false_positive_report_goes_to_queue_and_stats(tmp_path):
    client = _client(tmp_path)
    res = _inspect(client, TCKN_TEXT)
    missing = client.post(f"/v1/events/{res['event_id']}/false-positive",
                          json={"entity_types": ["CREDIT_CARD"]})
    assert missing.status_code == 422
    rep = client.post(f"/v1/events/{res['event_id']}/false-positive", json={
        "comment": "Bu 10000000146 test numarası", "entity_types": ["TCKN"],
    })
    assert rep.status_code == 200
    report_id = rep.json()["report_id"]
    row = _rows(tmp_path)[-1]
    assert row["record_type"] == "false_positive_report"
    assert "10000000146" not in row["comment"]
    assert [f["entity_type"] for f in row["reported_findings"]] == ["TCKN"]
    assert client.post(f"/v1/queue/{report_id}/review", json={"review_state": "approved"}).status_code == 200

    stats = client.get("/v1/feedback/stats").json()
    assert stats["false_positive_reports"] == 1 and stats["events"] == 1
    assert stats["noisy_rules"][0]["confirmed"] == 1
    assert client.get("/v1/audit/verify").json()["valid"] is True

    assert cli.main(["feedback", "--path", str(tmp_path / "audit.jsonl")]) == 0


def test_feedback_on_unknown_or_allowed_event(tmp_path):
    client = _client(tmp_path)
    assert client.post("/v1/events/api-nope/false-positive", json={}).status_code == 404
    res = _inspect(client, "Yarınki toplantı saat 10'da.")
    assert res["decision"] == "allow" and res["user_actions"]["can_report_false_positive"] is False
    assert client.post(f"/v1/events/{res['event_id']}/false-positive", json={}).status_code == 409
