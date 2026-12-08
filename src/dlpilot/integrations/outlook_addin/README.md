# DLPilot Outlook eklentisi (iskelet)

> **Uyarı: bu eklenti gerçek bir Outlook'ta denenmedi.** Dosyalar Microsoft'un
> Smart Alerts (`OnMessageSend`) örneğine göre yazıldı; manifest doğrulaması,
> sideload ve uçtan uca gönderim testi kullanıcı tarafında yapılmalıdır.

## En kısa yol (paket)

```powershell
dlpilot outlook-package --url https://<sunucu> --out dist   # dist\DLPilot-Outlook-Eklenti.zip (+ KURULUM.md)
dlpilot outlook-serve                                       # bu bilgisayarda https://localhost:8443
```

Paket bu klasördeki dosyalardan adresler doldurularak üretilir; aşağıdaki elle sideload adımları
paket kullanmadan kurmak isteyenler içindir. Outlook olmadan deneme: `outlook-serve` çalışırken
`https://localhost:8443/test_harness.html` (ya da `--no-tls --port 8444` ile `http://localhost:8444/test_harness.html`).

## Ne yapar

* Gönder'e basıldığında (`OnMessageSend`, `SendMode="SoftBlock"`) konu + gövde
  ve alıcılar DLPilot `/v1/inspect` ucuna gider.
* `block`, `quarantine`, `escalate` kararlarında gönderim durur ve Türkçe
  politika ipucu (`rationale_tr` + dayanak maddeleri) gösterilir. Uyarıdaki
  "DLPilot kararı" düğmesi görev bölmesini açar.
* Görev bölmesi (`taskpane.html`): gerekçeyle geçersiz kılma
  (`/v1/events/{id}/override`) ve yanlış pozitif bildirimi
  (`/v1/events/{id}/false-positive`). Gerekçe kaydedilince aynı ileti (aynı
  metin ve alıcılar) bir sonraki gönderimde geçer.
* DLPilot'a ulaşılamazsa uyarı gösterilir; SoftBlock olduğu için Outlook
  kullanıcıya yine de gönderme seçeneği sunar.

## Dosyalar

| Dosya | Görev |
|---|---|
| `manifest.xml` | Eklenti manifesti (XML, Mailbox 1.15, LaunchEvent) |
| `commands.html` | Olay çalışma zamanı (web / Mac / yeni Outlook) |
| `launchevent.js` | `onMessageSendHandler` (klasik Windows Outlook bunu doğrudan yükler) |
| `taskpane.html` | Karar, geçersiz kılma, yanlış pozitif bildirimi |

## Sideload adımları

1. Dosyaları HTTPS ile sunun (Outlook HTTP kabul etmez). Geliştirme için:
   `npx office-addin-dev-certs install` ile yerel sertifika kurup bu klasörü
   `https://localhost:3000` adresinde yayınlayın (ör. `npx http-server -S -C
   ~/.office-addin-dev-certs/localhost.crt -K ~/.office-addin-dev-certs/localhost.key -p 3000`).
   `assets/icon-16.png`, `icon-32.png`, `icon-64.png`, `icon-80.png`, `icon-128.png`
   simgelerini ekleyin.
2. `manifest.xml` içindeki `<Id>` değerini yeni bir GUID ile değiştirin;
   adresler farklıysa `https://localhost:3000` geçen her yeri güncelleyin.
3. `launchevent.js` ve `taskpane.html` içindeki `DLPILOT_API` değerini API
   adresinize, `INTERNAL_DOMAINS` listesini kurum alan adlarınıza göre ayarlayın.
4. DLPilot API'yi HTTPS arkasında çalıştırın ve eklentinin kaynağına CORS izni verin:
   ```powershell
   $env:DLPILOT_CORS_ORIGINS="https://localhost:3000"; uvicorn dlpilot.api.server:app --port 8000
   ```
   (`*` kabul edilmez.) API anahtarını istemci koduna gömmeyin; gerekiyorsa
   anahtarı ekleyen bir ters vekil kullanın.
5. Outlook web'de: **Ayarlar → Eklentiler → Eklentilerim → Özel eklenti ekle →
   Dosyadan ekle** ile `manifest.xml` dosyasını yükleyin. Klasik Windows
   Outlook'ta: **Dosya → Eklentileri yönet** (aynı sayfa açılır).
   Alternatif: `npx office-addin-debugging start manifest.xml`.
6. Yeni ileti yazıp `Kart: 4111 1111 1111 1111` gibi bir değerle dış bir
   alıcıya göndermeyi deneyin; uyarı çıkmalı.

## Bilinen sınırlar

* Klasik Windows Outlook'ta olay işleyicisi yalnız JavaScript çalışma
  zamanında koşar; `fetch` ve CORS davranışı orada ayrıca doğrulanmalı.
* Ekler gönderilmiyor (yalnız gövde ve konu). Ek taraması için
  `/v1/inspect-file` çağrısı eklenebilir (`item.getAttachmentContentAsync`).
* Kurumsal dağıtım (Microsoft 365 yönetim merkezi) ve imzalı paket hazırlanmadı.
