"""Tests for the 2026-12-08 round: 14 leaks/features (see TODO.md)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import email.message
import io
import json
from pathlib import Path
import random
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from dlpilot.agents.drip import DripTracker
from dlpilot.agents.orchestrator import AgenticOrchestrator, AuditLogger
from dlpilot.agents.user_risk import UserRiskBook, assess_user_risk, tighten
from dlpilot.api.server import DeterministicAPIDraftModel, create_app
from dlpilot.feedback import user_reference
from dlpilot.i18n import rationale_tr
from dlpilot.io.extractor import extract_bytes, label_level
from dlpilot.models.base import ModelResponse
from dlpilot.policy.retriever import HybridPolicyRetriever, load_policy_chunks
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Decision, Label
from dlpilot.validators import valid_tckn

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def masker():
    return PresidioMasker(allow_fallback=True)


@pytest.fixture(scope="module")
def retriever():
    return HybridPolicyRetriever()


def _orch(masker, retriever, tmp_path, **kw):
    return AgenticOrchestrator(DeterministicAPIDraftModel(), retriever, masker=masker,
                               audit_logger=AuditLogger(tmp_path / "audit.jsonl", masker=masker),
                               use_critic=False, **kw)


def _event(text, external=True, sender="ali@kurum.local", role="general", eid="t-1"):
    return ContentEvent(event_id=eid, content=text, channel=Channel.EMAIL, sender=sender, recipient="x@disari.com",
                        label=Label.SAFE, recipient_external=external, expected_decision=Decision.ESCALATE,
                        sender_role=role)


def _tckns(n, seed=5):
    rng, out = random.Random(seed), []
    while len(out) < n:
        d = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
        d.append(((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10)
        d.append(sum(d) % 10)
        value = "".join(map(str, d))
        if valid_tckn(value) and value not in out:
            out.append(value)
    return out


# 1. CVV / expiry next to a card ------------------------------------------------

def test_card_cvv_and_expiry_are_masked(masker):
    res = masker.mask("Kart: 4111 1111 1111 1111 SKT 12/27 CVV 123")
    assert "123" not in res.masked_text and "12/27" not in res.masked_text
    assert {"CREDIT_CARD", "CARD_CVV", "CARD_EXPIRY"} <= {f.entity_type for f in res.findings}


def test_three_digit_numbers_without_a_card_stay(masker):
    # A code written after CVV is reported without a card number too; the date and the room number are not.
    text = "Toplantı 12/27 tarihinde 123 numaralı salonda; CVV kelimesi geçse de kart yok: CVV 456."
    found = [(f.entity_type, text[f.start:f.end]) for f in masker.mask(text).findings
             if f.entity_type in {"CARD_CVV", "CARD_EXPIRY"}]
    assert found == [("CARD_CVV", "456")]


# 2. Bulk (instance count) -----------------------------------------------------

def test_bulk_tckn_list_raises_risk_then_blocks(masker, retriever, tmp_path, monkeypatch):
    orch = _orch(masker, retriever, tmp_path)
    one = orch.run(_event(f"Müşteri TCKN: {_tckns(1)[0]}"), write_audit=False)
    many = orch.run(_event("Liste:\n" + "\n".join(f"TCKN {t}" for t in _tckns(12))), write_audit=False)
    assert "bulk_personal_data" in many.risk.factors and many.risk.score >= one.risk.score + 30
    assert many.decision == "quarantine" and many.risk.bulk_count == 12
    huge = orch.run(_event("Liste:\n" + "\n".join(f"TCKN {t}" for t in _tckns(50))), write_audit=False)
    assert huge.decision == "block" and "DLP-8" in [c.chunk_id for c in huge.citations]
    monkeypatch.setenv("DLPILOT_BULK_THRESHOLD", "20")
    again = orch.run(_event("Liste:\n" + "\n".join(f"TCKN {t}" for t in _tckns(12))), write_audit=False)
    assert "bulk_personal_data" not in again.risk.factors


# 3. Employee records ----------------------------------------------------------

def test_employee_record_tied_to_a_name(masker, retriever, tmp_path):
    orch = _orch(masker, retriever, tmp_path)
    text = "Selam, maaşı 85.000 TL olan Zeynep Kara işten çıkarılacak, performans notu düşük. Gizli tutalım."
    res = orch.run(_event(text), write_audit=False)
    assert res.decision == "quarantine" and "employee_record_detected" in res.risk.factors
    assert "85.000" not in res.classification.masked_content
    internal = orch.run(_event(text, external=False), write_audit=False)
    assert internal.decision == "mask"
    hr = orch.run(_event(text, external=False, role="hr"), write_audit=False)
    assert hr.decision in {"allow", "mask"}


def test_general_hr_announcement_is_clean(masker):
    for text in ("Maaş zammı politikası duyurusu ekte.",
                 "Performans değerlendirme dönemi 1 Mart'ta başlıyor; yıllık izin planlarınızı girin."):
        assert not any(f.entity_type == "EMPLOYEE_RECORD" for f in masker.mask(text).findings), text


# 4. Turkish rationale + policy text_tr -------------------------------------------

def test_turkish_rationale_and_policy_translation(masker, retriever, tmp_path):
    assert rationale_tr("Restricted data is addressed externally; quarantine pending authorized approval.") \
        .startswith("Kısıtlı veri")
    res = _orch(masker, retriever, tmp_path).run(_event("Müşteri TCKN: 10000000146"), write_audit=False)
    assert res.rationale.startswith("Restricted")  # unchanged field (backwards compatible)
    assert "kurum dışındaki" in res.rationale_tr
    chunks = {c.chunk_id: c for c in load_policy_chunks()}
    assert all(chunks[f"DLP-{i}"].text_tr for i in range(1, 13))
    hit = retriever.get_by_id("DLP-2")
    assert hit.text_tr and hit.display_text == hit.text_tr


# 5. Bug fixes -----------------------------------------------------------------

def test_address_phone_plate_quarantine_has_consistent_risk(masker, retriever, tmp_path):
    text = ("Kargo adresi: Atatürk Mahallesi Cumhuriyet Caddesi No: 12 Daire 3 Kadıköy İstanbul, "
            "tel 0532 123 45 67, plaka 34 ABC 123")
    res = _orch(masker, retriever, tmp_path).run(_event(text), write_audit=False)
    assert res.decision == "quarantine" and res.risk.score >= 25 and res.risk.tier != "low"


def test_person_span_stops_at_case_suffix(masker):
    text = "Mehmet Yılmaz'ın TCKN'si 10000000146"
    spans = [text[f.start:f.end] for f in masker.mask(text).findings if "PERSON" in f.entity_type]
    assert spans == ["Mehmet Yılmaz"]


class _UngroundedModel:
    provider, model = "test", "ungrounded"

    def generate(self, messages, **kw):
        payload = json.loads(messages[-1].content)
        cid = payload["policy_chunks"][0]["chunk_id"]
        return ModelResponse(content=json.dumps({"decision": "allow", "rationale": "Sorun görünmüyor.",
                                                 "citations": [cid], "confidence": 0.9}),
                             provider=self.provider, model=self.model, latency_ms=1.0, cost_usd=0.0)


def test_ungrounded_llm_allow_is_escalated_and_flagged(tmp_path, monkeypatch):
    monkeypatch.delenv("DLPILOT_ESCALATE_UNGROUNDED", raising=False)
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", model=_UngroundedModel(), api_key=""))
    body = client.post("/v1/inspect", json={"content": "Haftalık toplantı notları ekte.",
                                            "recipient_external": False}).json()
    assert body["detectors"]["llm_quality"]["grounded"] is False
    assert body["decision"] == "escalate"
    assert body["citations"] and body["citations"][0]["verified"] is False
    monkeypatch.setenv("DLPILOT_ESCALATE_UNGROUNDED", "0")
    client = TestClient(create_app(audit_path=tmp_path / "b.jsonl", model=_UngroundedModel(), api_key=""))
    assert client.post("/v1/inspect", json={"content": "Haftalık toplantı notları ekte.",
                                            "recipient_external": False}).json()["decision"] == "allow"


# 6. Unscannable attachments ----------------------------------------------------

def _encrypted_flag_zip(inner_name="musteri.txt", data=b"TCKN 10000000146"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(inner_name, data)
    raw = bytearray(buf.getvalue())
    # Set the "encrypted" bit (what a password-protected entry looks like) in
    # the local header (offset 6) and the central directory entry (offset 8).
    raw[raw.find(b"PK\x03\x04") + 6] |= 0x1
    raw[raw.find(b"PK\x01\x02") + 8] |= 0x1
    return bytes(raw)


def _eml_with(filename, payload, maintype="application", subtype="octet-stream"):
    msg = email.message.EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "ali@kurum.local", "veli@disari.com", "Dosya"
    msg.set_content("Dosya ektedir.")
    msg.add_attachment(payload, maintype=maintype, subtype=subtype, filename=filename)
    return bytes(msg)


def test_encrypted_zip_in_mail_is_reported_not_skipped(masker, retriever, tmp_path):
    doc = extract_bytes(_eml_with("liste.zip", _encrypted_flag_zip()), "mail.eml")
    assert doc.unscannable and "şifreli" in doc.unscannable[0]
    res = _orch(masker, retriever, tmp_path).run(_event(doc.text), write_audit=False)
    assert res.decision == "quarantine" and "unscannable_attachment" in res.risk.factors
    assert any(f.entity_type == "UNSCANNABLE_ATTACHMENT" for f in res.findings)
    internal = _orch(masker, retriever, tmp_path).run(_event(doc.text, external=False), write_audit=False)
    assert internal.decision == "allow"


def test_encrypted_pdf_is_unscannable(masker, retriever, tmp_path):
    PdfWriter = pytest.importorskip("pypdf").PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(user_password="gizli123", owner_password="sahip456")
    buf = io.BytesIO()
    writer.write(buf)
    doc = extract_bytes(buf.getvalue(), "rapor.pdf")
    assert doc.unscannable and "parola" in doc.text
    via_mail = extract_bytes(_eml_with("rapor.pdf", buf.getvalue(), "application", "pdf"), "m.eml")
    assert via_mail.unscannable


def test_nested_zip_depth_and_size_limits():
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("not.txt", "TCKN 10000000146")
    level = inner.getvalue()
    for i in range(4):  # zip in zip in zip in zip
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w") as z:
            z.writestr(f"k{i}.zip", level)
        level = outer.getvalue()
    doc = extract_bytes(level, "derin.zip")
    assert any("iç içe arşiv sınırı" in item for item in doc.unscannable)
    shallow = extract_bytes(inner.getvalue(), "duz.zip")
    assert "10000000146" in shallow.text and not shallow.unscannable
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.txt", "A" * (21 * 1024 * 1024))
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("bomb.zip", bomb.getvalue())
    doc = extract_bytes(outer.getvalue(), "dis.zip")
    assert any("boyut" in item for item in doc.unscannable)


def test_api_inspect_file_decides_on_encrypted_file(tmp_path):
    import base64

    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key=""))
    body = client.post("/v1/inspect-file", json={
        "filename": "liste.zip", "data_base64": base64.b64encode(_encrypted_flag_zip()).decode(),
        "recipient_external": True}).json()
    assert body["decision"] == "quarantine" and body["unscannable"]


# 7. Drip ------------------------------------------------------------------------

def test_drip_tracker_escalates_slow_exfiltration(masker, retriever, tmp_path):
    now = [datetime(2026, 12, 1, tzinfo=timezone.utc)]
    tracker = DripTracker(tmp_path / "drip.json", window_days=7, threshold=20, clock=lambda: now[0], key=b"k" * 32)
    orch = _orch(masker, retriever, tmp_path, drip_tracker=tracker)
    values = _tckns(24, seed=11)
    decisions = []
    for day in range(8):
        now[0] += timedelta(hours=20)
        text = "Kayıtlar: " + ", ".join(f"TCKN {t}" for t in values[day * 3:day * 3 + 3])
        res = orch.run(_event(text, external=False, eid=f"d-{day}"), write_audit=True)
        decisions.append((res.decision, res.drip["window_count"], "drip_exfiltration" in res.risk.factors))
    assert decisions[0] == ("mask", 3, False)
    assert decisions[6][1] >= 20 and decisions[6][0] == "escalate" and decisions[6][2]
    state = (tmp_path / "drip.json").read_text(encoding="utf-8")
    assert values[0] not in state and "ali@kurum.local" not in state
    now[0] += timedelta(days=30)  # window passed: back to normal
    res = orch.run(_event("TCKN " + values[0], external=False, eid="d-late"), write_audit=True)
    assert res.drip["window_count"] == 1 and res.decision == "mask"


# 8. Adaptive user risk -----------------------------------------------------------

def test_user_risk_levels_decay_and_tighten():
    ref = user_reference("ali@kurum.local")
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)

    def row(days_ago, decision, **extra):
        return dict({"timestamp": (now - timedelta(days=days_ago)).isoformat(), "event_id": f"e{days_ago}{decision}",
                     "sender_ref": ref, "decision": decision}, **extra)

    assert assess_user_risk([row(1, "block")], ref, now=now).level == "moderate"
    assert assess_user_risk([row(1, "block"), row(2, "block"), row(3, "block")], ref, now=now).level == "elevated"
    assert assess_user_risk([row(10, "block")], ref, now=now, days=7).level == "minor"  # decayed
    fp = [row(1, "quarantine"), row(2, "quarantine"),
          {"timestamp": now.isoformat(), "record_type": "false_positive_report", "parent_event_id": "e1quarantine"}]
    assert assess_user_risk(fp, ref, now=now).level == "minor"
    assert assess_user_risk([row(1, "allow", risk_factors=["canary_hit"])], ref, now=now).level == "elevated"
    assert tighten("mask", "elevated", True) == "quarantine"
    assert tighten("allow", "moderate", True) == "mask"
    assert tighten("allow", "moderate", False) == "allow"


def test_user_risk_in_api_response(tmp_path, monkeypatch):
    monkeypatch.setenv("DLPILOT_USER_RISK", "1")
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key=""))
    payload = {"content": "Kart: 4111 1111 1111 1111", "sender": "ali@kurum.local", "recipient_external": False}
    first = client.post("/v1/inspect", json=payload).json()
    assert first["user_risk"]["level"] == "minor" and first["decision"] == "mask"
    for _ in range(3):
        client.post("/v1/inspect", json={"content": "api_key = 'AKIA1234567890ABCDEF'", "sender": "ali@kurum.local"})
    later = client.post("/v1/inspect", json=payload).json()
    assert later["user_risk"]["level"] == "elevated" and later["decision"] == "quarantine"
    assert "user_risk_elevated" in later["risk"]["factors"]


# 9. Sensitivity labels ------------------------------------------------------------

def _docx(body="Merhaba", custom_label=None, header=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p></w:body></w:document>")
        if header:
            z.writestr("word/header1.xml", f"<w:hdr><w:p><w:r><w:t>{header}</w:t></w:r></w:p></w:hdr>")
        if custom_label:
            gid = "MSIP_Label_1234abcd-0000-4000-8000-000000000001"
            z.writestr("docProps/custom.xml", (
                '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
                'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
                f'<property fmtid="x" pid="2" name="{gid}_Enabled"><vt:lpwstr>true</vt:lpwstr></property>'
                f'<property fmtid="x" pid="3" name="{gid}_Name"><vt:lpwstr>{custom_label}</vt:lpwstr></property>'
                '</Properties>'))
    return buf.getvalue()


def test_msip_and_header_labels_drive_decisions(masker, retriever, tmp_path):
    assert label_level("Confidential\\All Employees") == "gizli" and label_level("Hizmete Özel") == "hizmete_ozel"
    labelled = extract_bytes(_docx("Proje takvimi ektedir.", custom_label="Gizli"), "plan.docx")
    assert labelled.sensitivity_label == "Gizli"
    orch = _orch(masker, retriever, tmp_path)
    assert orch.run(_event(labelled.text), write_audit=False).decision == "quarantine"
    assert orch.run(_event(labelled.text, external=False), write_audit=False).decision == "allow"
    internal = extract_bytes(_docx("Proje takvimi ektedir.", header="HİZMETE ÖZEL"), "plan.docx")
    assert internal.sensitivity_label == "HİZMETE ÖZEL"
    assert orch.run(_event(internal.text), write_audit=False).decision == "escalate"
    plain = extract_bytes(_docx("Bu belge gizli tutulmalı mı, tartışalım."), "plan.docx")
    assert plain.sensitivity_label is None


# 10. Confidential business information ---------------------------------------------

def test_confidential_business_and_codenames(masker, retriever, tmp_path, monkeypatch):
    names = tmp_path / "kod_adlari.txt"
    names.write_text("# test\nATLAS\n", encoding="utf-8")
    monkeypatch.setenv("DLPILOT_CODENAMES_FILE", str(names))  # own list: the shipped file is an empty template
    orch = _orch(masker, retriever, tmp_path)
    text = ("Proje kod adı ATLAS: ... birleşme (M&A) hedef şirketi Beta A.Ş. — halka açıklanmadı, "
            "içeriden bilgi.")
    res = orch.run(_event(text), write_audit=False)
    assert res.decision == "quarantine" and "confidential_business_information" in res.risk.factors
    assert {"SPK-106", "DLP-10"} <= {c.chunk_id for c in res.citations}
    assert "ATLAS" not in res.classification.masked_content
    monkeypatch.setenv("DLPILOT_CODENAMES", "Kuzgun")
    coded = orch.run(_event("Kuzgun ihale dosyası ektedir."), write_audit=False)
    assert coded.decision == "escalate"
    benign = orch.run(_event("Fiyat teklifimiz ektedir, sorularınız için arayabilirsiniz."), write_audit=False)
    assert benign.decision == "allow"
    chunks = {c.chunk_id: c for c in load_policy_chunks()}
    assert "ÖZET" in chunks["SPK-106"].text and chunks["SPK-106"].source_url.startswith("https://www.mevzuat.gov.tr")


# 11. Canary records --------------------------------------------------------------

def test_canary_hit_blocks_and_opens_breach_clock(masker, retriever, tmp_path, monkeypatch):
    from dlpilot.compliance import incident_status
    from dlpilot.privacy.edm import generate_canaries

    monkeypatch.setenv("DLPILOT_EDM_KEY", "test-key-" + "x" * 24)
    monkeypatch.setenv("DLPILOT_CANARY_INDEX", str(tmp_path / "canary.json"))
    summary = generate_canaries(2, tmp_path / "canary_values.csv")
    assert summary["created"] == 4
    values = (tmp_path / "canary_values.csv").read_text(encoding="utf-8").splitlines()[1:]
    tckn = next(line.split(",")[1] for line in values if line.startswith("TCKN"))
    iban = next(line.split(",")[1] for line in values if line.startswith("TR_IBAN"))
    index = (tmp_path / "canary.json").read_text(encoding="utf-8")
    assert tckn not in index and iban not in index
    orch = _orch(masker, retriever, tmp_path)
    alone = orch.run(_event(f"Müşteri TCKN {tckn}", external=False), write_audit=False)
    assert alone.decision == "mask"  # a lone TCKN canary could be a real citizen's number
    res = orch.run(_event(f"Müşteri TCKN {tckn}, IBAN {iban}", external=False), write_audit=True)
    assert res.decision == "block" and res.risk.score == 100 and "canary_hit" in res.risk.factors
    assert res.incident_id and any(i["incident_id"] == res.incident_id
                                   for i in incident_status(orch.audit_logger.iter_records()))
    normal = orch.run(_event("Müşteri TCKN 10000000146", external=False), write_audit=False)
    assert normal.decision == "mask"


def test_canary_cli(tmp_path, monkeypatch):
    from dlpilot.cli import main

    monkeypatch.setenv("DLPILOT_EDM_KEY", "test-key-" + "y" * 24)
    assert main(["canary-generate", "--count", "3", "--out", str(tmp_path / "v.csv"),
                 "--index", str(tmp_path / "i.json")]) == 0
    assert len((tmp_path / "v.csv").read_text(encoding="utf-8").splitlines()) == 7


# 12. MCP gateway (end to end with a fake MCP server) -----------------------------

FAKE_SERVER = r'''
import json, sys
sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")  # MCP stdio is UTF-8
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("method") == "initialize":
        out = {"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2025-06-18", "capabilities": {}}}
    elif msg.get("method") == "tools/call":
        args = msg["params"]["arguments"]
        if args.get("q") == "leak":
            text = "Kayıt: api_key = 'AKIA1234567890ABCDEF'"
        else:
            text = "Yankı: " + json.dumps(args, ensure_ascii=False)
        out = {"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": text}]}}
    else:
        continue
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()
'''


def test_mcp_gateway_end_to_end(tmp_path):
    from dlpilot.integrations.client import LocalInspector
    from dlpilot.integrations.mcp_gateway import run_gateway

    server = tmp_path / "fake_mcp.py"
    server.write_text(FAKE_SERVER, encoding="utf-8")
    audit = AuditLogger(tmp_path / "audit.jsonl")
    inspector = LocalInspector(create_app(audit_path=tmp_path / "api.jsonl", api_key=""), api_key="")
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "search", "arguments": {"q": "hava durumu"}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "send", "arguments": {"body": "Şifre: api_key = 'AKIA1234567890ABCDEF'"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "save", "arguments": {"note": "Müşteri TCKN 10000000146 kaydedildi"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "search", "arguments": {"q": "leak"}}},
    ]
    stdin = io.BytesIO(("\n".join(json.dumps(r, ensure_ascii=False) for r in requests) + "\n").encode())
    stdout = io.BytesIO()
    code = run_gateway([sys.executable, "-I", str(server)], inspector, stdin=stdin, stdout=stdout,
                       external=False, audit_logger=audit)
    assert code == 0
    replies = {r["id"]: r for r in map(json.loads, stdout.getvalue().decode("utf-8").splitlines())}
    assert replies[1]["result"]["protocolVersion"]
    assert "hava durumu" in replies[2]["result"]["content"][0]["text"]
    assert replies[3]["error"]["data"]["decision"] == "block"  # not forwarded
    assert "10000000146" not in replies[4]["result"]["content"][0]["text"]  # masked before forwarding
    assert replies[5]["error"]["data"]["decision"] == "block"  # result withheld
    rows = [r for r in audit.iter_records() if r.get("record_type") == "mcp_call"]
    assert len(rows) >= 7 and all("AKIA" not in json.dumps(r) and "10000000146" not in json.dumps(r) for r in rows)


# 13. Outlook add-in + CORS ----------------------------------------------------------

def test_outlook_addin_files_and_cors(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET

    folder = ROOT / "src" / "dlpilot" / "integrations" / "outlook_addin"
    manifest = (folder / "manifest.xml").read_text(encoding="utf-8")
    ET.fromstring(manifest.encode("utf-8"))
    assert 'Type="OnMessageSend"' in manifest and "SoftBlock" in manifest
    js = (folder / "launchevent.js").read_text(encoding="utf-8")
    assert "Office.actions.associate(\"onMessageSendHandler\"" in js and "/v1/inspect" in js
    assert "/override" in (folder / "taskpane.html").read_text(encoding="utf-8")
    monkeypatch.setenv("DLPILOT_CORS_ORIGINS", "https://localhost:3000,*")
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key=""))
    ok = client.options("/v1/inspect", headers={"Origin": "https://localhost:3000",
                                                "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://localhost:3000"
    other = client.options("/v1/inspect", headers={"Origin": "https://evil.example",
                                                   "Access-Control-Request-Method": "POST"})
    assert other.headers.get("access-control-allow-origin") is None


# 14. Notification study --------------------------------------------------------------

def test_notification_study_build_and_score(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_notification_study as study

    assert study.fisher_exact(8, 2, 1, 5) == pytest.approx(0.0350, abs=1e-3)  # textbook tea-tasting style table
    info = study.build(tmp_path / "pkt", participants=6, scenario_count=2, seed=1)
    assert info["condition_counts"] == {"A": 3, "B": 3}
    form = tmp_path / "pkt" / "katilimci_formu.csv"
    import csv
    with form.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 12 and all(r["gosterilen_mesaj"] for r in rows)
    b_msgs = [r["gosterilen_mesaj"] for r in rows if r["kosul"] == "B"]
    assert all("Nasıl düzeltilir" in m for m in b_msgs)
    for r in rows:  # synthetic answers: B fixes everything, A half
        r["dogru_duzeltme"] = "1" if r["kosul"] == "B" or r["sira"] == "1" else "0"
        r["sure_sn"] = "30" if r["kosul"] == "B" else "55"
    with form.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = study.score(form)
    assert result["B"]["correct_rate"] == 1.0 and result["A"]["correct_rate"] == 0.5
    assert result["difference_B_minus_A"]["correct_rate"] == 0.5
    assert 0 < result["difference_B_minus_A"]["fisher_exact_p"] <= 1


# Review follow-ups ----------------------------------------------------------------

def test_review_fixes_fail_closed_and_no_pooling(tmp_path):
    from dlpilot.integrations.mcp_gateway import MAX_SCREEN_CHARS, McpGateway

    class Allow:
        def inspect(self, payload):
            return {"decision": "allow", "event_id": "x", "masked_content": payload["content"]}

    gw = McpGateway(Allow(), audit_logger=AuditLogger(tmp_path / "a.jsonl"))
    forward, reply = gw.from_client([{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {}}])
    assert forward is None and reply["error"]["data"]["decision"] == "block"  # batches refused
    long_call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "t", "arguments": {"x": "a" * (MAX_SCREEN_CHARS + 1)}}}
    assert gw.from_client(long_call)[0] is None  # not screenable in full: not forwarded

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("musteriler.odt", "x")
        z.writestr("logo.png", "x")
    doc = extract_bytes(buf.getvalue(), "paket.zip")
    assert len(doc.unscannable) == 1 and "desteklenmeyen" in doc.unscannable[0]
    broken = extract_bytes(b"PK\x03\x04 bozuk", "rapor.zip")
    assert broken.unscannable  # corrupt top-level archive: decided on, not a crash

    assert label_level("Non-Confidential") is None and label_level("Gizli Değildir") is None
    assert label_level("Public") is None and label_level("Kişiye Özel") == "gizli"

    tracker = DripTracker(tmp_path / "d.json", key=b"k" * 32)
    from dlpilot.privacy.finding import Finding
    assert tracker.observe("api-client", "10000000146", [Finding("TCKN", 0, 11, 0.9, "regex")]) is None
    assert UserRiskBook(tmp_path / "a.jsonl").level_for("cli") is None

    ref = user_reference("veli@kurum.local")
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    monitor_rows = [{"timestamp": now.isoformat(), "event_id": f"m{i}", "sender_ref": ref, "decision": "block",
                     "review_state": "monitor_only"} for i in range(3)]
    assert assess_user_risk(monitor_rows, ref, now=now).level == "minor"


def test_new_patterns_stay_linear_on_hostile_input(masker):
    import time

    from dlpilot.privacy.business_secrets import scan_business_signals
    from dlpilot.privacy.employee_records import scan_employee_records

    for text in ("maaşı" + " " * 50_000 + "x", "Kart 4111 1111 1111 1111 CVV" + " " * 50_000,
                 "1.000" * 20_000, "[DLPilot: taranamayan ek — " + "( " * 30_000):
        started = time.perf_counter()
        scan_employee_records(text)
        scan_business_signals(text)
        from dlpilot.privacy.card_details import scan_card_details
        from dlpilot.privacy.finding import Finding
        scan_card_details(text, [Finding("CREDIT_CARD", 5, 24, 0.9, "regex")])
        assert time.perf_counter() - started < 2.0
