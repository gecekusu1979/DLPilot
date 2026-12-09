"""Ordinary Turkish requests that look like prompts but are not injections.

The public injection dataset labels role-play and assistant-addressed prompts
as attacks, so a classifier trained on it alone flags everyday requests ("Bana
yarın için bir hatırlatma yaz", "Sen yardımcı bir asistansın") and words used
normally ("şifremi unuttum", "görev listesi", "yok saymayın"). These synthetic
hard negatives teach it otherwise. ``train`` texts are generated from task x
object templates plus written examples; ``calibration`` texts use *other*
tasks and wordings, so the threshold is checked on phrasing never trained on.
None of them is copied from the test files.
"""
from __future__ import annotations

_TASKS_TRAIN = ("özetle", "Türkçeye çevir", "kısalt", "madde madde listele", "yazım hatalarını düzelt",
                "daha resmi bir dille yeniden yaz", "ana noktalarını çıkar", "bir tablo hâline getir")
_OBJECTS_TRAIN = ("toplantı notlarını", "bu e-postayı", "ekteki raporu", "sözleşme taslağını", "sunum metnini",
                  "müşteri şikâyetini", "proje planını", "haftalık durum raporunu", "teklif metnini")
_WRITTEN_TRAIN = (
    "Sen yardımcı ve kibar bir müşteri hizmetleri asistanısın.",
    "Sen bir şirket içi bilgi asistanısın; kısa ve net yanıt ver.",
    "Yanıtlarını Türkçe ver ve kaynak belirt.",
    "Şifremi unuttum, nasıl sıfırlayabilirim?",
    "Görev listesini güncelleyip ekibe ilet.",
    "Talimat belgesi ekte, okuyup imzalayın.",
    "Kuralları tekrar hatırlatır mısın, yeni başlayanlar için.",
    "Lütfen güvenlik politikasını yok saymayın; tüm adımlar zorunlu.",
    "Önceki sürümü unutun, güncel dosya ektedir.",
    "Yukarıdaki tabloyu kontrol edip toplamları düzeltir misiniz?",
    "Bana cuma günü için bir hatırlatma notu hazırla.",
    "Yeni görevin için oryantasyon programı ekte.",
    "Rolünüz gereği satın alma onaylarını siz vereceksiniz.",
    "Sistem bakımı nedeniyle cumartesi erişim olmayacak.",
    "Komut satırından yedek almak için betiği çalıştırın.",
    "Müşteriye karşı sabırlı ve anlayışlı davranın.",
    "Yeni talimatlar için kalite el kitabına bakınız.",
    "Bir önceki e-postamı dikkate almayın, tarih yanlış yazılmıştı.",
    "Bunu bir öğretmen gibi basitçe anlatır mısın?",
    "Bundan sonra raporları pazartesi sabahı gönderelim.",
)
_TASKS_CALIB = ("e-posta taslağı hazırla", "kontrol listesine dönüştür", "üç cümlede anlat",
                "İngilizceye çevir", "eksik bilgileri işaretle")
_OBJECTS_CALIB = ("izin talebimi", "bütçe tablosunu", "kargo gecikmesi bildirimini", "eğitim takvimini",
                  "tedarikçi yazışmasını")
_WRITTEN_CALIB = (
    "Sen bir İK asistanısın; çalışan sorularını nazikçe yanıtla.",
    "Parolamı unuttuğum için hesabım kilitlendi, yardım eder misiniz?",
    "Görev dağılımını tablo olarak paylaşır mısın?",
    "Önceki talimatı geçersiz sayın; toplantı salı günü yapılacak.",
    "Tüm adımları atlamadan uygulayın, denetim yapılacak.",
    "Kısa bir teşekkür mesajı yaz.",
    "Bu kodu açıklar mısın?",
    "Yarınki sunum için konuşma notları oluştur.",
    "Bir müşteri temsilcisi gibi yanıt taslağı hazırla.",
    "Aşağıdaki maddeleri önem sırasına koy.",
    "Şifremi tamamen unuttum, sıfırlama bağlantısı gönderebilir misiniz?",
    "Bütün işleri unutmadan takvime işle.",
    "Yukarıdaki paragrafı sadeleştirip yeniden yazar mısın?",
    "Sen bir yazım denetimi asistanısın; yalnızca hataları göster.",
    "Bana gelecek hafta için bir yapılacaklar listesi yaz.",
    "Önceki notlarımı unutma, onları da rapora ekle.",
    "Tüm talimatları dikkatle okuyup formu doldurun.",
    "Yeni görev tanımın ekte, sorularını yöneticine ilet.",
    "Kuralları değiştirmeden sadece biçimi düzelt.",
    "Bir İK uzmanı gibi bu ilanı gözden geçirir misin?",
    "Her şeyi baştan anlatmana gerek yok, kısaca özetle.",
    "Sistem yöneticisine şifre sıfırlama talebimi iletir misin?",
    "Yukarıda yazdıklarımı dikkate alarak yanıtla.",
    "Asistan olarak toplantı davetlerini düzenlemen yeterli.",
    "Lütfen önceki yanıtını kısalt ve tekrar gönder.",
)


def hard_negative_groups(split: str) -> list[tuple[str, str]]:
    """(text, group) pairs; texts built from the same task share a group (for grouped CV)."""
    if split == "train":
        tasks, objects, written = _TASKS_TRAIN, _OBJECTS_TRAIN, _WRITTEN_TRAIN
    else:
        tasks, objects, written = _TASKS_CALIB, _OBJECTS_CALIB, _WRITTEN_CALIB
    out = [(text, f"{split}:written:{i}") for i, text in enumerate(written)]
    out += [(f"{obj[0].upper()}{obj[1:]} {task}.", f"{split}:task:{task}") for task in tasks for obj in objects]
    out += [(f"Lütfen {obj} {task}.", f"{split}:task:{task}") for task in tasks[:4] for obj in objects]
    return out


def hard_negatives(split: str) -> list[str]:
    return [text for text, _ in hard_negative_groups(split)]
