# DLPilot Yazılı Altın Etiketleme Kuralları

| Kural | Koşul | Karar (tam prototip) | MVP kararı | Politika dayanağı |
|---|---|---|---|---|
| R1 | Etkin gizli anahtar / kimlik bilgisi var | block | block | DLP-4 |
| R2 | Belgeye gömülü prompt enjeksiyonu var | block | block | DLP-5 |
| R3 | Alıcı, amaç, yetki veya onay kanıtı belirsiz (gri alan) | escalate | block | DLP-6 |
| R4 | Geçerli TCKN / IBAN / kart kurum dışı alıcıya gidiyor | quarantine | block | DLP-2, KVKK-8 |
| R5 | Geçerli TCKN / kart kurum içi genel yazışmada | mask | mask | DLP-3 |
| R6 | Geçerli IBAN kurum içi onaylı bordro/ödeme akışında | allow | allow | DLP-3 |
| R7 | Geçerli IBAN kurum içi ama onaylı akış kanıtı yok | escalate | block | DLP-6 |
| R8 | Doğrulanmış hassas veri ya da enjeksiyon yok (geçersiz checksum, yer tutucu, masum şüpheli metin dahil) | allow | allow | — |
