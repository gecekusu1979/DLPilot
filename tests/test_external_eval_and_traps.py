import importlib.util
from pathlib import Path

from dlpilot.data.fp_traps import build_fp_traps
from dlpilot.privacy.masker import PresidioMasker

ROOT = Path(__file__).resolve().parents[1]


def _load_script():
    spec = importlib.util.spec_from_file_location("evaluate_external", ROOT / "scripts" / "evaluate_external.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fp_trap_set_has_no_sensitive_findings():
    masker = PresidioMasker(allow_fallback=True)
    strict = {"TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET", "PERSON", "TR_PERSON",
              "TR_VKN", "TR_PASSPORT", "TR_PLATE", "TR_MERSIS", "PHONE_NUMBER"}
    for item in build_fp_traps():
        found = {f.entity_type for f in masker.analyze(item["content"])}
        assert not (found & strict), (item["trap_id"], found & strict)


def test_bio_conversion_and_pii_metrics():
    ev = _load_script()
    text, spans = ev._bio_to_spans(["Ayşe", "Demir", "geldi"], ["B-PER", "I-PER", "O"], None)
    assert text[spans[0]["start"]:spans[0]["end"]] == "Ayşe Demir"
    result = ev.eval_pii([(text, spans), ("TC Kimlik No 10000000146", [
        {"start": 13, "end": 24, "label": "TCKN"}])], PresidioMasker(allow_fallback=True))
    assert result["per_entity"]["PERSON"]["recall"] == 1.0
    assert result["per_entity"]["TCKN"]["tp"] == 1
    assert 0 <= result["micro"]["f2"] <= 1


def test_label_aliases():
    ev = _load_script()
    assert ev._canon_gold("B-PER") == "PERSON"
    assert ev._canon_gold("TC_KIMLIK") == "TCKN"
    assert ev._canon_gold("LOC") is None
