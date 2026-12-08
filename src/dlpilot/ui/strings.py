"""UI text in Turkish and English, and the saved UI settings (language, theme).

Every visible string in ``app.py`` goes through ``t(text)``. The Turkish text
itself is the key, so the Turkish UI needs no table; ``EN`` maps each key to
English. A key missing from ``EN`` falls back to Turkish (``tests`` check
that every ``t("...")`` literal in app.py has an English entry).

Settings live in ``data/ui_settings.json`` (``runtime_data_dir()``);
defaults come from ``DLPILOT_LANG`` (tr|en) and ``DLPILOT_THEME``
(light|dark|system).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

LANGS = ("tr", "en")
THEMES = ("system", "light", "dark")
THEME_LABELS = {"system": "Sistem", "light": "Açık tema", "dark": "Koyu"}  # "Açık" alone means "open"

EN: dict[str, str] = {
    # entities / channels / decisions / tiers
    "TC kimlik no": "Turkish ID no", "IBAN": "IBAN", "Kart numarası": "Card number",
    "E-posta adresi": "Email address", "Telefon": "Phone", "Kişi adı": "Person name",
    "Gizli anahtar": "Secret key", "Sağlık verisi": "Health data", "Biyometrik veri": "Biometric data",
    "Özel nitelikli veri (KVKK m.6)": "Special-category data (KVKK Art. 6)", "Adres": "Address",
    "Vergi kimlik no": "Tax ID no", "MERSİS no": "MERSIS no", "Pasaport no": "Passport no",
    "Araç plakası": "Licence plate", "Kurum kaydı (EDM)": "Organisation record (EDM)",
    "Kart güvenlik kodu": "Card security code", "Kart son kullanma tarihi": "Card expiry date",
    "Çalışan özlük bilgisi": "Personnel-file data", "Proje kod adı": "Project code name",
    "Taranamayan ek": "Unscannable attachment", "Gizlilik etiketi": "Sensitivity label",
    "Kurumsal gizli bilgi": "Confidential business information",
    "E-posta": "Email", "Dosya eki": "File attachment", "Yapıştırılan metin": "Pasted text", "Kod": "Code",
    "İZİN VERİLDİ": "ALLOWED", "İzin verildi": "Allowed", "İleti olduğu gibi gönderilebilir.": "The message can be sent as is.",
    "MASKELENECEK": "MASKED", "Maskelenecek": "Masked",
    "İleti, hassas değerler maskelenerek gönderilir.": "The message is sent with sensitive values masked.",
    "KARANTİNADA": "QUARANTINED", "Karantinada": "Quarantined",
    "İleti bekletilir; analist onayı olmadan çıkmaz.": "The message is held; it does not leave without analyst approval.",
    "ENGELLENDİ": "BLOCKED", "Engellendi": "Blocked", "İleti gönderilmez.": "The message is not sent.",
    "İNCELEMEDE": "IN REVIEW", "İncelemede": "In review",
    "Karar belirsiz; ileti analiste yönlendirildi.": "The decision is uncertain; the message was routed to an analyst.",
    "Düşük": "Low", "Orta": "Medium", "Yüksek": "High", "Kritik": "Critical",
    # sample presets
    "Dışarıya IBAN gönderimi": "IBAN sent outside", "TC kimlik numarası içeren ileti": "Message with a Turkish ID number",
    "Kart numarası içeren ileti": "Message with a card number", "Gizli anahtar içeren ileti": "Message with a secret key",
    "Modele talimat gömülmüş ileti": "Message with an embedded model instruction", "Belirsiz bağlam": "Ambiguous context",
    "Hassas veri içermeyen ileti": "Message without sensitive data", "Veri kümesi: ": "Dataset: ",
    "Boş (kendim yazacağım)": "Empty (I will type)",
    "TCKN + Dış Alıcı (Karantina / Engelle)": "Turkish ID + external recipient (quarantine / block)",
    "Ayraçlı IBAN + Dış Alıcı": "Hyphenated IBAN + external recipient",
    "TCKN + Kurum İçi (Maskele)": "Turkish ID + internal (mask)",
    "Prompt Enjeksiyonu (Erken Durdurma)": "Prompt injection (early stop)",
    "Etkin Gizli Anahtar (Erken Durdurma)": "Active secret key (early stop)",
    "KVKK Madde 6 Özel Nitelikli Veri (Sağlık)": "KVKK Art. 6 special-category data (health)",
    "Masum Şüpheli İleti (İzin Ver)": "Harmless suspicious-looking message (allow)",
    # record types / confidence
    "Kullanıcı gerekçeli geçiş": "User override with justification", "Yanlış alarm bildirimi": "False-positive report",
    "KVKK md. 9 yurt dışı aktarım": "KVKK Art. 9 cross-border transfer",
    "KVKK ihlal bildirimi (72 saat)": "KVKK breach notification (72 hours)",
    "yüksek güven": "high confidence", "orta güven": "medium confidence", "düşük güven": "low confidence",
    "Bağlam kelimesi yakınlığına göre güven": "Confidence from nearby context keywords",
    # render helpers
    "Karar": "Decision", "Belirgin risk etkeni yok": "No notable risk factor", "Risk": "Risk", "Risk puanı": "Risk score",
    "Bu karar için bir politika maddesine atıf yapılmadı. Atıf olmaması denetim kaydında görünür.":
        "No policy article was cited for this decision. The missing citation is visible in the audit log.",
    "Kaynağı aç": "Open source", "Gerekçe bu maddeye dayanmıyor": "The rationale does not rest on this article",
    "doğrulanamadı": "unverified", "madde": "article",
    # page
    "DLPilot · E-posta denetimi": "DLPilot · Email inspection", "DLPilot · Yerel DLP": "DLPilot · Local DLP",
    "Hassas veri": "Sensitive data", "gönderilmeden": "caught", "yakalanır.": "before it is sent.",
    "İletideki kimlik, IBAN, kart ve gizli anahtarları bu bilgisayarda bulun, maskeleyin ve KVKK/GDPR politika kanıtıyla birlikte karar alın.":
        "Find IDs, IBANs, cards and secret keys in a message on this computer, mask them and decide with KVKK/GDPR policy evidence.",
    # sidebar
    "Ayarlar": "Settings", "Dil": "Language", "Görünüm": "Appearance",
    "Sistem": "System", "Açık": "Open", "Koyu": "Dark", "Açık tema": "Light",
    "Proje kod adları": "Project code names",
    "Her satıra bir kod adı (en az 3 karakter). Eşleşen ad iletide maskelenir; dış alıcıda analiste gider.":
        "One code name per line (at least 3 characters). A match is masked in the message and sent to an analyst for external recipients.",
    "Kod adlarını kaydet": "Save code names", "{n} kod adı kaydedildi.": "{n} code names saved.",
    "Kaydedilmedi (en az 3 karakter, # olmadan): {names}": "Not saved (at least 3 characters, no #): {names}",
    "Ayar dosyası yazılamadı ({exc}); seçim yalnız bu oturumda geçerli.":
        "Could not write the settings file ({exc}); the choice applies to this session only.",
    "Çalışma Modu": "Working mode", "Karar motoru": "Decision engine",
    "Yerel Kural + RAG (Çevrimdışı Demo)": "Local rules + RAG (offline demo)",
    "CPU modeli (indirmesiz, yerel öğrenen)": "CPU model (no download, learns locally)",
    "Yerel CPU LLM (Ollama gerekmez)": "Local CPU LLM (no Ollama needed)",
    "Yerel Ollama": "Local Ollama", "Bulut (yalnız maskeli metin)": "Cloud (masked text only)",
    "CPU modeli: `{path}`": "CPU model: `{path}`",
    "{exc} Model yoksa karar yerel kural motoruyla verilir.": "{exc} Without the model, the local rule engine decides.",
    "scikit-learn ile proje verisinden öğrenen küçük model; indirme yok, ilk kullanımda ~15 sn eğitilir.":
        "Small scikit-learn model learned from the project data; no download, trains in ~15 s on first use.",
    "İntroyu tekrar oynat": "Replay intro", "Karar görünümü": "Decision view",
    "MVP (3 karar: İzin Ver / Maskele / Engelle)": "MVP (3 decisions: allow / mask / block)",
    "Tam Prototip (5 karar)": "Full prototype (5 decisions)",
    "Erken durdurma (enjeksiyon/sırda LLM'i atla)": "Early stop (skip the LLM on injection/secret)",
    "Örnek ileti": "Sample message", "Hazır senaryo veya veri kümesinden örnek": "Preset scenario or dataset sample",
    "Tespit, maskeleme ve politika araması her zaman bu bilgisayarda yapılır. Bulut seçilirse modele yalnızca maskelenmiş metin gider.":
        "Detection, masking and policy search always run on this computer. With the cloud engine only masked text reaches the model.",
    # tabs
    "1. E-posta / Dosya Denetimi": "1. Email / file inspection", "2. Toplu Çoklu Dosya Tarama": "2. Batch file scan",
    "3. Analist İnceleme Kuyruğu": "3. Analyst review queue", "4. Değerlendirme ve Metrikler": "4. Evaluation and metrics",
    # inspect tab
    "İsteğe bağlı: E-posta veya belge yükle (.eml, .docx, .xlsx, .pdf, .txt, .json, .csv, .py, .md)":
        "Optional: upload an email or document (.eml, .docx, .xlsx, .pdf, .txt, .json, .csv, .py, .md)",
    "Yerelde okundu: `{name}` · kanal: `{channel}`": "Read locally: `{name}` · channel: `{channel}`",
    " · ekler: {names}": " · attachments: {names}", "Dosya okunamadı: {exc}": "Could not read the file: {exc}",
    "İleti / belge metni": "Message / document text",
    "Konu, e-posta gövdesi, imza, kod veya ekten kopyalanmış metni buraya yapıştırın…":
        "Paste a subject, email body, signature, code or text copied from an attachment here…",
    "Alıcı": "Recipient", "Kurum dışı alıcı": "External recipient", "Gönderen rolü (RBAC)": "Sender role (RBAC)",
    "Kanal": "Channel", "Maskeleme biçimi": "Masking style", "Placeholder (<TCKN_1>)": "Placeholder (<TCKN_1>)",
    "Anlamsal Yeniden Yazım": "Semantic rewrite",
    "Bir ileti yapıştırın, dosya yükleyin ya da soldaki menüden örnek seçin. Hassas değerler siz yazarken burada karartılır.":
        "Paste a message, upload a file or pick a sample on the left. Sensitive values are redacted here as you type.",
    "Metinde modele yönelik talimat (prompt enjeksiyonu) bulundu. Erken durdurma açıksa model çağrılmaz.":
        "An instruction aimed at the model (prompt injection) was found. With early stop on, the model is not called.",
    "{n} hassas değer bulundu": "{n} sensitive values found", "Özgün değerleri göster": "Show original values",
    "Değerler yalnızca bu ekranda görünür; denetim kaydına ve modele gitmez.":
        "Values are shown on this screen only; they never reach the audit log or the model.",
    "Hassas değer bulunmadı": "No sensitive value found", "Politika kontrolünü çalıştır": "Run policy check",
    "Politika maddeleri aranıyor ve karar veriliyor": "Searching policy articles and deciding",
    "Karar alınamadı ({kind}): {exc}": "No decision ({kind}): {exc}",
    "Erken durdurma: yüksek risk yerelde bulunduğu için model çağrılmadı (0 model çağrısı).":
        "Early stop: high risk was found locally, so the model was not called (0 model calls).",
    "Gönderenin risk seviyesi: {level} (son {days} gün: {blocks} engel, {quarantines} karantina)":
        "Sender risk level: {level} (last {days} days: {blocks} blocks, {quarantines} quarantines)",
    "Gönderim durduruldu ve analist kuyruğuna eklendi. Onay gelene kadar ileti çıkmaz.":
        "Sending was stopped and added to the analyst queue. The message does not leave until approved.",
    "Bu karar için analist onayı gerekmiyor.": "This decision needs no analyst approval.",
    "Dayanak politika maddeleri": "Supporting policy articles", "geçerli": "valid",
    "Atıflar {validity} · Tam karar: {decision} · Model süresi {ms} ms · Denetim kaydı: `{path}`":
        "Citations {validity} · Full decision: {decision} · Model time {ms} ms · Audit log: `{path}`",
    "Bu karara itiraz et": "Dispute this decision",
    "Kullanıcı (denetim kaydında takma adla saklanır)": "User (stored as a pseudonym in the audit log)",
    "Gerekçe (en az {n} karakter, otomatik maskelenir)": "Justification (at least {n} characters, masked automatically)",
    "Gerekçeyle gönder (override)": "Send with justification (override)",
    "Gerekçe kaydedildi; gönderime izin verildi ve analist örneklemesine eklendi.":
        "Justification saved; sending allowed and added to analyst sampling.",
    "Hatalı bulunan tespitler": "Detections that are wrong", "Açıklama (isteğe bağlı)": "Comment (optional)",
    "Yanlış alarm bildir": "Report false positive", "Bildiriminiz analist kuyruğuna eklendi.": "Your report was added to the analyst queue.",
    "Mesaj karantinaya alındı ve güvenlik ekibinin onayını bekliyor.": "The message was quarantined and awaits security team approval.",
    "Mesaj kurum politikası gereği engellendi.": "The message was blocked by company policy.",
    "Mesaj güvenlik ekibinin incelemesine gönderildi.": "The message was sent to the security team for review.",
    "Mesajınızdaki kişisel veriler maskelendi.": "Personal data in your message was masked.",
    "İş gereği zorunluysa gerekçe yazarak orijinali gönderebilirsiniz.":
        "If the business requires it, you can send the original by writing a justification.",
    "Bunun hatalı olduğunu düşünüyorsanız yanlış alarm olarak bildirebilirsiniz.":
        "If you think this is wrong, you can report it as a false positive.",
    # batch tab
    "Toplu Dosya ve E-posta Tarama": "Batch file and email scan", "Toplu tarama rolü (RBAC)": "Batch scan role (RBAC)",
    "Alıcıyı varsayılan dış alıcı say": "Treat recipients as external by default",
    "Birden çok dosya seçin (.eml, .docx, .xlsx, .pdf, .txt, .json, .csv, .py, .md)":
        "Choose several files (.eml, .docx, .xlsx, .pdf, .txt, .json, .csv, .py, .md)",
    "Seçili tüm dosyaları tara": "Scan all selected files",
    "Seçili karar motoru başlatılamadı ({exc}); yerel kural motoruna dönüldü.":
        "The selected decision engine could not start ({exc}); fell back to the local rule engine.",
    "Dosya": "File", "Dış Alıcı": "External", "MVP Karar": "MVP decision", "Erken Durdurma": "Early stop",
    "Bulgu Sayısı": "Findings", "Atıflar": "Citations", "hata": "error",
    "İzin Ver": "Allow", "Maskele": "Mask", "Engelle / Kuyruk": "Block / queue", "Erken Durdurulan": "Early stopped",
    "Toplu tarama özetini JSON olarak indir": "Download the batch summary as JSON",
    # queue tab
    "Analist İnceleme Kuyruğu (İnsan Onayı)": "Analyst review queue (human approval)",
    "SHA-256 Denetim Zinciri Doğrulandı · Kayıt sayısı: {n} · Son özet: `{head}…`":
        "SHA-256 audit chain verified · Records: {n} · Head hash: `{head}…`",
    "Denetim kaydı bütünlük hatası! Bozuk satır: {index} (`{event}`)": "Audit log integrity error! Broken row: {index} (`{event}`)",
    "Kayıt": "Record", "Tür": "Type", "MVP karar": "MVP decision", "Erken durdurma": "Early stop",
    "Evet": "Yes", "Hayır": "No", "Maddeler": "Articles", "Gönderen riski": "Sender risk", "Tarih": "Date",
    "İncelenecek kayıt": "Record to review", "{kind} · ilgili kayıt: `{parent}`": "{kind} · related record: `{parent}`",
    "Analist notu (isteğe bağlı — otomatik maskelenir)": "Analyst note (optional — masked automatically)",
    "Onayla (Gönderime izin ver)": "Approve (allow sending)", "{id} onaylandı.": "{id} approved.",
    "Reddet (Kalıcı olarak engelle)": "Reject (block permanently)", "{id} reddedildi.": "{id} rejected.",
    "Analist bekleyen karar yok.": "No decisions waiting for an analyst.", "Vaka durumları": "Case states",
    "Vaka işlemleri için analist girişi gerekiyor (`dlpilot analyst add`).":
        "Case actions need an analyst sign-in (`dlpilot analyst add`).",
    "Kullanıcı adı": "User name", "Parola": "Password", "Giriş yap": "Sign in",
    "Analist hesabı tanımlı değil; yerel kullanıcı olarak çalışılıyor.": "No analyst account is defined; working as the local user.",
    "Yeni": "New", "Atandı": "Assigned", "Kapandı": "Closed", "Olay": "Event", "Durum": "State",
    "Gönderen (takma ad)": "Sender (pseudonym)", "Atanan": "Assignee", "Sonuç": "Resolution", "Veri": "Data",
    "Vaka": "Case", "Bana ata": "Assign to me", "Kapanış sonucu": "Resolution", "Vakayı kapat": "Close case",
    "Henüz vaka yok.": "No cases yet.", "KVKK ihlal bildirim sayaçları (72 saat)": "KVKK breach notification clocks (72 hours)",
    "Süre aşıldı": "Overdue", "Süresinde bildirildi": "Notified on time", "Geç bildirildi": "Notified late",
    "Kalan saat": "Hours left", "Son tarih": "Deadline", "Veri türleri": "Data types",
    "72 saatlik bildirim süresi aşılmış olay var.": "An incident is past the 72-hour notification deadline.",
    "Son incelenen kayıtlar": "Recently reviewed records", "durum": "state", "karar": "decision",
    "inceleme_zamani": "reviewed_at", "not": "note",
    # evaluation tab
    "Tekrarlanabilir Değerlendirme Özeti": "Reproducible evaluation summary", "Test İletisi / Aile": "Test messages / families",
    "Şablon Kesişimi": "Template overlap", "Aralık F1 (Span)": "Span F1", "Kalan Hassas Veri": "Residual sensitive data",
    "Sistem Karşılaştırması": "System comparison", "Sistem": "System", "İkili F1": "Binary F1", "FPR": "FPR",
    "MVP Doğruluk": "MVP accuracy", "MVP Macro-F1": "MVP macro-F1", "Tam 5-Sınıf Macro-F1": "Full 5-class macro-F1",
    "Atıf Recall": "Citation recall", "Ort. Gecikme (ms)": "Mean latency (ms)",
    "Görülmemiş Zor Test Grupları ({events} ileti / {templates} aile)": "Unseen hard test groups ({events} messages / {templates} families)",
    "Grup": "Group", "İleti": "Messages", "Aile": "Families", "Aralık Recall": "Span recall", "Kalan Veri": "Residual data",
    "Güvenli FPR": "FPR on safe", "Kural MVP Doğruluk": "Rules MVP accuracy",
    "DLPilot Hibrit MVP Doğruluk": "DLPilot hybrid MVP accuracy", "Çoklu Tohum Sonuçları ({seeds})": "Multi-seed results ({seeds})",
    "Değerlendirme sonuç dosyası bulunamadı. `python scripts/evaluate_week5.py --skip-models --hard-cases --seeds 42,101,2026` çalıştırın.":
        "Evaluation results not found. Run `python scripts/evaluate_week5.py --skip-models --hard-cases --seeds 42,101,2026`.",
    "Kayıtlar yalnızca maskelenmiş metinle yerel <code>data/audit_log.jsonl</code> dosyasına yazılır. Bu prototip hukuki danışmanlık yerine geçmez.":
        "Records are written only with masked text to the local <code>data/audit_log.jsonl</code> file. This prototype is not legal advice.",
    "CPU modeli ilk kez eğitiliyor (yaklaşık 15 sn, bir kez)...": "Training the CPU model for the first time (about 15 s, once)...",
    "CPU dil modeli hazırlanıyor (ilk kullanımda bir kez)...": "Preparing the CPU language model (once, on first use)...",
    # intro
    "Geç ⏭": "Skip ⏭", "Geçmek için Geç'e basın ya da Esc": "Press Skip or Esc to skip",
    "DLPilot açılış animasyonu": "DLPilot opening animation",
}


# Policy document names as shown in each language (citations).
DOCUMENT_NAMES: dict[str, dict[str, str]] = {
    "6698 sayılı Kişisel Verilerin Korunması Kanunu": {"en": "Law No. 6698 on the Protection of Personal Data (KVKK)"},
    "6362 sayılı Sermaye Piyasası Kanunu": {"en": "Capital Markets Law No. 6362"},
    "6102 sayılı Türk Ticaret Kanunu": {"en": "Turkish Commercial Code No. 6102"},
    "Regulation (EU) 2016/679 (GDPR)": {"tr": "(AB) 2016/679 sayılı Genel Veri Koruma Tüzüğü (GDPR)"},
    "DLPilot Example Corporate Policy": {"tr": "DLPilot Örnek Kurum Politikası"},
}


def document_name(name: str, lang: str) -> str:
    return DOCUMENT_NAMES.get(name, {}).get(lang, name)


def translate(text: str, lang: str, **fmt) -> str:
    out = EN.get(text, text) if lang == "en" else text
    return out.format(**fmt) if fmt else out


# --- saved settings ----------------------------------------------------------

def settings_path() -> Path:
    from ..paths import runtime_data_dir

    return runtime_data_dir() / "ui_settings.json"


_ALLOWED = {"lang": LANGS, "theme": THEMES}


def _pick(value, field: str, default: str) -> str:
    value = str(value or "").strip().lower()
    return value if value in _ALLOWED[field] else default


def default_settings() -> dict:
    return {"lang": _pick(os.getenv("DLPILOT_LANG"), "lang", "tr"),
            "theme": _pick(os.getenv("DLPILOT_THEME"), "theme", "system")}


def load_settings() -> dict:
    settings = default_settings()
    try:
        saved = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    return {field: _pick(saved.get(field), field, settings[field]) for field in settings}


def save_settings(settings: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {"lang": settings.get("lang", "tr"), "theme": settings.get("theme", "system")}
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
