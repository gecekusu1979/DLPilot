"""A card security code sent without the card number."""
import pytest

from dlpilot.privacy.detector import detect


def _kinds(text):
    return {f.entity_type for f in detect(text, include_presidio=False)}


@pytest.mark.parametrize("text", ["Kartın CVV'si 123, numarayı telefonda söylerim.", "CVC: 789", "cvv2 kodu 4821",
                                  "Kartın CVV kodu 482.", "CVV2 kodum: 482"])
def test_code_without_card_number_is_found(text):
    assert "CARD_CVV" in _kinds(text)


def test_expiry_next_to_a_lone_code_is_found_too():
    assert {"CARD_CVV", "CARD_EXPIRY"} <= _kinds("CVC: 789, kart son kullanma 11/29")


@pytest.mark.parametrize("text", ["CVV 3 haneli olmalı.", "CVV 123 haneli değildir", "Kapının güvenlik kodu 1234", "Son kullanma 11/29",
                                  "CVV alanı 2026 formunda yok", "CVV 12.345 formda yer alır", "Kart kampanyası 123 şubede başladı"])
def test_topics_and_other_codes_are_left_alone(text):
    assert not _kinds(text) & {"CARD_CVV", "CARD_EXPIRY"}
