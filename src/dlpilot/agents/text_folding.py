"""One canonical form for disguised text: used by the injection rules and the Turkish classifier.

``fold`` undoes the disguises that keep a sentence readable for a person or a
language model but change its characters: invisible characters, look-alike
letters, combining marks, letters written one by one, digits and signs in place
of letters. It is for matching only; findings are never located on folded text.
"""
from __future__ import annotations

import re
import unicodedata

# Cyrillic/Greek letters that look Latin ("іgnоre" written with Cyrillic і/о).
_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j",
    "ѕ": "s", "ԁ": "d", "ɡ": "g", "һ": "h", "ӏ": "l", "к": "k", "м": "m", "т": "t", "в": "b",
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "Х": "X", "У": "Y", "І": "I", "Ј": "J", "Ѕ": "S",
    "α": "a", "ο": "o", "ρ": "p", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "τ": "t", "υ": "u",
    "Α": "A", "Β": "B", "Ε": "E", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O", "Ρ": "P", "Τ": "T",
})
# Not in Unicode category Cf, yet nothing is drawn for them.
_BLANK = {"\u034f", "\u115f", "\u1160", "\u17b4", "\u17b5", "\u3164", "\uffa0"}
_LEET_MAP = str.maketrans({"4": "a", "3": "e", "1": "i", "0": "o", "5": "s", "7": "t", "@": "a", "$": "s"})
# Only words that mix letters and leet digits ("1gn0re"), never plain numbers.
_LEET_WORD = re.compile(r"(?=[\w@$]*[A-Za-zçğıöşüÇĞİÖŞÜ])(?=[\w@$]*[0134578@$])[\w@$]{3,}")
# "t a l i m a t", "t.a.l.i.m.a.t", "t-a-l-i-m-a-t": at least five single letters, one separator
# throughout. Two or more blanks (or a slash) end a word.
_SPELLED = re.compile(r"(?<![^\W_])[^\W\d_](?:([ .\-_*|·])[^\W\d_])(?:\1[^\W\d_]){3,}(?![^\W_])")
# Shorter runs ("y o k") are joined only next to a long one, so "A B C" lists stay as they are.
_SPELLED_SHORT = re.compile(r"(?<![^\W_])[^\W\d_](?:([ .\-_*|·])[^\W\d_])(?:\1[^\W\d_])+(?![^\W_])")
_SPACE = re.compile(r"\s+")
_TR_LOWER = str.maketrans({"İ": "i", "I": "ı"})
_TR_ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def fold_confusables(text: str) -> str:
    return text.translate(_CONFUSABLES)


def drop_invisible(text: str) -> str:
    """Compatibility form without zero-width characters and stray combining marks."""
    kept = "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch not in _BLANK)
    composed = unicodedata.normalize("NFKC", kept)
    return "".join(ch for ch in composed if unicodedata.category(ch) != "Mn")


def unleet(text: str) -> str:
    return _LEET_WORD.sub(lambda m: m.group(0).translate(_LEET_MAP), text)


def join_spelled(text: str) -> str:
    """"t a l i m a t" -> "talimat"."""
    pattern = _SPELLED_SHORT if _SPELLED.search(text) else _SPELLED
    return pattern.sub(lambda m: m.group(0).replace(m.group(1), ""), text)


def fold(text: str) -> str:
    """Lower case, Turkish letters as ASCII, disguises undone, blanks collapsed."""
    text = join_spelled(unleet(fold_confusables(drop_invisible(text))))
    return _SPACE.sub(" ", text.translate(_TR_LOWER).lower().translate(_TR_ASCII)).strip()
