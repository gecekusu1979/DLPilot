import pytest
from fastapi.testclient import TestClient

from dlpilot import cli
from dlpilot.api.server import create_app
from dlpilot.privacy.masker import PresidioMasker
from dlpilot.privacy.pseudonymize import (
    generate_map_key, hmac_token, open_mapping, partial_mask, pseudonymize, seal_mapping,
)
from dlpilot.privacy.rewriter import rewrite_for_privacy
from dlpilot.privacy.turkish_suffix import harmonize_suffix, number_word

TEXT = ("Ödeme Ahmet Yılmaz'ın hesabına, TC Kimlik No: 10000000146'ya bağlı "
        "IBAN TR33 0006 1005 1978 6457 8413 26'ya yapılacak.")


@pytest.mark.parametrize("stem,suffix,expected", [
    ("Ahmet Yılmaz", "e", "a"), ("Ayşe", "a", "ye"), ("Ali", "ın", "nin"), ("Kurt", "dan", "tan"),
    ("10000000146", "e", "ya"), ("120", "a", "ye"), ("THY", "a", "ye"), ("Mehmet", "la", "le"),
    ("Gül", "ya", "e"), ("Selin", "taki", "deki"), ("Burak", "ler", "lar"), ("Ahmet", "xyz", "xyz"),
])
def test_harmonize_suffix(stem, suffix, expected):
    assert harmonize_suffix(stem, suffix) == expected


def test_number_word():
    assert [number_word(n) for n in ("146", "1990", "300", "5000", "0")] == ["altı", "doksan", "yüz", "bin", "sıfır"]


def test_restore_repairs_llm_suffix():
    masked = PresidioMasker(allow_fallback=True).mask("Dosyayı Ahmet Yılmaz'a gönder.")
    llm_answer = "Dosya <PERSON_1>'e gönderildi, <PERSON_1>'in onayı alındı."
    assert masked.restore(llm_answer) == "Dosya Ahmet Yılmaz'a gönderildi, Ahmet Yılmaz'ın onayı alındı."
    assert masked.restore(llm_answer, repair_suffixes=False).startswith("Dosya Ahmet Yılmaz'e")


def test_abstract_rewrite_agrees_with_label():
    masker = PresidioMasker(allow_fallback=True)
    out = rewrite_for_privacy(TEXT, masker.mask(TEXT).findings)
    assert "[kişi adı]'nın" in out and "Yılmaz" not in out


def test_hmac_tokens_are_stable_and_normalised():
    key = b"test-key"
    a = hmac_token("TCKN", "10000000146", key)
    assert a == hmac_token("TCKN", "100 000 001 46", key) and a.startswith("<TCKN_")
    assert a != hmac_token("TCKN", "10000000146", b"other")
    assert hmac_token("PERSON", "AHMET YILMAZ", key) == hmac_token("PERSON", "ahmet  yılmaz", key)
    masker = PresidioMasker(allow_fallback=True)
    out, mapping = pseudonymize(TEXT, masker.mask(TEXT).findings, "hmac", key)
    assert "10000000146" not in out and mapping[a] == "10000000146"
    assert masker.restore(out, mapping) == TEXT


def test_partial_masks_keep_only_recognisable_parts():
    assert partial_mask("TCKN", "10000000146") == "*******0146"
    assert partial_mask("TR_IBAN", "TR33 0006 1005 1978 6457 8413 26") == "TR** **** **** **** **** **13 26"
    assert partial_mask("CREDIT_CARD", "4111-1111-1111-1111") == "****-****-****-1111"
    assert partial_mask("EMAIL_ADDRESS", "ali.veli@ornek.com.tr") == "a***@ornek.com.tr"
    assert partial_mask("TR_PERSON", "Ahmet Yılmaz") == "A*** Y***"
    assert partial_mask("SECRET", "AKIA...") is None and partial_mask("HEALTH_DATA", "diyabet") is None


def test_sealed_map_round_trip_and_tamper():
    key = generate_map_key()
    token = seal_mapping({"<TCKN_1>": "10000000146"}, key, context="evt-1")
    assert "10000000146" not in token
    assert open_mapping(token, key, context="evt-1") == {"<TCKN_1>": "10000000146"}
    with pytest.raises(ValueError):
        open_mapping(token, key, context="evt-2")
    with pytest.raises(ValueError):
        open_mapping(token, generate_map_key(), context="evt-1")


def test_api_mask_seal_and_unmask(tmp_path, monkeypatch):
    monkeypatch.setenv("DLPILOT_MAP_KEY", generate_map_key())
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key="k"))
    h = {"X-API-Key": "k"}
    res = client.post("/v1/mask", headers=h, json={"content": TEXT, "seal_map": True, "context": "c1"}).json()
    assert "10000000146" not in res["masked_content"] and res["sealed_map"].startswith("dlpmap1.")
    answer = res["masked_content"].replace("<PERSON_1>'ın", "<PERSON_1>'e")
    back = client.post("/v1/unmask", headers=h, json={
        "content": answer, "sealed_map": res["sealed_map"], "context": "c1",
    }).json()
    assert "Ahmet Yılmaz'a" in back["content"] and "10000000146" in back["content"]
    partial = client.post("/v1/mask", headers=h, json={"content": TEXT, "mode": "partial"}).json()
    assert "*******0146" in partial["masked_content"]

    open_client = TestClient(create_app(audit_path=tmp_path / "b.jsonl", api_key=""))
    assert open_client.post("/v1/unmask", json={"content": "x", "sealed_map": res["sealed_map"]}).status_code == 403


def test_cli_keygen_and_partial_mode(tmp_path, capsys):
    assert cli.main(["keygen"]) == 0
    assert len(capsys.readouterr().out.strip()) >= 43
    sample = tmp_path / "m.txt"
    sample.write_text("TC Kimlik No: 10000000146\n", encoding="utf-8")
    assert cli.main(["scan", str(sample), "--mode", "partial", "--json", "--no-fail-on-block"]) == 0
    assert "*******0146" in capsys.readouterr().out


def test_round_trip_keeps_original_suffixes_and_sealed_map_carries_them(monkeypatch, tmp_path):
    masker = PresidioMasker(allow_fallback=True)
    text = "Dosyayı Kemal Yılmaz'e ve Ahmet Kaya'nın ekibine ilettim."
    masked = masker.mask(text)
    assert masked.restore() == text
    monkeypatch.setenv("DLPILOT_MAP_KEY", generate_map_key())
    client = TestClient(create_app(audit_path=tmp_path / "a.jsonl", api_key="k"))
    h = {"X-API-Key": "k"}
    res = client.post("/v1/mask", headers=h, json={"content": text, "seal_map": True}).json()
    back = client.post("/v1/unmask", headers=h, json={"content": res["masked_content"],
                                                       "sealed_map": res["sealed_map"]}).json()
    assert back["content"] == text


def test_long_base64_blob_is_scanned():
    import base64

    from dlpilot.privacy.detector import detect

    body = ("Rapor satırı. " * 400) + "TC Kimlik No: 10000000146"
    blob = base64.b64encode(body.encode()).decode()
    assert len(blob) > 4096
    found = detect(f"Ek veri: {blob}", include_presidio=False)
    assert any("decoded_base64" in f.source for f in found)
