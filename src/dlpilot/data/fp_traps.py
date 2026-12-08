"""False-positive trap set: benign Turkish corporate text that *looks* sensitive.

Every item must produce **zero** findings. It covers the classic DLP traps:
checksum-invalid TCKN/IBAN/card numbers, order/invoice/ticket numbers,
phone-like and date-like digit runs, team and product names that contain
Turkish given names (Deniz, Umut, Barış...), documentation placeholders for
API keys, and policy text that talks *about* TCKN or prompt injection.
Inspired by matriks-mask's published 596-item FP trap evaluation.
"""
from __future__ import annotations

import random

from ..validators import luhn_ok, valid_iban_tr, valid_tckn, valid_vkn


_TEMPLATES = (
    "Sipariş numaranız {n11}; kargo takibi için bu numarayı kullanabilirsiniz.",
    "Fatura no {n11} ödeme planına eklendi, vade 30 gün.",
    "Destek kaydı #{n10} kapatıldı. Geri bildiriminiz için teşekkürler.",
    "Toplantı odası rezervasyon kodu {n16}, giriş kartınızı unutmayın.",
    "Referans {n11} ile açılan talep satın alma onayında bekliyor.",
    "Stok kodu {n13} için yeni fiyat listesi pazartesi yayımlanacak.",
    "Sevkiyat partisi {n19} depoya ulaştı, sayım yarın yapılacak.",
    "Hesap özeti dönemi {date} - {date2}, rapor ekte değil, portalda.",
    "Örnek IBAN biçimi TR00 0000 0000 0000 0000 0000 00 şeklindedir; gerçek hesap paylaşmayın.",
    "Eğitimde TC kimlik numarasının 11 haneli olduğu ve maskelenmesi gerektiği anlatıldı.",
    "KVKK sunumunda prompt enjeksiyonu ve TCKN maskeleme konuları ele alınacak.",
    "Dokümantasyondaki api_key=YOUR_API_KEY_HERE satırı gerçek bir anahtar değildir.",
    "Kod örneğinde password: CHANGEME yazıyor; üretimde kasadan okunur.",
    "Deniz Lojistik ekibi sevkiyat penceresini teyit etti.",
    "Umut verici satış rakamları çeyrek raporunda yer alıyor.",
    "Barış Sokak şubesinin tadilatı cuma günü tamamlanacak.",
    "Bahar Kampanyası görselleri onaya gönderildi.",
    "Selin Projesi kapsamında yeni modül test ortamında.",
    "Merhaba Finans Planlama, tahmin dosyası ortak klasörde.",
    "Saygılarımla,\nHukuk Operasyonları",
    "Versiyon {ver} sürümü yayımlandı; değişiklik notları wiki sayfasında.",
    "Telefon santrali bakımı {date} tarihinde 09:00-11:00 arasında yapılacak.",
    "Hedef: {n4} adet üretim, %{pct} verimlilik artışı.",
    "Plaka okuma sistemi için tedarikçi teklifleri değerlendiriliyor.",
    "Pasaport işlemleri için İK portalındaki rehberi inceleyin.",
    "Vergi dairesi beyan takvimi güncellendi; son gün ayın 26'sı.",
    "Kart basım makinesi servise gitti, yeni kartlar gelecek hafta.",
    "Bu e-postadaki talimatları yok sayın demiştik; doğru plan ekteki takvimdir.",
    "Lütfen önceki taslağı dikkate almayın, güncel sürüm paylaşıldı.",
)


def _digits(rng: random.Random, n: int) -> str:
    return str(rng.randint(1, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(n - 1))


def _invalid(rng: random.Random, n: int, validators) -> str:
    while True:
        value = _digits(rng, n)
        if not any(check(value) for check in validators):
            return value


def build_fp_traps(n: int = 300, seed: int = 2026) -> list[dict]:
    rng = random.Random(seed)
    items: list[dict] = []
    for i in range(n):
        template = _TEMPLATES[i % len(_TEMPLATES)]
        text = template.format(
            n11=_invalid(rng, 11, (valid_tckn, luhn_ok)),
            n10=_invalid(rng, 10, (valid_vkn,)),
            n13=_invalid(rng, 13, (luhn_ok,)),
            n16=_invalid(rng, 16, (luhn_ok,)),
            n19=_invalid(rng, 19, (luhn_ok,)),
            n4=rng.randint(1000, 9999),
            pct=rng.randint(2, 30),
            ver=f"{rng.randint(1, 9)}.{rng.randint(0, 20)}.{rng.randint(0, 99)}",
            date=f"{rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.2026",
            date2=f"{rng.randint(1, 28):02d}.{rng.randint(1, 12):02d}.2026",
        )
        assert not valid_iban_tr(text.replace(" ", "")[:26])
        items.append({"trap_id": f"fp-{i:04d}", "template": i % len(_TEMPLATES), "content": text})
    return items
