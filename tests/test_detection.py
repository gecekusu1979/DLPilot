from dlpilot.privacy.detector import detect
from dlpilot.privacy.finding import Finding
from dlpilot.privacy.masker import PresidioMasker


def test_unified_detector_returns_value_free_typed_spans():
    text = "ID 10000000146, key AKIA1234567890ABCDEF"
    findings = detect(text, include_presidio=False)
    assert {item.entity_type for item in findings} >= {"TCKN", "SECRET"}
    assert all(text[item.start:item.end] for item in findings)
    assert all(not hasattr(item, "value") for item in findings)
    assert {item.source for item in findings} >= {"regex", "secret_scanner"}


def test_default_detector_works_when_presidio_is_unavailable():
    # The default public interface should retain local regex/secret coverage
    # even in a minimal installation without Presidio.
    findings = detect("TCKN 10000000146")
    assert any(item.entity_type == "TCKN" for item in findings)


def test_detect_rejects_invalid_checksum_examples():
    text = "TCKN 12345678901 and card 4111 1111 1111 1112"
    findings = detect(text, include_presidio=False)
    assert findings == []


def test_unified_detector_combines_presidio_results():
    class PresidioStub:
        def _presidio_findings(self, text):
            start = text.index("person@example.com")
            return [Finding("EMAIL_ADDRESS", start, start + len("person@example.com"),
                            0.9, "presidio")]

    findings = detect("Contact person@example.com", masker=PresidioStub())
    assert any(item.entity_type == "EMAIL_ADDRESS" and "presidio" in item.source.split("+")
               for item in findings)


def test_mask_returns_tuple_placeholders_and_restores_only_from_local_map():
    token = "ghp_" + "A1b2C3d4" * 4 + "A1b2"
    text = f"TCKN 10000000146; token {token}"
    masker = PresidioMasker(allow_fallback=True)
    masked_text, findings = masker.mask(text)
    assert "<TCKN_1>" in masked_text
    assert "<SECRET_1>" in masked_text
    assert masker.restore(masked_text) == text
    assert all(item.placeholder and not hasattr(item, "value") for item in findings)


def test_masking_recall_evaluator_uses_test_gold_offsets_without_saving_values():
    from scripts.measure_masking_recall import evaluate

    content = "TCKN 10000000146"
    event = {
        "event_id": "synthetic-test-1", "content": content, "split": "test",
        "pii_spans": [{"entity_type": "TCKN", "start": 5, "end": len(content)}],
    }
    result = evaluate([event], PresidioMasker(allow_fallback=True))
    assert result["masking_recall"] == 1.0
    assert "10000000146" not in str(result)
