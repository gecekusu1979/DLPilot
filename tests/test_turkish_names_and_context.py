from dlpilot.privacy.context import confidence_tier, find_context_keyword
from dlpilot.privacy.detector import detect
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.privacy.turkish_kvkk import scan_turkish_identifiers
from dlpilot.privacy.turkish_names import scan_lexicon_names, scan_transformer_names
from dlpilot.validators import valid_vkn


def _spans(text, findings, kind=None):
    return [text[f.start:f.end] for f in findings if kind is None or f.entity_type == kind]


def test_lexicon_finds_full_turkish_names_with_suffixes():
    text = "Merhaba Ahmet Yılmaz, dosyayı Ayşe Nur Kaya'ya ilettim. Sayın Elif, teşekkürler."
    assert _spans(text, scan_lexicon_names(text)) == ["Ahmet Yılmaz", "Ayşe Nur Kaya", "Elif"]


def test_lexicon_ignores_team_names_and_common_words():
    for text in ("Deniz Lojistik ekibi", "Umut verici sonuçlar", "Finans Planlama\nAhmet",
                 "Merhaba Hazine Ekibi,", "Selin Ekibi toplantıda"):
        assert scan_lexicon_names(text) == [], text


def test_honorific_marks_single_first_name():
    text = "Mehmet Bey dosyayı iletti."
    found = scan_lexicon_names(text)
    assert _spans(text, found) == ["Mehmet"]
    assert found[0].context == "honorific"


def test_masker_masks_turkish_person_name():
    masker = PresidioMasker(allow_fallback=True)
    result = masker.mask("Ödeme Ahmet Yılmaz'ın hesabına yapılacak.")
    assert "Yılmaz" not in result.masked_text
    assert "<PERSON_1>'ın" in result.masked_text


def test_transformer_ner_is_off_without_env(monkeypatch):
    monkeypatch.delenv("DLPILOT_TR_NER_MODEL", raising=False)
    assert scan_transformer_names("Ahmet Yılmaz") == []


def test_transformer_ner_maps_per_entities(monkeypatch):
    from dlpilot.privacy import turkish_names

    def fake_pipeline(model_name):
        return lambda chunk: [
            {"entity_group": "PER", "start": 0, "end": 14, "score": 0.98},
            {"entity_group": "LOC", "start": 18, "end": 24, "score": 0.9},
        ]

    monkeypatch.setattr(turkish_names, "_ner_pipeline", fake_pipeline)
    text = "Ahmet Yılmaz'ın İzmir ziyareti"
    found = scan_transformer_names(text, model_name="fake/model")
    assert _spans(text, found) == ["Ahmet Yılmaz"]
    assert found[0].source == "turkish_ner"


def test_checksum_identifier_confidence_depends_on_keyword():
    with_kw = "TC Kimlik No: 10000000146"
    without = "Referans 10000000146"
    high = [f for f in detect(with_kw, include_presidio=False) if f.entity_type == "TCKN"]
    medium = [f for f in detect(without, include_presidio=False) if f.entity_type == "TCKN"]
    assert high[0].confidence == "high" and high[0].context == "tc kimlik"
    assert medium[0].confidence == "medium" and medium[0].context is None
    assert confidence_tier(0.5) == "low"


def test_context_keyword_is_case_insensitive_for_turkish_i():
    text = "T.C. KİMLİK NUMARASI 10000000146"
    assert find_context_keyword(text, "TCKN", 21, 32) is not None


def test_vkn_checksum():
    assert valid_vkn("1234567890")
    assert not valid_vkn("1234567891")
    assert not valid_vkn("0000000000")


def test_identifiers_require_keyword():
    found = scan_turkish_identifiers(
        "Firma VKN: 1234567890, MERSİS No: 0123-4567-8901-2345, "
        "pasaport U12345678, araç plakası 34 ABC 123."
    )
    assert {f.entity_type for f in found} == {"TR_VKN", "TR_MERSIS", "TR_PASSPORT", "TR_PLATE"}
    assert all(f.confidence == "high" for f in found)
    assert scan_turkish_identifiers("Sipariş 1234567890 ve kod U12345678, 34 ABC 123") == []


def test_vkn_accepts_common_five_five_grouping_with_checksum_and_context():
    text = ("Vergi kimlik numarası 10089-39044; tedarikçi VKN 86737 33511; "
            "vergi no 123-4567-890.")
    found = scan_turkish_identifiers(text)
    assert [text[f.start:f.end] for f in found if f.entity_type == "TR_VKN"] == [
        "10089-39044", "86737 33511", "123-4567-890",
    ]


def test_vkn_five_five_grouping_still_requires_context():
    assert not scan_turkish_identifiers("Sipariş 10089-39044")


def test_passport_to_external_recipient_is_restricted():
    from dlpilot.agents.rbac import evaluate_role_policy

    decision = evaluate_role_policy("general", {"passport"}, True, False)
    assert decision is not None and decision.decision == "quarantine"


def test_names_do_not_cross_sentence_or_list_boundaries():
    assert scan_lexicon_names("Teşekkürler Ayşe. Yarın görüşürüz.") == []
    assert scan_lexicon_names("Ekip: Ahmet, Mehmet, Ayşe.") == []


def test_dotted_honorifics_mark_first_name():
    text = "Dr. Ayşe geldi, Av. Mehmet Kaya dosyayı aldı."
    assert _spans(text, scan_lexicon_names(text)) == ["Ayşe", "Mehmet Kaya"]


def test_unavailable_ner_model_warns_once(monkeypatch):
    import warnings

    from dlpilot.privacy import turkish_names

    calls = []

    def broken(model_name):
        calls.append(model_name)
        raise OSError("offline")

    monkeypatch.setattr(turkish_names, "_ner_pipeline", broken)
    monkeypatch.setattr(turkish_names, "_FAILED_MODELS", set())
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert scan_transformer_names("Ahmet Yılmaz", model_name="x/y") == []
        assert scan_transformer_names("Ahmet Yılmaz", model_name="x/y") == []
    assert calls == ["x/y"] and len(caught) == 1
