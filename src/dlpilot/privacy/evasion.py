"""De-obfuscation views: catch identifiers and keys hidden by simple encodings.

Attackers rarely paste a card number as is; they hex it, percent-encode it,
write it in full-width or Arabic-Indic digits, put a slash between every
digit, turn it backwards, ROT13 it or spell it out ("bir sıfır sıfır ...").
Each *view* below rewrites the text once, keeps a map back to the original
offsets, and is scanned with the checksum/secret rules only. A finding in a
view is reported on the original span, so the masker hides the obfuscated
form as a whole.

Views are built only when their trigger is present, and the reversed/ROT13
views keep checksum-validated identifiers and provider keys only (no generic
high-entropy rule), so ordinary text does not gain false positives.

Known limits: a value split into halves far apart in the text, compression
other than gzip, and custom ciphers are not reconstructed.
"""
from __future__ import annotations

import base64
import binascii
import codecs
from dataclasses import replace
import html
import re
import unicodedata
import zlib

from ..baselines.regex_dlp import find_spans
from .finding import Finding
from .secrets import scan_secrets
from .turkish_kvkk import scan_turkish_identifiers

VIEW_TYPES = frozenset({"TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET", "TR_PASSPORT", "TR_VKN"})
CHECKSUM_TYPES = frozenset({"TCKN", "TR_IBAN", "CREDIT_CARD", "TR_VKN"})
_GENERIC_SECRET = ("generic", "high-entropy")
_MAX_VIEW_CHARS = 200_000
_MAX_BLOBS = 64


class View:
    """Rewritten text plus, per output character, the source span it came from."""

    __slots__ = ("text", "starts", "ends", "label")

    def __init__(self, text: str, starts: list[int], ends: list[int], label: str):
        self.text, self.starts, self.ends, self.label = text, starts, ends, label

    def map(self, finding: Finding, **changes) -> Finding | None:
        if finding.end <= finding.start or finding.end > len(self.starts):
            return None
        first, last = finding.start, finding.end - 1  # reversed views run backwards
        return replace(finding, start=min(self.starts[first], self.starts[last]),
                       end=max(self.ends[first], self.ends[last]), **changes)


def substitute(text: str, subs: list[tuple[int, int, str]], label: str) -> View | None:
    """Apply non-overlapping (start, end, replacement) edits; None if nothing changes."""
    if not subs:
        return None
    out, starts, ends, cursor = [], [], [], 0
    for start, end, repl in sorted(subs, key=lambda s: (s[0], -s[1])):
        if start < cursor:
            continue  # overlapping edit: the earlier one wins
        for i in range(cursor, start):
            out.append(text[i])
            starts.append(i)
            ends.append(i + 1)
        for ch in repl:
            out.append(ch)
            starts.append(start)
            ends.append(end)
        cursor = end
    for i in range(cursor, len(text)):
        out.append(text[i])
        starts.append(i)
        ends.append(i + 1)
    return View("".join(out), starts, ends, label)


def _printable(decoded: str) -> bool:
    return bool(decoded) and sum(c.isprintable() or c in "\r\n\t" for c in decoded) / len(decoded) >= 0.9


def _bytes_text(raw: bytes) -> str | None:
    if raw[:2] == b"\x1f\x8b":  # gzip
        try:
            raw = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw, 65_536)
        except zlib.error:
            return None
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return decoded if _printable(decoded) else None


# ---- 1. character normalisation -------------------------------------------

_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "с": "c", "р": "p", "і": "i", "х": "x", "у": "y", "к": "k",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "Х": "X", "Ι": "I", "Ο": "O", "Α": "A", "Β": "B", "Ε": "E", "Κ": "K", "Τ": "T",
})
# "lOOOOOOOl46": letters standing in for digits inside a long number.
_LETTER_DIGITS = re.compile(r"(?<![A-Za-z0-9])(?:TR)?(?=[0-9OoIl|]*\d[0-9OoIl|]*\d)[0-9OoIl|]{10,}(?![A-Za-z0-9])")
_LETTER_MAP = {"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"}


def normalise_view(text: str) -> View | None:
    subs = []
    if not text.isascii():
        for i, ch in enumerate(text):
            if ch.isascii():
                continue
            new = ch.translate(_CONFUSABLES)
            if new == ch:
                if ch.isdecimal():
                    new = str(unicodedata.decimal(ch))
                else:
                    folded = unicodedata.normalize("NFKC", ch)
                    if len(folded) == 1 and folded.isascii():
                        new = folded
            if new != ch:
                subs.append((i, i + 1, new))
    for match in _LETTER_DIGITS.finditer(text):
        base = match.start() + (2 if match.group(0).startswith("TR") else 0)
        for i in range(base, match.end()):
            if text[i] in _LETTER_MAP:
                subs.append((i, i + 1, _LETTER_MAP[text[i]]))
    return substitute(text, subs, "normalised")


# ---- 2. encodings -----------------------------------------------------------

_ESCAPE = re.compile(
    r"%([0-9A-Fa-f]{2})|\\x([0-9A-Fa-f]{2})|\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})"
    r"|&#(\d{1,7});|&#[xX]([0-9A-Fa-f]{1,6});|&([A-Za-z]{2,8});"
)
_HEX_PAIRS = re.compile(r"(?<![0-9A-Za-z])(?:(?:0[xX])?[0-9A-Fa-f]{2}(?:[ ,:\-]{1,2}|$)){6,}")
_HEX_BARE = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{12,}(?![0-9A-Za-z])")
_BASE32 = re.compile(r"(?<![A-Za-z0-9])[A-Z2-7]{16,}={0,6}(?![A-Za-z0-9=])")
_B64_ANY = re.compile(r"(?<![A-Za-z0-9+/\-_])[A-Za-z0-9+/\-_]{12,}={0,2}(?![A-Za-z0-9+/=\-_])")
# MIME-wrapped base64: several full lines of the alphabet.
# The lookbehind keeps this linear: without it every position of a long run re-scans to the end.
_B64_WRAPPED = re.compile(r"(?<![A-Za-z0-9+/])(?:[A-Za-z0-9+/]{16,}\r?\n){1,}[A-Za-z0-9+/]{4,}={0,2}")


def _escape_char(match: re.Match) -> str | None:
    pct, hx, u4, u8, dec, hexent, name = match.groups()
    if name is not None:
        value = html.unescape(match.group(0))
        return value if value != match.group(0) else None
    code = int(next(v for v in (pct, hx, u4, u8, dec, hexent) if v is not None),
               10 if dec is not None else 16)
    if (pct is not None or hx is not None) and code >= 0x80:
        return None  # a UTF-8 byte: joined with its neighbours in decode_view
    try:
        return chr(code)
    except (ValueError, OverflowError):
        return None


def _b64_text(token: str) -> str | None:
    token = re.sub(r"\s+", "", token).rstrip("=")
    if len(token) % 4 == 1:
        return None
    alt = b"-_" if ("-" in token or "_" in token) else None
    if alt and ("+" in token or "/" in token):
        return None
    try:
        raw = base64.b64decode(token + "=" * (-len(token) % 4), altchars=alt, validate=True)
    except (ValueError, binascii.Error):
        return None
    return _bytes_text(raw)


def _utf8_complete(pending: list[re.Match]) -> bool:
    lead = int(pending[0].group(1) or pending[0].group(2), 16)
    need = 2 if lead >> 5 == 0b110 else 3 if lead >> 4 == 0b1110 else 4 if lead >> 3 == 0b11110 else 1
    return len(pending) >= need


def decode_view(text: str) -> View | None:
    """Percent/HTML/\\x/\\u escapes, hex, base32, base64url, wrapped base64, gzip."""
    subs: list[tuple[int, int, str]] = []
    escapes = 0
    pending: list[re.Match] = []  # consecutive %C4%B1 / \\xc4\\xb1 bytes of one UTF-8 character

    def flush() -> None:
        try:
            char = bytes(int(m.group(1) or m.group(2), 16) for m in pending).decode("utf-8")
        except UnicodeDecodeError:
            char = ""
        if len(char) == 1:
            subs.append((pending[0].start(), pending[-1].end(), char))
        pending.clear()

    for match in _ESCAPE.finditer(text):
        is_byte = match.group(1) or match.group(2)
        if pending and (not is_byte or match.start() != pending[-1].end()):
            flush()
        if is_byte and int(is_byte, 16) >= 0x80:
            pending.append(match)
            escapes += 1
            if len(pending) == 4 or _utf8_complete(pending):
                flush()
            continue
        char = _escape_char(match)
        if char is not None:
            subs.append((match.start(), match.end(), char))
            escapes += 1
    if pending:
        flush()
    if escapes < 4:
        subs = []  # a stray "%20" or "&amp;" is not an encoding attempt
    blobs = 0
    for pattern, decoder in (
        (_HEX_PAIRS, lambda t: _bytes_text(bytes.fromhex(re.sub(r"0[xX]|[^0-9A-Fa-f]", "", t)))),
        (_HEX_BARE, lambda t: _bytes_text(bytes.fromhex(t)) if len(t) % 2 == 0 else None),
        (_BASE32, _b32_text),
        (_B64_WRAPPED, _b64_text),
        (_B64_ANY, _b64_text),
    ):
        for match in pattern.finditer(text):
            if blobs >= _MAX_BLOBS:
                break
            try:
                decoded = decoder(match.group(0).rstrip(" ,:-"))
            except ValueError:
                decoded = None
            if decoded:
                blobs += 1
                end = match.start() + len(match.group(0).rstrip(" ,:-"))
                subs.append((match.start(), end, decoded))
    return substitute(text, subs, "decoded")


def _b32_text(token: str) -> str | None:
    token = token.rstrip("=")
    try:
        raw = base64.b32decode(token + "=" * (-len(token) % 8))
    except (ValueError, binascii.Error):
        return None
    return _bytes_text(raw)


# ---- 3. separators and spelled-out digits -----------------------------------

_W_TR = r"[a-zçğıöşü]*"
_SEP = r"[\s\-./_:*·\\]"  # no "|": table cells are not a split value
# Short chunks (<=4 chars) joined by the *same* separator: "1/0/0/0...",
# "5555-5555-...", one character per line, a key cut into 4-char lines.
# A single space can itself be a chunk when every character was split ("T/R/3/3/ /0/0").
_CHUNK = r"(?:[\w\-]{1,4}| )"
_CHUNK_RUN = re.compile(r"(?<![\w])(?:TR)?[\w\-]{1,4}(?P<sep>" + _SEP + r"{1,3})" + _CHUNK +
                        r"(?:(?P=sep)" + _CHUNK + r"){3,}(?![\w])")
_DIGIT_SPACE = re.compile(r"(?<=\d) (?=[A-Za-z0-9_\-])")
_WORDS = {
    "sıfır": "0", "sifir": "0", "bir": "1", "iki": "2", "üç": "3", "uc": "3", "dört": "4", "dort": "4",
    "beş": "5", "bes": "5", "altı": "6", "alti": "6", "yedi": "7", "sekiz": "8", "dokuz": "9",
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
_WORD = "(?:" + "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True)) + r"|\d)"
_WORD_RUN = re.compile(r"(?<!\w)" + _WORD + r"(?:[\s,\-]+" + _WORD + r"(?!\w)){9,}", re.IGNORECASE)
_WORD_ONE = re.compile(_WORD + r"(?!\w)", re.IGNORECASE)


def squeeze_view(text: str) -> View | None:
    subs = []
    for match in _CHUNK_RUN.finditer(text):
        sep = match.group("sep")
        for piece in re.finditer(re.escape(sep), match.group(0)):
            subs.append((match.start() + piece.start(), match.start() + piece.end(), ""))
    return substitute(text, subs, "squeezed")


def digit_space_view(text: str) -> View | None:
    """"AKIAIOSFODNN7 EXAMPLQ": a space typed after each digit inside a key."""
    subs = [(m.start(), m.end(), "") for m in _DIGIT_SPACE.finditer(text)]
    return substitute(text, subs, "digit_space")


def _fold_word(word: str) -> str:
    """Lower-case a Turkish number word ("İKİ".lower() keeps a combining dot)."""
    return word.lower().replace("\u0307", "")


# "yüz yirmi üç, dört yüz elli altı ...": an identifier read out in groups.
_TENS = {
    "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "kirk": 40, "elli": 50, "altmış": 60, "altmis": 60,
    "yetmiş": 70, "yetmis": 70, "seksen": 80, "doksan": 90,
}
_TR_UNITS = {
    "sıfır": 0, "sifir": 0, "bir": 1, "iki": 2, "üç": 3, "uc": 3, "dört": 4, "dort": 4, "beş": 5, "bes": 5,
    "altı": 6, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
}
_GROUP_WORD = "(?:" + "|".join(sorted((*_TENS, *_TR_UNITS, "yüz", "yuz"), key=len, reverse=True)) + ")"
_GROUP_RUN = re.compile(r"(?<!\w)" + _GROUP_WORD + r"(?:[\s,.;/\-]{1,3}" + _GROUP_WORD + r"(?!\w)){4,}", re.IGNORECASE)
_GROUP_ONE = re.compile(_GROUP_WORD + r"(?!\w)", re.IGNORECASE)


def _number_groups(run: str) -> list[tuple[int, int, str]]:
    """(start, end, digits) of each number in a run of Turkish number words.

    Words join while they still build one number below a thousand ("dört yüz
    elli altı"); punctuation, a zero or a word that cannot continue it starts
    the next one, so "sıfır kırk altı" stays "0" + "46".
    """
    out: list[tuple[int, int, str]] = []
    value, level, start, end = 0, 0, -1, 0  # level: smallest place still filled (3 hundreds, 2 tens, 1 units)

    def flush() -> None:
        if start >= 0:
            out.append((start, end, str(value)))

    for match in _GROUP_ONE.finditer(run):
        word = _fold_word(match.group(0))
        broken = start >= 0 and bool(run[end:match.start()].strip())
        if word in ("yüz", "yuz"):
            if start >= 0 and not broken and level == 1 and 2 <= value <= 9:
                value, level, end = value * 100, 3, match.end()  # "dört yüz"
                continue
            place, amount = 3, 100
        elif word in _TENS:
            place, amount = 2, _TENS[word]
        else:
            place, amount = 1, _TR_UNITS[word]
        if start >= 0 and not broken and amount and value and place < level:
            value, level, end = value + amount, place, match.end()
            continue
        flush()
        value, level, start, end = amount, place, match.start(), match.end()
    flush()
    return out


def number_groups_view(text: str) -> View | None:
    subs = []
    for run in _GROUP_RUN.finditer(text):
        groups = _number_groups(run.group(0))
        if all(len(digits) == 1 for *_, digits in groups):
            continue  # digit by digit: number_words_view
        cursor = run.start()
        for start, end, digits in groups:
            subs.append((cursor, run.start() + start, ""))
            subs.append((run.start() + start, run.start() + end, digits))
            cursor = run.start() + end
    return substitute(text, [s for s in subs if s[0] < s[1]], "number_groups")


def number_words_view(text: str) -> View | None:
    subs = []
    for run in _WORD_RUN.finditer(text):
        words = list(_WORD_ONE.finditer(run.group(0)))
        if sum(not w.group(0).isdigit() for w in words) < 5:
            continue  # mostly plain digits: other views handle it
        cursor = run.start()
        for word in words:
            start, end = run.start() + word.start(), run.start() + word.end()
            subs.append((cursor, start, ""))  # separators between digits
            subs.append((start, end, _WORDS.get(_fold_word(word.group(0)), word.group(0))))
            cursor = end
    return substitute(text, [s for s in subs if s[0] < s[1]], "number_words")


# ---- 4. reversed and ROT13 --------------------------------------------------

# A bare number read backwards passes the Luhn check one time in ten, so a
# reversed card/TCKN/VKN is only accepted when the text says it is reversed
# ("tersten oku") or the whole message is backwards (more common words read
# right to left). Reversed IBANs ("...62RT") and provider keys need no cue.
_REVERSE_CUE = re.compile(r"\b(?:ters(?:ten|ine)?|sondan\s+başa|reverse[ds]?|backwards?)\b", re.IGNORECASE)
_COMMON = re.compile(r"(?<!\w)(?:ve|bir|bu|için|ile|olarak|numarası|numaram|kart|hesap|the|and|for|is|my|number)(?!\w)",
                     re.IGNORECASE)
_DIGIT_ONLY = frozenset({"TCKN", "CREDIT_CARD", "TR_VKN"})


def _reversed_keep(text: str):
    read_back, read_fwd = len(_COMMON.findall(text[::-1])), len(_COMMON.findall(text))
    backwards = read_back >= 1 and read_back > read_fwd
    cued = bool(_REVERSE_CUE.search(text)) or backwards

    def keep(finding: Finding) -> bool:
        return _strict(finding) and (cued or finding.entity_type not in _DIGIT_ONLY)
    return keep


def reversed_view(text: str) -> View:
    n = len(text)
    return View(text[::-1], [n - 1 - i for i in range(n)], [n - i for i in range(n)], "reversed")


def rot13_view(text: str) -> View:
    n = len(text)
    return View(codecs.encode(text, "rot13"), list(range(n)), list(range(1, n + 1)), "rot13")


# ---- scanning ------------------------------------------------------------------

def light_scan(text: str) -> list[Finding]:
    """Checksum identifiers and keys only (no NER, no context words needed)."""
    out = [Finding(entity_type=k, start=s, end=e, score=sc, source="regex")
           for k, s, e, sc in find_spans(text) if k in VIEW_TYPES]
    out.extend(Finding(entity_type="SECRET", start=i.start, end=i.end, score=i.confidence,
                       source="secret_scanner", rule_id=i.rule_id) for i in scan_secrets(text))
    out.extend(f for f in scan_turkish_identifiers(text) if f.entity_type in VIEW_TYPES)
    return out


def _strict(finding: Finding) -> bool:
    if finding.entity_type == "SECRET":
        rule = finding.rule_id or ""
        # keyword-anchored "password=..." stays; bare high-entropy strings do not
        return rule.startswith("generic-password") or not rule.startswith(_GENERIC_SECRET)
    return finding.entity_type in CHECKSUM_TYPES


def view_findings(text: str, deep_scan=None) -> list[Finding]:
    """Findings from every triggered view, mapped back to ``text``.

    ``deep_scan`` (the full detector) is used on the decoded view so that a
    value encoded twice (hex of base64...) is still followed one level down.
    """
    if not text or len(text) > _MAX_VIEW_CHARS:
        return []
    out: list[Finding] = []

    def add(view: View | None, findings, keep, score_cap: float) -> None:
        if view is None:
            return
        for f in findings(view.text):
            if f.entity_type in VIEW_TYPES and keep(f):
                mapped = view.map(f, score=min(f.score, score_cap),
                                  source=f"{f.source}+{view.label}", context=view.label)
                if mapped is not None:
                    out.append(mapped)

    decoded = decode_view(text)
    if decoded is not None:
        scan = deep_scan or light_scan
        add(decoded, scan, lambda f: True, 0.8)
    add(normalise_view(text), light_scan, lambda f: True, 0.8)  # homoglyphs are a signal by themselves
    add(squeeze_view(text), light_scan, _strict, 0.8)
    add(number_words_view(text), light_scan, _strict, 0.75)
    # Numbers read in groups join into long digit runs, and one run in ten passes
    # the Luhn check: a card is accepted only when the message names a card.
    names_card = bool(_TYPE_CUE["CREDIT_CARD"].search(text))
    add(number_groups_view(text), light_scan,
        lambda f: f.entity_type in ("TCKN", "TR_IBAN") or (f.entity_type == "CREDIT_CARD" and names_card), 0.75)
    add(digit_space_view(text), light_scan, lambda f: f.entity_type == "SECRET" and _strict(f), 0.8)
    if any(ch.isdigit() for ch in text) or "_" in text or "-" in text:
        add(reversed_view(text), light_scan, _reversed_keep(text), 0.6)
    if len(text) <= 50_000 and re.search(r"[A-Za-z]{3}", text):
        add(rot13_view(text), light_scan, _strict, 0.6)
    out.extend(split_value_findings(text))
    return out


# ---- 5. a value cut into pieces inside one message ----------------------------

# "TC kimlik numaramın ilk 6 hanesi 100000, son 5 hanesi 00146" / "IBAN'ın ilk kısmı
# TR33 0006 1005, devamı 1978 6457 8413 26". Only tried when the message names the
# type *and* says it is in parts, so ordinary numbers are never glued together.
_SPLIT_CUE = re.compile(r"(?<![\wçğıöşü])(?:ilk|son|devam" + _W_TR + r"|kalan" + _W_TR + r"|parça" + _W_TR
                        + r"|kısım|kısmı|bölüm" + _W_TR + r"|hane" + _W_TR + r"|baş(?:ı|taki)|first|last|rest"
                        + r"|part\s*\d|remaining)(?![\wçğıöşü])", re.I)
_TYPE_CUE = {
    "TCKN": re.compile(r"(?i:tc\b|t\.c\.|tckn|kimlik|vatandaşlık|national\s+id)"),
    "CREDIT_CARD": re.compile(r"(?i:kart|card|visa|mastercard)"),
    "TR_IBAN": re.compile(r"(?i:iban)"),
}
_COUNT_AFTER = re.compile(r"\s*(?:hane|digit|karakter|rakam|haneli)", re.I)
_FRAGMENT = re.compile(r"(?<![\w])(TR)?(\d[\d ]{0,30}\d|\d)(?![\w])", re.I)


def split_value_findings(text: str) -> list[Finding]:
    from ..validators import luhn_ok, valid_iban_tr, valid_tckn

    if len(text) > 20_000 or not _SPLIT_CUE.search(text):
        return []
    kinds = [k for k, cue in _TYPE_CUE.items() if cue.search(text)]
    if not kinds:
        return []
    # "ilk 8 hanesi": a count, not a piece of the value
    frags = [(m.start(), m.end(), (m.group(1) or "").upper(), re.sub(r"\D", "", m.group(2)))
             for m in _FRAGMENT.finditer(text)
             if not _COUNT_AFTER.match(text, m.end())][:60]
    out: list[Finding] = []
    for i in range(len(frags)):
        for j in range(i + 1, min(i + 3, len(frags))):  # two or three consecutive pieces
            pieces = frags[i:j + 1]
            if pieces[-1][0] - pieces[0][1] > 160:
                break
            digits = "".join(p[3] for p in pieces)
            found = None
            if "TCKN" in kinds and len(digits) == 11 and valid_tckn(digits):
                found = "TCKN"
            elif "CREDIT_CARD" in kinds and 13 <= len(digits) <= 19 and luhn_ok(digits):
                found = "CREDIT_CARD"
            elif "TR_IBAN" in kinds and pieces[0][2] == "TR" and len(digits) == 24 and valid_iban_tr("TR" + digits):
                found = "TR_IBAN"
            # the type is named before the first piece, and a "first/rest" word precedes
            # each piece after the first
            if found and not (_TYPE_CUE[found].search(text, max(0, pieces[0][0] - 80), pieces[0][0])
                              and all(_SPLIT_CUE.search(text, prev[1], cur[0])
                                      for prev, cur in zip(pieces, pieces[1:]))):
                found = None
            if found:
                out.extend(Finding(entity_type=found, start=p[0], end=p[1], score=0.7,
                                   source="regex+split", rule_id="split-value", context="split")
                           for p in pieces)
    return out
