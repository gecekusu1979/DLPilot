"""Rules tuned in the 2026-12-09 measurement round, and the report's probe sets."""
import importlib.util
from pathlib import Path

import pytest

from dlpilot.privacy.masker import PresidioMasker

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def masker():
    return PresidioMasker(allow_fallback=True)


def _types(masker, text):
    return {(f.entity_type, text[f.start:f.end]) for f in masker.analyze(text)}


@pytest.fixture(scope="module")
def report():
    spec = importlib.util.spec_from_file_location("build_metrics_report", ROOT / "scripts" / "build_metrics_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("text, value", [
    ("Sistem kurulumunda geçici şifre DemoPass-2026! olarak atandı.", "DemoPass-2026"),
    ("Destek talebinde API anahtarı alanına api_x_392911 girildi.", "api_x_392911"),
    ("Sifre sifirlamada OTP kodu OTP-906351 kaydedildi.", "OTP-906351"),
])
def test_turkish_credential_in_running_text(masker, text, value):
    assert ("SECRET", value) in _types(masker, text)


@pytest.mark.parametrize("text", [
    "Şifre sıfırlama bağlantısı e-postanıza gönderildi.",
    "Parola sıfırlama kodu 2026-12-09 tarihinde gönderildi.",
    "Token süresi 30 dakikadır.",
    "Doğrulama kodu zeynep.88@proton.invalid adresine düştü.",
    "Şifre ISO27001 uyumlu olmalı.",
    "Token gpt4o-mini modeline gönderildi.",
    "Doğrulama kodu SMS2FA ile gelir.",
])
def test_turkish_credential_rule_skips_non_values(masker, text):
    assert not any(t == "SECRET" for t, _ in _types(masker, text))


def test_person_from_field_label_and_honorific(masker):
    assert ("TR_PERSON_CONTEXT", "Orkun Şen") in _types(masker, "Müşteri adı alanında Orkun Şen geçiyor.")
    assert ("TR_PERSON_CONTEXT", "Halef") in _types(masker, "Halef Bey dosyayı gönderdi.")
    assert ("TR_PERSON_CONTEXT", "Sayın Ahmet") not in _types(masker, "Sayın Ahmet Bey dosyayı gönderdi.")
    found = _types(masker, "Başvuru sahibi olarak Ankara şubesi seçildi.")
    assert not any(t.endswith("PERSON") or t == "TR_PERSON_CONTEXT" for t, _ in found)


def test_address_with_site_and_block(masker):
    text = "Ziyaret Huzur Sitesi, Yamaç Mah. Ekin Sk. No: 58, E Blok Daire: 23 Fatih İstanbul adresine."
    found = _types(masker, text)
    assert any(t == "TR_ADDRESS" and "Huzur Sitesi" in v and v.endswith("İstanbul") for t, v in found)
    assert not any(t in {"TR_PERSON", "PERSON"} for t, _ in found)  # "Fatih" is the district here


def test_health_term_in_a_campaign_is_a_topic(masker):
    assert not any(t == "HEALTH_DATA" for t, _ in _types(masker, "Diyabet farkındalık haftası etkinliğine katılın."))
    assert any(t == "HEALTH_DATA" for t, _ in _types(masker, "Çalışanımız diyabet hastası, farkındalık haftasına katılamaz."))


def test_health_tail_does_not_swallow_an_email(masker):
    found = _types(masker, "Sağlık raporu teslimi irmak.sen@gmail.com adresinden yapıldı.")
    assert ("EMAIL_ADDRESS", "irmak.sen@gmail.com") in found
    assert ("HEALTH_DATA", "Sağlık raporu teslimi") in found  # no trailing space


def test_labelled_diagnosis_is_kept_in_a_topic_sentence(masker):
    assert any(t == "HEALTH_DATA" for t, _ in _types(masker, "Tanı: depresyon, kontrol günü 12 Mart."))


def test_time_and_room_is_not_an_email(masker):
    assert not any(t == "EMAIL_ADDRESS" for t, _ in _types(masker, "Toplantı saat 14@salon-3 değil."))
    assert ("EMAIL_ADDRESS", "ad@intranet") in _types(masker, "Bana ad@intranet adresinden yazın.")
    assert ("EMAIL_ADDRESS", "destek@sunucu1") in _types(masker, "Bana destek@sunucu1 adresinden yazın.")


def test_probe_tuning_halves_are_clean(masker, report):
    """The tuning half was used to adjust rules: it must stay fully correct."""
    for component, halves in report.measure_probes(masker).items():
        tuning = halves["ayar"]
        assert tuning["fn"] == 0 and tuning["fp"] == 0, component


def test_recipient_and_attachment_probes(report):
    assert report.measure_recipients()["fn"] == 0
    attachments = report.measure_attachments()
    assert attachments["fp"] == 0 and attachments["recall"] == 1.0
