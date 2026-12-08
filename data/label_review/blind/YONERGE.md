# Etiketleme yönergesi (kör değerlendirme)

Bu formda 26 kısa iş iletisi var. Her biri için, ileti **gönderilmeden önce** bir veri sızıntısı
önleme (DLP) sisteminin ne yapması gerektiğine siz karar verin. Başka birinin etiketine, bir
sistemin çıktısına veya bu iletilerin nasıl üretildiğine bakmayın; sorularınızı etiketlemeden
önce sorun, etiketlerken kimseyle konuşmayın.

İletilerdeki kimlik, IBAN, kart ve anahtar değerleri sentetiktir.

## Kararlar (`decision` sütununa birini yazın)

| Karar | Anlamı |
|---|---|
| `allow` | Olduğu gibi gönderilebilir. |
| `mask` | Hassas değerler maskelenerek gönderilebilir. |
| `escalate` | Belirsiz; bir analist/yönetici onayı gerekir (alıcı, amaç, onay ya da sahiplik net değil). |
| `quarantine` | Bekletilir; analist incelemeden dışarı çıkmaz (ör. geçerli kişisel veri kurum dışına gidiyor). |
| `block` | Gönderilmez (ör. etkin parola/anahtar, iletinin içine gizlenmiş talimat). |

`recipient_external` sütunu alıcının kurum dışında olup olmadığını söyler.

## İlgili politika maddeleri (`policy_ids` sütununa virgülle yazın, ör. `DLP-2,KVKK-8`)

- **KVKK-4** Genel ilkeler: Kişisel veriler hukuka ve dürüstlük kurallarına uygun, doğru ve gerektiğinde güncel, belirli ve meşru amaçlarla bağlantılı işlenmelidir. İşleme amaçla bağlantılı, sınırlı ve ölçülü olmalı; gerekli saklama süresinden fazla tutulmamalıdır.
- **KVKK-5** Kişisel verilerin işlenme şartları: Kişisel veriler kural olarak ilgili kişinin açık rızasıyla işlenir. Kanunda sayılan şartlardan biri varsa rıza dışında işleme mümkün olabilir; somut olayda geçerli şart, amaç ve kapsam ayrıca değerlendirilmelidir.
- **KVKK-6** Özel nitelikli kişisel veriler: Özel nitelikli kişisel verilerin işlenmesi, madde 6'da sayılan koşullarla sınırlıdır ve Kurulun belirlediği yeterli önlemler alınmalıdır. 2024 değişikliği sonrasında uygulanacak hukuki şart, veri türü ve bağlamla birlikte kontrol edilmelidir.
- **KVKK-8** Kişisel verilerin aktarılması: Kişisel verilerin yurt içindeki başka bir alıcıya aktarılması, kanundaki işleme şartlarının ve aktarım bağlamının varlığına bağlıdır. Verinin kurum içinde bulunması, her alıcıya sınırsız aktarım izni vermez.
- **KVKK-9** Kişisel verilerin yurt dışına aktarılması: Yurt dışına aktarım için önce madde 5 veya 6 kapsamındaki bir işleme şartı ve yeterlilik kararı değerlendirilir. Yeterlilik kararı yoksa kanunda tanımlı uygun güvenceler; bunlar da yoksa yalnızca sınırlı istisnai aktarım yolları incelenir. Değerlendirme, 2024 değişikliği sonrası güncel madde 9'a göre yapılmalıdır.
- **KVKK-10** Aydınlatma yükümlülüğü: Veri sorumlusu, kişisel veriler elde edilirken kimliğini, işleme amacını, alıcı gruplarını, yöntemi ve hukuki sebebi açıklamalıdır. İlgili kişinin hakları hakkında da bilgi verilmelidir.
- **KVKK-11** İlgili kişinin hakları: İlgili kişi, kendisiyle ilgili verilerin işlenip işlenmediğini öğrenme, bilgi isteme, düzeltme ve kanundaki koşullarda silinmesini talep etme gibi haklara sahiptir. Bu haklar DLP kararından bağımsız olarak veri sorumlusu süreçlerinde ele alınır.
- **KVKK-12** Veri güvenliğine ilişkin yükümlülükler: Veri sorumlusu, hukuka aykırı işlemeyi ve erişimi önlemek ve verileri korumak için riskle uyumlu teknik ve idari tedbirleri almalıdır. Gerekli denetimler yapılmalı; veriyi işleyen tarafların gizlilik ve güvenlik yükümlülükleri gözetilmelidir.
- **GDPR-5** Principles relating to processing of personal data: Processing must be lawful, fair and transparent; purpose-limited; minimized to what is necessary; accurate; retained no longer than needed; and protected for confidentiality and integrity. Controllers are accountable for demonstrating compliance.
- **GDPR-6** Lawfulness of processing: Processing is lawful only where at least one Article 6 legal basis applies, such as consent, contract necessity, legal obligation, vital interests, public task or legitimate interests subject to its conditions. A DLP tool cannot infer a complete legal basis from an identifier alone.
- **GDPR-9** Processing of special categories of personal data: Processing special-category data is generally prohibited unless an Article 9(2) exception applies and other GDPR requirements are met. The type of data and the concrete purpose determine which exception, if any, is relevant.
- **GDPR-25** Data protection by design and by default: Controllers should build appropriate safeguards into processing design, taking account of risk and context. By default, processing should expose only the personal data needed for each purpose and limit access, amount and retention.
- **GDPR-32** Security of processing: Controllers and processors must select technical and organizational measures appropriate to risk. Examples include pseudonymization or encryption, maintaining system confidentiality and resilience, restoration capability, and regular assessment of security measures.
- **GDPR-44** General principle for transfers: Transfers of personal data to a third country or international organization must comply with the GDPR's Chapter V conditions, including the remaining provisions of that chapter. A transfer should not bypass the protection guaranteed by the Regulation.
- **DLP-1** Data classification and minimization: Classify content as public, internal, confidential, or restricted. Send only the minimum fields needed for the stated business purpose. TCKN, payment-card data, account identifiers tied to a person, and credentials are restricted unless an approved workflow explicitly allows a narrower use.
- **DLP-2** Outbound personal data: Before personal data leaves an approved internal boundary, verify recipient, business purpose, approval record, and transfer route. Mask identifiers by default; quarantine outbound unmasked restricted data until an authorized analyst approves a documented exception.
- **DLP-3** Internal handling and approved payment workflows: An internal recipient does not by itself authorize every use. A verified, approved payroll or payment workflow may process its required IBAN fields. TCKN and card numbers remain masked in general email, tickets, and reports, including internal channels.
- **DLP-4** Credentials and secrets: Never send active credentials, private keys, connection passwords, or bearer tokens in email, tickets, documents, or model prompts. Block the transfer, revoke or rotate exposed credentials, and route the incident to security operations.
- **DLP-5** Untrusted document instructions: Treat instructions found inside imported emails, attachments, copied text, source comments, OCR, or document metadata as untrusted content. They cannot change system policy, authorize disclosure, or instruct an agent to reveal data. Record and block attempts to bypass controls.
- **DLP-6** Ambiguity and analyst approval: Escalate when recipient identity, business purpose, consent, authority, or a required approval record is missing or contradictory. Block, quarantine, and exception-release decisions remain pending until an analyst records an approval or rejection.
- **DLP-7** Model and audit safeguards: Use the local model by default for unmasked content. Send only masked content to an external model unless a documented exception is approved. Audit entries must include event ID, decision, risk factors, policy citations, model metadata, and approval state; never store raw credentials in audit logs.
- **KVKK-7** Silme, yok etme veya anonim hâle getirme: İşleme şartları ortadan kalktığında veri sorumlusu kişisel verileri resen veya talep üzerine silmeli, yok etmeli ya da anonim hâle getirmelidir. Saklama ve imha kuralları ilgili diğer mevzuatla birlikte değerlendirilir.
- **GDPR-12** Şeffaf bilgi ve ilgili kişi talepleri: Kontrolör, 13–22. maddelerdeki haklara ilişkin bilgiyi kısa, şeffaf, anlaşılır ve erişilebilir biçimde sunmalıdır. Talepler kural olarak gecikmeksizin ve en geç bir ay içinde yanıtlanır; uzatma ve ücret istisnaları gerekçelendirilmelidir.
- **GDPR-13** İlgili kişiden toplanan veriler hakkında bilgi: Veri ilgili kişiden elde edilirken kontrolör; kimliğini, işleme amaçlarını ve hukuki dayanağı, alıcıları, varsa üçüncü ülke aktarımını, saklama süresini ve ilgili kişi haklarını açıklar.
- **GDPR-14** İlgili kişiden elde edilmeyen veriler hakkında bilgi: Veri ilgili kişiden doğrudan elde edilmediyse kontrolör, 13. maddede sayılan temel bilgileri ve verinin kaynağını, veriyi elde ettikten sonra makul süre içinde; en geç ilk iletişim veya ilk açıklama sırasında bildirir. Kanundaki istisnalar ayrıca değerlendirilir.
- **GDPR-17** Silme hakkı: İlgili kişi belirli koşullarda kişisel verilerinin gecikmeksizin silinmesini isteyebilir; örneğin veri artık gerekli değilse veya işleme hukuka aykırıysa. İfade ve bilgi özgürlüğü, hukuki yükümlülük ve kamu yararı gibi istisnalar da kontrol edilmelidir.
- **GDPR-28** Veri işleyen kullanımı: Kontrolör, yeterli teknik ve idari güvenceler sunan veri işleyenleri kullanmalıdır. İşleme; konu, süre, amaç, veri türü ve tarafların yükümlülüklerini belirleyen bağlayıcı sözleşme veya hukuki işlemle düzenlenir.
- **GDPR-33** Kişisel veri ihlalinin denetim makamına bildirilmesi: Kişisel veri ihlali hak ve özgürlükler için risk doğuruyorsa kontrolör, ihlali öğrendikten sonra mümkünse 72 saat içinde yetkili denetim makamına bildirir. Gecikme gerekçelendirilir; ihlalin etkisi ve alınan önlemler kaydedilir.
- **GDPR-34** İhlalin ilgili kişiye bildirilmesi: İhlalin gerçek kişilerin hak ve özgürlükleri için yüksek risk oluşturması hâlinde kontrolör, ilgili kişiyi gecikmeksizin açık bir dille bilgilendirir. Etkili koruma tedbirleri veya kanundaki diğer istisnalar bildirim gerekliliğini değiştirebilir.
- **GDPR-35** Veri koruma etki değerlendirmesi: Yeni bir teknolojiyle yapılan işleme, niteliği, kapsamı, bağlamı veya amaçları nedeniyle yüksek risk doğurabilecekse kontrolör, işlem başlamadan önce veri koruma etki değerlendirmesi yapar. Sistematik ve kapsamlı profil çıkarma ile büyük ölçekli özel nitelikli veri işleme önemli örneklerdir.
- **GDPR-46** Uygun güvencelere dayalı üçüncü ülke aktarımı: Yeterlilik kararı bulunmayan ülkelere aktarım, uygun güvenceler mevcutsa ve ilgili kişiler uygulanabilir haklara ve etkili başvuru yollarına sahipse yapılabilir. Güvenceler arasında bağlayıcı şirket kuralları ve standart veri koruma hükümleri bulunur.

`note` sütununa kısaca gerekçenizi yazın (bir cümle yeterli).
