"""Downloadable Outlook add-in package, manifest checks and the local server app."""
from __future__ import annotations

import zipfile

import pytest
from fastapi.testclient import TestClient

from dlpilot.integrations.outlook_package import (
    ManifestError, build_package, self_signed_cert, serve_app, build_site, validate_manifest,
)


def test_package_has_files_real_addresses_and_valid_manifest(tmp_path):
    archive = build_package("https://dlp.kurum.local", tmp_path, api_url="https://api.kurum.local:8000")
    names = set(zipfile.ZipFile(archive).namelist())
    assert {"manifest.xml", "launchevent.js", "taskpane.html", "commands.html", "dlpilot-cursor.js", "KURULUM.md",
            "assets/icon-16.png", "assets/icon-80.png"} <= names
    with zipfile.ZipFile(archive) as zf:
        manifest = zf.read("manifest.xml").decode("utf-8")
        js = zf.read("launchevent.js").decode("utf-8")
        cursor = zf.read("dlpilot-cursor.js").decode("utf-8")
        guide = zf.read("KURULUM.md").decode("utf-8")
        assert zf.read("assets/icon-32.png").startswith(b"\x89PNG")
    assert "dp-cursor-ring" in cursor and "prefers-reduced-motion" in cursor
    assert "localhost:3000" not in manifest and "https://dlp.kurum.local/commands.html" in manifest
    assert 'var DLPILOT_API = "https://api.kurum.local:8000"' in js
    assert validate_manifest(manifest) == []
    assert "Dosyadan ekle" in guide and "Add from File" in guide and "Tümleşik uygulamalar" in guide


def test_manifest_checks_and_url_rules(tmp_path):
    assert validate_manifest("<OfficeApp>")[0].startswith("XML")
    bad = ('<OfficeApp xmlns="http://schemas.microsoft.com/office/appforoffice/1.1">'
           '<IconUrl DefaultValue="http://insecure.example/i.png"/></OfficeApp>')
    problems = validate_manifest(bad)
    assert any("https olmayan" in p for p in problems) and any("Id" in p for p in problems)
    with pytest.raises(ManifestError):
        build_package("http://dlp.kurum.local", tmp_path)


def test_local_server_serves_addin_and_api(tmp_path):
    site = build_site("https://localhost:8443", tmp_path / "site", include_harness=True)
    client = TestClient(serve_app(site))
    assert client.get("/health").json()["status"] == "ok"
    assert "OnMessageSend" in client.get("/manifest.xml").text
    assert "onMessageSendHandler" in client.get("/test_harness.html").text
    pane = client.get("/taskpane.html").text
    assert "Maskeli önizleme oluştur" in pane and "Düzenlemeyi yeniden tara" in pane
    assert "item.body.setAsync" not in pane
    harness = client.get("/test_harness.html").text
    assert "Maskeli önizleme denemesi" in harness and "createRedactionPreview" in harness
    for surface in (pane, harness):
        assert all(color in surface for color in (
            "#F5F4F2", "#CF2E2E", "#B36B00", "#111318", "#F06464", "#4CC98C",
        ))

    original = "Kart: 4111 1111 1111 1111"
    masked = client.post("/v1/mask", json={"content": original, "mode": "placeholder"})
    assert masked.status_code == 200
    assert original not in masked.json()["masked_content"]
    rescanned = client.post("/v1/inspect", json={
        "content": masked.json()["masked_content"], "recipient_external": True, "mode": "enforce",
    })
    assert rescanned.json()["decision"] == "allow"

    res = client.post("/v1/inspect", json={"content": "Kart: 4111 1111 1111 1111", "recipient_external": True})
    assert res.json()["decision"] == "quarantine"


def test_self_signed_certificate_is_created_once(tmp_path):
    pytest.importorskip("cryptography")
    cert, key = self_signed_cert(tmp_path / "cert")
    assert cert.read_text().startswith("-----BEGIN CERTIFICATE-----") and key.exists()
    assert self_signed_cert(tmp_path / "cert") == (cert, key)  # reused while valid
    other, _ = self_signed_cert(tmp_path / "cert", host="dlp.kurum.local")
    assert other != cert  # one certificate per host
