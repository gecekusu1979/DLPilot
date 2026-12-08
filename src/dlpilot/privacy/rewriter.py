from __future__ import annotations

from typing import Sequence

from .finding import SIGNAL_TYPES, Finding
from .turkish_suffix import SUFFIX_RE, harmonize_suffix


ABSTRACT_LABELS: dict[str, str] = {
    "TCKN": "[doğrulanmış kimlik numarası]",
    "TR_IBAN": "[banka hesap numarası]",
    "CREDIT_CARD": "[ödeme kartı bilgisi]",
    "SECRET": "[gizli erişim anahtarı]",
    "HEALTH_DATA": "[özel nitelikli sağlık bilgisi]",
    "BIOMETRIC_DATA": "[biyometrik veri]",
    "SENSITIVE_PERSONAL": "[KVKK Md. 6 özel nitelikli veri]",
    "TR_ADDRESS": "[açık adres bilgisi]",
    "TR_PERSON_CONTEXT": "[kişi adı]",
    "PERSON": "[kişi adı]",
    "EMAIL_ADDRESS": "[e-posta adresi]",
    "PHONE_NUMBER": "[telefon numarası]",
    "TR_PERSON": "[kişi adı]",
    "TR_VKN": "[vergi kimlik numarası]",
    "TR_MERSIS": "[MERSİS numarası]",
    "TR_PASSPORT": "[pasaport numarası]",
    "TR_PLATE": "[araç plakası]",
    "EDM_RECORD": "[kurum kayıtlarındaki kişisel veri]",
    "CARD_CVV": "[kart güvenlik kodu]",
    "CARD_EXPIRY": "[kart son kullanma tarihi]",
    "EMPLOYEE_RECORD": "[çalışan özlük bilgisi]",
    "PROJECT_CODENAME": "[gizli proje adı]",
}


def rewrite_for_privacy(text: str, findings: Sequence[Finding], mode: str = "abstract") -> str:
    findings = [item for item in findings if item.entity_type not in SIGNAL_TYPES]
    if not findings:
        return text
    ordered = sorted(findings, key=lambda item: (item.start, item.end))
    rewritten = text
    for item in reversed(ordered):
        end = item.end
        if mode == "placeholder" and item.placeholder:
            replacement = item.placeholder
        else:
            replacement = ABSTRACT_LABELS.get(item.entity_type, f"[{item.entity_type.lower()}]")
            # "Ahmet Yılmaz'a" -> "[kişi adı]'na"-style agreement with the label.
            suffix = SUFFIX_RE.match(text, item.end)
            if suffix:
                replacement += suffix.group(1) + harmonize_suffix(replacement.strip("[]"), suffix.group(2))
                end = suffix.end()
        rewritten = rewritten[:item.start] + replacement + rewritten[end:]
    return rewritten
