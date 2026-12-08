import json

import pytest

from dlpilot import cli
from dlpilot.privacy import edm
from dlpilot.privacy.detector import detect
from dlpilot.privacy.masker import PresidioMasker

CSV = """musteri_no;ad_soyad;tckn;telefon;eposta
MUS-104233;Ahmet Yılmaz;10000000146;0532 123 45 67;ahmet.yilmaz@ornek.com.tr
MUS-104234;Ayşe Nur Kaya;20000000046;0533 765 43 21;ayse.kaya@ornek.com.tr
"""


@pytest.fixture
def index(tmp_path, monkeypatch):
    monkeypatch.setenv("DLPILOT_EDM_KEY", "test-edm-key")
    src = tmp_path / "musteriler.csv"
    src.write_text(CSV, encoding="utf-8")
    out = tmp_path / "edm.json"
    assert cli.main(["edm-build", str(src), "--out", str(out)]) == 0
    monkeypatch.setenv("DLPILOT_EDM_INDEX", str(out))
    edm._load.cache_clear()
    yield out
    edm._load.cache_clear()


def test_index_holds_no_values(index):
    raw = index.read_text(encoding="utf-8")
    for value in ("10000000146", "Yılmaz", "yılmaz", "0532", "ornek.com.tr", "MUS-104233"):
        assert value not in raw
    data = json.loads(raw)
    assert set(data["primary"]) == {"musteri_no", "tckn", "telefon", "eposta"}
    assert data["columns"]["ad_soyad"] == "text"


def test_customer_number_found_only_via_edm(index):
    text = "Müşteri MUS-104233 için iade talebi."
    found = [f for f in detect(text, include_presidio=False) if f.entity_type == "EDM_RECORD"]
    assert [text[f.start:f.end] for f in found] == ["MUS-104233"]
    assert found[0].confidence == "high" and found[0].context == "edm:musteri_no"
    assert detect("Müşteri MUS-999999 için iade talebi.", include_presidio=False) == []


def test_corroborated_match_upgrades_existing_finding(index):
    text = "Ahmet Yılmaz, TC Kimlik No: 10000000146, telefon 0532 123 45 67"
    tckn = next(f for f in detect(text, include_presidio=False) if f.entity_type == "TCKN")
    assert "edm" in tckn.source and tckn.score == 0.97
    assert tckn.context.startswith("tc kimlik; edm:tckn+")
    assert "ad_soyad" in tckn.context and "telefon" in tckn.context


def test_valid_tckn_not_in_records_is_not_upgraded(index):
    found = detect("TC Kimlik No: 30000000014", include_presidio=False)
    tckn = next(f for f in found if f.entity_type == "TCKN")
    assert "edm" not in tckn.source and tckn.context == "tc kimlik"


def test_edm_classification_and_masking(index):
    masker = PresidioMasker(allow_fallback=True)
    res = masker.mask("Hesap MUS-104234 kapatılacak.")
    assert "<EDM_1>" in res.masked_text
    from dlpilot.agents.classification import ContentClassificationAgent

    cls = ContentClassificationAgent(masker).classify("Hesap MUS-104234 kapatılacak.")
    assert "edm" in cls.pii_types and cls.label == "sensitive"


def test_misconfiguration_warns_and_disables(index, monkeypatch):
    monkeypatch.setenv("DLPILOT_EDM_KEY", "another-key")
    edm._load.cache_clear()
    with pytest.warns(RuntimeWarning, match="does not match"):
        assert detect("Müşteri MUS-104233", include_presidio=False) == []
    assert edm.edm_status()["state"].startswith("disabled")
    monkeypatch.setenv("DLPILOT_EDM_INDEX", str(index) + ".yok")
    edm._load.cache_clear()
    with pytest.warns(RuntimeWarning, match="not found"):
        assert edm.edm_status()["state"].startswith("disabled: index file not found")


def test_edm_hit_inside_iban_keeps_iban_span(tmp_path, monkeypatch):
    monkeypatch.setenv("DLPILOT_EDM_KEY", "k2")
    src = tmp_path / "hesap.csv"
    src.write_text("hesap_no\n0006100519786457\n", encoding="utf-8")
    out = tmp_path / "e.json"
    assert cli.main(["edm-build", str(src), "--out", str(out), "--primary", "hesap_no"]) == 0
    monkeypatch.setenv("DLPILOT_EDM_INDEX", str(out))
    edm._load.cache_clear()
    text = "IBAN: TR33 0006 1005 1978 6457 8413 26"
    iban = [f for f in detect(text, include_presidio=False) if f.entity_type == "TR_IBAN"]
    edm._load.cache_clear()
    assert len(iban) == 1 and text[iban[0].start:iban[0].end] == "TR33 0006 1005 1978 6457 8413 26"
    assert "edm" in iban[0].source
