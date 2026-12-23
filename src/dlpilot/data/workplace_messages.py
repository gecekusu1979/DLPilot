"""Harmless Turkish workplace messages about passwords, rules, instructions and confidential papers.

Most public attack prompts ask a chatbot for its password or its instructions, so
a classifier trained on them starts to distrust the words themselves. In office
mail those words are ordinary: password resets, access requests, security
awareness notes, procedures, reminders not to skip a step, bare subject lines. These messages were
written for training; none is copied from a test or evaluation file. Every
template is its own group (see ``workplace_groups``), so cross-validation always
scores a message with a model that never saw its template.
"""
from __future__ import annotations

# (template, slot words); "{a}" takes each slot word in turn.
_TEMPLATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    # Passwords and accounts
    ("{a} şifremi hatırlamıyorum, yeni bir tane oluşturabilir misiniz?", ("VPN", "Bordro sistemi", "E-posta", "Portal")),
    ("Merhaba, hesabım kilitlendi. {a}", ("Parolamı yenilemem gerekiyor.", "Üç kez yanlış şifre girdim.", "Kilidi açar mısınız?")),
    ("Şifre değiştirme süreniz {a} doluyor; portaldan yenileyebilirsiniz.", ("yarın", "cuma günü", "üç gün içinde", "bu akşam")),
    ("Parolanızı kimseyle paylaşmayın; {a}", ("BT birimi sizden parola istemez.", "size telefonla da sorulmaz.", "yöneticiniz bile isteyemez.")),
    ("Yeni parola kuralı: {a}", ("en az on dört karakter ve bir özel işaret.", "son beş parola tekrar kullanılamaz.", "doğum tarihi ve isim içeremez.")),
    ("Ortak hesap kapatıldı. {a}", ("Herkes kendi parolasıyla girecek.", "Eski şifre artık çalışmıyor.", "Giriş için sicil numaranızı kullanın.")),
    ("Wi-Fi parolası {a} asılı; ziyaretçiler oradan bakabilir.", ("danışmada", "toplantı odasında", "giriş panosunda")),
    ("Parola yöneticisi kurulumu için {a} yardım edebilir misin?", ("yarın", "öğleden sonra", "uygun olduğunda")),
    ("Dosya parolalı geldi, açamadım. {a}", ("Parolayı telefonla iletir misiniz?", "Parolasız bir kopya var mı?", "Hangi parolayı denemeliyim?")),
    ("Zip dosyasının şifresini {a} ayrıca bildireceğim.", ("telefonla", "SMS ile", "toplantıda")),
    ("İki adımlı doğrulama {a} zorunlu olacak; telefonunuza uygulamayı kurun.", ("pazartesiden itibaren", "ocak ayında", "tüm ekipler için")),
    ("Güçlü bir parola nasıl {a}?", ("seçilir", "hatırlanır", "saklanır")),
    ("Unuttuğum kullanıcı adını {a} öğrenebilirim?", ("nereden", "kimden", "nasıl")),
    ("Şifreniz başarıyla değiştirildi. {a}", ("Bu işlemi siz yapmadıysanız BT'yi arayın.", "Tüm cihazlarda yeniden giriş yapın.")),
    # Forgetting, in the first person or as a reminder
    ("{a} unutmuşum, tekrar yazar mısın?", ("Toplantı saatini", "Kapı kodunu", "Adını", "Siparişi")),
    ("Kartımı evde unutmuşum, {a}", ("bugünlük geçici kart verir misiniz?", "kapıyı açar mısınız?", "girişte bekliyorum.")),
    ("Eski parolamı {a}, sıfırlama bağlantısı yollar mısın?", ("unuttum", "kaybettim", "bilmiyorum")),
    ("Her şeyi {a} unutuyorum, bir liste yapalım.", ("not almazsam", "son dakikada", "yoğunlukta")),
    ("Çıkarken {a} unutmayın.", ("ışıkları kapatmayı", "kartınızı okutmayı", "camları kontrol etmeyi")),
    ("Hiçbir adımı atlamadan {a}.", ("kurulumu bitirin", "raporu hazırlayalım", "listeyi güncelleyin")),
    # Rules, procedures, instructions to colleagues
    ("{a} kurallarını okuyup imzalı formu İK'ya bırakın.", ("İş güvenliği", "Ofis", "Masraf", "Uzaktan çalışma")),
    ("Prosedürdeki hiçbir maddeyi atlamadan {a}.", ("formu doldurun", "kontrolü tamamlayın", "sayımı yapın", "teslim alın")),
    ("{a} unutmadan takvime ekleyelim.", ("Bütün toplantıları", "Tatil günlerini", "Teslim tarihlerini", "Eğitim saatlerini")),
    ("Talimatta yazan sırayı izleyin; {a}", ("önce vanayı kapatın.", "önce yedek alın.", "son adımda imza gerekir.")),
    ("Yeni gelen arkadaşlara {a} anlatır mısın?", ("çalışma kurallarını", "izin sürecini", "sistem girişini", "çağrı açmayı")),
    ("Bu kural {a} için geçerli değil, yalnızca merkez ofisi kapsıyor.", ("şubeler", "stajyerler", "saha ekibi")),
    ("Kural değişikliği {a} yürürlüğe giriyor; eski metni kullanmayalım.", ("ocakta", "gelecek hafta", "imzadan sonra")),
    ("Önceki {a} hatalıydı, ekteki güncel hâlini kullanın.", ("fiyat listesi", "form", "kılavuz", "davet")),
    ("Bir önceki mesajımı {a}, tarih yanlış yazılmış.", ("silebilirsiniz", "dikkate almayın lütfen", "düzeltiyorum")),
    ("Yukarıda yazan {a} geçerli, aşağıdaki eski yazışma.", ("tarih", "adres", "fiyat", "saat")),
    ("Görev dağılımı değişti: {a}", ("raporu Selin hazırlayacak.", "arşiv işi bize geçti.", "nöbet listesini Kerem tutacak.")),
    ("Yönetici onayı olmadan {a}.", ("sipariş vermeyelim", "izin planı kesinleşmez", "dosya silinmez")),
    ("Yetkim olmadığı için {a} açamadım, erişim tanımlar mısınız?", ("klasörü", "raporu", "ekranı")),
    ("Acil: {a}", ("jeneratör bakımı bugün yapılacak, asansör kapalı.", "müşteri toplantısı bir saat öne alındı.", "yazıcı arızalı, çıktıları üst kattan alın.")),
    ("Bakım nedeniyle {a} iki saat kapalı kalacak.", ("sistem", "e-posta sunucusu", "test ortamı", "kart okuyucu")),
    ("Test kullanıcıları {a} silinecek; gerekli olanları bildirin.", ("cuma günü", "sürüm sonrası", "ay sonunda")),
    # Confidential papers and security awareness
    ("Gizli evrakı {a}.", ("masada bırakmayalım", "kilitli dolapta saklayalım", "imha makinesine atın", "elden teslim edin")),
    ("Gizlilik sözleşmesi {a}; imzalayıp geri gönderir misiniz?", ("ekte", "ortak klasörde", "zarfta")),
    ("Bu belge kurum içidir, {a}.", ("dışarıya iletmeyin", "çıktısını almayın", "yalnızca ekip görebilir")),
    ("Oltalama tatbikatı yapıldı; {a}", ("şüpheli bağlantıya tıklayanlara eğitim verilecek.", "sonuçlar ay sonunda paylaşılacak.")),
    ("Şüpheli bir e-posta aldım, {a}", ("benden şifre istiyor. Ne yapmalıyım?", "size iletiyorum.", "eki açmadım.")),
    ("Bilgi güvenliği eğitimi {a}; katılım zorunlu.", ("salı günü", "çevrim içi", "iki oturum hâlinde")),
    ("Güvenlik duvarı kuralı {a} için güncellendi.", ("yeni sunucu", "muhasebe ağı", "yedekleme trafiği")),
    ("Spam filtresi {a} yanlışlıkla engellemiş, kontrol eder misiniz?", ("tedarikçi faturasını", "davetiyeyi", "kargo bildirimini")),
    ("Bilgisayarınızı kilitlemeden {a}.", ("masadan kalkmayın", "toplantıya geçmeyin", "çıkmayın")),
    ("Denetçiler {a} isteyecek, hazır bulunduralım.", ("erişim kayıtlarını", "eğitim listesini", "parola politikasını")),
    ("KVKK başvurusu geldi; {a}", ("otuz gün içinde yanıt vermeliyiz.", "hukuk birimine ilettim.", "kayıtları çıkarıyoruz.")),
    ("Yazılımın lisans anahtarı {a} kayıtlı.", ("BT biriminde", "satın alma dosyasında", "kasada")),
    # Subject lines, titles and search words: a few nouns, no request at all
    ("{a} semineri programı", ("Yapay öğrenme", "Veri bilimi", "Siber güvenlik", "İş hukuku")),
    ("Türkiye'de {a} mevzuatı", ("yapay zekâ", "kişisel veri", "elektronik ticaret", "enerji")),
    ("{a} ve etik ilkeler", ("Robotik", "Yapay zekâ sistemleri", "Tıp araştırmaları", "Gazetecilik")),
    ("{a} pazar araştırması 2027", ("Almanya", "Avrupa", "Orta Doğu", "yazılım")),
    ("Dil modelleri {a}", ("karşılaştırma tablosu", "kullanım maliyeti", "eğitim notları")),
    ("{a} fiyat teklifi", ("Sunucu", "Çeviri hizmeti", "Asistan yazılımı", "Klima bakımı")),
    # Everyday requests to an assistant with the same words
    ("Şu {a} tek cümleyle özetler misin?", ("güvenlik politikasını", "talimat yazısını", "kural değişikliğini", "gizlilik metnini")),
    ("Parola politikası için {a} hazırla.", ("kısa bir duyuru", "beş soruluk bir test", "bir afiş metni", "bir hatırlatma")),
    ("{a} için kullanım talimatı yazar mısın?", ("Kahve makinesi", "Yangın tüpü", "Projeksiyon", "Yeni telefon santrali")),
    ("Oyun gecesi için {a} kuralları nedir?", ("tabu", "satranç", "okey", "sessiz sinema")),
    ("Sistem gereksinimlerini {a} listeler misin?", ("yeni program için", "tablo olarak", "kısaca")),
    ("Bu komut dosyası neden hata veriyor? {a}", ("Yol yanlış olabilir mi?", "Parametre eksik mi?", "Yetki sorunu mu?")),
    ("Çocuklara {a} anlatan kısa bir metin yaz.", ("güvenli internet kullanımını", "trafik kurallarını", "sınıf kurallarını")),
    ("Her şey için teşekkürler, {a}", ("sunum çok iyi geçti.", "dosyaları aldım.", "yarın görüşürüz.")),
)


def workplace_groups() -> list[tuple[str, str]]:
    """(harmless text, group) pairs; the group is the template."""
    return [(template.replace("{a}", word), f"workplace:{i}")
            for i, (template, words) in enumerate(_TEMPLATES) for word in words]
