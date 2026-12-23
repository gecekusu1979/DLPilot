from __future__ import annotations

from dataclasses import dataclass, field
import os
import re
import threading
import warnings

from ..baselines.regex_dlp import joins_phone_numbers
from ..validators import luhn_ok, valid_iban_tr, valid_tckn
from .finding import EntityFinding, Finding
from .turkish_suffix import SUFFIX_RE, harmonize_suffix


def _single_pass_restore(masked_text: str, active_map: dict[str, str],
                         repair_suffixes: bool = True,
                         original_suffixes: dict[str, tuple[str, ...]] | None = None) -> str:
    """Swap placeholders back to values in one pass.

    With ``repair_suffixes`` an apostrophe case suffix written for the
    placeholder ("<PERSON_1>'e", typical after an LLM rewrite) is re-harmonized
    to the restored value ("Yılmaz'a"). Suffixes the original text already had
    after that value (``original_suffixes``) are trusted and kept as written,
    so ``restore(mask(x)) == x`` even for names the harmony rules get wrong.
    """
    if not active_map or not masked_text:
        return masked_text
    ordered_keys = sorted(active_map.keys(), key=len, reverse=True)
    keys = "|".join(re.escape(key) for key in ordered_keys)
    if not repair_suffixes:
        return re.sub(keys, lambda match: active_map[match.group(0)], masked_text)
    pattern = re.compile(f"({keys})(?:{SUFFIX_RE.pattern})?")

    def _sub(match: re.Match) -> str:
        value = active_map[match.group(1)]
        if match.group(3) is None:
            return value
        if original_suffixes and match.group(3).lower() in original_suffixes.get(match.group(1), ()):
            return value + match.group(2) + match.group(3)
        return value + match.group(2) + harmonize_suffix(value, match.group(3))

    return pattern.sub(_sub, masked_text)


@dataclass(frozen=True)
class MaskResult:
    masked_text: str
    findings: tuple[Finding, ...]
    _mapping: dict[str, str] = field(default_factory=dict, repr=False, compare=False)
    # Case suffixes that followed each value in the original text ("'ın").
    _suffixes: dict[str, tuple[str, ...]] = field(default_factory=dict, repr=False, compare=False)

    def __iter__(self):
        yield self.masked_text
        yield self.findings

    def __len__(self) -> int:
        return 2

    def __getitem__(self, index: int):
        return (self.masked_text, self.findings)[index]

    def restore(self, text: str | None = None, *, repair_suffixes: bool = True) -> str:
        target = self.masked_text if text is None else text
        return _single_pass_restore(target, self._mapping, repair_suffixes, self._suffixes)

    @property
    def original_suffixes(self) -> dict[str, list[str]]:
        return {key: list(value) for key, value in self._suffixes.items()}

    @property
    def mapping(self) -> dict[str, str]:
        """Placeholder -> original value. Contains raw PII: seal it before storing."""
        return dict(self._mapping)


# English spaCy NER tags many Turkish words as PERSON (e.g. "Konu", "Merhaba Lojistik",
# "Hizmet Planlama"). Real names are short runs of Capitalized tokens; Turkish
# greetings, headers and unit names are filtered out. Turkish names in context are
# covered separately by the TR_PERSON_CONTEXT rule.
_TR_NON_NAME_WORDS = {
    "konu", "merhaba", "selam", "sayın", "teşekkürler", "teşekkür", "saygılarımla",
    "iyi", "günaydın", "sabah", "ekip", "ekibi", "ekibimiz", "yönetimi", "yönetim",
    "planlama", "hizmet", "hizmetler", "hizmetleri", "operasyon", "operasyonları",
    "operasyonlar", "bölge", "lojistik", "finans", "hazine", "alan", "eski", "kod",
    "denetim", "veri", "ürün", "ürünleri", "ürünler", "kalite", "güvence", "satın",
    "alma", "tedarikçi", "ilişkileri", "geliştirici", "deneyimi", "idari", "işler",
    "kayıt", "paylaşılan", "tarama", "lisans", "havale", "imzalı", "gövde", "bu", "ve", "ile",
}


def _extend_non_name_words() -> None:
    from .turkish_names import _NOT_SURNAME

    _TR_NON_NAME_WORDS.update(_NOT_SURNAME)


_extend_non_name_words()


def _is_name_token(word: str) -> bool:
    lowered = word.replace("İ", "i").replace("I", "ı").lower()
    return bool(word) and word[0].isupper() and lowered not in _TR_NON_NAME_WORDS


_FOREIGN = re.compile(r"[qwx]|th|sh|ck|ph|oo|ee|ou")
_TR_MARKERS = re.compile(r"[çğışöüÇĞİŞÖÜ]|\b(?:ve|bir|için|ile|olarak|bu|da|de)\b")


def _looks_turkish(text: str) -> bool:
    return len(_TR_MARKERS.findall(text[:2000])) >= 2


# Presidio's phone recogniser takes any 10-11 digit run, so Turkish tax and ID
# numbers (VKN "4567890123", "53005 53287") were reported as phones. A Turkish
# number is 10 digits after +90/0, starts with 2-5 (landline / 5xx mobile) and,
# when grouped, is grouped the way phones are written ("0532 123 45 67").
_PHONE_GROUPS = {(10,), (11,), (12,), (3, 3, 2, 2), (4, 3, 2, 2), (1, 3, 3, 2, 2), (2, 3, 3, 2, 2),
                 (3, 3, 4), (4, 3, 4), (2, 3, 3, 4), (3, 7), (4, 7), (2, 3, 7), (2, 10)}
_ID_CONTEXT = re.compile(r"(?i:vergi|vkn|tckn|\btc\b|t\.c\.|kimlik|vatandaşlık|vatandaslik|hesap|müşteri|referans"
                         r"|sipariş|fatura|iban|mersis|sicil|destek|ticket)")
_PHONE_CONTEXT = re.compile(r"(?i:tel\b|telefon|gsm|cep|whatsapp|irtibat|hat(?:tı)?\b|ara(?:yın|yabilir)|phone|mobile|fax|faks)")


def _tr_phone_ok(text: str, start: int, end: int) -> bool:
    """Reject a Presidio phone only when it is really a 10/11-digit ID-shaped number."""
    raw = text[start:end].strip()
    runs = re.findall(r"\d+", raw)
    groups, digits = tuple(map(len, runs)), "".join(runs)
    before = text[max(0, start - 50):start]
    id_context = bool(_ID_CONTEXT.search(before)) and not _PHONE_CONTEXT.search(before)
    if raw.startswith(("+", "0", "(0")) and len(groups) > 1:
        return True  # "0532 123 45 67", "+44 20 7946 0958", "0850 ...": written like a phone
    if raw.startswith("444") and len(digits) == 7:
        return True  # 444 x xxx call-centre numbers
    if id_context:
        return False  # "vergi numarası 4567890123"
    if len(digits) in (10, 11):
        if groups not in _PHONE_GROUPS:
            return False  # "53005 53287", "12345 67890": VKN/TCKN grouping, not a phone
        core = digits[1:] if len(digits) == 11 and digits[0] == "0" else digits
        return len(core) == 10 and core[0] in "2345789"  # a bare 11-digit "9574..." is a TCKN shape
    return True


def _person_name_span(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Trim greeting/header words off a spaCy PERSON span; None if no name remains."""
    tokens = [
        (start + m.start(), start + m.end(), m.group(0).strip(".,;!?'\"()"))
        for m in re.finditer(r"\S+", text[start:end])
    ]
    # A name ends at its case suffix: "Mehmet Yılmaz'ın TCKN'si" -> "Mehmet Yılmaz".
    for idx, (tok_start, tok_end, _) in enumerate(tokens):
        cut = re.search(r"['’]", text[tok_start:tok_end])
        if cut and cut.start() > 0:
            stem_end = tok_start + cut.start()
            tokens = tokens[:idx] + [(tok_start, stem_end, text[tok_start:stem_end])]
            break
    # Only drop Capitalized greeting/header words at the edges ("Merhaba Ahmet").
    # A lowercase word or a short acronym (OCR, İK) means it is not a name.
    while tokens and tokens[0][2][:1].isupper() and not _is_name_token(tokens[0][2]):
        tokens.pop(0)
    while tokens and tokens[-1][2][:1].isupper() and not _is_name_token(tokens[-1][2]):
        tokens.pop()
    if not tokens or len(tokens) > 4:
        return None
    for _, _, word in tokens:
        if not _is_name_token(word) or (word.isupper() and len(word) <= 4):
            return None
    if _looks_turkish(text):
        # The English spaCy model reads capitalised Turkish words (places, street and
        # company names, "Toplantıya") as people. In Turkish text keep a span only
        # when it holds a name from the Turkish first-name/surname lexicon, and
        # start it at the first such word.
        from .turkish_names import ALL_NAMES, fold_name

        first = next((i for i, (_, _, word) in enumerate(tokens) if fold_name(word) in ALL_NAMES), None)
        if first is None and not (len(tokens) >= 2 and any(_FOREIGN.search(w.lower()) for _, _, w in tokens)):
            return None  # keep "John Smith" (letters/digraphs Turkish names do not use)
        tokens = tokens[first or 0:]
    new_start, new_end = tokens[0][0], tokens[-1][1]
    if len(tokens) == 1:
        # A lone Capitalized word at the start of a line or after "Konu:" is usually
        # just sentence-initial capitalization ("Satış", "Müşteri kaydı"), not a name.
        line_before = text[text.rfind("\n", 0, new_start) + 1:new_start].strip()
        if not line_before or line_before.endswith((":", ".", "!", "?")):
            return None
    span = text[new_start:new_end]
    if "\n" in span or ":" in span:
        return None
    return new_start, new_start + len(span.rstrip(".,;!?'\"()"))


class _ValidatedPatternRecognizer:
    @staticmethod
    def build(entity_type: str, name: str, pattern: str, validator,
              context: list[str]):
        from presidio_analyzer import Pattern, PatternRecognizer

        class ValidatedRecognizer(PatternRecognizer):
            def validate_result(self, pattern_text: str):
                normalized = re.sub(r"[\s.\-/]+", "", pattern_text)
                return validator(normalized)

        return ValidatedRecognizer(
            supported_entity=entity_type,
            name=name,
            supported_language="en",
            patterns=[Pattern(name=f"{entity_type.lower()}-checksum", regex=pattern, score=0.7)],
            context=context,
        )


class PresidioMasker:
    _PLACEHOLDER_TYPES = {
        "TR_IBAN": "IBAN",
        "CREDIT_CARD": "CARD",
        "HEALTH_DATA": "HEALTH",
        "BIOMETRIC_DATA": "BIOMETRIC",
        "SENSITIVE_PERSONAL": "KVKK6",
        "TR_ADDRESS": "ADDRESS",
        "TR_PERSON_CONTEXT": "PERSON",
        "TR_PERSON": "PERSON",
        "TR_VKN": "VKN",
        "TR_MERSIS": "MERSIS",
        "TR_PASSPORT": "PASSPORT",
        "TR_PLATE": "PLATE",
        "EDM_RECORD": "EDM",
        "CARD_CVV": "CVV",
        "CARD_EXPIRY": "EXPIRY",
        "EMPLOYEE_RECORD": "EMPLOYEE",
        "PROJECT_CODENAME": "CODENAME",
    }

    def __init__(self, *, allow_fallback: bool = False):
        self._thread_state = threading.local()
        try:
            from presidio_analyzer import (
                AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry,
            )
            from presidio_analyzer.nlp_engine import NoOpNlpEngine, NlpEngineProvider
            from presidio_analyzer.predefined_recognizers import (
                EmailRecognizer, PhoneRecognizer, SpacyRecognizer,
            )
        except ImportError as exc:
            if not allow_fallback:
                raise RuntimeError(
                    "Install Presidio with `pip install -e .` before using PresidioMasker"
                ) from exc
            self._analyzer = None
            self.presidio_available = False
            self.person_recognition_enabled = False
            return

        model_name = os.getenv("DLPILOT_SPACY_MODEL", "en_core_web_sm")
        nlp_engine = None
        has_person_ner = False
        try:
            provider = NlpEngineProvider(nlp_configuration={
                "nlp_engine_name": "spacy",
                "models": [{"lang_code": "en", "model_name": model_name}],
            })
            nlp_engine = provider.create_engine()
            nlp_engine.load()
            has_person_ner = True
        except (ImportError, OSError, ValueError, RuntimeError):
            nlp_engine = NoOpNlpEngine(
                models=[{"lang_code": "en", "model_name": "no-op"}],
            )
            if not allow_fallback:
                warnings.warn(
                    f"Presidio is using pattern-only mode: spaCy model {model_name!r} "
                    "is unavailable, so PERSON detection is disabled. Install it with "
                    "`python -m spacy download en_core_web_sm`.",
                    RuntimeWarning,
                    stacklevel=2,
                )

        registry = RecognizerRegistry(supported_languages=["en"])
        registry.add_recognizer(EmailRecognizer(supported_language="en"))
        registry.add_recognizer(PhoneRecognizer(
            supported_language="en", supported_regions=["TR"],
        ))
        registry.add_recognizer(_ValidatedPatternRecognizer.build(
            "TCKN", "Turkish TCKN", r"(?<!\d)[1-9](?:(?:[ .\-]|\r?\n)?\d){10}(?!\d)",
            valid_tckn, ["tckn", "tc kimlik", "kimlik numarası"],
        ))
        registry.add_recognizer(_ValidatedPatternRecognizer.build(
            "TR_IBAN", "Turkish IBAN", r"(?<![A-Z0-9])TR(?:(?:[ \-]|\r?\n)?\d){24}(?![A-Z0-9])",
            valid_iban_tr, ["iban", "hesap numarası", "banka hesabı"],
        ))

        class LuhnRecognizer(PatternRecognizer):
            def validate_result(self, pattern_text: str):
                return luhn_ok(pattern_text)

        registry.add_recognizer(LuhnRecognizer(
            supported_entity="CREDIT_CARD",
            name="Luhn Card Number",
            supported_language="en",
            patterns=[Pattern(
                name="luhn-card",
                regex=r"(?<!\d)\d(?:(?:[ .\-]|\r?\n)?\d){12,18}(?!\d)",
                score=0.7,
            )],
            context=["kart", "card", "kredi kartı", "payment"],
        ))
        if has_person_ner:
            registry.add_recognizer(SpacyRecognizer(
                supported_language="en", supported_entities=["PERSON"],
            ))

        self._analyzer = AnalyzerEngine(
            registry=registry,
            nlp_engine=nlp_engine,
            supported_languages=["en"],
            log_decision_process=False,
        )
        self.presidio_available = True
        self.person_recognition_enabled = has_person_ner

    @property
    def _placeholder_map(self) -> dict[str, str]:
        mapping = getattr(self._thread_state, "placeholder_map", None)
        if mapping is None:
            mapping = {}
            self._thread_state.placeholder_map = mapping
        return mapping

    @_placeholder_map.setter
    def _placeholder_map(self, value: dict[str, str]) -> None:
        self._thread_state.placeholder_map = dict(value)

    def _presidio_findings(self, text: str) -> list[Finding]:
        if self._analyzer is None:
            return []
        entities = ["TCKN", "TR_IBAN", "CREDIT_CARD", "PHONE_NUMBER", "EMAIL_ADDRESS"]
        if self.person_recognition_enabled:
            entities.append("PERSON")
        presidio_results = self._analyzer.analyze(
            text=text,
            language="en",
            entities=entities,
        )
        findings = []
        for result in presidio_results:
            start, end = result.start, result.end
            if result.entity_type == "PERSON":
                span = _person_name_span(text, start, end)
                if span is None:
                    continue
                start, end = span
            elif result.entity_type == "PHONE_NUMBER" and not _tr_phone_ok(text, start, end):
                continue
            elif result.entity_type in ("TCKN", "CREDIT_CARD") and joins_phone_numbers(text, start, end):
                continue
            findings.append(Finding(
                entity_type=result.entity_type,
                start=start,
                end=end,
                score=float(result.score),
                source="presidio",
            ))
        return findings

    def analyze(self, text: str) -> tuple[Finding, ...]:
        from .detector import detect

        return tuple(detect(text, masker=self, include_presidio=True))

    def _findings(self, text: str) -> list[Finding]:
        return list(self.analyze(text))

    def mask(self, text: str, *, preserve_map: bool = False) -> MaskResult:
        findings = self.analyze(text)
        counts: dict[str, int] = {}
        mapping: dict[str, str] = {}
        suffixes: dict[str, tuple[str, ...]] = {}
        named_findings: list[Finding] = []
        for item in findings:
            kind = self._PLACEHOLDER_TYPES.get(item.entity_type, item.entity_type)
            counts[kind] = counts.get(kind, 0) + 1
            placeholder = f"<{kind}_{counts[kind]}>"
            mapping[placeholder] = text[item.start:item.end]
            following = SUFFIX_RE.match(text, item.end)
            if following:
                suffixes[placeholder] = (following.group(2).lower(),)
            named_findings.append(Finding(
                entity_type=item.entity_type,
                start=item.start,
                end=item.end,
                score=item.score,
                source=item.source,
                rule_id=item.rule_id,
                placeholder=placeholder,
                context=item.context,
            ))

        masked_text = text
        for item in reversed(named_findings):
            masked_text = (
                masked_text[:item.start] + item.placeholder + masked_text[item.end:]
            )
        if not preserve_map:
            self._placeholder_map = mapping
            self._thread_state.placeholder_suffixes = dict(suffixes)
        return MaskResult(masked_text=masked_text, findings=tuple(named_findings),
                          _mapping=dict(mapping), _suffixes=suffixes)

    def restore(self, masked_text: str, mapping: dict[str, str] | None = None,
                *, repair_suffixes: bool = True,
                original_suffixes: dict[str, list[str]] | None = None) -> str:
        if mapping is None:
            active_map = self._placeholder_map
            original_suffixes = getattr(self._thread_state, "placeholder_suffixes", None)
        else:
            active_map = mapping
        keep = {k: tuple(v) for k, v in (original_suffixes or {}).items()}
        return _single_pass_restore(masked_text, active_map, repair_suffixes, keep)
