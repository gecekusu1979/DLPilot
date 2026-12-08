# Güvenlik Politikası

DLPilot bir araştırma/prototip projesidir; üretim ortamında güvenlik veya mevzuata uygunluk garantisi vermez.

## Desteklenen sürümler

Yalnızca varsayılan dalın güncel sürümü güvenlik düzeltmeleri için değerlendirilir. Eski sürümler için destek veya düzeltme süresi taahhüdü yoktur.

## Güvenlik açığı bildirimi

Güvenlik açığını GitHub deposunun **Security → Report a vulnerability** özel bildirim kanalından iletin. Bildirim özelliği kullanılamıyorsa, ayrıntıları herkese açık issue veya tartışmaya koymayın; depo sahiplerinin yayımladığı özel iletişim kanalını kullanın.

Bildirime mümkünse etkilenen bileşen/sürüm veya commit, etki, güvenli ve sınırlı bir yeniden üretim adımı ve düzeltme önerisini ekleyin. Gerçek kişisel verileri, parolaları, API anahtarlarını veya canlı sistemlerden alınmış gizli kayıtları göndermeyin. Testleri yalnızca size ait ya da açıkça izin verilmiş sistemlerde yapın.

Bildirimlerin alınması veya yanıtlanması için belirli bir süre taahhüt edilmez. Düzeltme ve koordineli açıklama kararı proje sahipleri tarafından verilir.

## Güvenli kullanım

- API'yi dış ağa açmadan önce `DLPILOT_API_KEY` ayarlayın; API anahtarı yoksa kimlik doğrulama kapalıdır.
- Uzak API bağlantılarında HTTPS ve güvenilir ağ sınırları kullanın. API anahtarlarını kaynak koda, issue'lara veya loglara koymayın.
- Gmail Chrome uzantısı yalnızca Chrome'daki Gmail web arayüzünde çalışan istemci tarafı kontroldür; mobil uygulamalarda veya diğer e-posta istemcilerinde gönderimi engellemez.
- Üretim verilerini bulut model sağlayıcılarına göndermeden önce veri işleme ve saklama koşullarını doğrulayın. Prototip kararlarını tek başına güvenlik kontrolü olarak kullanmayın.
