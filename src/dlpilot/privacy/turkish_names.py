"""Turkish person-name detection.

Two local tiers, both optional-dependency free by default:

1. **Lexicon + suffix-aware matching** (always on). A capitalized first name
   from a curated list followed by a capitalized surname ("Ahmet Yılmaz'a"),
   or a first name next to an honorific ("Sayın Ayşe", "Mehmet Bey"). The
   English spaCy model used by Presidio misses most Turkish names or keeps
   only the first token; this closes that gap without a GPU or download.
2. **Transformer NER** (opt-in). Set ``DLPILOT_TR_NER_MODEL`` to a Hugging
   Face token-classification model such as
   ``akdeniz27/bert-base-turkish-cased-ner`` (MIT). It needs
   ``pip install -e ".[tr-ner]"`` and downloads the model on first use.

Findings carry no value; only offsets, a score and the matching rule.
"""
from __future__ import annotations

from functools import lru_cache
import os
import re
import warnings

from .finding import Finding


# Common Turkish given names (TÜİK most-given-name lists and general usage).
FIRST_NAMES = frozenset("""
abdullah abdulkadir adem adnan ahmet akın ali alper alp anıl arda arif aslı atakan atilla ayhan aylin ayşe ayşegül
aysel aysun aytaç ayten bahar bahri baran barış başak batuhan bayram behiye belgin belma berat berk berkay berke
betül beyza bilal bilge birol buket bülent burak burcu bünyamin büşra cafer can canan cansu cem cemal cemil cengiz
ceren cihan cumali çağatay çağla çağrı çiğdem damla davut defne demet deniz derya didem dilan dilek dilara doğan
duygu ebru ecem ece eda egemen ekin ekrem elif elçin emel emin emine emir emre engin enes erdal erdem eren ergün
erhan erkan esin esma esra eylül ezgi fadime fahri faruk fatih fatma fazıl feride ferhat fikret filiz fuat funda
furkan gamze gizem gökay gökhan gönül görkem gül gülay gülşen gülten güler gürkan güven hakan halil halime hamza
hande hasan hatice havva hayati hazal hilal hülya hüseyin ibrahim ilhan ilker ilknur irem ismail işıl kaan kader
kadir kamil kemal kenan kerem kübra kürşat leyla mahmut melek melike melis meltem meral merve mesut metin mehmet
mert mine murat musa mustafa necati nesrin neslihan nevin nihat nilay nilüfer nur nuray nurcan nuri oğuz oğuzhan
okan onur orhan osman ozan ömer özge özgür özlem pelin pınar rabia ramazan recep reşat rıza sabri sadık saadet
salih seda sedat selçuk selim selin sema semra serap serdar serkan sevda sevgi sevim sevil seyfi sibel simge sinan
songül suat sultan sude sümeyye şahin şebnem şenay şengül şerife şeyma şükrü taha tahir talha tamer tarık tayfun
tolga tuba tuğba tuğçe tuncay turgay turan tülay tülin ufuk uğur ulaş umut ümit ünal vedat volkan yağmur yakup
yasemin yasin yavuz yeliz yıldız yiğit yunus yusuf yücel zafer zehra zekiye zeynep ziya
""".split())

# Common Turkish surnames.
SURNAMES = frozenset("""
acar akbulut akça akdeniz akgül akın akkaya akkuş aksoy aktaş aktürk akyol akyüz alkan altun altıntaş arslan aslan
avcı aydemir aydın aydoğan ayhan baş başaran bayram bayrak bulut bozkurt cömert coşkun çakır çakmak çalışkan çelik
çetin çiftçi demir demirci demirel doğan doğru duman durmaz duran ekinci er erdem erdoğan eren erol ertürk eser
gök gökçe güler gültekin gümüş gündoğdu güneş güngör günay güven inan ince işık kahraman kalkan kara karaca karadağ
karakaya karakuş karataş kaya kaplan keskin kılıç kılınç koç korkmaz koyuncu köse kurt kuş kutlu metin oral oruç
öz özbek özcan özdemir özer özgür özkan öztürk polat sarı sevim sezer soylu sönmez şahin şen şimşek taş taşkın
tekin temiz tok toprak tunç turan tuncer türk uçar uysal uzun ünal ünlü yalçın yaman yavuz yazıcı yıldırım yıldız
yılmaz yiğit yücel yüksel yurt zengin
""".split())

HONORIFICS_AFTER = frozenset({"bey", "hanım", "hanim", "beyefendi", "hanımefendi"})
HONORIFICS_BEFORE = frozenset({
    "sayın", "sn.", "sn", "dr.", "dr", "av.", "av", "prof.", "prof", "doç.", "doç",
    "uzm.", "uzm", "op.", "op",
})

# Capitalized words that look like names but are titles, units or greetings.
_NOT_SURNAME = frozenset({
    "bey", "hanım", "beyefendi", "hanımefendi", "konu", "merhaba", "selam", "ekibi", "ekip",
    "müdürü", "müdür", "direktörü", "yönetimi", "birimi", "departmanı", "şube", "şubesi",
    "hukuk", "finans", "insan", "kaynakları", "satış", "satın", "lojistik", "bilgi",
    "teknolojileri", "güvenlik", "operasyon", "operasyonları", "planlama", "pazarlama",
    # Places, organisations and things named after people ("Barış Sokak",
    # "Bahar Kampanyası", "Selin Projesi", "Deniz Holding").
    "sokak", "sokağı", "cadde", "caddesi", "bulvarı", "mahallesi", "apartmanı", "sitesi",
    "kampanya", "kampanyası", "proje", "projesi", "programı", "modülü", "ürünü", "markası",
    "holding", "şirketi", "grubu", "vakfı", "derneği", "hastanesi", "okulu", "koleji",
    "üniversitesi", "otel", "oteli", "kafe", "restoran", "eczanesi", "market", "marketi",
    "ticaret", "sanayi", "a.ş.", "ltd.", "limited", "lojistik", "yazılım", "danışmanlık",
    "inşaat", "enerji", "tekstil", "gıda", "turizm", "dönemi", "toplantısı", "raporu",
})

ALL_NAMES = FIRST_NAMES | SURNAMES
_TR_WORD = r"[A-ZÇĞİÖŞÜ][a-zçğıöşü]+"
# Apostrophe + Turkish case suffix: "Ahmet'in", "Yılmaz'a", "Ayşe’ye".
_SUFFIX = r"(?:['’][a-zçğıöşü]{1,6})?"
_TOKEN = re.compile(rf"(?<![\wÇĞİÖŞÜçğıöşü'’])({_TR_WORD}){_SUFFIX}")
_ANY_WORD = re.compile(r"\S+")


def _fold(word: str) -> str:
    return word.replace("İ", "i").replace("I", "ı").lower()


def fold_name(word: str) -> str:
    """Turkish case fold without the apostrophe suffix: "Ahmet'in" -> "ahmet"."""
    return _fold(re.split(r"['’]", word, maxsplit=1)[0])


def scan_lexicon_names(text: str) -> list[Finding]:
    if not text:
        return []
    # Every whitespace-separated word, with its capitalized-name parse if any.
    words = []  # (start, end, folded, is_capitalized_name_token, ends_with_punct)
    for m in _ANY_WORD.finditer(text):
        raw = m.group(0)
        ends_punct = raw[-1:] in ".,;:!?)]}\""
        tok = _TOKEN.fullmatch(raw.rstrip(".,;:!?)\"")) if raw[:1].isupper() else None
        if tok is not None:
            stem = tok.group(1)
            words.append((m.start(), m.start() + len(stem), _fold(stem), True, ends_punct))
        else:
            words.append((m.start(), m.end(), _fold(raw.strip(".,;:!?()\"")), False, ends_punct))

    findings: list[Finding] = []
    i = 0
    while i < len(words):
        start, end, low, is_cap, _ = words[i]
        if not is_cap or low not in FIRST_NAMES:
            i += 1
            continue

        def cap_at(k: int) -> bool:
            # A name never spans a sentence/list boundary ("Ayşe. Yarın", "Ahmet, Mehmet").
            return (k < len(words) and words[k][3] and not words[k - 1][4]
                    and "\n" not in text[words[k - 1][1]:words[k][0]])

        name_len = 1
        if cap_at(i + 1) and words[i + 1][2] in FIRST_NAMES and cap_at(i + 2) and words[i + 2][2] not in _NOT_SURNAME:
            name_len = 3  # "Ayşe Nur Kaya"
        elif cap_at(i + 1) and words[i + 1][2] not in _NOT_SURNAME:
            name_len = 2
        prev_word = words[i - 1][2] if i > 0 else ""
        honorific_before = prev_word in HONORIFICS_BEFORE
        honorific_after = (i + name_len < len(words) and words[i + name_len][2] in HONORIFICS_AFTER)
        if name_len == 1 and not (honorific_before or honorific_after):
            i += 1
            continue
        last = words[i + name_len - 1]
        surname_known = name_len >= 2 and last[2] in SURNAMES
        honorific = honorific_before or honorific_after
        findings.append(Finding(
            entity_type="TR_PERSON", start=start, end=last[1],
            score=0.9 if (surname_known or honorific) else 0.8,
            source="turkish_names", rule_id="tr-name-lexicon",
            context="honorific" if honorific else None,
        ))
        i += name_len
    return findings


def _strip_suffix(text: str, start: int, end: int) -> int:
    """Return end offset without a trailing apostrophe suffix."""
    span = text[start:end]
    for mark in ("'", "’"):
        idx = span.rfind(mark)
        if idx > 0:
            return start + idx
    return end


_FAILED_MODELS: set[str] = set()


@lru_cache(maxsize=2)
def _ner_pipeline(model_name: str):
    from transformers import pipeline  # optional dependency

    return pipeline("token-classification", model=model_name, aggregation_strategy="simple")


def _plausible_model_name(text: str, start: int, end: int, score: float) -> bool:
    """Keep a model PER span only when it looks like a written personal name.

    BERTurk-style models also tag the name inside an e-mail ("ahmet.dogan@pm.me"),
    lowercase fragments, codes and single capitalised words such as places or
    street names; on BTX24 that cut PERSON precision from 0.96 to 0.63.
    """
    try:
        floor = float(os.getenv("DLPILOT_TR_NER_MIN_SCORE", "0.80"))
    except ValueError:
        floor = 0.80
    span = text[start:end]
    if score < floor or not span[:1].isupper() or re.search(r"[\d@_/\\]", span):
        return False
    left = max(text.rfind(c, 0, start) for c in " \n\t\r") + 1
    tail = re.search(r"\s", text[end:])
    right = end + tail.start() if tail else len(text)
    if "@" in text[left:right]:
        return False  # part of an e-mail address
    words = [w for w in re.split(r"\s+", span) if w]
    if not all(w[:1].isupper() for w in words):
        return False
    known = any(fold_name(w) in ALL_NAMES for w in words)
    return known or (len(words) >= 2 and score >= 0.95)


def scan_transformer_names(text: str, model_name: str | None = None) -> list[Finding]:
    model_name = model_name or os.getenv("DLPILOT_TR_NER_MODEL", "").strip()
    if not model_name or not text or model_name in _FAILED_MODELS:
        return []
    try:
        ner = _ner_pipeline(model_name)
    except Exception as exc:  # ImportError, OSError (no network), ValueError
        _FAILED_MODELS.add(model_name)  # warn and retry only once per process
        warnings.warn(f"Turkish NER model {model_name!r} unavailable: {exc}", RuntimeWarning, stacklevel=2)
        return []
    findings: list[Finding] = []
    # BERT models see 512 word pieces; 500 characters stay well below that
    # even for digit/base64-heavy text, and windows overlap by 100 characters.
    window, step = 500, 400
    seen: set[tuple[int, int]] = set()
    for offset in range(0, max(len(text), 1), step):
        chunk = text[offset:offset + window]
        try:
            entities = ner(chunk)
        except Exception as exc:  # never let the optional model break detection
            warnings.warn(f"Turkish NER failed on a window: {exc}", RuntimeWarning, stacklevel=2)
            entities = []
        for entity in entities:
            label = str(entity.get("entity_group", "")).upper()
            if label not in {"PER", "PERSON"}:
                continue
            start, end = offset + int(entity["start"]), offset + int(entity["end"])
            end = _strip_suffix(text, start, end)
            if (start, end) in seen or end - start < 2:
                continue
            if not _plausible_model_name(text, start, end, float(entity.get("score", 0.0))):
                continue
            seen.add((start, end))
            findings.append(Finding(
                entity_type="TR_PERSON", start=start, end=end,
                score=round(float(entity.get("score", 0.0)), 4),
                source="turkish_ner", rule_id=f"ner:{model_name}",
            ))
        if offset + window >= len(text):
            break
    return findings


def scan_turkish_names(text: str) -> list[Finding]:
    return scan_lexicon_names(text) + scan_transformer_names(text)
