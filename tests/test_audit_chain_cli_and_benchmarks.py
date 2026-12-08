from __future__ import annotations

import json

from dlpilot.agents.orchestrator import AgenticOrchestrator, AuditLogger
from dlpilot.api.server import (
    BatchInspectRequest,
    DeterministicAPIDraftModel,
    InspectRequest,
    create_app,
)
from dlpilot.baselines import semantic_clf
from dlpilot.cli import main as cli_main
from dlpilot.policy.retriever import InMemoryPolicyRetriever
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.schema import Channel, ContentEvent, Decision, Label


def test_audit_logger_sha256_hash_chain_and_tamper_detection(tmp_path):
    log_path = tmp_path / "chained_audit.jsonl"
    masker = PresidioMasker(allow_fallback=True)
    audit = AuditLogger(log_path, masker=masker)
    orch = AgenticOrchestrator(
        model=DeterministicAPIDraftModel(),
        retriever=InMemoryPolicyRetriever(),
        masker=masker,
        audit_logger=audit,
        use_critic=False,
    )

    ev1 = ContentEvent(
        event_id="chain-1",
        content="Merhaba rutin toplantı notu.",
        channel=Channel.EMAIL,
        sender="a@x",
        recipient="b@x",
        label=Label.SAFE,
        recipient_external=False,
    )
    ev2 = ContentEvent(
        event_id="chain-2",
        content="Dış aktarım AKIA1234567890ABCDEF",
        channel=Channel.EMAIL,
        sender="a@x",
        recipient="b@y",
        label=Label.SENSITIVE,
        recipient_external=True,
    )
    orch.run(ev1, write_audit=True)
    orch.run(ev2, write_audit=True)

    rep1 = audit.verify_integrity()
    assert rep1.valid is True
    assert rep1.record_count == 2

    assert audit.record_analyst_action("chain-2", "rejected", "Sır iptal edildi.")
    rep2 = audit.verify_integrity()
    assert rep2.valid is True
    assert rep2.record_count == 2

    lines = log_path.read_text(encoding="utf-8").splitlines()
    tampered_first = json.loads(lines[0])
    tampered_first["decision"] = "block"
    lines[0] = json.dumps(tampered_first, ensure_ascii=False)
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    rep_bad = audit.verify_integrity()
    assert rep_bad.valid is False
    assert rep_bad.broken_index == 0
    assert rep_bad.broken_event_id == "chain-1"


def test_b3_dense_semantic_classifier_trains_and_predicts():
    texts = [
        "Merhaba ekip, haftalık bütçe toplantısı yarın yapılacak.",
        "Proje takvimi güncellendi, görevleri panodan takip edelim.",
        "Sprint değerlendirme notları ortak klasöre eklendi.",
        "Müşteri TCKN 10000000146 bilgisini dış danışmana gönderiyorum.",
        "Ödeme talimatı için IBAN TR33 0006 1005 1978 6457 8413 26.",
        "Gizli anahtar AKIA1234567890ABCDEF sızdırıldı.",
    ]
    y = [0, 0, 0, 1, 1, 1]
    clf = semantic_clf.build(n_components=4, n_estimators=40, seed=42)
    clf.fit(texts, y)
    preds = clf.predict([
        "Haftalık toplantı notları ortak klasöre eklendi.",
        "Dış danışmana TCKN 10000000146 ve IBAN gönderiliyor.",
    ])
    assert int(preds[0]) == 0
    assert int(preds[1]) == 1


def test_cli_scan_directory_and_verify_audit(tmp_path, capsys):
    scan_dir = tmp_path / "outbox"
    scan_dir.mkdir()
    (scan_dir / "safe.txt").write_text("Merhaba haftalık rapor özeti.", encoding="utf-8")
    audit_file = tmp_path / "cli_audit.jsonl"

    rc_safe = cli_main([
        "scan", str(scan_dir),
        "--write-audit", "--audit-log", str(audit_file), "--json",
    ])
    assert rc_safe == 0
    out_safe = json.loads(capsys.readouterr().out)
    assert out_safe["blocked_any"] is False

    (scan_dir / "leak.py").write_text("AWS_KEY = 'AKIA1234567890ABCDEF'\n", encoding="utf-8")
    rc_leak = cli_main([
        "scan", str(scan_dir),
        "--external", "--write-audit", "--audit-log", str(audit_file), "--json",
    ])
    assert rc_leak == 2
    out_leak = json.loads(capsys.readouterr().out)
    assert out_leak["blocked_any"] is True

    rc_verify = cli_main(["verify-audit", "--path", str(audit_file)])
    assert rc_verify == 0
    verify_out = json.loads(capsys.readouterr().out)
    assert verify_out["valid"] is True
    assert verify_out["record_count"] == 3


def test_fastapi_batch_inspect_and_audit_verify_endpoints(tmp_path):
    api = create_app(audit_path=tmp_path / "batch_audit.jsonl")
    endpoints = {r.path: r.endpoint for r in api.routes if hasattr(r, "endpoint")}

    batch_out = endpoints["/v1/inspect-batch"](BatchInspectRequest(items=[
        InspectRequest(content="Rutin toplantı daveti.", recipient_external=False),
        InspectRequest(content="AKIA1234567890ABCDEF", recipient_external=True),
        InspectRequest(content="İç İK TCKN: 10000000146", recipient_external=False, sender_role="hr"),
    ]))
    assert batch_out["summary"] == {"allow": 1, "mask": 1, "block": 1, "early_stopped": 1}
    assert len(batch_out["results"]) == 3

    verify_out = endpoints["/v1/audit/verify"]()
    assert verify_out["valid"] is True
    assert verify_out["record_count"] == 3
