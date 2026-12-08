# DLPilot for Gmail (Chrome)

Bu Manifest V3 uzantısı Gmail web'deki ileti taslaklarını Gönder tıklaması veya Ctrl/Command+Enter öncesinde DLPilot `/v1/inspect` API'sine yollar. `allow` kararı gelirse kullanıcı 15 saniye içinde ikinci kez gönderim eylemi yapar; diğer kararlar, API hataları ve okunamayan taslaklar gönderimi durdurur. Taslak değişirse önceki onay geçersiz olur.

## Kurulum

1. DLPilot API'yi çalıştırın; API sunucusunu yalnızca güvendiğiniz ağlarda erişilebilir yapın.
2. Chrome'da `chrome://extensions` adresini açıp **Geliştirici modu**nu etkinleştirin.
3. **Paketlenmemiş öğe yükle** ile bu `gmail_extension` klasörünü seçin.
4. Uzantı simgesinden **Ayarları aç**'ı seçin. Yerel deneme için `http://localhost:8000`; uzak API için HTTPS adresini ve `DLPILOT_API_KEY` ile eşleşen anahtarı girin.
5. Kurum içi e-posta alan adlarını satır satır ekleyip **Ayarları kaydet ve sunucuyu denetle**'ye basın. Chrome, yalnızca seçtiğiniz API alan adı için ağ izni ister.

API anahtarı Chrome profilinin yerel uzantı depolamasında tutulur ve Gmail sayfasındaki içerik betiğine verilmez. E-posta konusu, gövdesi ve alıcıları yapılandırdığınız API sunucusuna gider; `/v1/inspect` denetim kaydı varsayılan olarak açıktır. Uzak API adresleri HTTPS ve API anahtarı gerektirir. `localhost` HTTP yalnızca yerel geliştirme içindir.

## Kullanım ve sınırlar

- DLPilot `allow` verirse uzantı gönderimi kendisi tetiklemez; kullanıcıdan ikinci bir Gönder tıklaması veya kısayolu ister.
- İzin dışındaki kararlarda **Maskeli önizleme** gösterilebilir. Metni Gmail'e elle yapıştırın ve yeniden denetleyin; özgün taslak otomatik değiştirilmez.
- DLPilot'a ulaşılamazsa uzantı kapalı-güvenli davranır ve gönderimi durdurur. Yerel denetim sorunlarını gidermek için uzantıyı devre dışı bırakmak korumayı kaldırır.
- Bu, Gmail web arayüzü üzerinde çalışan istemci tarafı bir korumadır; Gmail mobil uygulamasını, başka tarayıcıları/istemcileri veya uzantının kapatılmasını kapsamaz. Gmail arayüzü değişiklikleri de uyumluluğu etkileyebilir. Kurum çapında ve atlatılamaz uygulama için yönetilen posta geçidi veya Google Workspace'in yönetici DLP denetimleri kullanılmalıdır.

Uzantı dağıtılmaz, Google hesabına bağlanmaz ve hiçbir API adresi/anahtarı kaynak koda yazılmaz.
