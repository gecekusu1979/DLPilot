from __future__ import annotations

from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
DELIVERY = ROOT / "DLPilot_Teslim"
FIGURES = DELIVERY / "Sekiller"
OUTPUT = DELIVERY / "DLPilot_Proje_Oneri_Raporu.docx"
NAVY = "16324F"
BLUE = "245B83"
PALE = "EAF1F7"
GRAY = "586779"


def set_cell_shading(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    properties.append(shading)


def set_cell_margins(cell, top=90, start=110, bottom=90, end=110) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = margins.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_run(run, size=10.3, bold=False, color=None, italic=False):
    run.font.name = "Arial"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return run


def add_body(doc, text, *, after=5, size=10.2, align=None, keep=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.08
    p.paragraph_format.keep_together = keep
    p.paragraph_format.widow_control = True
    if align is not None:
        p.alignment = align
    set_run(p.add_run(text), size)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(9 if level == 1 else 5)
    p.paragraph_format.space_after = Pt(4)
    set_run(p.add_run(text), 14 if level == 1 else 11, True, NAVY if level == 1 else BLUE)
    return p


def add_bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Cm(0.55)
    p.paragraph_format.first_line_indent = Cm(-0.25)
    p.paragraph_format.space_after = Pt(2.5)
    p.paragraph_format.line_spacing = 1.03
    p.paragraph_format.keep_together = True
    set_run(p.add_run(text), 9.8)
    return p


def add_table(doc, headers, rows, widths=None, font_size=8.6):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.style = "Table Grid"
    for i, label in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_shading(cell, NAVY)
        set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        set_run(p.add_run(label), font_size, True, "FFFFFF")
    for ridx, row in enumerate(rows):
        cells = table.add_row().cells
        for i, value in enumerate(row):
            cell = cells[i]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cell)
            if ridx % 2 == 1:
                set_cell_shading(cell, "F2F6FA")
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            set_run(p.add_run(value), font_size)
    if widths:
        for row in table.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Cm(width)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)
    set_run(run, 8.5, color=GRAY)


def make_jpegs() -> tuple[Path, Path]:
    source_to_jpg = [
        (FIGURES / "DLPilot_Islem_Akisi.png", FIGURES / "DLPilot_Islem_Akisi.jpg"),
        (FIGURES / "DLPilot_Degerlendirme_Duzenegi.png", FIGURES / "DLPilot_Degerlendirme_Duzenegi.jpg"),
    ]
    for src, dst in source_to_jpg:
        if not src.exists():
            raise FileNotFoundError(f"Mimari görseli bulunamadı: {src}")
        with Image.open(src) as image:
            image.convert("RGB").save(dst, "JPEG", quality=96, subsampling=0, optimize=True)
    return source_to_jpg[0][1], source_to_jpg[1][1]


def build_report(flow_jpg: Path, evaluation_jpg: Path) -> Path:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin, section.bottom_margin = Cm(1.75), Cm(1.65)
    section.left_margin, section.right_margin = Cm(1.85), Cm(1.85)
    section.header_distance, section.footer_distance = Cm(0.75), Cm(0.75)

    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10.2)
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.08
    for style_name in ("Heading 1", "Heading 2"):
        style = doc.styles[style_name]
        style.font.name = "Arial"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run(header.add_run("DLPilot  |  Proje Öneri Raporu"), 8.3, color=GRAY)
    footer = section.footer.paragraphs[0]
    add_page_number(footer)

    # Cover and project summary.
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(50)
    p.paragraph_format.space_after = Pt(8)
    set_run(p.add_run("PROJE ÖNERİ RAPORU"), 14, True, BLUE)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    set_run(p.add_run("DLPilot"), 34, True, NAVY)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(20)
    set_run(p.add_run("Türkçe E-posta için Gizlilik Odaklı Veri Sızıntısı Önleme Sistemi"), 15, True, BLUE)

    add_table(
        doc,
        ["Ad Soyad", "Öğrenci No", "Telefon", "E-posta"],
        [
            ["Hüseyin Ayhan", "2526006063", "0 530 646 24 42", "ayhan43huseyin@gmail.com"],
            ["Berkay Kaya", "2526006071", "0 533 509 52 00", "berkyky@gmail.com"],
        ],
        widths=[3.3, 3.0, 4.1, 6.8],
        font_size=8.7,
    )

    add_heading(doc, "Proje Özeti", 1)
    add_body(
        doc,
        "DLPilot, Türkçe kurumsal e-postalarda kişisel veri ve gizli bilgi sızıntısı riskini azaltmayı amaçlayan bir karar destek prototipidir. Sistem, e-posta içeriğini önce yerel tespit ve maskeleme katmanlarından geçirir; ardından yalnızca maskelenmiş metni ve kamuya açık politika parçalarını kullanarak karar önerisi üretir. Model çıktısı Critic ve deterministik kurallarla denetlenir. Riskli veya belirsiz iletiler insan incelemesine yönlendirilir. Proje, tamamen sentetik verilerle yürütülecek kontrollü bir değerlendirme tasarımı sunar; hukuki uygunluk kararı veya üretim ortamı DLP ürünü olma iddiası taşımaz.",
        size=10.6,
    )
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    set_run(p.add_run("Anahtar kelimeler: "), 9.6, True, NAVY)
    set_run(p.add_run("veri kaybı önleme, Türkçe e-posta, yerel maskeleme, RAG, prompt enjeksiyonu"), 9.6)

    # Project rationale and scope.
    doc.add_page_break()
    add_heading(doc, "1. Problem ve Gerekçe", 1)
    add_body(
        doc,
        "Kurumsal e-postalar; kimlik numarası, banka hesabı, ödeme kartı ve erişim anahtarı gibi hassas içerikler taşıyabilir. Bu metinlerin üretken yapay zekâ hizmetlerine gönderilmesi, fark edilmeyen bir veri aktarımı riski doğurur. Yalnızca sabit kalıplara dayanan kontroller biçim değişikliklerini veya metin içindeki bağlamı kaçırabilir. Öte yandan, dil modelinin tek başına verdiği kararlar tutarsız olabilir ve e-posta gövdesine yerleştirilmiş talimatlardan etkilenebilir.",
    )
    add_body(
        doc,
        "Türkçe kişisel veri keşfi üzerine çalışmalar yerel dil bağlamının önemini; PromptShield gibi kullanıcı tarafı DLP çalışmaları ise politika ve insan denetiminin gereğini ortaya koyar. Dolaylı prompt enjeksiyonu araştırmaları, dışarıdan gelen e-posta içeriğinin talimat olarak değil güvenilmeyen veri olarak ele alınması gerektiğini gösterir (Yayık vd., 2022; Keleş ve Bahtiyar, 2025; Greshake vd., 2023). DLPilot bu unsurları giden Türkçe e-posta senaryosunda birlikte ele alır.",
    )
    add_heading(doc, "2. Amaç ve Hedefler", 1)
    add_body(
        doc,
        "Projenin amacı, hassas içeriği dış modele ulaşmadan önce yerelde belirleyip maskeleyen; kararını kamuya açık KVKK/GDPR politika parçalarıyla gerekçelendiren ve yüksek riskte insan incelemesi isteyen bir DLP karar destek prototipi geliştirmek ve sentetik veride ölçmektir.",
    )
    for item in [
        "TCKN, TR IBAN, kart numarası ve gizli anahtarları yerel doğrulayıcılarla aramak; eşleşmeleri ham değerleri dışarı çıkarmadan maskelemek.",
        "E-posta içeriğinde prompt enjeksiyonu ve bağlam risklerini işaretlemek; e-posta metnini model için güvenilmeyen veri olarak sınırlandırmak.",
        "Kamuya açık mevzuat ve örnek proje politikası parçalarını yerel olarak getirmek; karar gerekçelerine madde atfı eklemek.",
        "Karar modeli, Critic ve deterministik doğrulayıcıları tek bir denetlenebilir akışta birleştirmek.",
        "Hibrit yaklaşımı sabit kurallı ve yalnızca LLM kullanan referanslarla aynı görülmemiş şablon ailelerinde karşılaştırmak.",
    ]:
        add_bullet(doc, item)
    add_heading(doc, "3. DLPilot'ın Farkı ve Sağladığı Artılar", 1)
    add_body(
        doc,
        "DLPilot'ın temel farkı, tek bir algılayıcıya veya tek başına bir dil modeline dayanmamasıdır. Hassas veri taraması ve maskeleme model çağrısından önce yerelde yapılır; karar aşamasında kamuya açık politika kanıtı kullanılır; son çıktı Critic ve deterministik kurallarla denetlenir. Bu tasarım, kullanıcı tarafı DLP ve politika farkındalığı çalışmalarından (Keleş ve Bahtiyar, 2025), RAG ile kanıt getirme yaklaşımından (Asai vd., 2024) ve güvenilmeyen metindeki enjeksiyon risklerine ilişkin bulgulardan (Greshake vd., 2023) yararlanır.",
        size=9.8,
    )
    add_table(
        doc,
        ["Yaklaşım", "Sınırı / DLPilot'taki karşılığı"],
        [
            ["Regex + checksum", "Hızlı ve deterministik doğrulama sağlar; biçimi veya bağlamı değişen örnekleri kaçırabilir. DLPilot bu kuralları temel tespit ve son güvenlik denetimi olarak kullanır."],
            ["Yalnızca LLM", "Bağlamı yorumlayabilir; ancak ham içeriğin modele gitmesi, tutarsız karar ve enjeksiyon etkisi riski taşır. DLPilot önce yerel maskeleme yapar, politika kanıtı ve ek denetimler ekler."],
            ["Yalnızca politika getiren RAG", "İlgili metni karar aşamasına taşıyabilir; tek başına hassas veriyi modelden önce maskelemez veya kararı deterministik biçimde doğrulamaz."],
            ["DLPilot hibrit akışı", "Yerel tespit/maskeleme, politika araması, model kararı, Critic, deterministik son denetim ve gerektiğinde insan incelemesini bir araya getirir."],
        ],
        widths=[3.5, 11.7],
        font_size=8.3,
    )
    add_body(
        doc,
        "Beklenen artılar; hassas metnin dış modele aktarılma miktarını azaltmak, kararları politika dayanağıyla açıklamak, farklı hata türlerine karşı katmanlı kontrol kurmak ve riskli durumları insan incelemesine bırakmaktır. Şablon ailesi bazında ayrılmış sentetik test kümesi de yaklaşımın görülmemiş örneklerde ölçülmesini sağlar.",
        size=9.6,
    )
    add_body(
        doc,
        "Bu özellikler tasarım hedefleridir; mevcut öneri DLPilot'ın tüm ticari DLP ürünlerinden üstün olduğunu iddia etmez. Başarım iddiası, aynı sentetik test iletilerindeki B1, B2 ve hibrit karşılaştırmasının sonuçlarıyla sınırlı tutulacaktır.",
        size=9.4,
    )
    add_heading(doc, "4. Araştırma Soruları", 1)
    for item in [
        "Yerel tespit ve maskeleme, sentetik Türkçe e-postalarda hassas aralıkların dış modele aktarılma riskini ne ölçüde azaltır?",
        "Politika erişimi, Critic ve deterministik son denetim, yalnızca LLM yaklaşımına kıyasla karar doğruluğunu ve atıf başarısını nasıl etkiler?",
        "Görülmemiş şablon ailelerinde hangi örnek türleri yanlış pozitif veya kaçırma riski taşır?",
    ]:
        add_bullet(doc, item)
    add_heading(doc, "5. Kapsam ve Sınırlar", 1)
    add_body(
        doc,
        "İlk ölçüm Türkçe giden e-posta metnine odaklanır. Tasarımda dosya, kopyalanmış metin ve kod gibi kanallar yer alabilse de bunlar temel değerlendirme kapsamına dahil değildir. Ölçülen kararlar izin ver, maskele ve engelle ile sınırlıdır; daha geniş prototipte karantina ve insan incelemesine yükseltme seçenekleri de tanımlanır. Kullanılan kurum politikası örnek amaçlıdır; kamuya açık mevzuat özetleri hukuk danışmanlığının yerine geçmez. Gerçek kişisel veri ve gerçek Enron e-postası kullanılmaz.",
    )

    # Process architecture figure.
    add_heading(doc, "6. Önerilen Sistem Mimarisi", 1)
    add_body(
        doc,
        "İşleme sırası, hassas içerik denetimini model çağrısından önce tutar. Tespit ve maskeleme yerelde yapılır; model yalnızca maskelenmiş iletiyi ve kamuya açık politika parçalarını görür. Critic ile deterministik tabanlar karar biçimini ve atıfları doğrular. Prompt enjeksiyonu veya etkin gizli anahtar saptandığında model çağrısını atlama ve gönderimi durdurma tasarım hedefidir; bu kuralın uygulamadaki durumu proje raporunda ayrıca doğrulanmalıdır.",
        size=9.9,
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(3)
    p.add_run().add_picture(str(flow_jpg), width=Cm(14.8))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(3)
    set_run(p.add_run("Şekil 1. DLPilot içerik işleme akışı."), 8.7, italic=True, color=GRAY)

    # Data and evaluation methodology.
    doc.add_page_break()
    add_heading(doc, "7. Veri Kümesi ve Etiketleme", 1)
    add_body(
        doc,
        "Değerlendirme, 99 şablon ailesinden türetilen 1.000 sentetik Türkçe kurumsal e-postayı kullanır. Sentetik TCKN, TR IBAN ve kart değerleri gerçek kişilerle ilişkilendirilmez. Veri ayrımı ileti satırına göre değil şablon ailesine göre yapılır; böylece aynı şablonun türevleri eğitim ve test bölümlerine dağılmaz.",
    )
    add_table(
        doc,
        ["Bölüm", "İleti", "Şablon ailesi", "Kullanım"],
        [
            ["Eğitim", "737", "73", "Model ve kuralların geliştirilmesi"],
            ["Test", "263", "26 görülmemiş aile", "Nihai karşılaştırmalı ölçüm"],
            ["Kesişim", "—", "0", "Aile sızıntısı yok"],
        ],
        widths=[2.7, 2.1, 4.2, 6.2],
        font_size=8.6,
    )
    add_body(
        doc,
        "Her örneğin beklenen kararı, hassas veri türü ve destekleyen politika maddesi örnek üretilmeden önce yazılı kuralla belirlenir. Etiketler model çıktısından türetilmez. İki proje yazarı test etiketlerini bağımsız gözden geçirir; uyuşmazlıklar kayıtlı kurala göre çözülür. Geçersiz TCKN, ayraçlı veya parçalanmış numaralar, alıntı/altbilgi/JSON/kod içindeki enjeksiyonlar ve hassas veri içermediği halde şüpheli görünen masum iletiler ayrı test grupları olarak raporlanır.",
        size=9.7,
    )
    add_heading(doc, "8. Karşılaştırma Yöntemi ve Ölçütler", 1)
    add_table(
        doc,
        ["Sistem", "Yöntem"],
        [
            ["B1 — Regex + checksum", "Sabit desenler ve TCKN / IBAN / kart doğrulamaları"],
            ["B2 — Yalnızca LLM", "Politika araması olmayan karar modeli; ham metin sadece sentetik ve yalıtılmış değerlendirmede"],
            ["DLPilot hibrit", "Yerel tespit ve maskeleme, kamu politikası araması, karar modeli ve deterministik son denetim"],
        ],
        widths=[4.0, 11.2],
        font_size=8.5,
    )
    add_body(
        doc,
        "Üç sistem aynı 263 test iletisi üzerinde ölçülür. Varlık tespitinde aralık precision, recall, F1 ve yanlış pozitif oranı; karar aşamasında doğruluk, macro-F1 ve karışıklık matrisi hesaplanır. Ayrıca maskeleme sonrası kalan hassas veri, politika atıf başarısı, gecikme ve varsa API maliyeti raporlanır. Model adı/sürümü, tohum ve veri bölümü kaydedilir. Sonraki doğrulamalarda yeni şablon aileleri ve birden çok tohum kullanılır.",
        size=9.7,
    )

    # Evaluation architecture figure.
    doc.add_page_break()
    add_heading(doc, "9. Değerlendirme Düzeni", 1)
    add_body(
        doc,
        "Eğitim ve test ayrımı şablon ailesi düzeyinde sabitlenir. Altın karar ve politika dayanağı önceden yazılır; B1, B2 ve hibrit sistem aynı test iletilerinde çalıştırılır. Sonuçlar tek bir ortalama puana indirgenmeden tespit, karar, gizlilik ve işletim ölçütleriyle birlikte sunulur.",
        size=9.8,
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.add_run().add_picture(str(evaluation_jpg), width=Cm(17.0))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_run(p.add_run("Şekil 2. Sistemlerin ortak test kümesinde karşılaştırılması."), 8.7, italic=True, color=GRAY)
    add_body(
        doc,
        "Yanlış pozitifler özellikle önemlidir: hassas veri içermeyen bir iletinin gereksiz yere engellenmesi de kullanıcı iş akışını etkiler. Bu nedenle testte, şüpheli görünüp izin verilmesi gereken örnekler ayrıca tutulur. Sonuçlar sentetik veri ve belirli model/sürüm koşullarıyla sınırlı yorumlanır.",
        size=9.6,
    )

    # Deliverables, implementation phases, boundaries, references.
    doc.add_page_break()
    add_heading(doc, "10. Beklenen Çıktılar", 1)
    for item in [
        "Türkçe giden e-posta için yerel tespit/maskeleme ve politika destekli karar önerisi üreten çalışan prototip.",
        "Gerçek kişisel veri içermeyen, şablon ailesine göre ayrılmış sentetik test kümesi ve yazılı altın etiketleme kuralları.",
        "Kural tabanlı, LLM-only ve hibrit akışın aynı test setinde karşılaştırıldığı ölçüm raporu.",
        "Hata örnekleri, sınırlılıklar ve insan incelemesi gerektiren durumları açıklayan tekrarlanabilir deney çıktıları.",
    ]:
        add_bullet(doc, item)
    add_heading(doc, "11. Çalışma Aşamaları", 1)
    add_table(
        doc,
        ["Aşama", "Çalışma", "Teslim çıktısı"],
        [
            ["Hazırlık", "Literatür, kapsam ve politika kurallarını kesinleştirme", "Kaynaklı problem tanımı ve karar kuralları"],
            ["Veri", "Sentetik örnekleri üretme, aile bazında ayırma, etiketleri gözden geçirme", "Sürüm ve bölme manifesti"],
            ["Geliştirme", "Yerel tespit/maskeleme, politika araması ve karar denetimini birleştirme", "Çalışan prototip"],
            ["Değerlendirme", "Üç sistemi ortak testte çalıştırma ve ölçütleri raporlama", "Sonuç tablosu, hata analizi ve demo"],
        ],
        widths=[2.6, 7.6, 5.0],
        font_size=8.2,
    )
    add_heading(doc, "12. Etik ve Sınırlılıklar", 1)
    add_body(
        doc,
        "Tüm veri örnekleri sentetiktir; üretimdeki gerçek e-postalarla performans bu çalışma kapsamında ölçülmez. Sentetik kimlik ve ödeme değerleri gerçek kişilerle eşleştirilmez. Bulut modeli kullanılacak deneylerde yalnızca sentetik veri gönderilir; ham giriş koşulu yalıtılmış değerlendirme içindir. Tespit kuralları tüm hassas bilgi türlerini kapsamayabilir; maskelenmiş değer kalıntısı ayrıca ölçülür. Politika atfı doğru olsa dahi hukuki yorumun doğruluğu garanti edilmez. Riskli kararlar insan incelemesine bırakılır.",
        size=9.6,
    )
    add_heading(doc, "Kaynakça", 1)
    references = [
        "Alneyadi, S., Sithirasenan, E., & Muthukkumarasamy, V. (2014). A semantics-aware classification approach for data leakage prevention. In Information Security and Privacy (pp. 413–421). Springer. https://doi.org/10.1007/978-3-319-08344-5_27",
        "Asai, A., Wu, Z., Wang, Y., Sil, A., & Hajishirzi, H. (2024). Self-RAG: Learning to retrieve, generate, and critique through self-reflection. ICLR 2024.",
        "Debenedetti, E., et al. (2024). AgentDojo: A dynamic environment to evaluate prompt injection attacks and defenses for LLM agents. NeurIPS 2024 Datasets and Benchmarks Track. https://doi.org/10.52202/079017-2636",
        "Es, S., James, J., Espinosa Anke, L., & Schockaert, S. (2024). RAGAs: Automated evaluation of retrieval augmented generation. EACL 2024 System Demonstrations, 150–158. https://doi.org/10.18653/v1/2024.eacl-demo.16",
        "Greshake, K., et al. (2023). Not what you’ve signed up for: Compromising real-world LLM-integrated applications with indirect prompt injection. arXiv:2302.12173. https://doi.org/10.48550/arXiv.2302.12173",
        "Keleş, E., & Bahtiyar, S. (2025). PromptShield: Policy-aware DLP framework for generative AI prompts. UBMK 2025, 1537–1542. https://doi.org/10.1109/UBMK67458.2025.11206862",
        "Yayık, A., et al. (2022). Deep learning-aided automated personal data discovery and profiling. Turkish Journal of Electrical Engineering and Computer Sciences, 30(1), 167–183. https://doi.org/10.3906/elk-2102-54",
    ]
    for ref in references:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.55)
        p.paragraph_format.first_line_indent = Cm(-0.55)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.keep_together = True
        set_run(p.add_run(ref), 8.2)

    doc.core_properties.title = "DLPilot Proje Öneri Raporu"
    doc.core_properties.subject = "Türkçe e-posta için gizlilik odaklı veri sızıntısı önleme sistemi"
    doc.core_properties.author = "Hüseyin Ayhan; Berkay Kaya"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    return OUTPUT


if __name__ == "__main__":
    flow, evaluation = make_jpegs()
    report = build_report(flow, evaluation)
    print(report)
    print(flow)
    print(evaluation)
