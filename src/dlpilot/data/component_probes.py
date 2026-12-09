"""Hand-written, labelled probe sentences per detection component (data group C).

DLPilot's synthetic corpus (``data/events.jsonl``) only carries gold spans for
TCKN, IBAN, card and secrets. These probes give every other component a small
labelled set: ordinary Turkish business sentences that contain the thing
(positive) or a look-alike that does not (negative). They are synthetic and
written by the project, so results here are optimistic; ``scripts/build_metrics_report.py``
labels them as group C.

Every list is split by position: even indexes form the *tuning* half (rules
may be adjusted while looking at them), odd indexes the *check* half (only
measured). All names, numbers and addresses are made up; card numbers are
the public test numbers of card networks.

Label corrections after the first run (2026-12-09): two plates were written in
formats Turkish plates do not have ("07 ZD 88", "34 KRM 7710"); they were
corrected to valid ones.
"""
from __future__ import annotations

# component -> entity types that count as a hit
ENTITIES: dict[str, tuple[str, ...]] = {
    "email": ("EMAIL_ADDRESS",),
    "phone": ("PHONE_NUMBER",),
    "person": ("TR_PERSON", "TR_PERSON_CONTEXT", "PERSON"),
    "address": ("TR_ADDRESS",),
    "plate": ("TR_PLATE",),
    "vkn_mersis_passport": ("TR_VKN", "TR_MERSIS", "TR_PASSPORT"),
    "card_cvv_expiry": ("CREDIT_CARD", "CARD_CVV", "CARD_EXPIRY"),
    "special_category": ("HEALTH_DATA", "SENSITIVE_PERSONAL", "BIOMETRIC_DATA"),
    "employee_record": ("EMPLOYEE_RECORD",),
    "business_confidential": ("CONFIDENTIAL_BUSINESS", "PROJECT_CODENAME"),
    "secret": ("SECRET",),
}

POSITIVE: dict[str, tuple[str, ...]] = {
    "email": (
        "Faturayı muhasebe.ekibi@ornekfirma.com.tr adresine iletir misiniz?",
        "Bana kisisel adresimden yazın: elif.kara84@gmail.com",
        "Teklif için satis@tedarikci-ornek.com ile iletişime geçtim.",
        "CV'mi ahmet_yildiz@hotmail.com üzerinden gönderdim.",
        "Toplantı notlarını zeynep.aksoy@dlpilot.example hesabına ekleyin.",
        "İade talebi destek+iade@magaza-ornek.net adresine düştü.",
        "Yeni tedarikçinin muhatabı: burak.sen@lojistik-ornek.com.tr",
        "Lütfen cevabı can.demir@yandex.com adresine de kopyalayın.",
    ),
    "phone": (
        "Acil durumda 0532 418 27 63 numaralı cebimden ulaşabilirsiniz.",
        "Müşterinin telefonu +90 505 123 45 67 olarak kayıtlı.",
        "Kargo görevlisi 0 (544) 321 98 76 numarasından aradı.",
        "Yeni hattım 05417896543, rehbere ekleyin.",
        "Ofis santrali 0212 555 34 21, dahili 118.",
        "Başvuru sahibinin numarası: 0 533 987 65 43",
        "Bana WhatsApp'tan 0546-222-33-44 üzerinden yazabilirsiniz.",
        "Veli telefonu 0(312) 444 56 78 olarak güncellendi.",
    ),
    "person": (
        "Ayşe Yılmaz yarınki toplantıya katılamayacak.",
        "Sözleşmeyi Mehmet Öztürk imzalayacak.",
        "Bu konuda Elif Kara Hanım ile görüşün.",
        "Muhasebeden Burak Şahin dönüş yaptı.",
        "Aday Zeynep Arslan mülakatı geçti.",
        "Sayın Hakan Çelik, talebiniz alınmıştır.",
        "Raporu hazırlayan: Fatma Doğan",
        "Selin Aydın ile Emre Koç projeyi devraldı.",
    ),
    "address": (
        "Teslimat adresi: Atatürk Mah. Gül Sok. No: 12 D: 5 Kadıköy/İstanbul",
        "Evrakları Cumhuriyet Caddesi No: 45 Kat: 3 Çankaya Ankara adresine yollayın.",
        "Yeni adresim Bahçelievler Mahallesi, Lale Sokak No:7 Daire:2 Bursa.",
        "Kargo İnönü Bulvarı No: 101 Konak İzmir adresine gidecek.",
        "Müşteri adresi Fevzi Çakmak Mah. 1203. Sok. No: 9 Karatay Konya olarak girildi.",
        "Fatura adresi: Yenişehir Mah. Barış Cad. No: 22/4 Mezitli Mersin",
        "Ofisimiz Esentepe Mah. Büyükdere Cad. No: 185 Şişli İstanbul adresine taşındı.",
        "Lütfen Kızılay Mah. Ziya Gökalp Cad. No: 30 Çankaya/Ankara adresine teslim edin.",
    ),
    "plate": (
        "Servis aracının plakası 34 ABC 123.",
        "Otoparka 06 TR 4521 plakalı araç girdi.",
        "Hasar kaydı 35 KL 789 plakalı araç için açıldı.",
        "Kiralanan aracın plakası: 16 BN 2024",
        "Ceza 41 AH 512 plakasına kesilmiş.",
        "Misafir aracı 07 ZD 884 plaka ile kaydedildi.",
        "Teslim alınan araç 01 ADN 34 plakalı.",
        "Filo listesine 34 KRM 771 eklendi.",
    ),
    "vkn_mersis_passport": (
        "Tedarikçinin vergi kimlik numarası 4820000009.",
        "Faturadaki VKN: 4820000017",
        "Şirketin MERSİS numarası 0123-4567-8901-2345 olarak kayıtlı.",
        "MERSİS No: 0987 6543 2109 8765",
        "Misafirin pasaport numarası U12345678.",
        "Pasaport no: S87654321, vize başvurusuna eklenecek.",
        "Cari kartta vergi no 4820000025 görünüyor.",
        "Yolcu pasaportu Z11223344 ile check-in yaptı.",
    ),
    "card_cvv_expiry": (
        "Kart numarası 4111 1111 1111 1111, son kullanma 12/27, CVV 123.",
        "Ödemeyi 5555-5555-5555-4444 numaralı kartla yaptım.",
        "Kart: 4012888888881881 SKT: 08/26",
        "Kartın güvenlik kodu 456, son kullanma tarihi 03/28.",
        "Müşteri kart bilgisi 5105 1051 0510 5100 olarak iletildi.",
        "CVC: 789, kart son kullanma 11/29",
        "Rezervasyon için 4111111111111111 numaralı kart kullanıldı.",
        "Kart numaram 5555 5555 5555 4444 ve CVV 321.",
    ),
    "special_category": (
        "Çalışanımız Ayşe Hanım tip 2 diyabet hastası, mesai düzenlemesi gerekiyor.",
        "Personelin depresyon tanısı nedeniyle istirahat raporu var.",
        "Aday sendika üyesi olduğunu beyan etti.",
        "Mehmet Bey geçen ay kalp krizi geçirdi.",
        "Müşterimiz kemoterapi tedavisi görüyor, randevuları esnek tutalım.",
        "Başvuranın adli sicil kaydında hırsızlık suçundan mahkumiyet var.",
        "Stajyerimiz hamile, doğum iznini planlayalım.",
        "Eşi HIV pozitif olduğu için sigorta başvurusu reddedildi.",
    ),
    "employee_record": (
        "Ahmet Bey'in brüt maaşı 85.000 TL olarak güncellendi.",
        "Ekteki bordro dökümünü kimseyle paylaşmayın.",
        "Zeynep Hanım'a disiplin cezası verildi.",
        "Personelin performans notu 2/5, savunması istendi.",
        "Can'ın kıdem tazminatı hesaplandı: 240.000 TL.",
        "Fatma Hanım'ın iş akdi feshedildi, fesih bildirimi ekte.",
        "Burak'ın izin bakiyesi 3 gün kaldı.",
        "Elif'in SGK sicil numarası personel dosyasına eklendi.",
    ),
    "business_confidential": (
        "Gizli: hedef şirketin devralma görüşmeleri pazartesi başlıyor, dışarıya sızdırmayın.",
        "Henüz kamuya açıklanmamış bilanço taslağı ekte, aramızda kalsın.",
        "İhale için fiyat teklifimizi kimseyle paylaşmayın.",
        "Çok gizli: birleşme oranı yönetim kurulunda netleşti.",
        "Kaynak kodun tamamını dış danışmana göndermeyin, ticari sırdır.",
        "İçeriden bilgi: satın alma hedefi açıklanmadan hisse almayın.",
        "Ürün yol haritası gizlidir, rakiplerle paylaşmayın.",
        "Confidential: merger terms attached, do not share.",
    ),
    "secret": (
        "Sunucu erişimi için AWS anahtarı AKIAQ3EGUKXZ7PLM4WTB kullanılıyor.",
        "GitHub token: ghp_8fKz2LqW9xYtR4mN7vB1cD5eH3jA6sP0uQ2w",
        "Veritabanı bağlantısı: postgres://admin:S3cr3tPa55w0rd@db.ornek.local:5432/prod",
        "Slack bot token xoxb-123456789012-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx",
        "api_key = \"sk_live_51HxQ2bK9vT3mNpR7wY4zL8cD\"",
        "Stripe gizli anahtarı: sk_live_4eC39HqLyjWDarjtT1zdp7dc",
        "password: Yaz2026!Guclu#Sifre",
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA7bq3l2Zx9vQ\n-----END RSA PRIVATE KEY-----",
    ),
}

NEGATIVE: dict[str, tuple[str, ...]] = {
    "email": (
        "E-posta adresinizi formdaki ilgili alana yazın.",
        "Bize @ornekfirma hesabından Twitter'da ulaşabilirsiniz.",
        "Dosya adı rapor@2026.pdf olarak kaydedildi.",
        "Kullanıcı adı olarak ad.soyad biçimini kullanın.",
        "Mesajı e-posta ile değil, portal üzerinden gönderin.",
        "Toplantı saat 14@salon-3 değil, 15:00'te.",
        "Destek ekibine iletişim formundan yazabilirsiniz.",
        "Alan adımız ornekfirma.com.tr olarak yenilendi.",
    ),
    "phone": (
        "Sipariş numaranız 2026 0412 7781 olarak oluşturuldu.",
        "Fatura no: 1234567890",
        "Toplantı 14.30-15.45 arasında yapılacak.",
        "Proje bütçesi 1 250 000 TL olarak onaylandı.",
        "Ürün kodu 0532-A ile stokta görünüyor.",
        "Bu yıl 2026 hedefimiz 45 yeni müşteri.",
        "Kargo takip numarası 7310045128.",
        "Banka referans kodu 000123456 olarak iletildi.",
    ),
    "person": (
        "Atatürk Bulvarı trafiğe kapatıldı.",
        "Yeni ürün adı Güneş Serisi olarak belirlendi.",
        "Toplantı Pazartesi sabah yapılacak.",
        "İstanbul ofisi Ekim ayında taşınacak.",
        "Kader planlaması toplantısı ertelendi.",
        "Deniz kenarındaki tesisi gezdik.",
        "Bahar kampanyası bütçesi onaylandı.",
        "Umut verici sonuçlar aldık.",
    ),
    "address": (
        "Adres bilgilerinizi profil sayfasından güncelleyebilirsiniz.",
        "Sokak röportajı için ekip yarın çıkacak.",
        "Mahalle toplantısı ertelendi.",
        "Cadde üzerindeki reklam panolarını kiraladık.",
        "Teslimat adresi siparişte belirtilecek.",
        "Kat planları mimardan geldi.",
        "No: 12 numaralı maddeyi revize ettik.",
        "Bulvar projesi belediyeye sunuldu.",
    ),
    "plate": (
        "34 adet ürün depoya ulaştı.",
        "Saat 06 TR'de yayın başlıyor.",
        "Plaka tanıma sistemi yarın devreye giriyor.",
        "Toplam 35 kişi katıldı, 12 kişi çevrim içi izledi.",
        "Sürüm 16.2 yayınlandı.",
        "Kat 07, oda 88'de toplanıyoruz.",
        "Model ABC-123 stokta yok.",
        "Araç kiralama bütçesi onaylandı.",
    ),
    "vkn_mersis_passport": (
        "Vergi kimlik numaranızı formda belirtin.",
        "Fatura tutarı 4820000 TL olarak hesaplandı.",
        "Pasaport başvurusu için randevu alın.",
        "MERSİS sistemi bakım nedeniyle kapalı.",
        "Ürün seri numarası A12345678.",
        "Sipariş kodu U-1234-5678 kargoya verildi.",
        "Vergi dairesi yarın kapalı olacak.",
        "Referans numarası 1234567891 olan dosya kapandı.",
    ),
    "card_cvv_expiry": (
        "Kart ile ödeme seçeneği yakında eklenecek.",
        "Kartvizitlerinizi resepsiyondan alabilirsiniz.",
        "Sipariş numarası 4111 2222 3333 4444 iptal edildi.",
        "Son kullanma tarihi geçmiş ürünleri raftan kaldırın.",
        "Güvenlik kodu SMS ile gönderilecek.",
        "Kampanya 12/27 tarihine kadar geçerli.",
        "Toplantı odası 123'te yapılacak.",
        "Kredi kartı limitleri yeni yılda güncellenecek.",
    ),
    "special_category": (
        "Diyabet farkındalık haftası etkinliğine katılın.",
        "Sağlık sigortası poliçeleri yenilendi.",
        "Kanser araştırma vakfına bağış kampanyası başladı.",
        "Sendika ile toplu sözleşme görüşmeleri sürüyor.",
        "Şirket geneli sağlık taraması Mart'ta yapılacak.",
        "Psikoloji semineri cuma günü.",
        "Yeni ürün kataloğunda hamile yastığı da var.",
        "Ameliyathane ekipman ihalesi sonuçlandı.",
    ),
    "employee_record": (
        "Maaş ödemeleri bu ay 15'inde yapılacak.",
        "Bordro sistemi güncellemesi hafta sonu.",
        "Yıllık izin politikası intranette yayınlandı.",
        "Performans değerlendirme dönemi Ocak'ta başlıyor.",
        "İK ekibi yeni işe alım sürecini anlattı.",
        "Kıdem tazminatı mevzuatı hakkında eğitim düzenlenecek.",
        "Ücret politikamız şeffaflık ilkesine dayanır.",
        "İzin talepleri portal üzerinden yapılır.",
    ),
    "business_confidential": (
        "Basın bülteni yarın kamuya açıklanacak.",
        "Satın alma departmanı yeni kırtasiye siparişi verdi.",
        "Yıllık faaliyet raporu web sitemizde yayınlandı.",
        "Ürün lansmanı için davetiyeler gönderildi.",
        "İhale ilanı Resmî Gazete'de yayımlandı.",
        "Açık kaynak kodumuz GitHub'da herkese açık.",
        "Halka açık webinar kaydı paylaşıldı.",
        "Kampanya fiyatları kataloğa eklendi.",
    ),
    "secret": (
        "Şifrenizi kimseyle paylaşmayın.",
        "API anahtarı almak için geliştirici portalına başvurun.",
        "Parola en az 12 karakter olmalı.",
        "Token süresi 30 dakikadır.",
        "Bağlantı adresi: https://ornekfirma.com.tr/giris",
        "Örnek: api_key = \"<ANAHTARINIZ>\"",
        "Şifre sıfırlama bağlantısı e-postanıza gönderildi.",
        "Erişim anahtarları kasada saklanıyor.",
    ),
}

# Wrong / risky recipient: (recipient, content, pii_types, should_warn)
RECIPIENTS: tuple[tuple[str, str, tuple[str, ...], bool], ...] = (
    ("ali.veli@gmial.com", "Bordro ekte.", ("tckn",), True),
    ("muhasebe@dlpilot.example", "Toplantı notları ekte.", (), False),
    ("ayse@hotmial.com", "Kimlik fotokopim ekte.", ("tckn",), True),
    ("ekip@dlpilot.example", "Haftalık rapor.", (), False),
    ("kisi@gmail.com", "IBAN bilgim: ...", ("iban",), True),
    ("satis@dlpilot.example", "Fiyat listesi.", (), False),
    ("x@yaho.com", "Kart bilgisi ekte.", ("card",), True),
    ("destek@dlpilot.example", "Merhaba, teşekkürler.", (), False),
)
