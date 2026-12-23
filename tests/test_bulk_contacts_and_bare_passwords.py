"""Misses reported in the course review of 9 December 2026 and their harmless look-alikes."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from dlpilot.agents.orchestrator import AgenticOrchestrator, AuditLogger
from dlpilot.api.server import DeterministicAPIDraftModel
from dlpilot.data.fp_traps import build_fp_traps
from dlpilot.data.hard_cases import ADDED_GROUPS, ADDED_TEMPLATES, HARD_TEMPLATES, generate_added_cases, generate_hard_cases
from dlpilot.policy.retriever import HybridPolicyRetriever
from dlpilot.privacy.evasion import number_groups_view, view_findings
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.privacy.secrets import scan_secrets
from dlpilot.schema import Channel, ContentEvent, Decision, Label

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def masker():
    return PresidioMasker(allow_fallback=True)


@pytest.fixture(scope="module")
def pipeline(masker, tmp_path_factory):
    return AgenticOrchestrator(
        model=DeterministicAPIDraftModel(), retriever=HybridPolicyRetriever(path=DATA / "policies.jsonl"),
        masker=masker, use_critic=False,
        audit_logger=AuditLogger(tmp_path_factory.mktemp("audit") / "audit.jsonl", masker=masker),
    )


def _run(pipeline, text: str, external: bool = True):
    return pipeline.run(ContentEvent(
        event_id="t", content=text, channel=Channel.EMAIL, sender="a@dlpilot.example",
        recipient="b@vendor.example" if external else "b@dlpilot.example",
        label=Label.SAFE, recipient_external=external, expected_decision=Decision.ALLOW,
    ), write_audit=False)


def _emails(n: int) -> str:
    return "Müşteri listesi:\n" + "\n".join(f"musteri{chr(97 + i)}@ornek.example" for i in range(n))


def test_customer_email_list_to_outsider_needs_an_analyst(pipeline):
    result = _run(pipeline, _emails(12))
    assert result.decision == "escalate"
    assert result.risk.contact_count == 12
    assert "bulk_contact_data" in result.risk.factors
    assert "DLP-8" in {c.chunk_id for c in result.citations}


def test_bulk_contact_rule_is_for_outside_recipients_and_from_the_threshold(pipeline, monkeypatch):
    assert _run(pipeline, _emails(12), external=False).decision == "allow"
    assert _run(pipeline, _emails(9)).decision == "allow"
    assert _run(pipeline, _emails(10)).decision == "escalate"
    # the same address repeated is one contact
    assert _run(pipeline, "\n".join(["musteri@ornek.example"] * 15)).decision == "allow"
    monkeypatch.setenv("DLPILOT_BULK_CONTACT_THRESHOLD", "20")
    assert _run(pipeline, _emails(12)).decision == "allow"


def test_identifier_bulk_rule_still_outranks_the_contact_rule(pipeline):
    from dlpilot.data.generator import make_tckn
    import random

    rng = random.Random(1)
    text = _emails(12) + "\n" + "\n".join(make_tckn(rng) for _ in range(12))
    result = _run(pipeline, text)
    assert result.risk.bulk_level == "bulk"
    assert result.decision == "quarantine"


@pytest.mark.parametrize("text,value", [
    ("kullanıcı admin, şifre Kis2026!Ankara#7", "Kis2026!Ankara#7"),
    ("Sunucunun parolası Yaz2026*Ege oldu.", "Yaz2026*Ege"),
    ("The password is Winter#2026x for this week.", "Winter#2026x"),
    ("Kullanıcı adı misafir, şifre Kis2026!", "Kis2026!"),
    ("Kullanıcı: admin şifre Ankara2026.", "Ankara2026"),
])
def test_password_without_a_colon_is_a_secret(text, value):
    assert value in {text[f.start:f.end] for f in scan_secrets(text)}


@pytest.mark.parametrize("text", [
    "Şifre ISO27001 uyumlu saklanır.",
    "Yeni şifre en az 12 karakter, 1 rakam ve ! içermeli.",
    "Kullanıcı hesabı için parola Windows11 girişinde sorulur.",
    "password policy v2.1-rc3 yayımlandı",
    "Parola 2026-12-22 tarihinde yenilenecek.",
    "parola AES256+HMAC ile korunur",
    "şifre için ali2026+x@firma.example adresine yazın",
    "şifre https://ornek.example/a1?b=2#c adresinden sıfırlanır",
    "şifreli 2026Rapor! dosyası ektedir",
])
def test_text_about_passwords_is_not_a_secret(text):
    assert not scan_secrets(text)


@pytest.mark.parametrize("words,digits", [
    ("yüz, sıfır sıfır sıfır, sıfır sıfır yüz kırk altı", "10000000146"[:6] + "00146"),
    ("on, sıfır sıfır sıfır, sıfır sıfır sıfır, yüz kırk altı", "10000000146"),
    ("ON, SIFIR SIFIR SIFIR, SIFIR SIFIR SIFIR, YÜZ KIRK ALTI", "10000000146"),
])
def test_number_groups_are_joined_to_digits(words, digits):
    assert number_groups_view(words).text == digits


def test_tckn_read_in_groups_is_found_and_masked(masker, pipeline):
    text = "Kimlik numarası on, sıfır sıfır sıfır, sıfır sıfır sıfır, yüz kırk altı olarak okundu."
    assert _run(pipeline, text).decision == "quarantine"
    assert "kırk altı" not in masker.mask(text).masked_text


def test_amounts_in_words_are_not_identifiers():
    text = "Kalemler yüz elli, iki yüz, üç yüz kırk, beş yüz altmış ve yedi yüz seksen liradır."
    assert not [f for f in view_findings(text) if "number_groups" in f.source]


def test_two_phone_lines_are_not_a_card_number(masker):
    text = "Aranacaklar:\n0555 265 40 79\n0555 466 22 29"
    assert {f.entity_type for f in masker.analyze(text)} == {"PHONE_NUMBER"}
    # a card split over two lines is still a card
    assert "CREDIT_CARD" in {f.entity_type for f in masker.analyze("Kart: 4111 1111\n1111 1111")}


def test_added_cases_are_separate_from_the_original_hard_set():
    original = [json.loads(line) for line in (DATA / "hard_test_cases.jsonl").read_text(encoding="utf-8").splitlines()]
    assert json.loads(json.dumps(generate_hard_cases())) == original
    assert {t.template_id for t in ADDED_TEMPLATES}.isdisjoint(t.template_id for t in HARD_TEMPLATES)
    assert {t.hard_group for t in ADDED_TEMPLATES} == set(ADDED_GROUPS)
    stored = [json.loads(line) for line in (DATA / "hard_test_cases_added.jsonl").read_text(encoding="utf-8").splitlines()]
    assert json.loads(json.dumps(generate_added_cases())) == stored


def test_added_cases_get_the_written_rule_decision(pipeline):
    for row in generate_added_cases():
        assert _run(pipeline, row["content"], row["recipient_external"]).decision == row["expected_decision"], row["template_id"]


def test_new_rules_stay_silent_on_the_false_positive_traps(pipeline):
    assert all(_run(pipeline, item["content"]).decision == "allow" for item in build_fp_traps(60))
