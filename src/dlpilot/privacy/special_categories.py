"""KVKK Art. 6 special-category data: a term list plus a "this is about a person" check.

A disease or a religion named in a sentence is not personal data by itself
("Kanser araştırmalarına bağış kampanyası başladı"). It becomes Art. 6 data
when the sentence ties it to someone: a name, a role ("çalışan", "aday",
"hasta"), a relation ("annesi"), first person ("kullanıyorum") or a
predicate such as "olduğu", "tanısı", "kullanıyor". So each term is reported
only when such a cue is in the same sentence.

Categories (KVKK md. 6): health and sexual life, religion / sect / belief,
political opinion and party or union membership, race / ethnic origin,
criminal convictions and security measures, dress (headscarf), biometric and
genetic data (covered by ``turkish_kvkk``).
"""
from __future__ import annotations

import re

from .finding import Finding
from .turkish_names import FIRST_NAMES, _fold

_W = r"[a-zçğıöşü]*"  # Turkish suffixes

_TERMS: dict[str, tuple[str, ...]] = {
    "HEALTH_DATA": (
        r"tip\s*[12]\s+diyabet", r"diyabet" + _W, r"şeker\s+hasta" + _W, r"insülin" + _W,
        r"depresyon" + _W, r"depresif\s+bozukluk" + _W, r"anksiyete" + _W, r"panik\s+atak" + _W,
        r"bipolar" + _W, r"şizofreni" + _W, r"obsesif\s+kompulsif" + _W, r"dehb", r"otizm" + _W,
        r"kanser" + _W, r"tümör" + _W, r"lösemi" + _W, r"lenfoma" + _W, r"kemoterapi" + _W,
        r"radyoterapi" + _W, r"hiv\b", r"aids\b", r"hepatit" + _W, r"tüberküloz" + _W, r"verem" + _W,
        r"epilepsi" + _W, r"multipl\s+skleroz" + _W, r"migren" + _W, r"astım" + _W, r"koah\b",
        r"kalp\s+krizi" + _W, r"bypass\s+ameliyat" + _W, r"anjiyo" + _W, r"stent" + _W,
        r"inme\s+geçir" + _W, r"felç" + _W, r"böbrek\s+yetmezliği" + _W, r"diyaliz" + _W,
        r"organ\s+nakli" + _W, r"hamile" + _W, r"gebelik" + _W, r"düşük\s+yap" + _W, r"kürtaj" + _W,
        r"engellilik\s+oranı" + _W, r"(?:işitme|görme|bedensel|zihinsel)\s+engelli" + _W,
        r"(?:alkol|madde|kumar)\s+bağımlılığı" + _W, r"psikiyatri" + _W, r"antidepresan" + _W,
        r"psikoterapi" + _W, r"ameliyat" + _W, r"istirahat\s+rapor" + _W, r"sağlık\s+rapor" + _W,
        r"heyet\s+rapor" + _W, r"covid[\s\-]*(?:19\s+)?pozitif" + _W, r"tedavi\s+gör" + _W,
    ),
    "SENSITIVE_PERSONAL": (
        r"sendika\s+üye" + _W, r"sendikalı",
        r"(?:alevi|sünni|hristiyan|hıristiyan|yahudi|ateist|müslüman|budist|ezidi|yezidi|süryani)" + _W,
        r"şii(?:dir|yim|yiz|ler|ydi|lik)?(?![a-zçğıöşü])",  # not "şiir"
        r"(?:chp|akp|ak\s+parti|mhp|hdp|dem\s+parti|iyi\s+parti|tip|zafer\s+partisi)['’]?" + _W
        + r"\s+(?:üye|sempatizan|delege|il\s+başkan|ilçe\s+başkan)" + _W,
        r"parti\s+üye" + _W, r"siyasi\s+görüş" + _W, r"etnik\s+köken" + _W,
        r"(?:kürt|ermeni|rum|roman|arap|çerkez|laz)\s+kökenli",
        r"adli\s+sicil\s+kayd" + _W, r"sabıka" + _W, r"mahkumiyet" + _W, r"mahkûmiyet" + _W,
        r"hüküm\s+giy" + _W, r"hapis\s+ceza" + _W, r"cezaevi" + _W, r"tutuklan" + _W,
        r"[a-zçğıöşü]+\s+suçundan", r"denetimli\s+serbestlik" + _W,
        r"eşcinsel" + _W, r"biseksüel" + _W, r"lezbiyen" + _W, r"cinsel\s+yönelim" + _W,
        r"başörtülü", r"türbanlı",
    ),
}
_TERM_RE = {kind: re.compile(r"(?<![\wçğıöşü])(?:" + "|".join(terms) + r")", re.I)
            for kind, terms in _TERMS.items()}

# Ties the term to someone. Strong cues name a person (role, relation, first
# person, a declaration, a name); weak cues are predicates ("olduğu", "tanısı")
# that only make sense for a person's health, so religion/ethnicity/politics
# need a strong cue ("Hristiyan nüfusun yoğun olduğu bölge" is not about anyone).
_STRONG_CUE = re.compile(
    r"(?<![\wçğıöşü])(?:(?i:"
    r"(?:çalışan|personel|aday|başvur(?:an|u\s+sahibi)|hasta|müşteri|öğrenci|üye|kiracı|sigortalı|işçi"
    r"|eşi|annesi|babası|kızı|oğlu|kardeşi|yakını|meslektaş|stajyer|müdür|şefi?)" + _W +
    r"|benim|bende|hastasıyım|kullanıyorum|üyesiyim|belirtti|bildirdi|beyan" + _W + r")"
    + r"|[A-ZÇĞİÖŞÜ][a-zçğıöşü]+\s+(?:Bey|Hanım)|(?:Sayın|Bay|Bayan)\s+[A-ZÇĞİÖŞÜ]"
    r")",
)
_WEAK_CUE = re.compile(
    r"(?<![\wçğıöşü])(?i:olduğu" + _W + r"|tanısı|tanı\s+kon" + _W + r"|teşhis" + _W + r"|kullandığı" + _W
    + r"|kullanıyor" + _W + r"|tedavi" + _W + r"|raporlu|raporu|istirahatli|geçirdi" + _W + r"|oldu\b)",
)

# A term inside these is a topic, not a person's data.
_TOPIC = re.compile(r"(?:farkındalık|araştırma|kampanya|bağış|eğitim|seminer|haftası|günü|derneği|vakfı"
                    r"|ürün|katalog|sigorta\s+poliçesi|broşür|istatistik)", re.I)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


_CAPITALISED = re.compile(r"[A-ZÇĞİÖŞÜ][a-zçğıöşü]+")


def _has_name(sentence: str) -> bool:
    return any(_fold(word) in FIRST_NAMES for word in _CAPITALISED.findall(sentence))


def scan_special_categories(text: str) -> list[Finding]:
    if not text:
        return []
    out: list[Finding] = []
    for sentence in _SENTENCE.finditer(text[:200_000]):
        body = sentence.group(0)
        if not body.strip():
            continue
        hits = [(kind, m) for kind, pattern in _TERM_RE.items() for m in pattern.finditer(body)]
        if not hits:
            continue
        named = _has_name(body)
        strong = named or bool(_STRONG_CUE.search(body))
        weak = bool(_WEAK_CUE.search(body))
        if _TOPIC.search(body) and not named:
            continue
        for kind, match in hits:
            if not (strong or (weak and kind == "HEALTH_DATA")):
                continue
            out.append(Finding(entity_type=kind, start=sentence.start() + match.start(),
                               end=sentence.start() + match.end(), score=0.8,
                               source="turkish_kvkk", rule_id="kvkk6-lexicon"))
    return out
