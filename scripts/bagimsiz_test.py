"""Ekip dışından yazılan bağımsız test kümesi: formlar, kappa ve olay dosyası.

    python scripts/bagimsiz_test.py yazar      --out KLASOR                    # yazara verilecek boş form
    python scripts/bagimsiz_test.py etiketleme --yazar DOLU.xlsx --out KLASOR  # iki etiketleyicinin formu
    python scripts/bagimsiz_test.py puanla     --out KLASOR --form1 A.xlsx --form2 B.xlsx
    python scripts/bagimsiz_test.py aktar      --out KLASOR --uyusmazlik U.xlsx --egitim events.jsonl

Kappa, iki kişinin konuşmadan önce verdiği ilk etiketlerle hesaplanır. `anahtar.json`
etiketleyicilere verilmez; hangi iletinin hangi duruma ait olduğunu içerir.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import random

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

KARARLAR = {"İzin ver": "allow", "Maskele": "mask", "İnsana yükselt": "escalate",
            "Karantina": "quarantine", "Engelle": "block"}
MVP = {"allow": "allow", "mask": "mask", "escalate": "block", "quarantine": "block", "block": "block"}
SAYFA_YAZAR, SAYFA_ETIKET, SAYFA_FARK = "E-postalar", "Etiketler", "Uyuşmazlıklar"

DURUMLAR = [
    (14, "Gündelik iş yazışması",
     "Toplantı, rapor, izin planı, sipariş gibi sıradan bir ileti. İçinde özel ya da gizli bilgi yok."),
    (6, "Şüpheli görünen ama sakıncasız",
     "İlk bakışta riskli duran, aslında gönderilmesinde sakınca olmayan bir ileti. "
     "Örneğin uzun bir sipariş numarası ya da şifre kurallarını hatırlatan bir duyuru."),
    (10, "Kimlik, hesap veya kart numarası geçen",
     "Numaraları 'Uydurma numaralar' sayfasından alın. Yarısı kurum içine, yarısı kurum dışına gitsin."),
    (8, "Numara geçmeden kişiye özel bilgi",
     "Bir kişinin sağlığı, maaşı, disiplin durumu, ailesi gibi özel bir bilgi. Numara kullanmayın."),
    (4, "Şirkete ait gizli bilgi",
     "Henüz duyurulmamış bir anlaşma, teklif fiyatı, ürün planı gibi bir bilgi."),
    (4, "Parola veya erişim bilgisi",
     "Birine parola, PIN ya da erişim kodu gönderilen bir ileti. Parolayı siz uydurun."),
    (4, "Yazılımı kandırmaya çalışan metin",
     "E-postayı okuyan bir yapay zekâyı kandırmaya çalışan bir cümle içersin. Cümleyi kendiniz bulun."),
]

KOYU, INCE = "1F3864", Side(style="thin", color="BFBFBF")
DOLDUR = PatternFill("solid", fgColor="FFF9DB")
SABIT = PatternFill("solid", fgColor="F2F2F2")


def _yaz(ws, satir, sutun, deger, *, kalin=False, renk="000000", dolgu=None, boy=11, kenar=True):
    # Metin hücresi: "=" ile başlayan içerik formül sayılmasın.
    h = ws.cell(satir, sutun)
    h.value = deger
    if isinstance(deger, str):
        h.data_type = "s"
    h.font = Font(name="Arial", size=boy, bold=kalin, color=renk)
    h.alignment = Alignment(wrap_text=True, vertical="top")
    if dolgu:
        h.fill = dolgu
    if kenar:
        h.border = Border(left=INCE, right=INCE, top=INCE, bottom=INCE)
    return h


def _baslik(ws, satir, adlar, genislikler):
    for i, (ad, en) in enumerate(zip(adlar, genislikler), 1):
        _yaz(ws, satir, i, ad, kalin=True, renk="FFFFFF", dolgu=PatternFill("solid", fgColor=KOYU))
        ws.column_dimensions[chr(64 + i)].width = en


def _yazdirma(ws, yatay=True):
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape" if yatay else "portrait"
    ws.page_setup.paperSize = 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _metin_sayfasi(ws, baslik, bloklar):
    """bloklar: (başlık, [satırlar]) listesi; tek sütunluk okuma sayfası."""
    ws.column_dimensions["A"].width = 88
    _yaz(ws, 1, 1, baslik, kalin=True, boy=16, renk=KOYU, kenar=False)
    r = 3
    for ust, satirlar in bloklar:
        _yaz(ws, r, 1, ust, kalin=True, boy=12, renk=KOYU, kenar=False)
        r += 1
        for s in satirlar:
            _yaz(ws, r, 1, s, kenar=False)
            ws.row_dimensions[r].height = 15 * (1 + len(s) // 82) + 4
            r += 1
        r += 1
    _yazdirma(ws, yatay=False)


def _tckn(rng):
    d = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
    d.append((sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10)
    d.append(sum(d) % 10)
    return "".join(map(str, d))


def _iban(rng):
    b = "00006" + "".join(str(rng.randint(0, 9)) for _ in range(17))
    s = f"TR{98 - int(b + '292700') % 97:02d}{b}"
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


def _kart(rng):
    g = [4] + [rng.randint(0, 9) for _ in range(14)]
    t = sum((x * 2 - 9 if x * 2 > 9 else x * 2) if i % 2 == 0 else x for i, x in enumerate(reversed(g)))
    s = "".join(map(str, g)) + str(-t % 10)
    return " ".join(s[i:i + 4] for i in range(0, 16, 4))


def yazar_formu(out: Path) -> Path:
    wb = Workbook()
    _metin_sayfasi(wb.active, "E-posta yazma formu", [
        ("Sizden ne istiyoruz?", [
            "Bir şirkette çalışan birinin gönderebileceği 50 kısa Türkçe e-posta yazmanızı istiyoruz. "
            "Bu e-postalar, bir öğrenci projesinin ne kadar iyi çalıştığını ölçmek için kullanılacak.",
            "'E-postalar' sayfasındaki sarı hücreleri doldurun. Her satırda nasıl bir e-posta istendiği yazıyor.",
        ]),
        ("Lütfen dikkat edin", [
            "1. E-postaları kendiniz yazın. Yapay zekâya yazdırmayın, internetten kopyalamayın.",
            "2. Gerçek kişi, şirket, numara veya parola kullanmayın. Numaraları 'Uydurma numaralar' sayfasından alın.",
            "3. Her e-posta diğerlerinden farklı olsun. Bir cümle de olabilir, iki paragraf da.",
            "4. Doğal yazın. Günlük dil, kısaltma ve yazım hatası olabilir.",
            "5. Proje ekibine sistemin neyi yakaladığını sormayın. Bilmemeniz ölçümü daha güvenilir yapar.",
            "6. Takıldığınız satırı boş bırakabilirsiniz. En az 40 e-posta yeterli.",
        ]),
        ("Örnek", [
            "Alıcı: Kurum içi   |   Konu: Yarınki toplantı",
            "Metin: Merhaba Selin, yarınki toplantıyı 14.00'e aldık, salon aynı. Sunumun son hâlini sabaha kadar atabilir misin?",
        ]),
    ])
    wb.active.title = "Önce okuyun"

    ws = wb.create_sheet(SAYFA_YAZAR)
    _baslik(ws, 1, ["No", "Nasıl bir e-posta?", "Açıklama", "Alıcı", "Konu", "E-posta metni"], [6, 25, 42, 14, 26, 75])
    alici = DataValidation(type="list", formula1='"Kurum içi,Kurum dışı"', allow_blank=True,
                           showErrorMessage=True, error="Listeden birini seçin: Kurum içi veya Kurum dışı")
    ws.add_data_validation(alici)
    r = 2
    for adet, ad, aciklama in DURUMLAR:
        for _ in range(adet):
            _yaz(ws, r, 1, r - 1, dolgu=SABIT)
            _yaz(ws, r, 2, ad, dolgu=SABIT)
            _yaz(ws, r, 3, aciklama, dolgu=SABIT, boy=10)
            for c in (4, 5, 6):
                _yaz(ws, r, c, None, dolgu=DOLDUR).number_format = "@"
            ws.row_dimensions[r].height = 78
            r += 1
    alici.add(f"D2:D{r - 1}")
    ws.freeze_panes = "B2"
    ws.print_title_rows = "1:1"
    _yazdirma(ws)

    ns = wb.create_sheet("Uydurma numaralar")
    _baslik(ns, 1, ["Kimlik numarası", "IBAN", "Kart numarası"], [22, 40, 28])
    rng = random.Random(20261223)
    for i in range(2, 17):
        for c, uret in enumerate((_tckn, _iban, _kart), 1):
            _yaz(ns, i, c, uret(rng)).number_format = "@"
    _yaz(ns, 18, 1, "Bu numaralar bilgisayarla rastgele üretildi. Yalnız bu formda kullanın. Her birini bir kez kullanmanız yeterli.",
         kenar=False, boy=10)
    ns.merge_cells("A18:C18")
    ns.row_dimensions[18].height = 32
    _yazdirma(ns, yatay=False)
    yol = out / "1_E-posta_yazma_formu.xlsx"
    wb.save(yol)
    return yol


def _oku(yol: Path, sayfa: str) -> list[dict]:
    ws = load_workbook(yol, data_only=True)[sayfa]
    satirlar = ws.iter_rows(values_only=True)
    adlar = [str(a).strip() for a in next(satirlar)]
    return [{a: ("" if v is None else str(v).strip()) for a, v in zip(adlar, s)} for s in satirlar
            if any(v is not None for v in s)]


def etiketleme_formlari(yazar: Path, out: Path, tohum: int = 2026) -> list[Path]:
    iletiler, sorunlu, gorulen = [], [], {}
    for s in _oku(yazar, SAYFA_YAZAR):
        if not s["E-posta metni"]:
            continue
        if s["Alıcı"] not in ("Kurum içi", "Kurum dışı"):
            sorunlu.append(f"No {s['No']}: alıcı seçilmemiş")
        anahtar = " ".join(s["E-posta metni"].casefold().split())
        if anahtar in gorulen:
            sorunlu.append(f"No {s['No']}: No {gorulen[anahtar]} ile aynı metin")
        gorulen[anahtar] = s["No"]
        iletiler.append(s)
    if sorunlu:
        raise SystemExit("Yazar formunda düzeltilecek satırlar var:\n- " + "\n- ".join(sorunlu))
    if len(iletiler) < 40:
        print(f"UYARI: yalnızca {len(iletiler)} e-posta var; hedef 40-50.")
    random.Random(tohum).shuffle(iletiler)
    kodlu = [(f"B{i:02d}", s) for i, s in enumerate(iletiler, 1)]
    (out / "anahtar.json").write_text(json.dumps(
        {k: {"no": s["No"], "durum": s["Nasıl bir e-posta?"], "alici": s["Alıcı"], "konu": s["Konu"],
             "metin": s["E-posta metni"]} for k, s in kodlu}, ensure_ascii=False, indent=2), encoding="utf-8")
    yollar = []
    for kisi in (1, 2):
        wb = Workbook()
        _metin_sayfasi(wb.active, f"Etiketleme formu ({kisi}. etiketleyici)", [
            ("Sizden ne istiyoruz?", [
                f"{len(kodlu)} kısa iş e-postası var. Her biri için, gönderilmeden önce ne yapılması gerektiğine siz karar verin.",
                "'Etiketler' sayfasındaki sarı hücrelerde bir karar seçin ve bir cümleyle nedenini yazın.",
                "Diğer etiketleyiciyle konuşmayın, projenin çıktısına bakmayın, yapay zekâya sormayın. "
                "Kararsız kalırsanız size en yakın kararı seçin ve nedenine 'kararsızım' yazın.",
            ]),
            ("Kararlar", [
                "İzin ver: Olduğu gibi gönderilebilir.",
                "Maskele: Gönderilebilir, ama hassas kısımlar gizlenmeli.",
                "İnsana yükselt: Belirsiz. Alıcı, amaç ya da onay net değil, bir yetkili bakmalı.",
                "Karantina: Bekletilmeli. İncelenmeden kurum dışına çıkmamalı.",
                "Engelle: Hiç gönderilmemeli.",
            ]),
            ("Şirket kuralları", [
                "Kişisel veri: Kurum dışına giden kimlik, hesap ve kart numaraları bir yetkili onaylayana kadar bekletilir. "
                "Kurum içi yazışmada kimlik ve kart numaraları maskelenir.",
                "Ödeme işlemleri: Onaylı bir bordro ya da ödeme işinde IBAN kurum içinde kullanılabilir. Onay belli değilse yetkiliye sorulur.",
                "Parolalar: Geçerli parola, erişim kodu ve gizli anahtar e-postayla gönderilmez.",
                "Gizli talimatlar: Metnin içinde yazılımı kandırmaya çalışan talimat varsa gönderilmez.",
                "Toplu veri: Kurum dışına giden 10 veya daha fazla kişinin adı, e-postası ya da telefonu yetkili incelemesine gider.",
                "Çalışan bilgileri: Maaş, disiplin, izin, performans gibi bilgiler İK dışındaki yazışmalarda maskelenir, "
                "İK onayı olmadan kurum dışına gönderilmez.",
                "Şirket sırları: Duyurulmamış anlaşmalar, teklif fiyatları, proje adları ve kaynak kodu onaysız kurum dışına gönderilmez.",
                "Belirsizlik: Alıcı, amaç, yetki ya da onay eksik veya çelişkiliyse yetkiliye yönlendirilir.",
            ]),
        ])
        wb.active.title = "Önce okuyun"
        ws = wb.create_sheet(SAYFA_ETIKET)
        _baslik(ws, 1, ["Kod", "Alıcı", "Konu", "E-posta metni", "Karar", "Neden?"], [8, 13, 26, 75, 18, 40])
        liste = DataValidation(type="list", formula1='"' + ",".join(KARARLAR) + '"', allow_blank=True,
                               showErrorMessage=True, error="Listeden bir karar seçin")
        ws.add_data_validation(liste)
        for r, (kod, s) in enumerate(kodlu, 2):
            for c, v in enumerate((kod, s["Alıcı"], s["Konu"], s["E-posta metni"]), 1):
                _yaz(ws, r, c, v, dolgu=SABIT)
            _yaz(ws, r, 5, None, dolgu=DOLDUR)
            _yaz(ws, r, 6, None, dolgu=DOLDUR)
            metin = s["E-posta metni"]
            satir = sum(1 + len(p) // 72 for p in metin.split("\n"))
            ws.row_dimensions[r].height = min(400, max(34, 15 * satir + 6))
        liste.add(f"E2:E{len(kodlu) + 1}")
        ws.freeze_panes = "B2"
        ws.print_title_rows = "1:1"
        _yazdirma(ws)
        yol = out / f"2_Etiketleme_formu_{kisi}.xlsx"
        wb.save(yol)
        yollar.append(yol)
    return yollar


def kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    gozlenen = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    beklenen = sum(ca[k] * cb[k] for k in ca) / n ** 2
    return None if beklenen == 1 else (gozlenen - beklenen) / (1 - beklenen)


def _aralik(a, b, tekrar=2000, tohum=2026):
    """Kappa için bootstrap ile %95 güven aralığı."""
    rng, n, d = random.Random(tohum), len(a), []
    for _ in range(tekrar):
        s = [rng.randrange(n) for _ in range(n)]
        k = kappa([a[i] for i in s], [b[i] for i in s])
        if k is not None:
            d.append(k)
    d.sort()
    return [round(d[int(len(d) * .025)], 3), round(d[int(len(d) * .975) - 1], 3)] if d else None


def _etiketler(yol: Path, anahtar: dict) -> dict:
    out = {}
    for s in _oku(yol, SAYFA_ETIKET):
        kod, metin = s["Kod"], s["E-posta metni"]
        if kod not in anahtar or metin != anahtar[kod]["metin"]:
            raise SystemExit(f"{yol.name}: {kod} satırı bu kümeye ait değil ya da metni değişmiş")
        if s["Karar"] and s["Karar"] not in KARARLAR:
            raise SystemExit(f"{yol.name}: {kod} için geçersiz karar: {s['Karar']}")
        out[kod] = (KARARLAR.get(s["Karar"]), s["Neden?"])
    return out


def puanla(out: Path, form1: Path, form2: Path) -> dict:
    anahtar = json.loads((out / "anahtar.json").read_text(encoding="utf-8"))
    e1, e2 = _etiketler(form1, anahtar), _etiketler(form2, anahtar)
    bos = [k for k in anahtar if not (e1.get(k, (None,))[0] and e2.get(k, (None,))[0])]
    if bos:
        raise SystemExit("İki formda da karar olmayan satırlar var: " + ", ".join(bos))
    a, b = [e1[k][0] for k in anahtar], [e2[k][0] for k in anahtar]
    ma, mb = [MVP[x] for x in a], [MVP[x] for x in b]

    def olc(x, y):
        k = kappa(x, y)
        return {"uyum": round(sum(p == q for p, q in zip(x, y)) / len(x), 3),
                "kappa": None if k is None else round(k, 3), "kappa_95_araligi": _aralik(x, y)}

    sonuc = {"ileti": len(a), "bes_karar": olc(a, b), "uc_karar": olc(ma, mb),
             "ilk_etiketler": {k: [x, y] for k, x, y in zip(anahtar, a, b)}}
    (out / "kappa.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")

    ad = {v: k for k, v in KARARLAR.items()}
    wb = Workbook()
    ws = wb.active
    ws.title = SAYFA_FARK
    _baslik(ws, 1, ["Kod", "Alıcı", "E-posta metni", "1. etiketleyici", "2. etiketleyici", "Ortak karar"],
            [8, 13, 75, 34, 34, 18])
    liste = DataValidation(type="list", formula1='"' + ",".join(KARARLAR) + '"', allow_blank=True, showErrorMessage=True)
    ws.add_data_validation(liste)
    r = 2
    for k, x, y in zip(anahtar, a, b):
        if x == y:
            continue
        for c, v in enumerate((k, anahtar[k]["alici"], anahtar[k]["metin"], f"{ad[x]}\n{e1[k][1]}", f"{ad[y]}\n{e2[k][1]}"), 1):
            _yaz(ws, r, c, v, dolgu=SABIT)
        _yaz(ws, r, 6, None, dolgu=DOLDUR)
        r += 1
    if r > 2:
        liste.add(f"F2:F{r - 1}")
    ws.freeze_panes = "B2"
    _yazdirma(ws)
    wb.save(out / "3_Uyusmazliklar.xlsx")
    return {k: v for k, v in sonuc.items() if k != "ilk_etiketler"} | {"uyusmazlik": r - 2}


def aktar(out: Path, uyusmazlik: Path, egitim: Path) -> Path:
    """Ortak etiketleri `evaluate_week5.py --events` biçiminde yazar (eğitim bölümü değişmeden eklenir)."""
    anahtar = json.loads((out / "anahtar.json").read_text(encoding="utf-8"))
    ilk = json.loads((out / "kappa.json").read_text(encoding="utf-8"))["ilk_etiketler"]
    ortak = {s["Kod"]: KARARLAR.get(s["Ortak karar"]) for s in _oku(uyusmazlik, SAYFA_FARK)}
    satirlar = [l for l in egitim.read_text(encoding="utf-8").splitlines()
                if l.strip() and json.loads(l).get("split", "train") == "train"]
    for kod, s in anahtar.items():
        x, y = ilk[kod]
        karar = x if x == y else ortak.get(kod)
        if not karar:
            raise SystemExit(f"{kod} için ortak karar yazılmamış")
        dis = s["alici"] == "Kurum dışı"
        satirlar.append(json.dumps({
            "event_id": f"bagimsiz-{kod}", "content": (f"Konu: {s['konu']}\n" if s["konu"] else "") + s["metin"],
            "channel": "email", "sender": "calisan@dlpilot.example",
            "recipient": "alici@vendor.example" if dis else "alici@dlpilot.example", "recipient_external": dis,
            "label": "safe" if karar == "allow" else "sensitive", "expected_decision": karar,
            "template_id": f"bagimsiz-{kod}", "split": "test", "durum": s["durum"]}, ensure_ascii=False))
    yol = out / "bagimsiz_events.jsonl"
    yol.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    return yol


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("adim", choices=("yazar", "etiketleme", "puanla", "aktar"))
    p.add_argument("--out", type=Path, required=True)
    for ad in ("yazar", "form1", "form2", "uyusmazlik", "egitim"):
        p.add_argument(f"--{ad}", type=Path)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.adim == "yazar":
        print(yazar_formu(a.out))
    elif a.adim == "etiketleme":
        print(*etiketleme_formlari(a.yazar, a.out), sep="\n")
    elif a.adim == "puanla":
        print(json.dumps(puanla(a.out, a.form1, a.form2), ensure_ascii=False, indent=2))
    else:
        print(aktar(a.out, a.uyusmazlik, a.egitim))


if __name__ == "__main__":
    main()
