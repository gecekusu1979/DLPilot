from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(r'C:\Users\ayhan\OneDrive\Desktop\DLPilot')
OUT = ROOT / 'Hafta-2'
FIGS = OUT / 'Sekiller'
OUT.mkdir(parents=True, exist_ok=True)
FIGS.mkdir(parents=True, exist_ok=True)
ARIAL = r'C:\Windows\Fonts\arial.ttf'
ARIAL_BOLD = r'C:\Windows\Fonts\arialbd.ttf'
NAVY, BLUE, GRAY = '16324F', '245B83', '4B5563'

def imgfont(size, bold=False):
    return ImageFont.truetype(ARIAL_BOLD if bold else ARIAL, size)

def centered(draw, rect, text, fnt, fill, spacing=7):
    x1, y1, x2, y2 = rect
    bb = draw.multiline_textbbox((0, 0), text, font=fnt, spacing=spacing, align='center')
    w, h = bb[2]-bb[0], bb[3]-bb[1]
    draw.multiline_text((x1+(x2-x1-w)/2, y1+(y2-y1-h)/2), text, font=fnt,
                        fill=fill, spacing=spacing, align='center')

def node(draw, rect, text, fill='#FFFFFF', outline='#16324F', fs=31, bold=False):
    draw.rounded_rectangle(rect, radius=26, fill=fill, outline=outline, width=5)
    centered(draw, rect, text, imgfont(fs, bold), '#172B3A')

def arrow(draw, points, color='#65758B', width=7, head=18):
    draw.line(points, fill=color, width=width, joint='curve')
    (x1,y1),(x2,y2)=points[-2],points[-1]
    if abs(x2-x1)>=abs(y2-y1):
        s=1 if x2>=x1 else -1
        tri=[(x2,y2),(x2-s*head,y2-head//2),(x2-s*head,y2+head//2)]
    else:
        s=1 if y2>=y1 else -1
        tri=[(x2,y2),(x2-head//2,y2-s*head),(x2+head//2,y2-s*head)]
    draw.polygon(tri, fill=color)

def draw_flow(path):
    W,H=2000,2200
    im=Image.new('RGB',(W,H),'#F6F8FC'); d=ImageDraw.Draw(im)
    d.text((W//2,35),'DLPILOT İŞLEM AKIŞI',font=imgfont(48,True),fill='#16324F',anchor='mt')
    d.text((W//2,100),'Ham içerik yerelde kalır; bulut modeline yalnızca maskelenmiş içerik gider',
           font=imgfont(26),fill='#435466',anchor='mt')
    x1,x2=260,1430; h=165; ys=[205,460,715,970,1225,1480,1735]
    labels=[
      'Giriş\nTürkçe e-posta metni (ham)',
      '1  Yerel tarama\nPII, TCKN/IBAN checksum, kart ve gizli anahtar\nPrompt injection göstergeleri',
      '2  Yerel maskeleme\nTCKN / IBAN / kart / anahtar → <TCKN_1> gibi\nHam değerler cihazdan çıkmaz',
      '3  Kamu politikası araması\nKVKK / GDPR madde parçaları\nTF-IDF vektörleri yerelde; Chroma yalnızca vektör deposu',
      '4  Karar LLM’i\nMaskelenmiş ileti + kamuya açık politika parçaları\nİleti güvenilmeyen veridir; modelin araç erişimi yok',
      '5  Critic ve deterministik denetim\nŞema ve atıf doğrulaması; checksum ve politika tabanları\nLLM önerisi tek başına son kararı vermez',
      '6  Karar ve kayıt\nTam sistem: izin ver / maskele / karantinaya al / engelle / insana yükselt\nRiskli kararlar insan incelemesine gider; kayıt maskelidir',
    ]
    fills=['#EAF0F6','#DCEAF5','#DCEFEA','#EAF0F6','#DCEAF5','#DCEFEA','#EAF0F6']
    for i,(y,label) in enumerate(zip(ys,labels)):
        node(d,(x1,y,x2,y+h),label,fill=fills[i],fs=29 if i in (1,3,5,6) else 31,bold=(i==0))
        if i<len(ys)-1: arrow(d,[(W//2,y+h+7),(W//2,ys[i+1]-14)])
    stop=(1480,650,1950,865)
    node(d,stop,'HEDEF MVP KURALI\n(planlanan)\nInjection veya etkin\nanahtar saptanırsa:\nLLM çağrısını atla,\ngönderimi durdur,\ninsan incelemesine al',
         fill='#FCE8E6',outline='#9F2D24',fs=23,bold=True)
    cy=ys[1]+h//2
    arrow(d,[(x2-8,cy),(1460,cy),(1460,757),(1477,757)],color='#9F2D24',width=7,head=17)
    d.rounded_rectangle((230,1960,1770,2135),radius=22,fill='#FFF7E8',outline='#C27B22',width=4)
    centered(d,(250,1970,1750,2125),
       'MVP’de 3 çıktı: izin ver / maskele / engelle. Tam prototipte karantina ve insana yükseltme ayrımı korunur.',
       imgfont(27,True),'#4B3A22',spacing=5)
    im.save(path,dpi=(240,240),optimize=True)

def draw_evaluation(path):
    W,H=2100,1330
    im=Image.new('RGB',(W,H),'#F6F8FC'); d=ImageDraw.Draw(im)
    d.text((W//2,25),'DEĞERLENDİRME DÜZENEĞİ',font=imgfont(46,True),fill='#16324F',anchor='mt')
    node(d,(55,140,650,435),'SENTETİK KORPUS\n1.000 Türkçe kurumsal e-posta\n99 şablon ailesi\nGerçek kişisel veri kullanılmaz',
         fill='#EAF0F6',fs=28,bold=True)
    node(d,(755,140,1425,435),'ŞABLON AİLESİNE GÖRE AYRIM\nEğitim: 737 ileti / 73 aile\nTest: 263 ileti / 26 görülmemiş aile\nKesişim: 0',
         fill='#DCEFEA',fs=27,bold=True)
    arrow(d,[(650,287),(737,287)])
    node(d,(1525,140,2045,435),'ALTIN ETİKET\nŞablon başına karar ve\nbeklenen politika maddesi\nYazılı kural + insan kontrolü',
         fill='#FFF3E3',outline='#C27B22',fs=26,bold=True)
    arrow(d,[(1425,287),(1507,287)])
    rects=[(55,645,650,925),(750,645,1345,925),(1445,645,2040,925)]
    texts=[
      'B1  REGEX + CHECKSUM\nSabit kurallar ve\nTCKN / IBAN / Luhn doğrulaması',
      'B2  LLM-ONLY\nYalnızca sentetik örnekler\nİzolasyonlu değerlendirme',
      'P  DLPILOT HİBRİT\nYerel tespit ve maskeleme\nPolitika araması + LLM\nDeterministik son denetim',
    ]
    fills=['#EEF3F8','#EEF3F8','#DCEAF5']
    for r,t,f in zip(rects,texts,fills):
        node(d,r,t,fill=f,fs=25,bold=True)
        cx=(r[0]+r[2])//2
        arrow(d,[(1090,435),(1090,535),(cx,625)],width=6,head=15)
    node(d,(220,1020,1880,1278),
      'AYNI TEST KÜMESİNDE ÖLÇÜM\nVarlık: aralık precision / recall / F1 ve yanlış pozitif oranı  •  Karar: doğruluk, macro-F1, karışıklık matrisi\nGizlilik: maskeleme sonrası kalan veri  •  Kanıt ve işletim: atıf başarısı, gecikme, maliyet',
      fill='#FFFFFF',fs=23,bold=True)
    for r in rects:
        cx=(r[0]+r[2])//2
        arrow(d,[(cx,925),(cx,982),(cx,1008)],width=6,head=14)
    d.text((W//2,1305),'Aynı şablon-bazlı test kullanılır; ham metin LLM-only koşuluna yalnızca sentetik veride verilir.',
           font=imgfont(18),fill='#435466',anchor='ms')
    im.save(path,dpi=(240,240),optimize=True)

def runfont(run,size=10.3,bold=None,color=None,italic=None):
    run.font.name='Arial'
    run._element.get_or_add_rPr().rFonts.set(qn('w:ascii'),'Arial')
    run._element.get_or_add_rPr().rFonts.set(qn('w:hAnsi'),'Arial')
    run.font.size=Pt(size)
    if bold is not None: run.bold=bold
    if color: run.font.color.rgb=RGBColor.from_string(color)
    if italic is not None: run.italic=italic

def setup(doc,compact=False):
    for s in doc.sections:
        s.page_width,s.page_height=Cm(21),Cm(29.7)
        s.top_margin=Cm(1.65 if compact else 1.8); s.bottom_margin=Cm(1.65 if compact else 1.8)
        s.left_margin=Cm(1.8); s.right_margin=Cm(1.8)
    n=doc.styles['Normal']; n.font.name='Arial'; n.font.size=Pt(9.6 if compact else 10.3)
    n._element.rPr.rFonts.set(qn('w:ascii'),'Arial'); n._element.rPr.rFonts.set(qn('w:hAnsi'),'Arial')
    n.font.color.rgb=RGBColor.from_string('202B36')
    n.paragraph_format.space_after=Pt(3.5 if compact else 6); n.paragraph_format.line_spacing=1.04 if compact else 1.11
    for name,size,color in [('Title',23,NAVY),('Heading 1',15,NAVY),('Heading 2',11.2,BLUE)]:
        s=doc.styles[name]; s.font.name='Arial'; s.font.size=Pt(size); s.font.bold=True
        s._element.rPr.rFonts.set(qn('w:ascii'),'Arial'); s._element.rPr.rFonts.set(qn('w:hAnsi'),'Arial')
        s.font.color.rgb=RGBColor.from_string(color); s.paragraph_format.keep_with_next=True
        s.paragraph_format.space_before=Pt(0 if name=='Title' else 9); s.paragraph_format.space_after=Pt(4)
    ppr=doc.styles['Title']._element.get_or_add_pPr()
    bdr=ppr.find(qn('w:pBdr'))
    if bdr is not None: ppr.remove(bdr)

def body(doc,text,compact=False):
    p=doc.add_paragraph(); p.paragraph_format.widow_control=True
    p.paragraph_format.space_after=Pt(3.2 if compact else 5.5)
    p.paragraph_format.line_spacing=1.03 if compact else 1.1
    r=p.add_run(text); runfont(r,9.2 if compact else 10.2)
    return p

def bullet(doc,text):
    p=doc.add_paragraph(style='List Bullet'); p.paragraph_format.left_indent=Cm(.55)
    p.paragraph_format.first_line_indent=Cm(-.28); p.paragraph_format.space_after=Pt(3)
    p.paragraph_format.line_spacing=1.06
    r=p.add_run(text); runfont(r,9.7)

def shade(cell,fill):
    tcPr=cell._tc.get_or_add_tcPr(); sh=tcPr.find(qn('w:shd'))
    if sh is None: sh=OxmlElement('w:shd'); tcPr.append(sh)
    sh.set(qn('w:fill'),fill)

def cellmargins(cell):
    tcPr=cell._tc.get_or_add_tcPr(); mar=tcPr.first_child_found_in('w:tcMar')
    if mar is None: mar=OxmlElement('w:tcMar'); tcPr.append(mar)
    for key,val in [('top',65),('start',75),('bottom',65),('end',75)]:
        e=mar.find(qn('w:'+key))
        if e is None: e=OxmlElement('w:'+key); mar.append(e)
        e.set(qn('w:w'),str(val)); e.set(qn('w:type'),'dxa')

def fillcell(cell,text,header=False,size=8.3,fill=None):
    cell.text=''; p=cell.paragraphs[0]; p.paragraph_format.space_after=Pt(0); p.paragraph_format.line_spacing=1
    r=p.add_run(text); runfont(r,size,bold=header,color='FFFFFF' if header else '202B36')
    cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; cellmargins(cell)
    if fill: shade(cell,fill)

STUDIES=[
('Ramírez vd. (2026)','Amaç, ticari API kullanan büyük dil modellerine gönderilen sorgularda kullanıcı gizlilik denetimini artırmaktır. Yöntem ve materyal olarak WildChat’ten alınan, özel içerik etiketli 15.282 çok dilli sorgudan oluşan PEEP veri kümesi ile PROFIT eğitim yöntemi kullanılmıştır. Sonuçta küçük yerel modeller gizliliği daha iyi korumuş ve daha büyük few-shot modellerle eşit ya da daha yüksek başarı göstermiştir. DLPilot’ta bu çalışma, hassas içeriği buluta göndermeden önce yerelde azaltıp maskeleme kararını destekler.','PEEP: 15.282 çok dilli sorgu; PROFIT yerel model eğitimi.','Küçük yerel modeller gizliliği korumuş; büyük few-shot modellerle eşit veya daha yüksek başarı bildirilmiştir. Yerel maskeleme dayanağıdır.'),
('Keles ve Bahtiyar (2025)','Amaç, çalışanların üretken yapay zekâ araçlarına yazdığı prompt’larda hassas verinin açığa çıkmasını önlemektir. PromptShield; MiniLM gömmeleri ve Random Forest ile Safe, Risky ve Confidential sınıflandırması, rol temelli politika ve isteğe bağlı insan denetimli maskeleme kullanır; 900 sentetik prompt ile geliştirilmiş ve 435 prompt üzerinde sınanmıştır. Sonuçta bağımsız test kümesinde %72,92 doğruluk elde edilmiştir. Bu orta düzey başarı, DLPilot’ta LLM’i tek karar verici yapmayıp kural denetimi ve insan incelemesiyle tamamlamamızı gerekçelendirir.','MiniLM + Random Forest; 3 sınıf; 900 eğitim ve 435 test prompt’u.','%72,92 doğruluk; hibrit kurallar ve insan denetimini gerekçelendirir.'),
('Li, W. vd. (2025)','Amaç, birden çok bilgi kaynağını kullanan dil modellerinde bağlamsal gizliliği korumaktır. 1-2-3 Check, muhakemeyi bilgi çıkarımı ve sınıflandırma gibi alt görevlere ayırmış; ConfAIde üzerinde GPT-4 ve Llama 3 ile değerlendirilmiştir. Çok ajanlı yaklaşım tek ajanlı yönteme göre özel bilgi sızıntısını %36 azaltırken açık içeriğin aslına uygunluğunu korumuştur. DLPilot’ta ajanları ayırmanın karşılaştırma noktasıdır; ham iletiyi buluta göndermeme kuralı yine yerel katmanda uygulanır.','1-2-3 Check; ConfAIde; GPT-4 ve Llama 3.','Özel bilgi sızıntısında %36 azalma bildirilmiştir; çok ajanlı aşamalara karşılaştırma sağlar.'),
('Ngong vd. (2025)','Amaç, sohbet ajanlarıyla etkileşimde kullanıcının amacı için gerekmeyen bağlam bilgisini azaltmaktır. ShareGPT konuşmaları incelenmiş, kullanıcı çalışması yapılmış ve prompt’ları hafif modellerle yeniden ifade eden bir çerçeve değerlendirilmiştir. Katılımcıların yaklaşık %76’sı yeniden yazılmış prompt’ları özgünlerine tercih etmiştir. DLPilot aynı veri azaltma ilkesini sosyal sohbet yerine giden e-postada yerel maskeleme yoluyla uygular.','ShareGPT ve kullanıcı çalışması; hafif yeniden yazım modelleri.','Katılımcıların yaklaşık %76’sı yeniden yazımı tercih etmiştir; kullanıcı tarafı veri azaltmayı destekler.'),
('Ahmad Zaini ve Zolkipli (2024)','Amaç, veri sızıntısını önlerken kullanıcı gizliliğinin nasıl korunabileceğini incelemektir. Yöntem; gerçek yaşam örnekleri, araştırmalar, mevzuat ve teknolojik gelişmeleri ele alan bir derlemedir. Özgün deney veya veri kümesi sunmaz; yazarlar güvenlik ile mahremiyet ilkelerinin birlikte gözetilmesi için öneriler verir. DLPilot’ta yerel tespit, ölçülü maskeleme ve ham içeriği tutmayan denetim kaydı kararlarına çerçeve sağlar.','Örnekler, literatür, mevzuat ve teknoloji üzerine derleme.','Gizlilik ilkeleriyle uyumlu DLP önerileri; Vol. 2024, No. 10 künyesi eklendi.'),
('Asai vd. (2024)','Amaç, gerektiğinde bilgi getirip yanıtını kanıtla denetleyen Self-RAG ile yanıt kalitesini artırmaktır. Yedi ve 13 milyar parametreli modeller çeşitli soru-cevap, akıl yürütme ve doğrulama görevlerinde sınanmıştır. Bazı görevlerde daha iyi sonuç ve uzun yanıtlarda daha yüksek atıf doğruluğu bildirilmiştir. DLPilot için RAG yalnızca kamuya açık KVKK/GDPR parçalarını kanıt olarak getirmeli; bu makale DLP başarımını doğrudan ölçmez.','Self-RAG; 7B/13B modeller; QA, akıl yürütme ve doğrulama görevleri.','Bazı görevlerde daha iyi yanıt ve daha yüksek atıf doğruluğu; kamu mevzuatı aramasına yöntemsel dayanak.'),
('Debenedetti vd. (2024)','Amaç, araç kullanan ajanların güvenilmeyen içerikteki prompt enjeksiyonuna dayanıklılığını değerlendirmektir. AgentDojo e-posta yönetimi ve benzeri alanlarda 97 görev ile 629 güvenlik senaryosu içerir. Gelişmiş modeller saldırısız görevlerde bile hata yapmış, enjeksiyonlar bazı güvenlik özelliklerini bozmuştur. DLPilot’ta e-posta gövdesini güvenilmeyen veri saymak, enjeksiyon vakalarını test etmek ve deterministik son denetim bu riske karşılık gelir.','AgentDojo; 97 görev ve 629 saldırı/güvenlik senaryosu.','Prompt enjeksiyonu bazı güvenlik özelliklerini bozmuştur; DLPilot’un saldırı testlerini destekler.'),
('Ding vd. (2024)','Amaç, sorguları küçük veya büyük modellere yönlendirerek kaliteyi korurken maliyeti azaltmaktır. Yönlendirici MixInstruct üzerinde sınanmış, kalite BART skoru ile ölçülmüştür. Büyük modele yapılan çağrıların %40’a kadar ve GPT-3.5 çağrılarının %22 azaltılabildiği bildirilmiştir. DLPilot’ta yerel/bulut seçimi için maliyet karşılaştırması sağlar; MVP’de model sabit tutularak değişken azaltılır.','MixInstruct, modele göre yönlendirme ve BART kalite ölçümü.','Büyük model çağrıları %40’a kadar azalmıştır; sonraki maliyet deneyine katkı sağlar.'),
('Dou vd. (2024)','Amaç, çevrim içi öz-ifşa kaynaklı gizlilik risklerini kullanıcı tarafında azaltmaktır. Tespit modeli 2.400 Reddit gönderisindeki 4.800 ifşa aralığıyla eğitilmiş; 21 kullanıcıyla yeniden yazım ve önem derecelendirme çalışması yapılmıştır. Kısmi aralık F1 değeri %65’i aşmış, katılımcıların %82’si yaklaşımı olumlu değerlendirmiştir. DLPilot aynı veri minimizasyonu hedefini kurumsal e-postada uygular; veri alanı farklıdır.','2.400 Reddit gönderisi, 4.800 aralık ve 21 katılımcı.','F1 > %65, olumlu kullanıcı değerlendirmesi %82; yerel veri minimizasyonuna dolaylı dayanak.'),
('Es vd. (2024)','Amaç, RAG çıktısını insan referans yanıtı olmadan değerlendirecek RAGAs çerçevesini sunmaktır. Sadakat, yanıt ve bağlam ilgisi metrikleri WikiEval’deki insan yargılarıyla karşılaştırılmıştır. Tahminler özellikle sadakat ve yanıt ilgisinde insan yargılarıyla yakından uyuşmuştur. DLPilot’ta atıf ve metne bağlılık ölçümünü destekler; doğru atıf hukuki karar doğruluğunu tek başına kanıtlamaz.','RAGAs metrikleri ve insan etiketli WikiEval.','Sadakat ve yanıt ilgisi insan yargılarıyla uyuşmuştur; atıf değerlendirmesine katkı sağlar.'),
('Li, Q. vd. (2024)','Amaç, LLM yaşam döngüsündeki veri gizliliği risklerini sistematik biçimde değerlendirmektir. LLM-PBE veri çıkarma, üyelik çıkarımı, prompt sızdırma ve jailbreak deneyleriyle farklı savunmaları ve model ailelerini inceler. Bulgular eğitim verisi çıkarımının model boyutuyla kolaylaşabildiğini ve savunmaların başarım maliyeti olabileceğini gösterir. Bu odak DLPilot’tan farklıdır; bulut model kullanımının kalan riskini açıklamak için tutulmuştur.','LLM-PBE; çıkarım, üyelik, prompt sızıntısı ve savunma deneyleri.','Model eğitim verisi riski DLPilot’un gönderim anı denetiminden ayrıdır; bağlam sağlar.'),
('Zeng vd. (2024)','Amaç, RAG sistemlerinin getirme veritabanındaki özel kayıtları sızdırıp sızdıramadığını incelemektir. Enron ve HealthCareMagic-101, Chroma ve farklı modellerle saldırılarda kullanılmıştır. Özel RAG kayıtlarının sızabileceği bildirilmiştir. DLPilot’un arama kümesi kamuya açık mevzuat ve örnek politikalardır; özel denetim kayıtları RAG’e eklenirse erişim denetimi ve kurum ayrımı gerekir.','Chroma; Enron ve HealthCareMagic-101; hedefli/hedefsiz saldırılar.','Özel retrieval kayıtları sızabilir; DLPilot’ta yalnızca özel kayıt eklenirse doğrudan uygulanır.'),
('Greshake vd. (2023)','Amaç, dış kaynaklı metinlerdeki dolaylı prompt enjeksiyonunun LLM uygulamalarına etkisini incelemektir. Tehdit sınıflandırması oluşturulmuş ve Bing Chat ile sentetik GPT-4 uygulamalarında saldırı örnekleri gösterilmiştir. Veriye gömülen talimatların modeli ve uygulama işlevlerini yönlendirebildiği görülmüştür. DLPilot e-posta ve ekleri LLM’e sunduğundan içeriği güvenilmeyen veri saymalı, araç erişimini kapalı tutmalı ve enjeksiyon işaretinde deterministik engelleme ile insan incelemesi uygulamalıdır.','Dolaylı prompt enjeksiyonu taksonomisi; gerçek ve sentetik uygulama örnekleri.','Gömülü talimatlar modeli yönlendirebilir; güvenilmeyen içerik sınırı ve testlere dayanak olur.'),
('Inan vd. (2023)','Amaç, politika sınıflarıyla LLM girdisi ve çıktısını denetleyen Llama Guard’ı sunmaktır. Llama 2-7B risk taksonomisine göre etiketlenmiş 13.997 prompt-yanıt örneğiyle ince ayarlanmıştır. Model çok sınıflı sınıflandırma ve ikili güvenlik kararı üretir. DLPilot’ta politika sınıfları ve Critic ajanı için karşılaştırma sağlar; LLM koruması deterministik son denetimin yerine geçmez.','Llama 2-7B; 13.997 etiketli prompt/yanıt; risk taksonomisi.','Taksonomiye dayalı girdi/çıktı denetimi; Critic ve politika sınıfları için karşılaştırma.'),
('Yayık vd. (2022)','Amaç, Türkiye’de 6698 sayılı KVKK uyumunu desteklemek için Türkçe belgelerde kişisel veri keşfi ve profillemesi yapmaktır. Bi-LSTM tabanlı adlandırılmış varlık tanıma ile bağlam kullanan kural eşleştirme birleştirilmiştir. Yetmiş belgede kişisel veri sınıflandırması için %91,76 mikro F1 ve profil çıkarımı için %72,46 doğruluk bildirilmiş; 33 bin belgede süre de incelenmiştir. Türkçe KVKK açısından en doğrudan dayanaklardan biridir; MVP daha dar kapsamda giden iletileri tarar.','Türkçe Bi-LSTM NER + bağlamsal kurallar; 70 belge ve 33 bin belge ölçek deneyi.','%91,76 mikro F1; %72,46 profil doğruluğu. En doğrudan Türkçe dayanak.'),
('Alneyadi vd. (2014)','Amaç, bilinen ve değiştirilmemiş içerikte güçlü olan regex/parmak izi DLP’nin değişmiş içeriği yakalama sınırlarını incelemektir. Çalışma, kök sözcük destekli n-gram istatistiklerini belge konu sınıflandırmasında değerlendirmiş, %92 genel doğruluk bildirmiş ve çoklu değişiklikte başarım düşüşünü tartışmıştır. Bu yöntem TF-IDF + SVM ile aynı değildir. Değişime duyarlı metin sınıflandırma karşılaştırması ve regex baseline’ı için gerekçe sağlar.','Kök sözcük destekli n-gram; değiştirilmiş metin sınıflandırması.','%92 genel doğruluk; çoklu değişiklikte düşüş. Regex ve TF-IDF/SVM kıyasını gerekçelendirir.'),
('Basak vd. (2023)','Amaç, yazılım sırrı tarayıcılarını karşılaştırmak için etiketli SecretBench kümesi oluşturmaktır. 818 GitHub deposundan 97.479 aday toplanmış; bunların 15.084’ü gerçek sır olarak etiketlenmiş, 49 dil ve 311 dosya türü kapsanmıştır. Küme kod içindeki anahtar taraması için benchmark fikri sağlar. Gerçek sırlar hassas olduğundan DLPilot bunları kopyalamaz; testler sentetik anahtarlarla yürütülür.','818 depo; 97.479 aday; 15.084 gerçek sır; 49 dil.','Secret tarayıcılarını ölçme fikri sağlar; gerçek sırlar DLPilot verisine alınmaz.'),
]

CITATIONS={
    'Ramírez vd. (2026)':'Ramírez vd., 2026',
    'Keles ve Bahtiyar (2025)':'Keles & Bahtiyar, 2025',
    'Li, W. vd. (2025)':'Li vd., 2025',
    'Ngong vd. (2025)':'Ngong vd., 2025',
    'Ahmad Zaini ve Zolkipli (2024)':'Ahmad Zaini & Zolkipli, 2024',
    'Asai vd. (2024)':'Asai vd., 2024',
    'Debenedetti vd. (2024)':'Debenedetti vd., 2024',
    'Ding vd. (2024)':'Ding vd., 2024',
    'Dou vd. (2024)':'Dou vd., 2024',
    'Es vd. (2024)':'Es vd., 2024',
    'Li, Q. vd. (2024)':'Li vd., 2024',
    'Zeng vd. (2024)':'Zeng vd., 2024',
    'Greshake vd. (2023)':'Greshake vd., 2023',
    'Inan vd. (2023)':'Inan vd., 2023',
    'Yayık vd. (2022)':'Yayık vd., 2022',
    'Alneyadi vd. (2014)':'Alneyadi vd., 2014',
    'Basak vd. (2023)':'Basak vd., 2023',
}

PLAN={
'intro':'Bu plan, DLPilot MVP’sinin verisini, etiketlerini ve karşılaştırma yöntemini tanımlar. Mevcut test ayrımı şablon ailesine göredir; test aileleri eğitimde görünmez.',
'data':'Mevcut korpus 1.000 sentetik Türkçe kurumsal e-postadan ve 99 şablon ailesinden oluşur. Sabit tohumlu üretimde 737 ileti (73 aile) eğitim, 263 ileti (26 aile) test bölümündedir; aile kesişimi sıfırdır. Şablondan üretilen bütün kardeş iletiler aynı bölümde tutulur. TCKN, TR IBAN ve kart değerleri kontrol basamaklarını geçecek biçimde rastgele üretilir; kişi veya banka kayıtlarında arama yapılmaz. Örneklerin gerçek kişilere ait olduğu iddia edilmez.',
'labels':'Her şablon için beklenen karar, veri türü ve destekleyen politika parçası, örnek üretilmeden önce kural tablosunda belirlenir; etiket model çıktısından türetilmez. İki yazar karar tablosunu ve test etiketlerini bağımsız gözden geçirir, uyuşmazlıkları yazılı kurala göre çözer. MVP’nin üç çıktısı izin ver, maskele ve engelle’dir; engelleme insan incelemesi bitene kadar gönderimi durdurur.',
'hard':'Testte ayrı sayılacak gruplar: geçersiz TCKN; metne gömülü, ayraçlı veya parçalanmış numaralar; beyaz yazı/OCR, alıntı, altbilgi, JSON ve kod içindeki prompt injection; hassas veri içermeyen fakat ilk bakışta şüpheli görünen ve kurala göre izin verilmesi gereken e-postalar. Mevcut üreticide geçersiz TCKN örneği yalnızca eğitim şablonundadır; test için ayrı ve eğitimde hiç görünmeyen şablonlar eklenmelidir. Injection test aileleri bulunsa da test bölümündeki sayıları ayrıca raporlanmalıdır.',
'eval':'Üç sistem aynı 263 test iletisiyle karşılaştırılır: B1 regex + checksum, B2 yalnızca LLM ve DLPilot (yerel tespit/maskeleme + kamu mevzuatı araması + LLM + deterministik son denetim). LLM-only ham girdiyi yalnızca sentetik veride, izole deney ortamında görür; gerçek içerik buluta gönderilmez. Ölçütler: aralık precision/recall/F1 ve yanlış pozitif oranı; karar accuracy, macro-F1 ve karışıklık matrisi; maskeleme sonrası kalan veri; atıf başarısı; gecikme ve varsa API maliyeti. Model, sürüm, tohum ve bölüm kaydedilir. Sonraki aşamada yeni şablon ailelerinden doğrulama kümesi ve birden çok tohum kullanılır.'
}

def add_plan(doc,compact=False):
    body(doc,PLAN['intro'],compact)
    for title,key in [('Veri kümesi ve ayrım','data'),('Altın etiket ve karar ölçütü','labels'),
                      ('Zor örnekler','hard'),('Karşılaştırma ve ölçütler','eval')]:
        doc.add_paragraph(title,style='Heading 2'); body(doc,PLAN[key],compact)

REFS=[
'Ahmad Zaini, N., & Zolkipli, M. F. (2024). A survey on balancing data loss prevention (DLP) with user privacy in a data-driven world. Journal of Innovation and Technology, Vol. 2024, No. 10. https://iuojs.intimal.edu.my/index.php/joit/article/view/523',
'Alneyadi, S., Sithirasenan, E., & Muthukkumarasamy, V. (2014). A semantics-aware classification approach for data leakage prevention. In W. Susilo & Y. Mu (Eds.), Information Security and Privacy (pp. 413–421). Springer. https://doi.org/10.1007/978-3-319-08344-5_27',
'Asai, A., Wu, Z., Wang, Y., Sil, A., & Hajishirzi, H. (2024). Self-RAG: Learning to retrieve, generate, and critique through self-reflection. In The Twelfth International Conference on Learning Representations (ICLR 2024). https://proceedings.iclr.cc/paper_files/paper/2024/hash/25f7be9694d7b32d5cc670927b8091e1-Abstract-Conference.html',
'Basak, S. K., Neil, L., Reaves, B., & Williams, L. (2023). SecretBench: A dataset of software secrets. In 2023 IEEE/ACM 20th International Conference on Mining Software Repositories (MSR) (pp. 347–351). IEEE. https://doi.org/10.1109/MSR59073.2023.00053',
'Debenedetti, E., Zhang, J., Balunovic, M., Beurer-Kellner, L., Fischer, M., & Tramèr, F. (2024). AgentDojo: A dynamic environment to evaluate prompt injection attacks and defenses for LLM agents. In Advances in Neural Information Processing Systems 37: Datasets and Benchmarks Track. https://doi.org/10.52202/079017-2636',
'Ding, D., Mallick, A., Wang, C., Sim, R., Mukherjee, S., Rühle, V., Lakshmanan, L. V. S., & Awadallah, A. H. (2024). Hybrid LLM: Cost-efficient and quality-aware query routing. In The Twelfth International Conference on Learning Representations (ICLR 2024). https://proceedings.iclr.cc/paper_files/paper/2024/hash/b47d93c99fa22ac0b377578af0a1f63a-Abstract-Conference.html',
'Dou, Y., Krsek, I., Naous, T., Kabra, A., Das, S., Ritter, A., & Xu, W. (2024). Reducing privacy risks in online self-disclosures with language models. In Proceedings of the 62nd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers) (pp. 13732–13754). Association for Computational Linguistics. https://doi.org/10.18653/v1/2024.acl-long.741',
'Es, S., James, J., Espinosa Anke, L., & Schockaert, S. (2024). RAGAs: Automated evaluation of retrieval augmented generation. In Proceedings of the 18th Conference of the European Chapter of the Association for Computational Linguistics: System Demonstrations (pp. 150–158). Association for Computational Linguistics. https://doi.org/10.18653/v1/2024.eacl-demo.16',
'Greshake, K., Abdelnabi, S., Mishra, S., Endres, C., Holz, T., & Fritz, M. (2023). Not what you’ve signed up for: Compromising real-world LLM-integrated applications with indirect prompt injection. arXiv:2302.12173. https://doi.org/10.48550/arXiv.2302.12173',
'Inan, H., Upasani, K., Chi, J., Rungta, R., Iyer, K., Mao, Y., Tontchev, M., Hu, Q., Fuller, B., Testuggine, D., & Khabsa, M. (2023). Llama Guard: LLM-based input-output safeguard for human-AI conversations. arXiv:2312.06674. https://doi.org/10.48550/arXiv.2312.06674',
'Keles, E., & Bahtiyar, S. (2025). PromptShield: Policy-aware DLP framework for generative AI prompts. In 2025 10th International Conference on Computer Science and Engineering (UBMK) (pp. 1537–1542). IEEE. https://doi.org/10.1109/UBMK67458.2025.11206862',
'Li, Q., Hong, J., Xie, C., Tan, J., Xin, R., Hou, J., Yin, X., Wang, Z., Hendrycks, D., Wang, Z., Li, B., He, B., & Song, D. (2024). LLM-PBE: Assessing data privacy in large language models. Proceedings of the VLDB Endowment, 17(11), 3201–3214. https://doi.org/10.14778/3681954.3681994',
'Li, W., Sun, L., Guan, Z., Zhou, X., & Sap, M. (2025). 1-2-3 Check: Enhancing contextual privacy in LLM via multi-agent reasoning. In Proceedings of the First Workshop on LLM Security (LLMSEC) (pp. 115–128). Association for Computational Linguistics. https://aclanthology.org/2025.llmsec-1.9/',
'Ngong, I. C., Kadhe, S. R., Wang, H., Murugesan, K., Weisz, J. D., Dhurandhar, A., & Natesan Ramamurthy, K. (2025). Protecting users from themselves: Safeguarding contextual privacy in interactions with conversational agents. In Findings of the Association for Computational Linguistics: ACL 2025 (pp. 26196–26220). Association for Computational Linguistics. https://doi.org/10.18653/v1/2025.findings-acl.1343',
'Ramírez, G., Birch, A., & Titov, I. (2026). Controlling what you share: Assessing language model adherence to privacy preferences. In Findings of the Association for Computational Linguistics: ACL 2026 (pp. 40024–40049). https://doi.org/10.18653/v1/2026.findings-acl.1990',
'Yayık, A., Aybar, V., Apik, H. H., İçöz, S., Bakar, B., & Güngör, T. (2022). Deep learning-aided automated personal data discovery and profiling. Turkish Journal of Electrical Engineering and Computer Sciences, 30(1), 167–183. https://doi.org/10.3906/elk-2102-54',
'Zeng, S., Zhang, J., He, P., Xing, Y., Liu, Y., Xu, H., Ren, J., Wang, S., Yin, D., Chang, Y., & Tang, J. (2024). The good and the bad: Exploring privacy issues in retrieval-augmented generation (RAG). In Findings of the Association for Computational Linguistics: ACL 2024 (pp. 4505–4524). Association for Computational Linguistics. https://doi.org/10.18653/v1/2024.findings-acl.267',
]

def make_plan():
    doc=Document(); setup(doc,True)
    p=doc.add_paragraph(style='Title'); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=p.add_run('DLPilot Veri ve Test Planı'); runfont(r,21,True,NAVY)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=p.add_run('Hafta 2 teslimi'); runfont(r,9.3,color=GRAY)
    add_plan(doc,True)
    path=OUT/'DLPilot_Veri_ve_Test_Plani.docx'; doc.save(path); return path

def make_report(flow,ev):
    doc=Document(); setup(doc)
    p=doc.add_paragraph(style='Title'); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=p.add_run('DLPilot Veri Sızıntısı Önleme (DLP) Sistemi Taraması'); runfont(r,17,True,NAVY)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=p.add_run('Hüseyin Ayhan 0 530 646 24 42  2526006063  '); runfont(r,10,color=GRAY)
    r=p.add_run('ayhan43huseyin@gmail.com'); runfont(r,10,color='4386C6'); r.underline=True
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=p.add_run('Berkay Kaya 0 533 509 52 00  2526006071  '); runfont(r,10,color=GRAY)
    r=p.add_run('berkyv0@gmail.com'); runfont(r,10,color='4386C6'); r.underline=True
    body(doc,'Bu rapor, DLPilot’un e-posta içeriğini dış modele göndermeden önce yerelde tarayıp maskeleme yaklaşımını Hafta-2 için günceller. Literatür; Türkçe kişisel veri keşfi, değişmiş içerikte DLP sınıflandırması, yazılım sırrı taraması ve dolaylı prompt enjeksiyonu konularıyla tamamlanmıştır. MVP, tek kanal olan Türkçe e-posta üzerinde izin ver / maskele / engelle kararlarını, regex + checksum, yalnızca LLM ve önerilen DLPilot sistemleriyle aynı şablon-bazlı test kümesinde karşılaştırır. Mevcut prototipteki daha geniş kanallar ve karar türleri bu ölçüm kapsamından ayrı tutulur.')

    doc.add_paragraph('Literatür taraması',style='Heading 1')
    for title,para,_,_ in STUDIES:
        doc.add_paragraph(title,style='Heading 2')
        if title == 'Li, Q. vd. (2024)':
            para=para.rstrip().rstrip('.') + ' Bu nedenle Li, Q. vd. tutulmuştur; LLM yaşam döngüsündeki veri çıkarımı ve prompt sızıntısını incelemesi DLPilot’un maskeleme sonrasındaki bulut riskine doğrudan bağ kurar.'
        p=body(doc,para.rstrip().rstrip('.') + f" ({CITATIONS[title]}).")
        p.paragraph_format.keep_together=True

    sec=doc.add_section(WD_SECTION_START.NEW_PAGE)
    sec.orientation=WD_ORIENT.LANDSCAPE; sec.page_width=Cm(29.7); sec.page_height=Cm(21)
    sec.top_margin=Cm(1.25); sec.bottom_margin=Cm(1.25); sec.left_margin=Cm(1.3); sec.right_margin=Cm(1.3)
    doc.add_paragraph('Literatür özeti tablosu',style='Heading 1')
    body(doc,'Tablo 1. Çalışmaların amacı, yöntemi, sonucu ve DLPilot ile ilişkisi.')
    t=doc.add_table(rows=1,cols=4); t.autofit=False; t.style='Table Grid'
    widths=[Cm(3.3),Cm(5.1),Cm(8.3),Cm(10.5)]
    heads=['Kaynak','Amaç','Materyal ve yöntem','Sonuç ve DLPilot ile ilişkisi']
    for j,val in enumerate(heads):
        t.columns[j].width=widths[j]; t.rows[0].cells[j].width=widths[j]
        fillcell(t.rows[0].cells[j],val,True,8.8,NAVY)
    trPr=t.rows[0]._tr.get_or_add_trPr(); trPr.append(OxmlElement('w:tblHeader'))
    for i,(title,para,method,result) in enumerate(STUDIES):
        row=t.add_row(); row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        goal=para.split('. ',1)[0].replace('Amaç, ','')
        for j,val in enumerate([title,goal,method,result]):
            row.cells[j].width=widths[j]; fillcell(row.cells[j],val,False,8.05,'F1F5F9' if i%2==0 else 'FFFFFF')

    sec=doc.add_section(WD_SECTION_START.NEW_PAGE)
    sec.orientation=WD_ORIENT.PORTRAIT; sec.page_width=Cm(21); sec.page_height=Cm(29.7)
    sec.top_margin=Cm(1.8); sec.bottom_margin=Cm(1.8); sec.left_margin=Cm(1.8); sec.right_margin=Cm(1.8)
    doc.add_paragraph('Literatürden projeye geçiş',style='Heading 1')
    body(doc,'İncelenen çalışmalar kişisel veri bulma, DLP sınıflandırması, prompt gizliliği, güvenli RAG ve ajan saldırılarını ayrı ayrı ele alıyor. Yayık vd. Türkçe KVKK bağlamında veri keşfini; Alneyadi vd. değişen metinde sınıflandırmanın sınırlarını; Greshake vd. ise e-posta ve dosyalara gömülen talimatların LLM’i yönlendirebilmesini gösteriyor. Bu çalışmalar DLPilot’un tek başına yeni bir algoritma olduğunu kanıtlamaz. Araştırma boşluğu, bu bileşenleri Türkçe giden ileti üzerinde birleştirip hassas veriyi yerelde maskelemek, kamuya açık KVKK/GDPR maddelerini gerekçe olarak göstermek, LLM önerisini deterministik doğrulayıcılarla sınırlamak ve belirsiz/riskli kararı insana bırakmaktır. Bu bütünleşik tasarım aynı test örneklerinde ölçülecektir.')

    doc.add_paragraph('Hedef sistem mimarisi',style='Heading 1')
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(flow),width=Cm(17.1))
    p=doc.add_paragraph('Şekil 1. Yerel tespit ve maskeleme model çağrısından önce yapılır.')
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    for r in p.runs: runfont(r,9,color=GRAY,italic=True)
    p=body(doc,'Ham ileti önce yerel TCKN/IBAN/kart doğrulamasından, PII ve gizli anahtar taramasından geçer; uygun bulgular maskelenir. Kamuya açık KVKK/GDPR parçaları yerelde aranır. Karar LLM’i ve Critic yalnızca maskelenmiş metni ve açık politika parçalarını görür; politika değiştiren araca erişmez. İleti gövdesi güvenilmeyen veri olarak ayrılır, atıflar getirilen parça kimlikleriyle sınırlanır ve deterministik son tabanlar LLM önerisini geçersiz kılabilir. MVP güvenlik kuralı olarak enjeksiyon veya etkin anahtar bulunduğunda LLM çağrısı atlanır; gönderim durur ve insan incelemesi istenir. Bu erken atlama davranışı mevcut kodda ayrıca uygulanması gereken iştir.')
    p.paragraph_format.page_break_before=True

    doc.add_paragraph('Değerlendirme düzeneği',style='Heading 1')
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(ev),width=Cm(17.1))
    p=doc.add_paragraph('Şekil 2. Korpus, karşılaştırma sistemleri ve ölçümler için ayrı deney akışı.')
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    for r in p.runs: runfont(r,9,color=GRAY,italic=True)
    body(doc,'Bu şekil çalışma zamanı akışından ayrıdır: baseline’lar ve korpus, sistemin her ileti işlerken geçtiği katmanlar değildir; karşılaştırma düzeneğidir. MVP karşılaştırmaları B1 regex + checksum, B2 yalnızca LLM ve önerilen DLPilot hibrit sistemidir. Daha geniş prototipte TF-IDF + SVM ve klasik RAG de bulunur. Agentic RAG, önerilen DLPilot mimarisinin adıdır; aynı sistemi ayrı baseline gibi saymıyoruz. Politika aramasında TF-IDF vektörleştirme yöntemidir, Chroma vektörleri ve belge metaverisini tutar, benzerlik sorgusu kosinüs uzaklığıyla yapılır.')

    doc.add_paragraph('Minimum uygulanabilir ürün',style='Heading 1')
    body(doc,'Hafta-2 MVP’si yalnızca Türkçe e-posta metnini alır ve üç sonuç üretir: izin ver, maskele veya engelle. Yerel checksum doğrulaması, kural tabanlı tarama ve gizli anahtar tespiti hassas aralıkları LLM’den önce maskeleyebilir. DLPilot kararında yerel kamu mevzuatı araması kanıt parçalarını getirir; LLM gerekçe taslağı yazar, Critic ve deterministik denetim bunu doğrular. Maskeleme kullanıcı onayıyla devam edebilir; engelleme insan incelemesi bitene kadar gönderimi durdurur. Karşılaştırma regex + checksum, yalnızca LLM ve önerilen hibrit sistemle başlar. Yalnızca LLM baseline’ı ham girdiyi sadece sentetik korpusta, izole test koşulunda görür. Diğer kanallar, beşli karar ayrımı, çoklu ajan ablation’ı ve canlı entegrasyonlar MVP ölçümünden sonraki kapsamdır.')

    doc.add_paragraph('Yapılan işler',style='Heading 1')
    for x in [
      'Depoda 1.000 sentetik ileti ve 99 şablon ailesi üretiliyor. Manifestte 737 eğitim iletisi (73 aile) ve 263 test iletisi (26 aile) var; aile kesişimi sıfır.',
      'Sentetik TCKN ve TR IBAN checksum ile, kart örnekleri Luhn kontrolüyle üretiliyor. Gerçek kişisel veri kullanılmıyor.',
      'Yerel PII/secret tarama, maskeleme, doğrulayıcılar, kamu mevzuatı araması, regex ve TF-IDF + LinearSVC baseline’ları ile LLM-only/klasik RAG/ajanlı akış kodu depoda mevcut.',
      'İlk sabit test bölümünde regex + doğrulayıcı F1=0,877; TF-IDF + LinearSVC F1=0,896 bulunmuş. Beş sınıflı politika kararında macro-F1=0,550; bu sonuç tek sentetik bölüme sınırlıdır.'
    ]: bullet(doc,x)

    doc.add_paragraph('Planlanan işler',style='Heading 1')
    for x in [
      'Enjeksiyon veya etkin sırı yerelde saptayınca LLM çağrısını atlamak; gönderimi durdurup analist incelemesi istemek. Mevcut kodda enjeksiyon işaretleri ve son politika tabanı bulunsa da erken atlama henüz yoktur.',
      'Geçersiz TCKN, parçalanmış/gömülü numara ve masum görünümlü şüpheli e-postaları yalnızca testte bulunan şablon aileleriyle eklemek. Mevcut geçersiz TCKN örneği eğitim şablonundadır.',
      'Etiketleri ve politika maddelerini iki yazarın bağımsız gözden geçirmesi; anlaşmazlıkları yazılı kuralla çözmek; maskeleme sonrası kalan veri ve atıf başarısını raporlamak.',
      'Model/sürüm değişkenlerini kaydedip yeni ailelerde doğrulama ve birden çok tohumla ölçüm yapmak. MVP sonuçlarından sonra diğer kanalları ve ek ajanları değerlendirmek.',
      'Özel kurum metinleri veya denetim kayıtları ileride RAG’e eklenirse indeks erişimini kurum bazında sınırlamak. Mevcut arama özel denetim kayıtlarını kullanmaz.'
    ]: bullet(doc,x)

    doc.add_paragraph('Veri ve test planı',style='Heading 1'); add_plan(doc,True)
    doc.add_paragraph('Yapay zekâ kullanımı',style='Heading 1')
    body(doc,'Bu Hafta-2 metninin literatür özetlerinin düzenlenmesi, Türkçe anlatımın gözden geçirilmesi ve şekil taslaklarının hazırlanmasında yapay zekâ destekli araçlardan yararlanılmıştır. Atıflar ve bildirilen bulgular yayımlanmış kaynaklarla karşılaştırılarak yazılmıştır; yapay zekâ ile yeni deney verisi veya sonuç üretilmemiştir. DLPilot test verisi sentetik üreticiden gelir.')
    p=doc.add_paragraph('Kaynakça',style='Heading 1'); p.paragraph_format.page_break_before=True
    for ref in REFS:
        p=doc.add_paragraph(); p.paragraph_format.left_indent=Cm(.6); p.paragraph_format.first_line_indent=Cm(-.6)
        p.paragraph_format.space_after=Pt(4); p.paragraph_format.line_spacing=1
        r=p.add_run(ref); runfont(r,8.8)
    path=OUT/'DLPilot_Hafta_2_Raporu.docx'; doc.save(path); return path

if __name__=='__main__':
    flow=FIGS/'DLPilot_Islem_Akisi.png'; ev=FIGS/'DLPilot_Degerlendirme_Duzeneği.png'
    draw_flow(flow); draw_evaluation(ev)
    plan=make_plan(); report=make_report(flow,ev)
    print(f'Created {report}')
    print(f'Created {plan}')
    print(f'Figures: {flow}, {ev}')
