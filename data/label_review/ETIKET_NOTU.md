# Etiketleme notu

`review_berkay_kaya.csv` ve `review_huseyin_ayhan.csv` içindeki kararlar Berkay Kaya ve
Hüseyin Ayhan'ın **birlikte verdiği ortak (uzlaşı) insan etiketleridir** (3 Aralık 2026).
`reviewer_policy_chunks` sütunu karara göre `written_gold_rules.md` tablosundan dolduruldu.

İki dosya aynı olduğu için `review_labels.py --adjudicate` kappa = 1.0 verir. Bu,
bağımsız iki değerlendirici arasındaki uyum ölçüsü **değildir**; raporda
"insanlar arası uyum (kappa)" olarak sunulmamalıdır. Anlamlı sonuç
`--judge-agreement` çıktısıdır: DLPilot kararı ile ortak insan etiketi arasındaki uyum.

Revizyon: 1, 2, 5, 7, 10 ve 11 numaralı satırlar (gray-escalate-05, gray-escalate-06,
pii-card-01, pii-iban-02, pii-tckn-01, pii-tckn-06) yazılı kurallarla tutarlı olacak
şekilde, gerekçeleri `notes` sütununda yazılı olarak revize edildi. Revizyon, DLPilot
kararlarıyla ilk karşılaştırma görüldükten sonra yapıldı; raporda bu belirtilmelidir.
