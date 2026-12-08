from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
import html
import io
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

from ..schema import Channel


CODE_EXTENSIONS = {".py", ".js", ".ts", ".java", ".go", ".rs", ".sql", ".sh", ".ps1", ".env", ".yml", ".yaml", ".toml"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".log", ".xml", ".html", ".htm"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".webp"}
OFFICE_EXTENSIONS = {".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm"}
# Not scanned and not reported either: pictures (logos, signatures; OCR is
# opt-in), calendar invites and S/MIME signatures. Any other format DLPilot
# cannot read becomes an UNSCANNABLE_ATTACHMENT marker.
NOT_REPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".webp", ".gif", ".svg", ".ico",
                           ".ics", ".p7s"}
SUPPORTED_ATTACHMENT_EXTENSIONS = CODE_EXTENSIONS | TEXT_EXTENSIONS | OFFICE_EXTENSIONS | {".pdf", ".eml", ".zip"}
# Formats DLPilot cannot open: reported as UNSCANNABLE_ATTACHMENT instead of being skipped.
OPAQUE_EXTENSIONS = {".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".gpg", ".pgp", ".asc",
                     ".p7m", ".aes", ".enc", ".kdbx", ".doc", ".xls", ".ppt"}

MAX_INPUT_BYTES = 10 * 1024 * 1024
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 250
MAX_EML_DEPTH = 2
MAX_ZIP_DEPTH = 3  # zip inside zip inside zip; deeper archives are reported, not opened

# Lines the extractor adds to the text so every caller (CLI, API, SMTP filter,
# UI) sees them without extra plumbing; ``document_signal_findings`` turns them
# into findings. Someone typing one by hand can only make a decision stricter.
UNSCANNABLE_MARKER = "[DLPilot: taranamayan ek — {name} ({reason})]"
LABEL_MARKER = "[DLPilot gizlilik etiketi: {label}]"
_UNSCANNABLE_RE = re.compile(r"\[DLPilot: taranamayan ek — ([^\]\n]{0,300}) \(([^)\n]{1,80})\)\]")
_LABEL_RE = re.compile(r"\[DLPilot gizlilik etiketi: ([^\]\n]{1,120})\]")

# Sensitivity label words (Turkish state/corporate classification and the usual
# Microsoft Purview label names). "gizli" -> at least quarantine to an outside
# recipient; "hizmete_ozel" -> escalate.
_LABEL_LEVELS = (
    ("gizli", re.compile(r"(?i:çok\s+gizli|gizlidir|gizli|kişiye\s+özel|kisiye\s+ozel|highly\s+confidential"
                         r"|strictly\s+confidential|confidential|restricted|secret)")),
    ("hizmete_ozel", re.compile(r"(?i:hizmete\s+özel|hizmete\s+ozel|internal(?:\s+use)?(?:\s+only)?|kurum\s+içi)")),
)


@dataclass(frozen=True)
class ExtractedDocument:
    filename: str
    channel: Channel
    text: str
    sender: str = ""
    recipient: str = ""
    subject: str = ""
    recipient_external: bool | None = None
    attachments: tuple[str, ...] = ()
    # Purview/MSIP label name or a header/footer marking ("GİZLİDİR"); None if unlabelled.
    sensitivity_label: str | None = None
    # "name (reason)" for every part that could not be read (encrypted, too deep ...).
    unscannable: tuple[str, ...] = ()


def _check_input_size(data: bytes, filename: str) -> None:
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError(f"{filename} exceeds maximum input size of {MAX_INPUT_BYTES} bytes")


def _safe_open_zip(data: bytes, filename: str) -> zipfile.ZipFile:
    _check_input_size(data, filename)
    archive = zipfile.ZipFile(io.BytesIO(data))
    infos = archive.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        archive.close()
        raise ValueError(f"{filename} contains too many archive entries ({len(infos)})")
    total_uncompressed = sum(max(0, info.file_size) for info in infos)
    if total_uncompressed > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
        archive.close()
        raise ValueError(
            f"{filename} uncompressed size ({total_uncompressed} bytes) exceeds safe limit"
        )
    return archive


def _infer_external(recipient: str, internal_domains: tuple[str, ...]) -> bool | None:
    if not recipient or "@" not in recipient:
        return None
    addresses = re.findall(r"[\w.\-+]+@([\w.\-]+)", recipient.lower())
    if not addresses:
        return None
    return any(domain not in internal_domains for domain in addresses)


def _strip_html(raw_html: str) -> str:
    without_scripts = re.sub(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", " ", raw_html, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", without_scripts)
    unescaped = html.unescape(text)
    return re.sub(r"[ \t]+", " ", unescaped).strip()


def _unscannable(name: str, reason: str) -> str:
    safe = re.sub(r"[\]\[\n\r()]", "_", name)[:200]
    return UNSCANNABLE_MARKER.format(name=safe, reason=reason)


def _reason(exc: Exception) -> str:
    if isinstance(exc, _Unscannable):
        return exc.reason
    if isinstance(exc, (zipfile.BadZipFile, KeyError, ET.ParseError)):
        return "şifreli veya bozuk dosya"
    if isinstance(exc, ValueError) and "exceed" in str(exc):
        return "boyut sınırı"
    return "okunamadı"


class _Unscannable(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


_NOT_CLASSIFIED = re.compile(r"(?i:\bnon[-\s]?|\bun(?=restricted|classified)|\bnot\s+|değil|olmayan"
                             r"|tasnif\s+dışı|\bpublic\b|herkese\s+açık|\bgenel\b)")


def label_level(label: str | None) -> str | None:
    """'gizli', 'hizmete_ozel' or None for a label name / header text."""
    if not label or _NOT_CLASSIFIED.search(label):  # "Non-Confidential", "Gizli Değildir", "Public"
        return None
    for level, pattern in _LABEL_LEVELS:
        if pattern.search(label):
            return level
    return None


_LEVEL_RANK = {None: 0, "hizmete_ozel": 1, "gizli": 2}


def _strictest_label(labels) -> str | None:
    labels = [item for item in labels if item]
    return max(labels, key=lambda item: _LEVEL_RANK[label_level(item)]) if labels else None


def _marking_line(lines: list[str]) -> str | None:
    """A whole line that is only a classification marking ("GİZLİDİR", "Hizmete Özel")."""
    for line in lines:
        cleaned = line.strip(" \t-–—*:.|[]()")
        if 3 <= len(cleaned) <= 40 and any(p.fullmatch(cleaned) for _, p in _LABEL_LEVELS):
            return cleaned
    return None


def _xml_text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"</(?:w:p|a:p|p)>", "\n", text)
    text = re.sub(r"&[lr]&\w*|&[A-Z]", " ", re.sub(r"<[^>]+>", "", text))  # Excel header codes (&L, &C)
    return html.unescape(text)


def _office_label(archive: zipfile.ZipFile, header_parts: list[str]) -> str | None:
    """MSIP (Purview) label from docProps/custom.xml, else a marking in a header/footer."""
    names = set(archive.namelist())
    if "docProps/custom.xml" in names:
        props: dict[str, str] = {}
        try:
            root = ET.fromstring(_read_member(archive, "docProps/custom.xml", 1_000_000))
        except ET.ParseError:
            root = []  # malformed properties: no label from here, headers are still read
        for prop in root:
            name = prop.attrib.get("name", "")
            value = "".join(node.text or "" for node in prop.iter() if node is not prop)
            props[name] = value.strip()
        enabled = [n[:-len("_Enabled")] for n, v in props.items()
                   if n.startswith("MSIP_Label_") and n.endswith("_Enabled") and v.lower() == "true"]
        label_names = [props.get(f"{prefix}_Name", "") for prefix in enabled]
        label = _strictest_label(label_names)
        if label:
            return label
    marks = []
    for part in header_parts:
        if part in names:
            marks.append(_marking_line(_xml_text(_read_member(archive, part, 2_000_000)).splitlines()))
    return _strictest_label(marks)


def _read_member(archive: zipfile.ZipFile, name, limit: int) -> bytes:
    """Read one archive member, never more than ``limit`` bytes (sizes in the header can lie)."""
    with archive.open(name) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise _Unscannable("boyut sınırı")
    return raw


def _with_markers(doc: ExtractedDocument, label: str | None = None, unscannable=()) -> ExtractedDocument:
    from dataclasses import replace as _replace

    lines = []
    if label:
        lines.append(LABEL_MARKER.format(label=re.sub(r"[\]\[\n]", " ", label)[:100]))
    lines.extend(unscannable)
    if not lines:
        return doc
    text = "\n".join(lines + ([doc.text] if doc.text else []))
    return _replace(doc, text=text, sensitivity_label=label or doc.sensitivity_label,
                    unscannable=doc.unscannable + tuple(unscannable))


def document_signal_findings(text: str):
    """UNSCANNABLE_ATTACHMENT / SENSITIVITY_LABEL findings from the extractor's marker lines."""
    from ..privacy.finding import Finding

    out = []
    for m in _UNSCANNABLE_RE.finditer(text):
        out.append(Finding(entity_type="UNSCANNABLE_ATTACHMENT", start=m.start(), end=m.end(), score=0.9,
                           source="extractor", rule_id="unscannable", context=m.group(2)))
    for m in _LABEL_RE.finditer(text):
        level = label_level(m.group(1))
        if level:
            out.append(Finding(entity_type="SENSITIVITY_LABEL", start=m.start(), end=m.end(), score=0.95,
                               source="extractor", rule_id=f"label-{level}", context=level))
    return out


def _extract_eml(data: bytes, filename: str, internal_domains: tuple[str, ...],
                 depth: int = 0, budget: list[int] | None = None) -> ExtractedDocument:
    _check_input_size(data, filename)
    msg = BytesParser(policy=policy.default).parsebytes(data)
    subject = str(msg.get("Subject", "") or "").strip()
    sender = str(msg.get("From", "") or "").strip()
    to_hdr = str(msg.get("To", "") or "").strip()
    cc_hdr = str(msg.get("Cc", "") or "").strip()
    recipient = ", ".join(part for part in (to_hdr, cc_hdr) if part)

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachment_texts: list[str] = []
    attachments: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disposition = (part.get_content_disposition() or "").lower()
            part_name = part.get_filename()
            if disposition == "attachment" or part_name:
                att_name = part_name or "attachment.bin"
                attachments.append(att_name)
                ext = Path(att_name).suffix.lower()
                if ext in OPAQUE_EXTENSIONS:
                    attachment_texts.append(_unscannable(att_name, "açılamayan biçim"))
                elif ext not in SUPPORTED_ATTACHMENT_EXTENSIONS:
                    if ext not in NOT_REPORTED_EXTENSIONS:
                        attachment_texts.append(_unscannable(att_name, "desteklenmeyen biçim"))
                else:
                    if depth >= MAX_EML_DEPTH:
                        attachment_texts.append(_unscannable(att_name, "iç içe ileti sınırı"))
                        continue
                    try:
                        att_bytes = part.get_payload(decode=True)
                        if isinstance(att_bytes, bytes) and att_bytes:
                            sub_doc = _extract_bytes_internal(
                                att_bytes, att_name, internal_domains, depth=depth + 1, budget=budget,
                            )
                            if sub_doc.text.strip():
                                attachment_texts.append(f"[Ek: {att_name}]\n{sub_doc.text.strip()}")
                    except Exception as exc:
                        # Was skipped silently: an unreadable attachment then looked clean.
                        attachment_texts.append(_unscannable(att_name, _reason(exc)))
                continue
            ctype = part.get_content_type()
            if ctype == "text/plain":
                payload = part.get_content()
                if isinstance(payload, str) and payload.strip():
                    plain_parts.append(payload.strip())
            elif ctype == "text/html":
                payload = part.get_content()
                if isinstance(payload, str) and payload.strip():
                    cleaned = _strip_html(payload)
                    if cleaned:
                        html_parts.append(cleaned)
    else:
        ctype = msg.get_content_type()
        payload = msg.get_content()
        if isinstance(payload, str) and payload.strip():
            if ctype == "text/html":
                cleaned = _strip_html(payload)
                if cleaned:
                    html_parts.append(cleaned)
            else:
                plain_parts.append(payload.strip())

    combined_plain = "\n".join(plain_parts)
    body_segments: list[str] = []
    if combined_plain:
        body_segments.append(combined_plain)
    for h_text in html_parts:
        if h_text and h_text not in combined_plain:
            body_segments.append(h_text)
    body_segments.extend(attachment_texts)

    body = "\n\n".join(seg for seg in body_segments if seg)
    full_text = f"Konu: {subject}\n{body}" if subject else body
    return ExtractedDocument(
        filename=filename,
        channel=Channel.EMAIL,
        text=full_text.strip(),
        sender=sender,
        recipient=recipient,
        subject=subject,
        recipient_external=_infer_external(recipient, internal_domains),
        attachments=tuple(attachments),
        sensitivity_label=_strictest_label(m.group(1) for m in _LABEL_RE.finditer(body)),
        unscannable=tuple(m.group(0) for m in _UNSCANNABLE_RE.finditer(body)),
    )


def _open_office(data: bytes, filename: str) -> zipfile.ZipFile:
    if data[:4] == b"\xd0\xcf\x11\xe0":
        # An OOXML file saved with a password is an OLE container, not a zip.
        raise _Unscannable("parola korumalı Office dosyası")
    try:
        return _safe_open_zip(data, filename)
    except zipfile.BadZipFile as exc:
        raise _Unscannable("şifreli veya bozuk dosya") from exc


def _edge_lines(lines: list[str]) -> list[str]:
    return lines[:3] + lines[-3:]


def _extract_docx(data: bytes, filename: str) -> ExtractedDocument:
    with _open_office(data, filename) as archive:
        if "word/document.xml" not in archive.namelist():
            raise ValueError(f"{filename} does not contain word/document.xml")
        xml_text = _read_member(archive, "word/document.xml", MAX_ARCHIVE_UNCOMPRESSED_BYTES).decode(
            "utf-8", errors="replace")
        headers = sorted(n for n in archive.namelist() if re.fullmatch(r"word/(?:header|footer)\d*\.xml", n))
        label = _office_label(archive, headers)
    xml_text = re.sub(r"</w:p>", "\n", xml_text)
    xml_text = re.sub(r"<w:tab\s*/>", "\t", xml_text)
    xml_text = re.sub(r"<[^>]+>", "", xml_text)
    plain = html.unescape(xml_text)
    lines = [line.strip() for line in plain.splitlines() if line.strip()]
    label = label or _marking_line(_edge_lines(lines))
    return _with_markers(ExtractedDocument(filename=filename, channel=Channel.FILE, text="\n".join(lines)), label)


def _extract_xlsx(data: bytes, filename: str) -> ExtractedDocument:
    with _open_office(data, filename) as archive:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(_read_member(archive, "xl/sharedStrings.xml", MAX_ARCHIVE_UNCOMPRESSED_BYTES))
            for si in root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [node.text or "" for node in si.iter() if node.tag.endswith("}t") or node.tag == "t"]
                    shared_strings.append("".join(parts))

        sheet_names = sorted(
            name for name in archive.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        rows_out: list[str] = []
        marks: list[str | None] = []
        for sheet in sheet_names:
            root = ET.fromstring(_read_member(archive, sheet, MAX_ARCHIVE_UNCOMPRESSED_BYTES))
            for node in root.iter():
                if node.tag.endswith(("}oddHeader", "}oddFooter", "}evenHeader", "}evenFooter",
                                      "}firstHeader", "}firstFooter")) and node.text:
                    marks.append(_marking_line(re.split(r"&[LCR]|\n", re.sub(r"&\"[^\"]*\"|&\d+", "", node.text))))
            for row in root.iter():
                if not (row.tag.endswith("}row") or row.tag == "row"):
                    continue
                cells: list[str] = []
                for cell in row:
                    if not (cell.tag.endswith("}c") or cell.tag == "c"):
                        continue
                    cell_type = cell.attrib.get("t", "")
                    val_text = ""
                    if cell_type == "inlineStr":
                        val_text = "".join(
                            node.text or "" for node in cell.iter()
                            if node.tag.endswith("}t") or node.tag == "t"
                        )
                    else:
                        v_node = next(
                            (child for child in cell if child.tag.endswith("}v") or child.tag == "v"),
                            None,
                        )
                        if v_node is not None and v_node.text is not None:
                            if cell_type == "s":
                                idx = int(v_node.text)
                                val_text = shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
                            else:
                                val_text = v_node.text
                    if val_text.strip():
                        cells.append(val_text.strip())
                if cells:
                    rows_out.append(" | ".join(cells))
        label = _office_label(archive, []) or _strictest_label(marks)
    return _with_markers(ExtractedDocument(filename=filename, channel=Channel.FILE, text="\n".join(rows_out)), label)


def _extract_pptx(data: bytes, filename: str) -> ExtractedDocument:
    with _open_office(data, filename) as archive:
        slides = sorted(
            (n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group(0)),
        )
        texts = []
        footer_lines: list[str] = []
        for name in slides[:500]:
            raw = _read_member(archive, name, MAX_ARCHIVE_UNCOMPRESSED_BYTES)
            slide = _xml_text(raw)
            lines = [line.strip() for line in slide.splitlines() if line.strip()]
            texts.append("\n".join(lines))
            footer_lines.extend(_edge_lines(lines))
        label = _office_label(archive, []) or _marking_line(footer_lines)
    return _with_markers(ExtractedDocument(filename=filename, channel=Channel.FILE,
                                           text="\n\n".join(t for t in texts if t)), label)


def _extract_pdf(data: bytes, filename: str) -> ExtractedDocument:
    _check_input_size(data, filename)
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("Install pypdf to extract PDF files locally.") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise _Unscannable("parola korumalı PDF")
        pages = [(page.extract_text() or "").strip() for page in reader.pages[:200]]
    except _Unscannable:
        raise
    except Exception as exc:  # pypdf raises many types for damaged or encrypted files
        raise _Unscannable("şifreli veya bozuk PDF") from exc
    lines = [line.strip() for part in pages for line in part.splitlines() if line.strip()]
    return _with_markers(ExtractedDocument(filename=filename, channel=Channel.FILE,
                                           text="\n\n".join(part for part in pages if part)),
                         _marking_line(_edge_lines(lines)))


def _extract_image_ocr(data: bytes, filename: str) -> ExtractedDocument:
    _check_input_size(data, filename)
    try:
        from PIL import Image
        import pytesseract
    except ImportError as exc:
        raise RuntimeError("Install Pillow and pytesseract (plus Tesseract OCR binary) for local image OCR.") from exc
    image = Image.open(io.BytesIO(data))
    text = pytesseract.image_to_string(image, lang="tur+eng").strip()
    return ExtractedDocument(
        filename=filename,
        channel=Channel.FILE,
        text=text,
    )


def _extract_zip(data: bytes, filename: str, internal_domains: tuple[str, ...],
                 depth: int, budget: list[int]) -> ExtractedDocument:
    """Open a zip (and zips inside it, up to MAX_ZIP_DEPTH) within a shared byte budget.

    Encrypted entries, entries over the budget and archives nested too deep
    are not skipped: each becomes an UNSCANNABLE_ATTACHMENT marker.
    """
    texts: list[str] = []
    bad: list[str] = []
    labels: list[str | None] = []
    nested_bad: list[str] = []  # reported by archives/mails inside this one (their text carries the marker)
    with _safe_open_zip(data, filename) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = f"{filename}/{info.filename}"
            ext = Path(info.filename).suffix.lower()
            if info.flag_bits & 0x1:
                bad.append(_unscannable(name, "şifreli arşiv"))
                continue
            if ext in OPAQUE_EXTENSIONS:
                bad.append(_unscannable(name, "açılamayan biçim"))
                continue
            if ext in NOT_REPORTED_EXTENSIONS:
                continue
            if ext not in SUPPORTED_ATTACHMENT_EXTENSIONS:
                bad.append(_unscannable(name, "desteklenmeyen biçim"))
                continue
            if ext == ".zip" and depth + 1 >= MAX_ZIP_DEPTH:
                bad.append(_unscannable(name, "iç içe arşiv sınırı"))
                continue
            if info.file_size > budget[0]:
                bad.append(_unscannable(name, "boyut sınırı"))
                continue
            try:
                raw = _read_member(archive, info, budget[0])
                budget[0] -= len(raw)
                sub = _extract_bytes_internal(raw, name, internal_domains, depth=depth + 1, budget=budget)
            except Exception as exc:
                bad.append(_unscannable(name, _reason(exc)))
                continue
            labels.append(sub.sensitivity_label)
            nested_bad.extend(sub.unscannable)
            if sub.text.strip():
                texts.append(f"[Arşiv: {name}]\n{sub.text.strip()}")
    return ExtractedDocument(filename=filename, channel=Channel.FILE, text="\n\n".join(texts + bad),
                             sensitivity_label=_strictest_label(labels),
                             unscannable=tuple(bad) + tuple(nested_bad))


def _extract_bytes_internal(data: bytes, filename: str,
                            internal_domains: tuple[str, ...],
                            depth: int = 0, budget: list[int] | None = None) -> ExtractedDocument:
    _check_input_size(data, filename)
    budget = budget if budget is not None else [MAX_ARCHIVE_UNCOMPRESSED_BYTES]
    ext = Path(filename).suffix.lower()
    if ext == ".eml":
        return _extract_eml(data, filename, internal_domains, depth=depth, budget=budget)
    if ext == ".zip" or ext in OFFICE_EXTENSIONS or ext == ".pdf":
        extractor = {".docx": _extract_docx, ".xlsx": _extract_xlsx, ".pptx": _extract_pptx,
                     ".docm": _extract_docx, ".xlsm": _extract_xlsx, ".pptm": _extract_pptx,
                     ".pdf": _extract_pdf,
                     ".zip": lambda d, f: _extract_zip(d, f, internal_domains, depth, budget)}[ext]
        try:
            return extractor(data, filename)
        except (_Unscannable, zipfile.BadZipFile, ET.ParseError) as exc:
            if depth:  # inside a mail/zip: the caller writes the marker
                raise
            # Corrupt or encrypted top-level file: decided on (unscannable), not a 500.
            marker = _unscannable(filename, _reason(exc))
            return ExtractedDocument(filename=filename, channel=Channel.FILE, text=marker, unscannable=(marker,))
    if ext in IMAGE_EXTENSIONS:
        return _extract_image_ocr(data, filename)
    if ext in OPAQUE_EXTENSIONS:
        marker = _unscannable(filename, "açılamayan biçim")
        return ExtractedDocument(filename=filename, channel=Channel.FILE, text=marker, unscannable=(marker,))
    text = data.decode("utf-8", errors="replace")
    channel = Channel.CODE if ext in CODE_EXTENSIONS else Channel.FILE
    if ext not in CODE_EXTENSIONS and ext not in TEXT_EXTENSIONS:
        channel = Channel.FILE
    return ExtractedDocument(filename=filename, channel=channel, text=text)


def extract_bytes(data: bytes, filename: str,
                  internal_domains: tuple[str, ...] = ("dlpilot.example", "kurum.local")) -> ExtractedDocument:
    return _extract_bytes_internal(data, filename, internal_domains=internal_domains, depth=0)


def extract_file(path: str | Path,
                 internal_domains: tuple[str, ...] = ("dlpilot.example", "kurum.local")) -> ExtractedDocument:
    file_path = Path(path)
    return extract_bytes(file_path.read_bytes(), file_path.name, internal_domains=internal_domains)
