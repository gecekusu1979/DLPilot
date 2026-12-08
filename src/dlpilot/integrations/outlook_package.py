"""Downloadable Outlook add-in package and a local HTTPS server to try it.

``dlpilot outlook-package --url https://dlp.kurum.local --out dist`` writes
``dist/DLPilot-Outlook-Eklenti.zip``: the manifest with every add-in address
pointing at ``--url``, the event handler and task pane (their API address
set to ``--api`` or ``--url``), generated icons and KURULUM.md (Turkish and
English sideload / admin-center steps). The manifest is checked before the
zip is written (well-formed XML, required elements, https only).

``dlpilot outlook-serve`` serves that package and the DLPilot API from one
HTTPS origin (default https://localhost:8443) with a self-signed certificate
created under ``data/outlook_cert/`` (never committed), plus
``/test_harness.html``, a page that runs the real ``launchevent.js`` against
a simulated Outlook message so the add-in can be tried without Outlook.
The certificate needs the ``cryptography`` package (``pip install -e .[crypto]``).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
import re
import shutil
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib

ADDIN_DIR = Path(__file__).with_name("outlook_addin")
PACKAGE_FILES = ("manifest.xml", "commands.html", "launchevent.js", "taskpane.html", "dlpilot-cursor.js")
PLACEHOLDER_URL = "https://localhost:3000"
PLACEHOLDER_API = "https://localhost:8000"
ICON_SIZES = (16, 32, 64, 80, 128)
NS = {"o": "http://schemas.microsoft.com/office/appforoffice/1.1"}
REQUIRED = ("Id", "Version", "ProviderName", "DefaultLocale", "DisplayName", "Description", "IconUrl", "Hosts")


class ManifestError(ValueError):
    pass


def _clean_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.\-]+(?::\d{1,5})?(?:/[\w\-./]*)?", url):
        raise ManifestError(f"Adres https:// ile başlayan geçerli bir adres olmalı: {url!r}")
    return url


def validate_manifest(xml_text: str) -> list[str]:
    """Problems found (empty list = valid enough to sideload)."""
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        return [f"XML iyi biçimli değil: {exc}"]
    problems = [f"zorunlu alan eksik: {name}" for name in REQUIRED if root.find(f"o:{name}", NS) is None]
    for match in re.finditer(r'(?:DefaultValue="|<AppDomain>)([^"<\s]+)', xml_text):
        value = match.group(1)
        if value.startswith("http") and not value.startswith("https://"):
            problems.append(f"https olmayan adres: {value}")
    if 'Type="OnMessageSend"' not in xml_text:
        problems.append("OnMessageSend olayı tanımlı değil")
    return problems


@lru_cache(maxsize=None)
def _png(size: int) -> bytes:
    """A red disc on transparent background (stdlib only)."""
    rows = []
    centre, radius = (size - 1) / 2, size * 0.46
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            inside = (x - centre) ** 2 + (y - centre) ** 2 <= radius ** 2
            row += bytes((207, 46, 46, 255)) if inside else bytes((0, 0, 0, 0))
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows)))
            + chunk(b"IEND", b""))


GUIDE = """# DLPilot Outlook eklentisi — kurulum / installation

> Bu paket gerçek bir Outlook'ta denenmedi. / This package has not been tested in a real Outlook.

Eklenti adresi / Add-in address: `{url}` · DLPilot API: `{api}`

## Türkçe

**Gereksinim:** Eklenti dosyaları ve DLPilot API'si **HTTPS** ile, Outlook'un erişebildiği bir adreste
sunulmalı (Outlook HTTP kabul etmez). Hızlı deneme için bu bilgisayarda: `dlpilot outlook-serve`
(https://localhost:8443, kendinden imzalı sertifika — tarayıcı/Outlook'a güvenilir olarak eklenmeli).

**Yeni Outlook / Outlook web (outlook.office.com):**
1. Bir iletiyi açın ya da yeni ileti başlatın.
2. **Uygulamalar** (ya da `…` → **Eklentileri al**) → **Eklentilerim**.
3. **Özel Eklentiler** altında **Özel eklenti ekle → Dosyadan ekle**.
4. Bu paketteki `manifest.xml` dosyasını seçin, uyarıyı onaylayın.

**Klasik Outlook (Windows):** **Giriş → Eklentileri al** (ya da **Dosya → Eklentileri yönet**) aynı
"Eklentilerim → Özel eklenti ekle → Dosyadan ekle" sayfasını açar.

**Kurumsal dağıtım:** Microsoft 365 yönetim merkezi → **Ayarlar → Tümleşik uygulamalar** →
**Özel uygulamaları karşıya yükle** → *Office Eklentisi* → `manifest.xml` → kullanıcıları/grupları seçip dağıtın.
Dağıtımın kullanıcılara ulaşması 24 saati bulabilir.

**Deneme:** Dış bir alıcıya `Kart: 4111 1111 1111 1111` içeren bir ileti göndermeyi deneyin; gönderim
durmalı ve "DLPilot kararı" bölmesi açılabilmeli. Outlook olmadan denemek için bu bilgisayarda
`dlpilot outlook-serve` çalıştırıp `https://localhost:8443/test_harness.html` adresini açın (sayfa pakette değildir).
Bu deneme sayfasında **Maskeli önizleme denemesi** ile konu/gövdeyi maskeleyip yeniden tarayabilirsiniz;
gerçek Outlook veya e-posta gönderimi gerekmez.

**Maskeli önizleme:** "DLPilot kararı" bölmesinde **Maskeli önizleme oluştur** seçeneği konu ve ileti gövdesini
maskeler, ardından önizlemeyi yeniden tarar. Temiz sonuçtan sonra konu/gövdeyi ayrı ayrı kopyalayıp Outlook'a
kendiniz yapıştırabilirsiniz. Eklenti taslağı otomatik olarak değiştirmez; gönderimde ileti tekrar denetlenir.

## English

**Requirement:** the add-in files and the DLPilot API must be served over **HTTPS** at an address Outlook can
reach (Outlook refuses HTTP). For a quick local try: `dlpilot outlook-serve` (https://localhost:8443,
self-signed certificate — trust it in the browser/OS first).

**New Outlook / Outlook on the web:** open or start a message → **Apps** (or `…` → **Get Add-ins**) →
**My add-ins** → **Custom Add-ins** → **Add a custom add-in → Add from File** → choose `manifest.xml`.

**Classic Outlook (Windows):** **Home → Get Add-ins** (or **File → Manage Add-ins**) opens the same
"My add-ins → Add a custom add-in → Add from File" page.

**Organisation-wide:** Microsoft 365 admin center → **Settings → Integrated apps** → **Upload custom apps**
→ *Office Add-in* → `manifest.xml` → choose users/groups → deploy (can take up to 24 hours).

**Try it:** send a message containing `Kart: 4111 1111 1111 1111` to an external address; sending should stop
and the "DLPilot kararı" pane should open. Without Outlook: run `dlpilot outlook-serve` and open
`https://localhost:8443/test_harness.html` (the page is not part of this package).
The page's **Maskeli önizleme denemesi** section can mask and rescan the subject/body without Outlook or sending email.

**Masked preview:** In the "DLPilot kararı" pane, choose **Maskeli önizleme oluştur** to mask the subject and
message body and rescan the preview. After a clean result, copy the subject/body separately and paste them into
Outlook yourself. The add-in never changes the draft automatically; the message is checked again on send.
"""


def build_site(url: str, out_dir: str | Path, api_url: str | None = None, include_harness: bool = False) -> Path:
    """Write the add-in files with real addresses into ``out_dir``; returns it."""
    url = _clean_url(url)
    api = _clean_url(api_url) if api_url else url
    out = Path(out_dir)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    names = PACKAGE_FILES + (("test_harness.html",) if include_harness else ())
    for name in names:
        text = (ADDIN_DIR / name).read_text(encoding="utf-8")
        text = text.replace(PLACEHOLDER_URL, url).replace(PLACEHOLDER_API, api)
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    problems = validate_manifest((out / "manifest.xml").read_text(encoding="utf-8"))
    if problems:
        raise ManifestError("; ".join(problems))
    for size in ICON_SIZES:
        (out / "assets" / f"icon-{size}.png").write_bytes(_png(size))
    (out / "KURULUM.md").write_text(GUIDE.format(url=url, api=api), encoding="utf-8", newline="\n")
    return out


def build_package(url: str, out_dir: str | Path, api_url: str | None = None) -> Path:
    """``out_dir/DLPilot-Outlook-Eklenti.zip``; returns its path."""
    out = Path(out_dir)
    staging = out / "DLPilot-Outlook-Eklenti"
    if staging.exists():
        shutil.rmtree(staging)
    build_site(url, staging, api_url)
    archive = out / "DLPilot-Outlook-Eklenti.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(staging.rglob("*")):
            if file.is_file():
                zf.write(file, file.relative_to(staging).as_posix())
    return archive


# --- local HTTPS server -------------------------------------------------------

def self_signed_cert(folder: str | Path, host: str = "localhost") -> tuple[Path, Path]:
    """(cert, key) PEM files for ``host``, created once and reused (valid 1 year)."""
    folder = Path(folder)
    safe = re.sub(r"[^A-Za-z0-9.-]", "_", host)
    cert_file, key_file = folder / f"{safe}-cert.pem", folder / f"{safe}-key.pem"
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
    except ImportError as exc:
        raise RuntimeError("Sertifika üretmek için: pip install -e .[crypto]") from exc
    import ipaddress

    if cert_file.exists() and key_file.exists():
        existing = x509.load_pem_x509_certificate(cert_file.read_bytes())
        if existing.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=7):
            return cert_file, key_file  # one certificate per host, renewed near expiry
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.now(timezone.utc)
    alt = [x509.DNSName(host)]
    if host == "localhost":
        alt.append(x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    folder.mkdir(parents=True, exist_ok=True)
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file


def serve_app(site_dir: str | Path):
    """The DLPilot API with the add-in files served from the same origin."""
    from fastapi.staticfiles import StaticFiles

    from ..api.server import create_app

    app = create_app()
    app.mount("/", StaticFiles(directory=str(site_dir), html=True), name="outlook-addin")
    return app


def serve(host: str = "localhost", port: int = 8443, tls: bool = True) -> None:
    import uvicorn

    from ..paths import runtime_data_dir

    scheme = "https" if tls else "http"
    base = f"{scheme}://{host}:{port}"
    site = build_site(base if tls else f"https://{host}:{port}", runtime_data_dir() / "outlook_site",
                      include_harness=True)
    if not tls:  # local harness only: the add-in itself needs https
        for name in ("launchevent.js", "taskpane.html", "test_harness.html"):
            path = site / name
            path.write_text(path.read_text(encoding="utf-8").replace(f"https://{host}:{port}", base),
                            encoding="utf-8")
    kwargs = {}
    if tls:
        cert, key = self_signed_cert(runtime_data_dir() / "outlook_cert", host)
        kwargs = {"ssl_certfile": str(cert), "ssl_keyfile": str(key)}
    print(f"DLPilot Outlook eklentisi: {base}/manifest.xml · deneme sayfası: {base}/test_harness.html")
    uvicorn.run(serve_app(site), host=host, port=port, log_level="warning", **kwargs)
