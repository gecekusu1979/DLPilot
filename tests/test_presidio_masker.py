import random

import pytest

pytest.importorskip("presidio_analyzer")

from dlpilot.data.generator import make_iban_tr, make_luhn_card, make_tckn
from dlpilot.privacy.masker import PresidioMasker


def test_presidio_masks_tckn_and_turkish_iban_locally():
    rng = random.Random(17)
    tckn = make_tckn(rng)
    iban = make_iban_tr(rng)
    original = f"TCKN: {tckn}; IBAN: {iban}"
    masker = PresidioMasker()
    masked_text, findings = masker.mask(original)
    assert "<TCKN_1>" in masked_text
    assert "<IBAN_1>" in masked_text
    assert tckn not in masked_text
    assert iban not in masked_text
    assert {item.entity_type for item in findings} >= {"TCKN", "TR_IBAN"}
    assert all(item.placeholder for item in findings)
    assert masker.restore(masked_text) == original


def test_invalid_tckn_and_luhn_card_are_not_masked():
    text = "TCKN: 12345678901; kredi kartı: 4111 1111 1111 1112"
    masked_text, findings = PresidioMasker().mask(text)
    assert masked_text == text
    assert findings == ()


def test_presidio_masks_luhn_valid_card_with_typed_placeholder():
    card = make_luhn_card(random.Random(29))
    masked_text, findings = PresidioMasker().mask(f"Kredi kartı: {card}")
    assert "<CARD_1>" in masked_text
    assert card not in masked_text
    assert any(item.entity_type == "CREDIT_CARD" and item.placeholder == "<CARD_1>"
               for item in findings)


def test_presidio_builtin_email_and_phone_recognizers():
    text = "Contact: ayse.kaya@example.com; phone +90 532 123 45 67"
    _, findings = PresidioMasker().mask(text)
    kinds = {item.entity_type for item in findings}
    assert "EMAIL_ADDRESS" in kinds
    assert "PHONE_NUMBER" in kinds


def test_presidio_builtin_person_recognizer_when_local_ner_model_is_installed():
    masker = PresidioMasker()
    if not masker.person_recognition_enabled:
        pytest.skip("Install en_core_web_sm to enable Presidio PERSON NER")
    _, findings = masker.mask("Please ask Jane Smith to review the draft.")
    assert any(item.entity_type == "PERSON" for item in findings)


def test_turkish_headers_and_unit_names_are_not_masked_as_person():
    masker = PresidioMasker()
    if not masker.person_recognition_enabled:
        pytest.skip("Install en_core_web_sm to enable Presidio PERSON NER")
    text = "Konu: Finans Planlama\nMerhaba Lojistik Ekibi,\nTeşekkürler,\nİdari İşler"
    masked, findings = masker.mask(text)
    assert not [item for item in findings if item.entity_type == "PERSON"]
    assert masked == text


def test_line_initial_single_words_are_not_masked_as_person():
    masker = PresidioMasker()
    if not masker.person_recognition_enabled:
        pytest.skip("Install en_core_web_sm to enable Presidio PERSON NER")
    text = "Konu: Sigorta başvurusu\nSatış\nHesabım güncellendi.\nKonu: Müşteri kaydı"
    _, findings = masker.mask(text)
    assert not [item for item in findings if item.entity_type == "PERSON"]
