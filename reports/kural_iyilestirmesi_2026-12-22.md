# Kural İyileştirmesi: Önce ve Sonra (22 Aralık 2026)

Bu rapor, bilinen üç kaçırma için yapılan düzeltmeyi ve ölçümünü açıklar: dış alıcıya giden müşteri listeleri, iki nokta kullanılmadan yazılan parolalar ve yazıyla verilen TCKN.

## Okuma notu

Yeni 28 ileti, sistemin **kaçırdığı bilinen durumlardan** seçilmiştir. Bu nedenle düzeltme öncesi sonuç beklendiği gibi düşüktür; düzeltme sonrası sonuç da bağımsız bir başarı ölçüsü değil, hatanın giderildiğinin kanıtıdır. Beklenen kararlar `gold_rules.py` içindeki yazılı kural tablosundan gelir; toplu iletişim bilgisi için tabloya R9 kuralı eklenmiştir. İki sonuç her zaman birlikte verilmelidir. Özgün 46 zor ileti ve yayımlanmış `benchmark/trdlp-email-v1` paketi değiştirilmemiştir.

Ölçülen sistem deterministik karar motorudur; LLM kullanılmamıştır.

## Yeni zor iletiler (28 ileti, 14 şablon)

| Grup | İleti | Düzeltme öncesi doğru | Düzeltme sonrası doğru |
|---|---:|---:|---:|
| Dışarıya toplu e-posta, ad veya telefon (`bulk_contacts`) | 6 | 0 | 6 |
| İki noktasız parola (`bare_password`) | 6 | 0 | 6 |
| Yazıyla TCKN (`worded_tckn`) | 6 | 2 | 6 |
| Zararsız benzerleri (`benign_lookalike`) | 10 | 10 | 10 |
| **Toplam** | **28** | **12 (0,429)** | **28 (1,000)** |

Durdurulması gereken 16 iletiden düzeltme öncesinde 12'si geçiyordu; düzeltme sonrasında geçen ileti kalmadı. Telefon listesi iletilerinin ikisi önceden de durduruluyordu, ancak yanlış nedenle: alt alta yazılan iki telefon numarası tek kart numarası sanılıyordu. Bu hata da giderildi.

## Mevcut kümelere etkisi

| Küme | İleti | Önce | Sonra | Değişen karar |
|---|---:|---:|---:|---:|
| Test (şablon ayrımlı) | 263 | 1,000 | 1,000 | 0 |
| Eğitim | 737 | 0,958 | 0,958 | 0 |
| Özgün zor iletiler | 46 | 1,000 | 1,000 | 0 |
| Yanlış pozitif tuzakları (bulgu çıkan) | 300 | 0 | 0 | 0 |

Karar değerleri kurallarla tutarlılığı gösterir. Test ve eğitim kümelerinde toplu iletişim listesi bulunmadığından bu kümeler yeni toplu liste kuralının yanlış alarm oranını ölçmez; bu oran gerçek kurumsal yazışmada ayrıca ölçülmelidir.

## Kurallar

- **Toplu iletişim bilgisi:** Kurum dışına giden iletide 10 veya daha fazla farklı e-posta adresi, telefon ya da kişi adı varsa karar en az "analist incelemesi" olur (politika DLP-8, `DLPILOT_BULK_CONTACT_THRESHOLD`). Kurum içi listeler ve daha küçük katılımcı listeleri kapsam dışıdır.
- **Tek kişisel veri bulgusu:** Dış alıcıya giden tek bir e-posta adresi, telefon ya da ad için "maskele" kararı değerlendirilmiş, ancak uygulanmamıştır; imza ve katılımcı bilgileri olağan iş yazışmasının parçasıdır ve bu kural neredeyse her dış iletiyi değiştirirdi.
- **İki noktasız parola:** "şifre", "parola" ya da "password" sözcüğünden sonra gelen; harf, rakam ve özel karakter içeren en az 8 karakterlik değer gizli anahtar sayılır.
- **Yazıyla TCKN:** Rakam rakam ya da grup grup yazılan sayı rakama çevrilir ve yalnızca kimlik numarası denetimini geçerse bulgu sayılır.

## Yeniden üretme

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q tests/test_bulk_contacts_and_bare_passwords.py
python scripts/evaluate_week5.py --skip-models --hard-cases --output reports/week5_kural_kontrol.json
```

`--output` verilmezse sonuç, 2 Aralık ölçümünü tutan `data/week5_results.json` dosyasının üzerine yazılır.

Yeni iletiler `data/hard_test_cases_added.jsonl` dosyasında, sonuçları `hard_cases_added` alanındadır.
