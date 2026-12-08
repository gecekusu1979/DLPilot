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
    assert {"manifest.xml", "launchevent.js", "taskpane.html", "commands.html", "KURULUM.md",
            "assets/icon-16.png", "assets/icon-80.png"} <= names
    with zipfile.ZipFile(archive) as zf:
        manifest = zf.read("manifest.xml").decode("utf-8")
        js = zf.read("launchevent.js").decode("utf-8")
        guide = zf.read("KURULUM.md").decode("utf-8")
        assert zf.read("assets/icon-32.png").startswith(b"\x89PNG")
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
    res = client.post("/v1/inspect", json={"content": "Kart: 4111 1111 1111 1111", "recipient_external": True})
    assert res.json()["decision"] == "quarantine"


def test_self_signed_certificate_is_created_once(tmp_path):
    pytest.importorskip("cryptography")
    cert, key = self_signed_cert(tmp_path / "cert")
    assert cert.read_text().startswith("-----BEGIN CERTIFICATE-----") and key.exists()
    assert self_signed_cert(tmp_path / "cert") == (cert, key)  # reused while valid
    other, _ = self_signed_cert(tmp_path / "cert", host="dlp.kurum.local")
    assert other != cert  # one certificate per host
