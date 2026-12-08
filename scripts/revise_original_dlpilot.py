from __future__ import annotations

import os
import re
import shutil
import sys
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import _Cell
from docx.text.paragraph import Paragraph
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
# Original proposal .docx to revise; override with DLPILOT_SOURCE_DOCX.
SOURCE = Path(os.getenv(
    "DLPILOT_SOURCE_DOCX",
    str(Path.home() / "Downloads" / "Hüseyin_Ayhan_2526006063 DLPilot .docx"),
))
OUT = ROOT / "DLPilot_Teslim"
FIGS = OUT / "Sekiller"
PDFS = OUT / "Kaynak_PDFler"
OUT.mkdir(parents=True, exist_ok=True)
FIGS.mkdir(parents=True, exist_ok=True)
PDFS.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT))
from scripts.build_week2_docs import CITATIONS, REFS, STUDIES  # noqa: E402

FONT = r"C:\Windows\Fonts\arial.ttf"
FONT_BOLD = r"C:\Windows\Fonts\arialbd.ttf"
NAVY = "16324F"
BLUE = "245B83"
GRAY = "4B5563"

ORDER = [
    "Ramírez vd. (2026)",
    "Keles ve Bahtiyar (2025)",
    "Li, W. vd. (2025)",
    "Ngong vd. (2025)",
    "Ahmad Zaini ve Zolkipli (2024)",
    "Asai vd. (2024)",
    "Debenedetti vd. (2024)",
    "Ding vd. (2024)",
    "Dou vd. (2024)",
    "Es vd. (2024)",
    "Li, Q. vd. (2024)",
    "Zeng vd. (2024)",
    "Basak vd. (2023)",
    "Greshake vd. (2023)",
    "Inan vd. (2023)",
    "Yayık vd. (2022)",
    "Alneyadi vd. (2014)",
]

RELATIONS = {
    "Ramírez vd. (2026)": "Hassas içeriği bulut modeline göndermeden önce yerelde azaltıp maskeleme yaklaşımını destekler.",
    "Keles ve Bahtiyar (2025)": "DLPilot’a en yakın kullanıcı tarafı DLP örneğidir; orta düzey doğruluk, kural denetimi ve insan incelemesini birlikte kullanma gerekçesidir.",
    "Li, W. vd. (2025)": "Çok ajanlı gizlilik muhakemesi, DLPilot’taki ajan ve Critic aşamaları için karşılaştırma sağlar; gönderim öncesi maskelemeyi doğrudan incelemez.",
    "Ngong vd. (2025)": "Kullanıcının amacı için gereksiz bilgiyi azaltma ilkesi DLPilot’un yerel maskelemesine yakındır; uygulama alanı sohbet ajanlarıdır.",
    "Ahmad Zaini ve Zolkipli (2024)": "DLP tasarımında kullanıcı gizliliğini gözetmeye çerçeve sağlar; deneysel bir baseline değildir.",
    "Asai vd. (2024)": "Kamuya açık mevzuat parçalarının gerektiğinde getirilmesi ve yanıtın kanıtla denetlenmesi için yöntemsel dayanak sağlar.",
    "Debenedetti vd. (2024)": "E-posta gibi güvenilmeyen içerikte prompt enjeksiyonunu sınamak ve LLM kararını deterministik denetimle sınırlamak için dayanak sağlar.",
    "Ding vd. (2024)": "Model yönlendirme ile kalite ve maliyet karşılaştırmasına katkı verir; bu ölçüm MVP kapsamı dışındadır.",
    "Dou vd. (2024)": "Kullanıcı tarafında hassas veriyi azaltma hedefi benzerdir; veri alanı çevrim içi öz-ifşadır, kurumsal e-posta değildir.",
    "Es vd. (2024)": "RAG çıktısının atıf ve yanıt kalitesini değerlendirmeye yardım eder; deterministik doğrulayıcıların yerini tutmaz.",
    "Li, Q. vd. (2024)": "Model eğitimi ve yaşam döngüsü riskleri DLPilot’un gönderim anı denetiminden ayrıdır; bulut LLM kullanımındaki artık gizlilik riskine bağlam sağlar.",
    "Zeng vd. (2024)": "Mevcut politika araması kamuya açık KVKK/GDPR metinlerini kullanır; bu risk özel denetim kayıtları veya kurum içi veriler RAG’e eklenirse doğrudan geçerli olur.",
    "Basak vd. (2023)": "Gizli anahtar taramasını ölçme yaklaşımına dayanak sağlar; gerçek sırlar kullanılmaz, testler sentetik anahtarlarla yürütülür.",
    "Greshake vd. (2023)": "E-posta ve dosyalara gömülü talimatların LLM’i yönlendirebileceğini gösterir; güvenilmeyen içerik sınırını ve enjeksiyon testlerini gerekçelendirir.",
    "Inan vd. (2023)": "Politika sınıflarına dayalı girdi/çıktı denetimi, DLPilot’un Critic ve politika kararları için karşılaştırma noktasıdır.",
    "Yayık vd. (2022)": "Türkçe kişisel veri keşfi ve KVKK bağlamı nedeniyle DLPilot’un en doğrudan yerel dil dayanaklarından biridir.",
    "Alneyadi vd. (2014)": "Değiştirilmiş içerikte regex ve parmak izi sınırlarını açıklar; regex ile TF-IDF/SVM baseline karşılaştırmasını gerekçelendirir.",
}

OLD_ROW_KEYS = {
    "Ramírez vd. (2026)": "Ramírez vd. (2026)",
    "Keles ve Bahtiyar (2025)": "Keles & Bahtiyar (2025)",
    "Li, W. vd. (2025)": "Li vd. (2025)",
    "Ngong vd. (2025)": "Ngong vd. (2025)",
    "Ahmad Zaini ve Zolkipli (2024)": "Ahmad Zaini & Zolkipli (2024)",
    "Asai vd. (2024)": "Asai vd. (2024)",
    "Debenedetti vd. (2024)": "Debenedetti vd. (2024)",
    "Ding vd. (2024)": "Ding vd. (2024)",
    "Dou vd. (2024)": "Dou vd. (2024)",
    "Es vd. (2024)": "Es vd. (2024)",
    "Li, Q. vd. (2024)": "Li vd. (2024)",
    "Zeng vd. (2024)": "Zeng vd. (2024)",
}

NEW_TABLE = {
    "Basak vd. (2023)": (
        "Yazılım sırrı tarayıcılarını karşılaştırmak için etiketli SecretBench kümesi oluşturmaktır.",
        "818 GitHub deposundan 97.479 aday toplanmıştır; 15.084 aday gerçek sır olarak etiketlenmiş, 49 dil ve 311 dosya türü kapsanmıştır.",
        "SecretBench, yazılım depolarında sır tarayıcılarını karşılaştırmak için etiketli bir benchmark sunmuştur.",
    ),
    "Greshake vd. (2023)": (
        "Dış kaynaklı metinlerdeki dolaylı prompt enjeksiyonunun LLM tabanlı uygulamalara etkisini incelemektir.",
        "Dolaylı enjeksiyon taksonomisi oluşturulmuş; gerçek ve sentetik uygulama örnekleri, Bing Chat ve GPT-4 tabanlı senaryolar incelenmiştir.",
        "Gömülü talimatların LLM bütünleşik uygulamalarda saldırgan tarafından kullanılabildiği gösterilmiştir.",
    ),
    "Inan vd. (2023)": (
        "Politika sınıflarıyla insan–LLM konuşmalarının girdisini ve çıktısını denetleyen Llama Guard’ı sunmaktır.",
        "Llama 2-7B ve 13.997 etiketli prompt/yanıt örneği, tanımlı güvenlik taksonomisiyle kullanılmıştır.",
        "Llama Guard, politika taksonomisine göre girdi/çıktı güvenlik sınıflandırması sunmuştur.",
    ),
    "Yayık vd. (2022)": (
        "KVKK uyumunu desteklemek için Türkçe belgelerde kişisel veri keşfi ve profillemesi yapmaktır.",
        "Bi-LSTM tabanlı adlandırılmış varlık tanıma, bağlam kullanan kurallarla birleştirilmiştir; 70 belge ve 33 bin belge ölçek deneyi değerlendirilmiştir.",
        "70 belgede kişisel veri sınıflandırması için %91,76 mikro F1; profil çıkarımı için %72,46 doğruluk bildirilmiştir.",
    ),
    "Alneyadi vd. (2014)": (
        "Klasik regex/parmak izi DLP’nin değiştirilmiş içerikteki sınırlarını incelemektir.",
        "Kök sözcük destekli n-gram istatistikleriyle metin sınıflandırılmış; metnin birden çok kez değiştirilmesi de değerlendirilmiştir.",
        "Genel doğruluk %92 olarak bildirilmiş; çoklu değişiklikte başarımın düştüğü gösterilmiştir.",
    ),
}

REPLACEMENTS = {
    "bridge": "Literatür taraması kapsamındaki çalışmalar; kişisel veri keşfi, kullanıcı tarafı DLP, bağlamsal gizlilik, RAG güvenliği ve dolaylı prompt enjeksiyonunu ayrı ayrı ele almaktadır. Yayık vd. Türkçe ve KVKK bağlamında kişisel veri keşfini, Keles ve Bahtiyar prompt düzeyinde DLP’yi, Greshake vd. ise güvenilmeyen dış içerikten gelen enjeksiyonları inceler. Bu çalışmalar, bu bileşenleri Türkçe giden e-posta üzerinde aynı sistemde birleştirip aynı şablon-aileli test kümesinde ölçmez. DLPilot’un ele aldığı boşluk; hassas veriyi yerelde bulup maskelemek, karar gerekçesini kamuya açık KVKK/GDPR maddelerine bağlamak, LLM çıktısını deterministik doğrulama ve insan incelemesiyle sınırlamaktır.",
    "objective": "Projenin amacı; kurum içi e-posta, dosya, kopyala-yapıştır metin ve kod içindeki TCKN, IBAN, kart numarası ve gizli anahtar gibi hassas verileri tespit edip dış modele gönderilmeden önce yerelde maskeleyen, kararlarını ilgili KVKK/GDPR maddeleriyle açıklayan ve riskli durumlarda insan incelemesine başvuran bir DLP prototipi geliştirmektir. İlk ölçüm Türkçe e-posta metnine odaklanır; diğer kanallar ve daha geniş karar ayrımı sonraki geliştirme kapsamındadır.",
}


def font(size=10.5, bold=None, color=None, italic=None):
    return size, bold, color, italic


def set_run(run, size=10.5, bold=None, color=None, italic=None):
    run.font.name = "Arial"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    if italic is not None:
        run.italic = italic


def set_paragraph(paragraph, text, lead=None, size=10.5, bold_lead=True, keep=False):
    paragraph.clear()
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.line_spacing = 1.08
    paragraph.paragraph_format.widow_control = True
    paragraph.paragraph_format.keep_together = keep
    if lead and text.startswith(lead):
        r = paragraph.add_run(lead)
        set_run(r, size, bold=bold_lead)
        r = paragraph.add_run(text[len(lead):])
        set_run(r, size)
    else:
        r = paragraph.add_run(text)
        set_run(r, size)
    return paragraph


def paragraph_before(anchor, text=None, style="Normal", lead=None, size=10.5, page_break=False):
    p = OxmlElement("w:p")
    anchor._p.addprevious(p)
    para = Paragraph(p, anchor._parent)
    para.style = style
    if text is not None:
        set_paragraph(para, text, lead=lead, size=size)
    if page_break:
        para.paragraph_format.page_break_before = True
    return para


def paragraph_after(anchor, text=None, style="Normal", lead=None, size=10.5):
    p = OxmlElement("w:p")
    anchor._p.addnext(p)
    para = Paragraph(p, anchor._parent)
    para.style = style
    if text is not None:
        set_paragraph(para, text, lead=lead, size=size)
    return para


def heading_before(anchor, text, page_break=False):
    p = paragraph_before(anchor, style="Normal", page_break=page_break)
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    set_run(r, 13, bold=True, color=NAVY)
    return p


def bullet_before(anchor, text):
    p = paragraph_before(anchor, style="Normal")
    p.paragraph_format.left_indent = Cm(0.55)
    p.paragraph_format.first_line_indent = Cm(-0.28)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.02
    r = p.add_run("• " + text)
    set_run(r, 9.5)
    return p


def cell_fill(cell, color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = tcpr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tcpr.append(shd)
    shd.set(qn("w:fill"), color)


def set_cell_borders(cell):
    tcpr = cell._tc.get_or_add_tcPr()
    borders = tcpr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcpr.append(borders)
    for side in ("top", "left", "bottom", "right"):
        edge = borders.find(qn(f"w:{side}"))
        if edge is None:
            edge = OxmlElement(f"w:{side}")
            borders.append(edge)
        edge.set(qn("w:val"), "single")
        edge.set(qn("w:sz"), "4")
        edge.set(qn("w:space"), "0")
        edge.set(qn("w:color"), "808080")


def set_cell_text(cell, text, header=False, size=8.0):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    r = p.add_run(text)
    set_run(r, size, bold=header, color="FFFFFF" if header else "202B36")
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    tcpr = cell._tc.get_or_add_tcPr()
    mar = tcpr.first_child_found_in("w:tcMar")
    if mar is None:
        mar = OxmlElement("w:tcMar")
        tcpr.append(mar)
    for side, val in (("top", 55), ("bottom", 55), ("start", 65), ("end", 65)):
        node = mar.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            mar.append(node)
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
    if header:
        cell_fill(cell, NAVY)


def set_section_size(sect, orient, width, height, margins):
    pg = sect.find(qn("w:pgSz"))
    pg.set(qn("w:orient"), orient)
    pg.set(qn("w:w"), str(width))
    pg.set(qn("w:h"), str(height))
    mar = sect.find(qn("w:pgMar"))
    for key, value in zip(("top", "right", "bottom", "left"), margins):
        mar.set(qn(f"w:{key}"), str(value))
    typ = sect.find(qn("w:type"))
    if typ is None:
        typ = OxmlElement("w:type")
        sect.insert(0, typ)
    typ.set(qn("w:val"), "nextPage")


def section_break(sect):
    p = OxmlElement("w:p")
    ppr = OxmlElement("w:pPr")
    ppr.append(deepcopy(sect))
    p.append(ppr)
    return p


def image_font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT, size)


def draw_center(draw, rect, text, fnt, color="#172B3A", spacing=6):
    x1, y1, x2, y2 = rect
    bbox = draw.multiline_textbbox((0, 0), text, font=fnt, spacing=spacing, align="center")
    width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.multiline_text((x1 + (x2 - x1 - width) / 2, y1 + (y2 - y1 - height) / 2), text,
                        font=fnt, fill=color, spacing=spacing, align="center")


def box(draw, rect, text, fill="#EAF0F6", outline="#16324F", size=27, bold=False):
    draw.rounded_rectangle(rect, radius=24, fill=fill, outline=outline, width=5)
    draw_center(draw, rect, text, image_font(size, bold))


def arrow(draw, points, color="#65758B", width=7, head=18):
    draw.line(points, fill=color, width=width, joint="curve")
    (x1, y1), (x2, y2) = points[-2], points[-1]
    if abs(x2 - x1) >= abs(y2 - y1):
        sign = 1 if x2 >= x1 else -1
        tri = [(x2, y2), (x2 - sign * head, y2 - head // 2), (x2 - sign * head, y2 + head // 2)]
    else:
        sign = 1 if y2 >= y1 else -1
        tri = [(x2, y2), (x2 - head // 2, y2 - sign * head), (x2 + head // 2, y2 - sign * head)]
    draw.polygon(tri, fill=color)


def draw_flow(path):
    w, h = 1900, 2260
    im = Image.new("RGB", (w, h), "#F6F8FC")
    d = ImageDraw.Draw(im)
    d.text((w // 2, 28), "DLPILOT İÇERİK İŞLEME AKIŞI", font=image_font(45, True), fill="#16324F", anchor="mt")
    d.text((w // 2, 91), "Ham içerik yerelde taranır ve maskelenir; dış modele yalnızca maskelenmiş metin gönderilir.",
           font=image_font(25), fill="#435466", anchor="mt")
    x1, x2 = 190, 1320
    box_h = 170
    ys = [185, 425, 665, 905, 1145, 1385, 1625]
    labels = [
        "Girdi\nTürkçe e-posta metni",
        "1  Yerel tespit\nKişisel veriler; TCKN, IBAN ve kart doğrulaması\nGizli anahtar ve prompt enjeksiyonu işaretleri",
        "2  Yerel maskeleme\nTCKN / IBAN / kart / anahtar → <TCKN_1> gibi\nHam değerler cihazdan çıkmaz",
        "3  Kamu mevzuatı araması\nKVKK / GDPR madde parçaları\nTF-IDF ile vektörleştirme yerelde; Chroma vektör deposu",
        "4  Karar modeli\nMaskelenmiş ileti + kamuya açık politika parçaları\nİleti güvenilmeyen veridir; modelin araç erişimi yoktur",
        "5  Critic ve deterministik denetim\nŞema, atıf, checksum ve politika tabanları doğrulanır\nLLM önerisi tek başına son kararı vermez",
        "6  Karar ve kayıt\nMaskelenmiş kayıt; riskli durumda insan incelemesi\nMVP: izin ver / maskele / engelle",
    ]
    fills = ["#EAF0F6", "#DCEAF5", "#DCEFEA", "#EAF0F6", "#DCEAF5", "#DCEFEA", "#EAF0F6"]
    for i, (y, label) in enumerate(zip(ys, labels)):
        box(d, (x1, y, x2, y + box_h), label, fill=fills[i], size=25 if i in (1, 3, 5) else 28, bold=(i == 0))
        if i < len(ys) - 1:
            arrow(d, [(w // 2, y + box_h + 4), (w // 2, ys[i + 1] - 12)])
    callout = (1370, 455, 1850, 670)
    box(d, callout,
        "PLANLANAN GÜVENLİK KURALI\nPrompt enjeksiyonu veya\netkin gizli anahtar varsa\nmodel çağrısı atlanır;\ngönderim durur ve insan\nincelemesi istenir.",
        fill="#FCE8E6", outline="#9F2D24", size=21, bold=True)
    arrow(d, [(x2 - 5, ys[1] + box_h // 2), (1350, ys[1] + box_h // 2), (1350, 560), (1365, 560)],
          color="#9F2D24", width=7, head=17)
    note = (180, 1905, 1720, 2150)
    d.rounded_rectangle(note, radius=22, fill="#FFF7E8", outline="#C27B22", width=4)
    draw_center(d, note,
                "Tam prototipte izin ver / maskele / karantinaya al / engelle / insana yükselt kararları bulunur.\nMVP ölçümü üç kararla sınırlıdır: izin ver / maskele / engelle.",
                image_font(25, True), color="#4B3A22", spacing=8)
    im.save(path, dpi=(240, 240), optimize=True)


def draw_evaluation(path):
    w, h = 2100, 1270
    im = Image.new("RGB", (w, h), "#F6F8FC")
    d = ImageDraw.Draw(im)
    d.text((w // 2, 25), "DEĞERLENDİRME DÜZENEĞİ", font=image_font(44, True), fill="#16324F", anchor="mt")
    box(d, (45, 135, 620, 405), "SENTETİK VERİ KÜMESİ\n1.000 Türkçe kurumsal e-posta\n99 şablon ailesi\nGerçek kişisel veri kullanılmaz",
        fill="#EAF0F6", size=26, bold=True)
    box(d, (745, 135, 1395, 405), "ŞABLON AİLESİNE GÖRE AYRIM\nEğitim: 737 ileti / 73 aile\nTest: 263 ileti / 26 görülmemiş aile\nKesişim: 0",
        fill="#DCEFEA", size=25, bold=True)
    box(d, (1520, 135, 2055, 405), "BEKLENEN ETİKET\nŞablon başına karar ve\ndestekleyen politika maddesi\nYazılı kural + insan kontrolü",
        fill="#FFF3E3", outline="#C27B22", size=24, bold=True)
    arrow(d, [(620, 270), (725, 270)])
    arrow(d, [(1395, 270), (1500, 270)])
    rects = [(45, 610, 650, 900), (750, 610, 1355, 900), (1450, 610, 2055, 900)]
    texts = [
        "B1  REGEX + CHECKSUM\nSabit kurallar\nTCKN / IBAN / Luhn doğrulaması",
        "B2  YALNIZCA LLM\nYalnızca sentetik örnekler\nYalıtılmış değerlendirme",
        "DLPILOT HİBRİT (ÖNERİLEN)\nYerel tespit ve maskeleme\nKamu mevzuatı araması + LLM\nDeterministik son denetim",
    ]
    for r, t, f in zip(rects, texts, ("#EEF3F8", "#EEF3F8", "#DCEAF5")):
        box(d, r, t, fill=f, size=24, bold=True)
        cx = (r[0] + r[2]) // 2
        arrow(d, [(1070, 405), (1070, 500), (cx, 590)], width=6, head=15)
    result = (185, 995, 1915, 1210)
    box(d, result,
        "AYNI TEST KÜMESİNDE ÖLÇÜM\nVarlık tespiti: aralık precision / recall / F1 ve yanlış pozitif oranı  •  Karar: doğruluk, macro-F1, karışıklık matrisi\nGizlilik: maskeleme sonrası kalan veri  •  Kanıt ve işletim: atıf başarısı, gecikme ve maliyet",
        fill="#FFFFFF", size=22, bold=True)
    for r in rects:
        cx = (r[0] + r[2]) // 2
        arrow(d, [(cx, 900), (cx, 975), (cx, 985)], width=6, head=14)
    d.text((w // 2, 1240), "Üç sistem aynı görülmemiş şablon ailelerinde değerlendirilir; LLM-only ham metni yalnızca sentetik veride görür.",
           font=image_font(18), fill="#435466", anchor="ms")
    im.save(path, dpi=(240, 240), optimize=True)


def normalize_ref(ref):
    if ref.startswith("Ahmad Zaini,"):
        return ref.replace("Journal of Innovation and Technology, Vol. 2024, No. 10.",
                           "Journal of Innovation and Technology, Vol. 2024, No. 10.")
    return ref


def build_report(flow_path, eval_path):
    if not SOURCE.exists():
        raise SystemExit(f"Kaynak .docx bulunamadı: {SOURCE}\nDLPILOT_SOURCE_DOCX ile yolunu verin.")
    doc = Document(SOURCE)
    doc.core_properties.title = "DLPilot Veri Sızıntısı Önleme (DLP) Sistemi Taraması"
    doc.core_properties.subject = "Literatür, sistem mimarisi ve değerlendirme planı"
    doc.core_properties.author = "Hüseyin Ayhan; Berkay Kaya"

    # Replace the original literature prose with the corrected study summaries,
    # retaining the original title and author block.
    literature_heading = next(p for p in doc.paragraphs if p.text.strip().startswith("Literatür Taraması"))
    table_caption = next(p for p in doc.paragraphs if p.text.strip().startswith("Tablo 1."))
    old_author_starts = ("Ramírez vd.", "Huang vd.", "Keles & Bahtiyar", "Li vd.", "Ngong vd.",
                         "Rostam & Kertész", "Ahmad Zaini & Zolkipli", "Asai vd.",
                         "Debenedetti vd.", "Ding vd.", "Dou vd.", "Es vd.", "Xiao vd.", "Zeng vd.")
    for p in list(doc.paragraphs):
        if p is literature_heading or p is table_caption:
            continue
        if p.text.strip().startswith(old_author_starts):
            p._p.getparent().remove(p._p)

    # The source used manual page-break-only paragraphs before the old table,
    # figure, and references. The revised document controls those transitions
    # with section and paragraph settings, so remove the stale breaks.
    for p in list(doc.paragraphs):
        if not p.text.strip() and p._p.xpath('.//w:br[@w:type="page"]'):
            p._p.getparent().remove(p._p)
    literature_heading.paragraph_format.keep_with_next = True

    by_title = {x[0]: x for x in STUDIES}
    for title in ORDER:
        _, summary, _, _ = by_title[title]
        if title == "Li, Q. vd. (2024)":
            summary = summary.rstrip().rstrip(".") + "; bu nedenle Li, Q. vd. çalışması tutulmuş, Xiao vd. (2024) benzer konu kapsamını yinelememek için çıkarılmıştır."
        citation = CITATIONS[title]
        text = title + " " + summary.rstrip().rstrip(".") + f" ({citation})."
        p = paragraph_before(table_caption, style="Normal", lead=title + " ", size=10.4)
        set_paragraph(p, text, lead=title + " ", size=10.4, keep=True)

    # Keep the original result cells intact, remove only the studies the instructor
    # specifically asked to omit, and add a distinct project-relevance column.
    table = doc.tables[0]
    for row in list(table.rows[1:]):
        author = row.cells[0].text.strip()
        if author.startswith(("Huang", "Rostam", "Xiao")):
            row._tr.getparent().remove(row._tr)
    table.add_column(Cm(6.9))
    widths_cm = [2.7, 4.1, 7.0, 5.3, 6.9]
    widths_twips = [1531, 2324, 3969, 3005, 3912]
    table.autofit = False
    tblpr = table._tbl.tblPr
    tblw = tblpr.find(qn("w:tblW"))
    if tblw is None:
        tblw = OxmlElement("w:tblW")
        tblpr.append(tblw)
    tblw.set(qn("w:w"), str(sum(widths_twips)))
    tblw.set(qn("w:type"), "dxa")
    layout = tblpr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tblpr.append(layout)
    layout.set(qn("w:type"), "fixed")
    for i, width in enumerate(widths_cm):
        table.columns[i].width = Cm(width)
        for row in table.rows:
            row.cells[i].width = Cm(width)
    gridcols = table._tbl.tblGrid.gridCol_lst
    for i, twips in enumerate(widths_twips):
        gridcols[i].set(qn("w:w"), str(twips))

    headers = ["Yazar Adı ve Yılı", "Çalışmanın Amacı", "Çalışmada Kullanılan Materyal ve Metot",
               "Çalışmanın Sonucu", "DLPilot ile İlişkisi"]
    for i, value in enumerate(headers):
        set_cell_text(table.rows[0].cells[i], value, header=True, size=8.2)

    old_rows = {row.cells[0].text.strip(): row for row in table.rows[1:]}
    for title, old_key in OLD_ROW_KEYS.items():
        row = old_rows.get(old_key)
        if row is None:
            raise ValueError(f"Expected original study row not found: {old_key}")
        set_cell_text(row.cells[4], RELATIONS[title], size=7.8)
        if title == "Keles ve Bahtiyar (2025)":
            set_cell_text(row.cells[2],
                "PromptShield, promptları MiniLM gömmeleriyle temsil eder; Random Forest ile Safe, Risky ve Confidential sınıflarına ayırır. İK, finans ve Ar-Ge rolleri için 900 sentetik promptla eğitilmiş, ayrı 435 promptluk test kümesinde sınanmıştır. Rol temelli politika ve isteğe bağlı insan denetimli maskeleme uygular.",
                size=7.8)
    new_titles = [t for t in ORDER if t not in OLD_ROW_KEYS]
    for title in new_titles:
        purpose, method, result = NEW_TABLE[title]
        row = table.add_row()
        for i, value in enumerate((title, purpose, method, result, RELATIONS[title])):
            set_cell_text(row.cells[i], value, size=7.8)
        for i, width in enumerate(widths_cm):
            row.cells[i].width = Cm(width)
        trpr = row._tr.get_or_add_trPr()
        if trpr.find(qn("w:cantSplit")) is None:
            trpr.append(OxmlElement("w:cantSplit"))

    for row in table.rows:
        for cell in row.cells:
            set_cell_borders(cell)

    # Reduce the original table typography slightly to keep all five columns readable.
    for ri, row in enumerate(table.rows):
        if ri == 0:
            continue
        for cell in row.cells[:4]:
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.line_spacing = 1.0
                for r in p.runs:
                    set_run(r, 7.8, bold=r.bold)
    table_caption.text = "Tablo 1. İncelenen çalışmaların amacı, materyali, yöntemi, sonucu ve DLPilot ile ilişkisi."
    table_caption.paragraph_format.space_after = Pt(4)
    for r in table_caption.runs:
        set_run(r, 10, bold=True)

    # Put only the literature table on a landscape section.
    body = doc._element.body
    body_sect = body.sectPr
    portrait = deepcopy(body_sect)
    landscape = deepcopy(body_sect)
    set_section_size(portrait, "portrait", 11906, 16838, (1134, 1134, 1134, 1134))
    set_section_size(landscape, "landscape", 16838, 11906, (680, 680, 680, 680))
    body.insert(body.index(table_caption._p), section_break(portrait))
    body.insert(body.index(table._tbl) + 1, section_break(landscape))
    # The document-level final section retains its original portrait properties.

    # Bridge from the literature to the original project, then correct its runtime order.
    p24 = next(p for p in doc.paragraphs if p.text.strip().startswith("Literatür taraması kapsamında"))
    p25 = next(p for p in doc.paragraphs if p.text.strip() == "Sistem mimarimiz altı temel katmandan oluşmaktadır:")
    set_paragraph(p24, REPLACEMENTS["bridge"], size=10.5)
    objective = paragraph_after(p24, REPLACEMENTS["objective"], size=10.5)
    set_paragraph(p25, "Sistemin çalışma akışı altı adımdan oluşur:", size=10.5, lead="Sistemin çalışma akışı")
    runtime_steps = [
        ("Giriş kanalları", "MVP ölçümü Türkçe e-posta metniyle başlar; geniş prototipte dosya, yapıştırılan metin ve kod da giriş olabilir."),
        ("Yerel tespit", "Kişisel veriler, TCKN/IBAN/kart kontrol basamakları, gizli anahtarlar ve prompt enjeksiyonu işaretleri yerelde taranır."),
        ("Yerel maskeleme", "Hassas aralıklar <TCKN_1> ve <IBAN_1> gibi belirteçlerle değiştirilir; ham değerler bulut modele gönderilmez."),
        ("Kamu mevzuatı araması", "KVKK/GDPR madde parçaları yerelde aranır. TF-IDF metin vektörleştirme yöntemidir; Chroma bu vektörleri ve belge metaverisini tutan yerel vektör deposudur."),
        ("Karar modeli ve Critic", "Model yalnızca maskelenmiş içeriği ve kamuya açık politika parçalarını görür. E-posta gövdesi güvenilmeyen veri olarak işaretlenir, modelin araç erişimi kapalıdır; Critic ve deterministik doğrulayıcılar çıktıyı denetler."),
        ("Karar ve kayıt", "Sistem maskelenmiş denetim kaydı üretir; riskli veya belirsiz durumlar insan incelemesine gider. Tam prototipte beş karar, MVP ölçümünde izin ver / maskele / engelle kullanılır."),
    ]
    step_paras = [p for p in doc.paragraphs if getattr(p.style, "name", "") == "List Paragraph" and p.text.strip().startswith((
        "Giriş Kanalları:", "Agent Katmanı:", "Gizlilik İşlem Akışı:", "Araç / Model Katmanı:", "Baseline Sistemleri:", "Veri Katmanı:"))]
    if len(step_paras) != 6:
        raise ValueError(f"Expected 6 original architecture steps, found {len(step_paras)}")
    for p, (lead, body_text) in zip(step_paras, runtime_steps):
        set_paragraph(p, f"{lead}: {body_text}", lead=f"{lead}: ", size=10.3)

    decision = next(p for p in doc.paragraphs if p.text.strip().startswith("Sistem, her içerik için izin ver"))
    set_paragraph(decision,
        "Tam prototip izin ver, maskele, karantinaya al, engelle veya insana yükselt kararlarından birini üretir. MVP ölçümünde üç karar kullanılır: izin ver, maskele ve engelle. Prompt enjeksiyonu ya da etkin gizli anahtar bulunduğunda gönderimi durdurup LLM çağrısını atlamak hedeflenir; bu erken durdurma mevcut kodda henüz uygulanmamıştır. Ham LLM çıktısı tek başına nihai karar değildir; politika tabanları, deterministik doğrulayıcılar ve Critic denetimi kararı sınırlar.",
        size=10.5)
    prototype = next(p for p in doc.paragraphs if p.text.strip().startswith("Projemiz, dönem projesi"))
    set_paragraph(prototype,
        "DLPilot, sentetik veriler üzerinde değerlendirilen çalışan bir prototiptir. Aşağıda mevcut bileşenler ile tamamlanması planlanan işler ayrı gösterilmiştir.",
        size=10.5)

    # Replace the single original architecture image with two clean, correctly ordered figures.
    old_caption = next(p for p in doc.paragraphs if p.text.strip().startswith("Şekil 1."))
    old_picture = next(p for p in doc.paragraphs if p._p.xpath(".//w:drawing"))
    next_blank_or_ref = next(p for p in doc.paragraphs if p.text.strip().startswith("Kaynakça"))
    old_caption._p.getparent().remove(old_caption._p)
    old_picture._p.getparent().remove(old_picture._p)
    for p in list(doc.paragraphs):
        if p.text.strip() == "" and p._p.getprevious() is not None and p._p.getprevious().tag == qn("w:p"):
            if p._p.xpath(".//w:drawing"):
                p._p.getparent().remove(p._p)

    flow_heading = paragraph_before(next_blank_or_ref, "Şekil 1. DLPilot içerik işleme akışı.", size=10.3, page_break=True)
    flow_heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in flow_heading.runs:
        set_run(r, 10.3, bold=True, color=NAVY)
    flow_p = paragraph_before(next_blank_or_ref)
    flow_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    flow_p.add_run().add_picture(str(flow_path), width=Cm(15.3))
    flow_note = paragraph_before(next_blank_or_ref,
        "Şekil 1 açıklaması: Yerel tespit ve maskeleme, model çağrısından önce yapılır. Enjeksiyon veya etkin gizli anahtarda LLM çağrısını atlama hedeflenen bir güvenlik kuralıdır; henüz uygulanmamıştır.", size=9.6)
    flow_note.paragraph_format.keep_together = True

    eval_heading = paragraph_before(next_blank_or_ref, "Şekil 2. DLPilot değerlendirme düzeneği.", size=10.3, page_break=True)
    eval_heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in eval_heading.runs:
        set_run(r, 10.3, bold=True, color=NAVY)
    eval_p = paragraph_before(next_blank_or_ref)
    eval_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    eval_p.add_run().add_picture(str(eval_path), width=Cm(16.8))
    eval_note = paragraph_before(next_blank_or_ref,
        "Şekil 2 açıklaması: Baseline’lar, veri kümesi ve ölçütler değerlendirme düzenine aittir; sistemin her ileti işlerken izlediği mimari adımlar değildir.", size=9.6)
    eval_note.paragraph_format.keep_together = True

    # Add the requested scope, completed/planned split, test plan pointer, and AI disclosure.
    heading_before(next_blank_or_ref, "MVP Kapsamı")
    paragraph_before(next_blank_or_ref,
        "İlk ölçüm yalnızca Türkçe e-posta metnini ve üç kararı kapsar: izin ver, maskele, engelle. Karşılaştırma regex + checksum, yalnızca LLM ve DLPilot hibrit akışı arasında yapılır. Yalnızca LLM baseline’ı ham metni sadece sentetik veriyle ve yalıtılmış değerlendirmede görür. Diğer giriş kanalları, beşli karar ayrımı ve ek ajan deneyleri sonraki kapsamdır.", size=10.3)

    heading_before(next_blank_or_ref, "Tamamlanan İşler")
    done = [
        "Veri kümesinde 1.000 sentetik Türkçe e-posta ve 99 şablon ailesi bulunur; 737 ileti / 73 aile eğitim, 263 ileti / 26 aile test bölümündedir ve aile kesişimi sıfırdır.",
        "Sentetik TCKN ve TR IBAN kontrol basamaklarını, kart örnekleri Luhn doğrulamasını geçecek şekilde üretilir; gerçek kişisel veri kullanılmaz.",
        "Yerel PII/gizli anahtar tarama ve maskeleme, doğrulayıcılar, kamuya açık mevzuat araması, regex ve TF-IDF + LinearSVC baseline’ları ile LLM/RAG akışları depoda mevcuttur.",
        "İlk sabit sentetik test bölümünde regex + doğrulayıcı F1=0,877; TF-IDF + LinearSVC F1=0,896; beş sınıflı politika kararında macro-F1=0,550 elde edilmiştir. Bu sonuçlar tek sentetik bölüme özgüdür.",
    ]
    for text in done:
        bullet_before(next_blank_or_ref, text)

    heading_before(next_blank_or_ref, "Planlanan İşler")
    planned = [
        "Prompt enjeksiyonu veya etkin gizli anahtar saptandığında LLM çağrısını atlamak, gönderimi durdurmak ve insan incelemesi istemek; erken durdurma henüz kodda yoktur.",
        "Geçersiz TCKN, parçalanmış/gömülü numara ve hassas veri içermeyen şüpheli örnekleri eğitimde hiç görülmeyen test şablonlarına eklemek. Mevcut geçersiz TCKN örneği eğitim şablonundadır.",
        "Altın etiketleri ve politika dayanaklarını bağımsız gözden geçirmek; uyuşmazlıkları yazılı kuralla çözmek; maskeleme sonrası kalan veri ve atıf başarısını raporlamak.",
        "Model/sürüm/tohum bilgilerini kaydedip görülmemiş şablon ailelerinde birden çok tohumla ölçüm yapmak; ek kanalları ve ajan ablation’larını daha sonra değerlendirmek.",
        "Özel kurum metinleri veya denetim kayıtları ileride RAG’e eklenirse indeks erişimini kurum bazında sınırlamak; mevcut politika araması özel denetim kayıtlarını kullanmaz.",
    ]
    for text in planned:
        bullet_before(next_blank_or_ref, text)

    heading_before(next_blank_or_ref, "Veri ve Test Planı")
    data_plan_sections = [
        ("Amaç",
         "Bu plan, DLPilot’un Türkçe e-posta MVP’si için veri üretimini, etiketlemeyi ve karşılaştırmalı değerlendirmeyi tanımlar."),
        ("Veri kümesi ve ayrım",
         "Veri kümesi, 1.000 sentetik Türkçe kurumsal e-postadan ve 99 şablon ailesinden oluşur. Sabit tohumlu ayrımda 737 ileti / 73 aile eğitimde, 263 ileti / 26 görülmemiş aile testtedir; aile kesişimi sıfırdır. Aynı şablonun türevleri tek bölümde kalır. TCKN, TR IBAN ve kart değerleri gerçek kişilerle eşleştirilmeden, kontrol basamaklarını geçecek şekilde üretilir."),
        ("Altın etiketleme ve karar ölçütü",
         "Her şablon için beklenen karar, veri türü ve destekleyen politika maddesi, örnek üretilmeden önce yazılı kuralla belirlenir; etiket model çıktısından çıkarılmaz. İki yazar test etiketlerini bağımsız gözden geçirir ve uyuşmazlıkları kurala göre çözer. MVP’nin üç kararı izin ver, maskele ve engelle şeklindedir; engelleme, insan incelemesi bitene kadar gönderimi durdurur."),
        ("Zor test örnekleri",
         "Testte ayrı raporlanacak gruplar şunlardır: geçersiz TCKN; ayraçlı, metne gömülü veya parçalanmış numaralar; alıntı, altbilgi, JSON ve kod içindeki prompt enjeksiyonu; hassas veri içermediği hâlde şüpheli görünen ve izin verilmesi gereken iletiler. Mevcut geçersiz TCKN örneği eğitim şablonundadır; test için eğitimde hiç görünmeyen ailelere örnek eklenmelidir. Enjeksiyon örnekleri de test ailelerine göre sayılmalıdır."),
        ("Karşılaştırma ve ölçütler",
         "B1 regex + checksum, B2 yalnızca LLM ve DLPilot hibrit akışı aynı 263 test iletisi üzerinde karşılaştırılır. LLM-only ham metni yalnızca sentetik veride ve yalıtılmış değerlendirmede görür. Ölçütler; aralık precision/recall/F1 ve yanlış pozitif oranı, karar doğruluğu, macro-F1 ve karışıklık matrisi, maskeleme sonrası kalan hassas veri, atıf başarısı, gecikme ve varsa API maliyetidir. Model, sürüm, tohum ve veri bölümü kaydedilir; sonraki aşamada yeni ailelerde doğrulama ve birden çok tohum kullanılır."),
    ]
    for title, body_text in data_plan_sections:
        sub = paragraph_before(next_blank_or_ref, style="Normal")
        sub.paragraph_format.space_before = Pt(5)
        sub.paragraph_format.space_after = Pt(2)
        sub.paragraph_format.keep_with_next = True
        run = sub.add_run(title)
        set_run(run, 10.2, bold=True, color=BLUE)
        body = paragraph_before(next_blank_or_ref, body_text, size=9.7)
        body.paragraph_format.space_after = Pt(4)
        body.paragraph_format.line_spacing = 1.0
        body.paragraph_format.keep_together = True

    heading_before(next_blank_or_ref, "Yapay Zekâ Kullanımı")
    paragraph_before(next_blank_or_ref,
        "Bu raporun dil ve yapı düzenlemesinde, kaynakların özetlenmesinde ve şekil taslaklarının hazırlanmasında yapay zekâ destekli araçlardan yararlanılmıştır. Kaynak bulguları yayımlanmış çalışmalarla karşılaştırılmış; yeni deney verisi veya sonuç yapay zekâ ile üretilmemiştir. DLPilot verisi sentetik üreticiden gelir.", size=10.3)

    # Refresh the reference list without the omitted studies and retain the A–Z order.
    ref_heading = next(p for p in doc.paragraphs if p.text.strip().startswith("Kaynakça"))
    ref_heading.text = "Kaynakça (A–Z)"
    ref_heading.paragraph_format.page_break_before = True
    for p in list(doc.paragraphs):
        if p._p is ref_heading._p:
            continue
        if p._p.getprevious() is not None:
            # The bibliography is at the end of the original file; remove all old entries only.
            try:
                idx_heading = list(doc._element.body).index(ref_heading._p)
                idx_p = list(doc._element.body).index(p._p)
            except ValueError:
                continue
            if idx_p > idx_heading and p.text.strip():
                p._p.getparent().remove(p._p)
    for ref in REFS:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.65)
        p.paragraph_format.first_line_indent = Cm(-0.65)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.0
        r = p.add_run(normalize_ref(ref))
        set_run(r, 9.0)

    output = OUT / "Huseyin_Ayhan_2526006063_DLPilot.docx"
    doc.save(output)
    return output


def build_plan():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin, sec.bottom_margin = Cm(1.35), Cm(1.35)
    sec.left_margin, sec.right_margin = Cm(1.55), Cm(1.55)
    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(9.1)
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
    normal.paragraph_format.space_after = Pt(3.5)
    normal.paragraph_format.line_spacing = 1.02
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("DLPilot Veri ve Test Planı")
    set_run(r, 19, bold=True, color=NAVY)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Hüseyin Ayhan 2526006063  •  Berkay Kaya 2526006071")
    set_run(r, 9.1, color=GRAY)

    sections = [
        ("Amaç", "Bu plan, DLPilot’un Türkçe e-posta MVP’si için veri üretimini, etiketlemeyi ve karşılaştırmalı değerlendirmeyi tanımlar."),
        ("Veri kümesi ve ayrım", "Veri kümesi, 1.000 sentetik Türkçe kurumsal e-postadan ve 99 şablon ailesinden oluşur. Sabit tohumlu ayrımda 737 ileti / 73 aile eğitimde, 263 ileti / 26 görülmemiş aile testtedir; aile kesişimi sıfırdır. Aynı şablonun türevleri tek bölümde kalır. TCKN, TR IBAN ve kart değerleri gerçek kişilerle eşleştirilmeden, kontrol basamaklarını geçecek şekilde üretilir."),
        ("Altın etiket ve karar ölçütü", "Her şablon için beklenen karar, veri türü ve destekleyen politika maddesi örnek üretilmeden önce yazılı kuralla belirlenir; etiket model çıktısından çıkarılmaz. İki yazar test etiketlerini bağımsız gözden geçirir ve uyuşmazlıkları kurala göre çözer. MVP'nin üç kararı izin ver, maskele ve engelle şeklindedir; engelleme insan incelemesi bitene kadar gönderimi durdurur."),
        ("Zor örnekler", "Testte ayrı raporlanacak gruplar: geçersiz TCKN; ayraçlı, metne gömülü veya parçalanmış numaralar; alıntı, altbilgi, JSON ve kod içindeki prompt enjeksiyonu; hassas veri içermediği hâlde şüpheli görünen ve izin verilmesi gereken iletiler. Mevcut geçersiz TCKN örneği eğitim şablonundadır; test için eğitimde hiç görünmeyen aileler eklenmelidir. Enjeksiyon örnekleri de test ailelerine göre sayılmalıdır."),
        ("Karşılaştırma ve ölçütler", "B1 regex + checksum, B2 yalnızca LLM ve DLPilot hibrit akışı aynı 263 test iletisiyle karşılaştırılır. LLM-only ham metni yalnızca sentetik veride ve yalıtılmış değerlendirmede görür. Ölçütler: aralık precision/recall/F1 ve yanlış pozitif oranı; karar doğruluğu, macro-F1 ve karışıklık matrisi; maskeleme sonrası kalan hassas veri; atıf başarısı; gecikme ve varsa API maliyeti. Model, sürüm, tohum ve veri bölümü kaydedilir; sonraki aşamada yeni ailelerde doğrulama ve birden çok tohum kullanılır."),
    ]
    for title, text in sections:
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        r = p.add_run(title)
        set_run(r, 10.2, bold=True, color=BLUE)
        p = doc.add_paragraph(text)
        p.paragraph_format.keep_together = True
        for r in p.runs:
            set_run(r, 9.1)
    out = OUT / "DLPilot_Veri_ve_Test_Plani.docx"
    doc.save(out)
    return out


def main():
    flow = FIGS / "DLPilot_Islem_Akisi.png"
    evaluation = FIGS / "DLPilot_Degerlendirme_Duzenegi.png"
    draw_flow(flow)
    draw_evaluation(evaluation)
    report = build_report(flow, evaluation)
    plan = build_plan()
    source_pdf_dir = ROOT / "Hafta-2" / "PDF_Kaynaklar"
    if source_pdf_dir.exists():
        for pdf in source_pdf_dir.glob("*.pdf"):
            shutil.copy2(pdf, PDFS / pdf.name)
    print(report)
    print(plan)
    print(flow)
    print(evaluation)


if __name__ == "__main__":
    main()
