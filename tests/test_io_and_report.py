"""Tests for local EML/DOCX/code extraction and evaluation report generation."""
from __future__ import annotations

import io
import zipfile

from dlpilot.io.extractor import extract_bytes
from dlpilot.schema import Channel
from scripts.generate_eval_report import build_report


def test_extract_eml_parses_headers_body_and_external_recipient():
    raw_eml = (
        "From: employee_101@dlpilot.example\r\n"
        "To: partner_202@vendor.example\r\n"
        "Subject: Tedarikci IBAN\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "\r\n"
        "Merhaba, IBAN bilgisi ektedir.\r\n"
    ).encode("utf-8")
    doc = extract_bytes(raw_eml, "sample.eml")
    assert doc.channel is Channel.EMAIL
    assert doc.recipient_external is True
    assert "Tedarikci IBAN" in doc.text
    assert "IBAN bilgisi ektedir." in doc.text


def test_extract_eml_detects_internal_recipient():
    raw_eml = (
        "From: a@dlpilot.example\r\n"
        "To: b@dlpilot.example\r\n"
        "Subject: Ic not\r\n"
        "\r\n"
        "Kurum ici mesaj.\r\n"
    ).encode("utf-8")
    doc = extract_bytes(raw_eml, "internal.eml")
    assert doc.recipient_external is False


def test_extract_docx_reads_paragraphs_locally():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr(
            "word/document.xml",
            "<w:document><w:body><w:p><w:r><w:t>Merhaba TCKN test</w:t></w:r></w:p></w:body></w:document>",
        )
    doc = extract_bytes(buf.getvalue(), "rapor.docx")
    assert doc.channel is Channel.FILE
    assert "Merhaba TCKN test" in doc.text


def test_extract_code_file_sets_code_channel():
    doc = extract_bytes(b"API_KEY = 'demo'\n", "config.py")
    assert doc.channel is Channel.CODE
    assert "API_KEY" in doc.text


def test_build_evaluation_report_contains_all_sections_without_raw_pii():
    md = build_report()
    assert "## 1. Veri Kümesi ve Deney Protokolü" in md
    assert "## 2. Yerel Aralık (Span) Tespiti ve Maskeleme Kalitesi" in md
    assert "## 3. Sistem Karşılaştırması" in md
    assert "## 4. Görülmemiş Zor Test Grupları" in md
    assert "## 5. Çoklu Tohum Kararlılık Ölçümü" in md
    assert "## 6. Şablon Bazlı Hata Analizi" in md
    assert "10000000146" not in md
