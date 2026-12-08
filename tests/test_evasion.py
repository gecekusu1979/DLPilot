"""Evasion red-team: obfuscated identifiers and keys must still be found."""
import base64
import codecs
import gzip

import pytest

from dlpilot.data.fp_traps import build_fp_traps
from dlpilot.privacy.detector import detect
from dlpilot.privacy.secrets import scan_secrets

TCKN = "10000000146"
CARD = "5555555555554444"
IBAN = "TR330006100519786457841326"
GHP = "ghp_R8xKq2Lm9TzVb4Nw7Yc1Hd5Jf3Gs6Pa0QeUi"
WORDS = "sıfır bir iki üç dört beş altı yedi sekiz dokuz".split()


def _types(text):
    return {f.entity_type for f in detect(text, include_presidio=False)}


def _covers(text, kind, needle):
    """A finding of ``kind`` covers the whole obfuscated ``needle``."""
    start = text.index(needle)
    return any(f.entity_type == kind and f.start <= start and f.end >= start + len(needle)
               for f in detect(text, include_presidio=False))


ENCODINGS = {
    "hex": lambda v: v.encode().hex(),
    "hex_spaced": lambda v: " ".join(f"{b:02x}" for b in v.encode()),
    "hex_escape": lambda v: "".join(f"\\x{b:02x}" for b in v.encode()),
    "percent": lambda v: "".join(f"%{b:02X}" for b in v.encode()),
    "html": lambda v: "".join(f"&#{ord(c)};" for c in v),
    "uescape": lambda v: "".join(f"\\u{ord(c):04x}" for c in v),
    "base32": lambda v: base64.b32encode(v.encode()).decode(),
    "base64_short": lambda v: base64.b64encode(v.encode()).decode(),
    "double_base64": lambda v: base64.b64encode(base64.b64encode(v.encode())).decode(),
    "gzip_base64": lambda v: base64.b64encode(gzip.compress(v.encode())).decode(),
    "fullwidth": lambda v: "".join(chr(ord(c) + 0xFEE0) for c in v),
    "arabic_digits": lambda v: "".join(chr(0x660 + int(c)) if c.isdigit() else c for c in v),
    "slash": lambda v: "/".join(v),
    "one_per_line": lambda v: "\n".join(v),
    "tab": lambda v: "\t".join(v),
    "number_words": lambda v: " ".join(WORDS[int(c)] if c.isdigit() else c for c in v),
}


@pytest.mark.parametrize("name", sorted(ENCODINGS))
@pytest.mark.parametrize("kind,value", [("TCKN", TCKN), ("CREDIT_CARD", CARD)])
def test_obfuscated_identifier_is_masked_as_a_whole(name, kind, value):
    hidden = ENCODINGS[name](value)
    text = f"Kayıt: {hidden} bilginize."
    assert _covers(text, kind, hidden) or (
        # an encoded blob may be reported as the stronger SECRET type; it is masked either way
        any(f.start <= text.index(hidden) and f.end >= text.index(hidden) + len(hidden)
            for f in detect(text, include_presidio=False)))


@pytest.mark.parametrize("name", ["hex", "percent", "html", "base32", "fullwidth", "slash", "one_per_line"])
def test_obfuscated_iban_and_key(name):
    hidden = ENCODINGS[name](IBAN)
    text = "IBAN: " + hidden
    start = text.index(hidden)
    # base32 blobs also look like a high-entropy key; SECRET then wins the overlap
    assert any(f.entity_type in {"TR_IBAN", "SECRET"} and f.start <= start and f.end >= start + len(hidden)
               for f in detect(text, include_presidio=False))
    assert "SECRET" in _types("token " + ENCODINGS[name](GHP))


def test_reversed_and_rot13():
    assert "TR_IBAN" in _types("IBAN " + IBAN[::-1])
    assert "SECRET" in _types("anahtar " + GHP[::-1])
    assert "SECRET" in _types("anahtar " + codecs.encode(GHP, "rot13"))
    assert "TR_IBAN" in _types(codecs.encode("IBAN " + IBAN, "rot13"))
    # a bare backwards number needs a cue or a backwards message
    assert "TCKN" in _types(f"Kimlik {TCKN[::-1]} (tersten oku)")
    assert "TCKN" in _types(f"TC kimlik numarası {TCKN} olarak kayıtlı."[::-1])


def test_letters_for_digits_and_spaced_key():
    assert "TCKN" in _types("TC: " + TCKN.replace("0", "O").replace("1", "l"))
    spaced = "".join(c + (" " if c.isdigit() else "") for c in "AKIAIOSFODNN7EXAMPLQ")
    assert "SECRET" in _types("anahtar " + spaced)


def test_password_rules():
    assert scan_secrets("config: db_password=Xk9#mQ2vL7pR4zT8")
    assert scan_secrets("şifre: Xk9#mQ2vL7pR4zT8")
    assert scan_secrets("db_p455w0rd=Xk9#mQ2vL7pR4zT8")
    assert not scan_secrets("Şifreniz: değiştirildi")
    assert not scan_secrets("Parolası: güncellendi.")


@pytest.mark.parametrize("text", [
    "Commit a3f5c9e2b7d14f6a8c0e9b2d4f6a8c0e9b2d4f6a düzeltmeyi içeriyor.",
    "Link: https://ornek.com/arama?q=yeni%20rapor%20%C3%A7eyrek%20sonu&sayfa=2",
    "<p>Merhaba&nbsp;ekip,&nbsp;toplant&#305; saat&nbsp;14:00&#39;te.</p>",
    "MAC adresi 00:1A:2B:3C:4D:5E:6F olan cihaz ağa bağlandı.",
    "Sürüm 1.2.3.4.5.6.7 yayımlandı; derleme 20240315.1.",
    "Tarih 12.03.2024 10:30 - 13.03.2024 11:45 arası bakım.",
    "Bir iki üç dört beş altı yedi sekiz dokuz on diye saydı çocuk.",
    "UUID 123e4567-e89b-12d3-a456-426614174000 kaydı silindi.",
    "Ürün kodları: AB12 CD34 EF56 GH78 IJ90 KL12",
    "ارقام ٠١٢٣٤٥ للاختبار فقط",
])
def test_lookalike_benign_text_stays_clean(text):
    assert not (_types(text) & {"TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET", "TR_VKN"})


def test_fp_traps_gain_nothing_from_views():
    for item in build_fp_traps():
        found = [f for f in detect(item["content"], include_presidio=False) if "+" in f.source]
        assert not found, (item["trap_id"], [(f.entity_type, f.source) for f in found])


@pytest.mark.parametrize("text,needle", [
    ("Adres değişti yeni yer Atatürk Sokak No: 62 Talas Mah. Mamak Ankara.", "Atatürk Sokak No: 62"),
    ("CRM sisteminde Eğitim Mah., Özgürlük Cad. No: 64 Torbalı İzmir adresi ile kayıtlıdır.", "Özgürlük Cad. No: 64"),
    ("Ödeme adresi Üretim Mah. Sahte Sk. No:11 Gemlik Bursa olarak tanımlı.", "Sahte Sk. No:11"),
    ("Yeni adresim: Kızılay Mah. Atatürk Bulvarı 45/7 Çankaya Ankara.", "Atatürk Bulvarı 45/7"),
])
def test_flexible_address_order(text, needle):
    start = text.index(needle)
    assert any(f.entity_type == "TR_ADDRESS" and f.start <= start and f.end >= start + len(needle)
               for f in detect(text, include_presidio=False))


@pytest.mark.parametrize("text", [
    "Atatürk Caddesi'nde bugün trafik yoğun.",
    "İstiklal Caddesi üzerindeki mağaza 10 gün kapalı.",
    "Rapor No: 12 Ankara ofisine gönderildi.",
])
def test_street_name_alone_is_not_an_address(text):
    assert "TR_ADDRESS" not in _types(text)
