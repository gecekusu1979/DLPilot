"""Local Presidio detection and per-call, reversible placeholder masking."""
from __future__ import annotations

from typing import NamedTuple
import os
import re
import warnings

from ..validators import luhn_ok, valid_iban_tr, valid_tckn
from .finding import EntityFinding, Finding


class MaskResult(NamedTuple):
    """Tuple-compatible result: ``masked_text, findings = masker.mask(text)``."""

    masked_text: str
    findings: tuple[Finding, ...]


class _ValidatedPatternRecognizer:
    """Build Presidio pattern recognizers with checksum validation."""

    @staticmethod
    def build(entity_type: str, name: str, pattern: str, validator,
              context: list[str]):
        from presidio_analyzer import Pattern, PatternRecognizer

        class ValidatedRecognizer(PatternRecognizer):
            def validate_result(self, pattern_text: str):
                normalized = re.sub(r"\s+", "", pattern_text)
                return validator(normalized)

        return ValidatedRecognizer(
            supported_entity=entity_type,
            name=name,
            supported_language="en",
            patterns=[Pattern(name=f"{entity_type.lower()}-checksum", regex=pattern, score=0.7)],
            context=context,
        )


class PresidioMasker:
    """Detect PII and secrets locally, then replace spans with typed tokens.

    Placeholder-to-value associations are retained only in this object's
    private in-memory map and are replaced on every mask call. Findings never
    contain matched values. A small English spaCy model enables Presidio's
    built-in person-name recognizer when present; without it, pattern
    recognizers continue to work and ``person_recognition_enabled`` is false.
    """

    _PLACEHOLDER_TYPES = {
        "TR_IBAN": "IBAN",
        "CREDIT_CARD": "CARD",
    }

    def __init__(self, *, allow_fallback: bool = False):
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
            self._placeholder_map: dict[str, str] = {}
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
            "TCKN", "Turkish TCKN", r"(?<!\d)[1-9]\d{10}(?!\d)",
            valid_tckn, ["tckn", "tc kimlik", "kimlik numarası"],
        ))
        registry.add_recognizer(_ValidatedPatternRecognizer.build(
            "TR_IBAN", "Turkish IBAN", r"(?<![A-Z0-9])TR(?:\s?\d){24}(?![A-Z0-9])",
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
                regex=r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)",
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
        self._placeholder_map: dict[str, str] = {}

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
        return [
            Finding(
                entity_type=result.entity_type,
                start=result.start,
                end=result.end,
                score=float(result.score),
                source="presidio",
            )
            for result in presidio_results
        ]

    def analyze(self, text: str) -> tuple[Finding, ...]:
        """Return unified value-free findings with source offsets."""
        from .detector import detect

        return tuple(detect(text, masker=self, include_presidio=True))

    def _findings(self, text: str) -> list[Finding]:
        """Compatibility alias for the former private helper."""
        return list(self.analyze(text))

    def mask(self, text: str) -> MaskResult:
        """Return masked text and findings with per-call placeholder IDs."""
        findings = self.analyze(text)
        counts: dict[str, int] = {}
        mapping: dict[str, str] = {}
        named_findings: list[Finding] = []
        for item in findings:
            kind = self._PLACEHOLDER_TYPES.get(item.entity_type, item.entity_type)
            counts[kind] = counts.get(kind, 0) + 1
            placeholder = f"<{kind}_{counts[kind]}>"
            mapping[placeholder] = text[item.start:item.end]
            named_findings.append(Finding(
                entity_type=item.entity_type,
                start=item.start,
                end=item.end,
                score=item.score,
                source=item.source,
                rule_id=item.rule_id,
                placeholder=placeholder,
            ))

        masked_text = text
        for item in reversed(named_findings):
            masked_text = (
                masked_text[:item.start] + item.placeholder + masked_text[item.end:]
            )
        self._placeholder_map = mapping
        return MaskResult(masked_text=masked_text, findings=tuple(named_findings))

    def restore(self, masked_text: str) -> str:
        """Restore placeholders from this instance's local, latest-call map."""
        restored = masked_text
        for placeholder, value in sorted(
            self._placeholder_map.items(), key=lambda item: len(item[0]), reverse=True,
        ):
            restored = restored.replace(placeholder, value)
        return restored
