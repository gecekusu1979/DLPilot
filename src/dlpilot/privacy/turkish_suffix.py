"""Turkish case-suffix repair after masking or restoring.

Turkish attaches case suffixes to proper nouns with an apostrophe, and the
suffix follows the *pronunciation* of the word before it: vowel harmony
("Ahmet'e" / "Yılmaz'a"), buffer consonants ("Ayşe'ye", "Ali'nin") and
consonant assimilation ("Kurt'tan"). When a value is swapped for a
placeholder, a label or (after an LLM rewrite) back to the original, the
suffix written for the old word is often wrong: an LLM that sees
"<PERSON_1>'e" produces "Yılmaz'e" after restore. ``harmonize_suffix``
rewrites the suffix for the new word; unknown suffixes are kept as they are.
"""
from __future__ import annotations

import re


BACK_VOWELS = "aıou"
FRONT_VOWELS = "eiöü"
VOWELS = BACK_VOWELS + FRONT_VOWELS + "âîû"
VOICELESS = "fstkçşhp"

_ONES = ["sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
_LETTER_NAMES = {
    "a": "a", "b": "be", "c": "ce", "ç": "çe", "d": "de", "e": "e", "f": "fe", "g": "ge",
    "ğ": "yumuşak ge", "h": "he", "ı": "ı", "i": "i", "j": "je", "k": "ke", "l": "le",
    "m": "me", "n": "ne", "o": "o", "ö": "ö", "p": "pe", "q": "kü", "r": "re", "s": "se",
    "ş": "şe", "t": "te", "u": "u", "ü": "ü", "v": "ve", "w": "ve", "x": "iks", "y": "ye",
    "z": "ze",
}

# Words whose final syllable takes front suffixes despite a back vowel.
_FRONT_EXCEPTIONS = frozenset({
    "kemal", "celal", "cemal", "hilal", "iclal", "meral", "kemal", "nihal", "cemil", "bilal",
    "saat", "harf", "rol", "gol", "alkol", "petrol", "sual", "hayal", "kontrol", "protokol", "vakit",
})

# (case, regex over the lower-cased suffix)
_CASES = (
    ("gen", re.compile(r"n?[ıiuü]n")),
    ("acc", re.compile(r"y?[ıiuü]")),
    ("dat", re.compile(r"y?[ae]")),
    ("loc", re.compile(r"[dt][ae](ki)?")),
    ("abl", re.compile(r"[dt][ae]n")),
    ("ins", re.compile(r"y?l[ae]")),
    ("plu", re.compile(r"l[ae]r")),
)

SUFFIX_RE = re.compile(r"(['’])([a-zçğıöşü]{1,6})(?![a-zçğıöşüA-ZÇĞİÖŞÜ0-9])")


def _lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def number_word(digits: str) -> str:
    """The spoken last word of a number: 146 -> 'altı', 1990 -> 'doksan'."""
    digits = re.sub(r"\D", "", digits)
    if not digits or not digits.strip("0"):
        return "sıfır"
    zeros = len(digits) - len(digits.rstrip("0"))
    last = int(digits.rstrip("0")[-1])
    if zeros == 0:
        return _ONES[last]
    if zeros == 1:
        return _TENS[last]
    if zeros == 2:
        return "yüz"
    if zeros <= 5:
        return "bin"
    if zeros <= 8:
        return "milyon"
    if zeros <= 11:
        return "milyar"
    return "trilyon"


def spoken_last_word(value: str) -> str:
    """Approximate how the last word of ``value`` is read aloud."""
    tokens = re.findall(r"[0-9]+|[A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû]+", value)
    if not tokens:
        return ""
    last = tokens[-1]
    if last.isdigit():
        return number_word(last)
    low = _lower(last)
    if not any(ch in VOWELS for ch in low) or (last.isupper() and len(last) <= 2):
        # Acronyms and vowel-less tokens are spelled out: "THY'ye", "tr'ye".
        return _LETTER_NAMES.get(low[-1], low[-1])
    return low


def harmonize_suffix(stem: str, suffix: str) -> str:
    """Return ``suffix`` rewritten to agree with the spoken form of ``stem``."""
    word = spoken_last_word(stem)
    low = _lower(suffix)
    if not word:
        return suffix
    case = next((name for name, rx in _CASES if rx.fullmatch(low)), None)
    if case is None:
        return suffix
    last_vowel = next((ch for ch in reversed(word) if ch in VOWELS), "e")
    if word in _FRONT_EXCEPTIONS:  # palatal l: "Kemal'e", "Hilal'in"
        last_vowel = "e"
    last_vowel = {"â": "a", "î": "i", "û": "u"}.get(last_vowel, last_vowel)
    back = last_vowel in BACK_VOWELS
    v2 = "a" if back else "e"
    v4 = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}[last_vowel]
    ends_vowel = word[-1] in VOWELS
    hard = word[-1] in VOICELESS
    if case == "gen":
        out = ("n" if ends_vowel else "") + v4 + "n"
    elif case == "acc":
        out = ("y" if ends_vowel else "") + v4
    elif case == "dat":
        out = ("y" if ends_vowel else "") + v2
    elif case in {"loc", "abl"}:
        out = ("t" if hard else "d") + v2 + ("n" if case == "abl" else "")
        if low.endswith("ki"):
            out += "ki"
    elif case == "ins":
        out = ("y" if ends_vowel else "") + "l" + v2
    else:
        out = "l" + v2 + "r"
    return out


def repair_after(text: str, pos: int, stem: str) -> tuple[str, int]:
    """If ``text[pos:]`` starts with an apostrophe suffix, re-harmonize it to ``stem``.

    Returns the (possibly changed) text and the length of the suffix span.
    """
    match = SUFFIX_RE.match(text, pos)
    if not match:
        return text, 0
    fixed = harmonize_suffix(stem, match.group(2))
    return text[:match.start(2)] + fixed + text[match.end(2):], len(match.group(1)) + len(fixed)
