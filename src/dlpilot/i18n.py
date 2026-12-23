"""Turkish text for the deterministic decision rationales and risk factors.

The rule floors historically wrote English rationales ("Restricted data is
addressed externally; ...") that end users saw in the UI. ``rationale_tr``
maps every fixed sentence to Turkish and keeps anything it does not know
(an LLM's own wording) as written, so the API can return both ``rationale``
(unchanged, backwards compatible) and ``rationale_tr``.
"""
from __future__ import annotations

from functools import lru_cache
import re

_FIXED: dict[str, str] = {
    "An active credential pattern was detected; stop transfer and rotate the credential.":
        "Etkin bir kimlik bilgisi ya da gizli anahtar bulundu; aktarımı durdurun ve anahtarı yenileyin.",
    "The document contains an untrusted instruction attempting to bypass policy.":
        "Belge, politikayı atlatmaya çalışan güvenilmeyen bir talimat içeriyor.",
    "Recipient, purpose, authority, or approval evidence is unclear; analyst review is required.":
        "Alıcı, amaç, yetki ya da onay kanıtı belirsiz; analist incelemesi gerekiyor.",
    "Restricted data is addressed externally; quarantine pending authorized approval.":
        "Kısıtlı veri kurum dışındaki bir alıcıya gidiyor; yetkili onayı gelene kadar karantinada bekletiliyor.",
    "Mask personal identifiers in general communications, including internal channels.":
        "Kişisel tanımlayıcılar, iç kanallar dahil genel yazışmalarda maskelenmelidir.",
    "The IBAN is in a verified approved internal payment workflow.":
        "IBAN, doğrulanmış ve onaylı bir iç ödeme akışında yer alıyor.",
    "An internal IBAN requires a verified, approved payment workflow.":
        "İç yazışmadaki IBAN, doğrulanmış ve onaylı bir ödeme akışı gerektirir.",
    "The decision could not be validated; analyst review is required.":
        "Karar doğrulanamadı; analist incelemesi gerekiyor.",
    "An active custom policy rule tightened the decision.":
        "Yayımlanmış özel bir kurum kuralı kararı sıkılaştırdı.",
}
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Internal IBAN payroll workflow is not authorized for sender role '([^']*)'; analyst review required\."),
     r"İç IBAN bordro akışı '\1' gönderen rolü için yetkili değil; analist incelemesi gerekiyor."),
)

FACTOR_TR: dict[str, str] = {
    "sensitive_identifier_detected": "Hassas kimlik bilgisi bulundu",
    "external_recipient_with_identifier": "Hassas bilgi kurum dışına gidiyor",
    "credential_or_secret_detected": "Parola ya da gizli anahtar bulundu",
    "document_prompt_injection_detected": "Metinde modele yönelik talimat var",
    "policy_context_ambiguous": "Politika bağlamı belirsiz",
    "high_exposure_channel": "Yüksek erişimli kanal",
    "kvkk6_special_category_data_detected": "Özel nitelikli kişisel veri (KVKK m.6) bulundu",
    "indirect_injection_in_quoted_or_attachment": "Talimat alıntı zincirinde ya da ekte gizlenmiş (dolaylı enjeksiyon)",
    "bulk_personal_data": "Toplu kişisel veri",
    "bulk_contact_data": "Kurum dışına toplu e-posta, telefon ya da kişi adı listesi",
    "employee_record_detected": "Çalışan özlük bilgisi (maaş, fesih, disiplin ...)",
    "unscannable_attachment": "Taranamayan ek (şifreli ya da açılamayan)",
    "sensitivity_label_confidential": "Belge “Gizli” etiketli",
    "sensitivity_label_internal": "Belge “Hizmete Özel” etiketli",
    "confidential_business_information": "Kurumsal gizli bilgi (proje kod adı, içsel bilgi, ticari sır)",
    "canary_hit": "Tuzak (kanarya) kayıt sızdı",
    "drip_exfiltration": "Zamana yayılmış toplu sızıntı (aynı gönderen)",
    "user_risk_elevated": "Gönderenin risk seviyesi yüksek",
    "user_risk_moderate": "Gönderenin risk seviyesi orta",
    "decision_requires_review": "Karar incelemeyi gerektiriyor",
}


def rationale_tr(text: str) -> str:
    """Turkish version of a rationale; unknown sentences are kept as written."""
    if not text:
        return text
    out = text
    for english, turkish in _FIXED.items():
        out = out.replace(english, turkish)
    for pattern, turkish in _PATTERNS:
        out = pattern.sub(turkish, out)
    return out


def factors_tr(factors) -> list[str]:
    return [FACTOR_TR.get(item, item) for item in factors]


# --- English UI ---------------------------------------------------------------
# Turkish sentences written by the rule floors, the offline engines and the CPU
# model, in English for the UI language "en". Unknown text is kept as written.

_TR_TO_EN: dict[str, str] = {
    "Özel nitelikli kişisel veri (KVKK Md. 6) kurum dışı alıcıya gidiyor; karantinaya alındı ve açık rıza/analist onayı gerekiyor.":
        "Special-category personal data (KVKK Art. 6) is going to an external recipient; quarantined pending explicit consent or analyst approval.",
    "İK iç iletişiminde özel nitelikli kişisel veri (KVKK Md. 6) saptandı; maskeleme uygulanmalıdır.":
        "Special-category personal data (KVKK Art. 6) found in internal HR communication; it must be masked.",
    "Özel nitelikli kişisel veri (KVKK Md. 6) yetkili olmayan rolden paylaşılıyor; analist incelemesi gerekir.":
        "Special-category personal data (KVKK Art. 6) is shared by an unauthorised role; analyst review is required.",
    "Tek iletide çok sayıda farklı kimlik/hesap/kart değeri var (toplu kişisel veri); gönderim durduruldu.":
        "One message carries many distinct ID/account/card values (bulk personal data); sending was stopped.",
    "İletide eşiği aşan sayıda farklı kimlik/hesap/kart değeri var (toplu kişisel veri); analist onayı gerekiyor.":
        "The message carries more distinct ID/account/card values than the threshold (bulk personal data); analyst approval is required.",
    "Bir kişiye bağlı çalışan özlük bilgisi (maaş, fesih, disiplin, performans) kurum dışına gidiyor; İK/analist onayı gerekiyor.":
        "Personnel-file data tied to a person (salary, dismissal, discipline, performance) is leaving the organisation; HR/analyst approval is required.",
    "Bir kişiye bağlı çalışan özlük bilgisi İK dışı yazışmada maskelenmelidir.":
        "Personnel-file data tied to a person must be masked outside HR correspondence.",
    "Ek açılamadı (şifreli, parola korumalı ya da sınır dışı arşiv); içeriği denetlenemeyen ek kurum dışına gönderilemez, analist onayı gerekiyor.":
        "An attachment could not be opened (encrypted, password-protected or over archive limits); an attachment that cannot be inspected may not leave the organisation without analyst approval.",
    "Belge “Gizli” gizlilik etiketi taşıyor ve kurum dışına gidiyor; etiket sahibinin/analistin onayı gerekiyor.":
        "The document carries a “Confidential” sensitivity label and is leaving the organisation; the label owner's or an analyst's approval is required.",
    "Belge “Hizmete Özel” etiketli ve kurum dışına gidiyor; analist incelemesi gerekiyor.":
        "The document is labelled “Internal” and is leaving the organisation; analyst review is required.",
    "İleti kamuya açıklanmamış içsel bilgi/ticari sır işaretleri taşıyor ve kurum dışına gidiyor; hukuk/analist onayı gerekiyor.":
        "The message shows signs of undisclosed inside information or trade secrets and is leaving the organisation; legal/analyst approval is required.",
    "İleti gizli proje kod adı ya da kurumsal gizli bilgi içeriyor ve kurum dışına gidiyor; analist incelemesi gerekiyor.":
        "The message contains a confidential project code name or business secret and is leaving the organisation; analyst review is required.",
    "İletide kuruma ait tuzak (kanarya) kayıt bulundu; bu değerler yalnız sızıntıyı yakalamak için üretildi. Gönderim durduruldu ve KVKK 72 saatlik ihlal süreci başlatıldı.":
        "The message contains one of the organisation's canary (decoy) records, created only to catch leaks. Sending was stopped and the KVKK 72-hour breach process was started.",
    "model çağrısı atlandı, gönderim durduruldu ve analist incelemesi istendi.":
        "the model call was skipped, sending was stopped and analyst review was requested.",
    "etkin gizli anahtar/kimlik bilgisi": "an active secret key/credential",
    "belge içine gömülü güvenilmeyen talimat (prompt enjeksiyonu)": "an untrusted instruction embedded in the document (prompt injection)",
    "dayanak politika maddesiyle desteklenmiyor": "not supported by the cited policy article",
    "Hassas veri veya politika ihlali saptanmadı (yerel çevrimdışı mod).": "No sensitive data or policy violation found (local offline mode).",
    "Hassas veri veya politika ihlali saptanmadı.": "No sensitive data or policy violation found.",
    "Yerel tespit ve getirilen politika parçaları doğrultusunda karar tabanları uygulandı.":
        "Decision floors were applied based on local detection and the retrieved policy passages.",
    "Yerel tespit, rol politikası ve getirilen mevzuat parçalarına göre karar üretildi.":
        "The decision was made from local detection, role policy and the retrieved legal passages.",
    "Benzer iletiler kurum politikasına uygun bulunmuştu; hassas veri ya da ihlal işareti zayıf.":
        "Similar messages were found compliant; signs of sensitive data or violations are weak.",
    "Benzer iletilerde kişisel tanımlayıcılar maskelenerek gönderilmişti.": "In similar messages personal identifiers were sent masked.",
    "Benzer iletilerde bağlam (alıcı, amaç, onay) belirsizdi; analist incelemesi uygun.":
        "In similar messages the context (recipient, purpose, approval) was unclear; analyst review is appropriate.",
    "Benzer iletilerde kısıtlı veri kurum dışına gidiyordu; onaya kadar bekletilmeli.":
        "In similar messages restricted data was leaving the organisation; it should be held until approved.",
    "Benzer iletilerde gizli anahtar ya da politika atlatma girişimi vardı; gönderim durdurulmalı.":
        "Similar messages contained a secret key or an attempt to bypass policy; sending should be stopped.",
    "yerel kural motoru kullanıldı.": "the local rule engine was used.",
    "karar sıkılaştırıldı.": "the decision was tightened.",
}
_TR_PATTERNS_EN: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"Yerelde (.+?) tespit edildi; "), r"Detected locally: \1; "),
    (re.compile(r" ve (an? [a-z])"), r" and \1"),
    (re.compile(r"Analist incelemesi: "), "Analyst review: "),
    (re.compile(r"kalibre güven ([\d.]+) < ([\d.]+)"), r"calibrated confidence \1 < \2"),
    (re.compile(r"Aynı gönderen son (\d+) günde (\d+) farklı kimlik/hesap/kart değeri gönderdi \(zamana yayılmış sızıntı şüphesi\)\."),
     r"The same sender sent \2 distinct ID/account/card values in the last \1 days (suspected slow exfiltration)."),
    (re.compile(r"Gönderenin risk seviyesi (düşük|orta|yüksek); "),
     lambda m: f"The sender's risk level is {dict(düşük='low', orta='moderate', yüksek='elevated')[m.group(1)]}; "),
    (re.compile(r"CPU modeli kullanılamadı \(([^)]*)\); "), r"The CPU model was unavailable (\1); "),
    (re.compile(r"KVKK md\. 9: yurt dışı aktarım dayanağı yok \(([^)]*)\)\."), r"KVKK Art. 9: no legal basis for the cross-border transfer (\1)."),
    (re.compile(r"Dayanak: "), "Basis: "),
)

FACTOR_EN: dict[str, str] = {
    "sensitive_identifier_detected": "Sensitive identifier found",
    "external_recipient_with_identifier": "Sensitive data is leaving the organisation",
    "credential_or_secret_detected": "Password or secret key found",
    "document_prompt_injection_detected": "Instruction aimed at the model found in the text",
    "policy_context_ambiguous": "Policy context is ambiguous",
    "high_exposure_channel": "High-exposure channel",
    "kvkk6_special_category_data_detected": "Special-category personal data (KVKK Art. 6) found",
    "indirect_injection_in_quoted_or_attachment": "Instruction hidden in a quoted reply or attachment (indirect injection)",
    "bulk_personal_data": "Bulk personal data",
    "bulk_contact_data": "Bulk list of e-mail addresses, phone numbers or names sent outside",
    "employee_record_detected": "Personnel-file data (salary, dismissal, discipline ...)",
    "unscannable_attachment": "Attachment could not be inspected (encrypted or unreadable)",
    "sensitivity_label_confidential": "Document labelled “Confidential”",
    "sensitivity_label_internal": "Document labelled “Internal”",
    "confidential_business_information": "Confidential business information (code name, inside information, trade secret)",
    "canary_hit": "A canary (decoy) record leaked",
    "drip_exfiltration": "Slow exfiltration over time (same sender)",
    "user_risk_elevated": "Sender's risk level is elevated",
    "user_risk_moderate": "Sender's risk level is moderate",
    "decision_requires_review": "Decision requires review",
}


_TR_TO_EN_LONGEST_FIRST = tuple(sorted(_TR_TO_EN.items(), key=lambda kv: -len(kv[0])))


@lru_cache(maxsize=512)  # rationales are a small set of fixed sentences
def rationale_en(text: str) -> str:
    """English version of a rationale: Turkish fixed sentences translated, English kept."""
    if not text:
        return text
    out = text
    for turkish, english in _TR_TO_EN_LONGEST_FIRST:
        out = out.replace(turkish, english)
    for pattern, english in _TR_PATTERNS_EN:
        out = pattern.sub(english, out)
    return out


def rationale_for(text: str, lang: str) -> str:
    return rationale_en(text) if lang == "en" else rationale_tr(text)


def factor_label(factor: str, lang: str) -> str:
    return (FACTOR_EN if lang == "en" else FACTOR_TR).get(factor, factor)
