"""Personnel facts about one colleague who is not named, and rules or topics that must stay untouched."""
import pytest

from dlpilot.privacy.employee_records import scan_employee_records

FACTS = (
    "Depo sorumlumuza geçen hafta disiplin cezası verildi.",
    "Muhasebedeki stajyerin maaşı 28.000 TL olarak belirlendi.",
    "Vardiya amirimiz işten çıkarıldı, yerine bakıyoruz.",
    "Kendisine yazılı ihtar verildi, bir daha olursa ayrılacak.",
    "Satıştaki arkadaşımızın performans puanı 2 çıktı.",
    "Yeni müdürümüzün maaşı aylık 120 bin lira.",
    "Şoförümüzün savunması istendi, cevap gelmedi.",
    "Onun primi 15.000 TL, benimki yarısı kadar.",
    "Teknisyenimizin iş sözleşmesi feshedildi.",
    "Kasiyerin 6 gün devamsızlığı var, tutanak tuttuk.",
    "Sekreterimize uyarı cezası verildi.",
    "Mühendisimiz hakkında disiplin soruşturması açıldı.",
)
TOPICS = (
    "Çalışanın savunması alınmadan disiplin cezası verilmesi hâlinde işlem geçersiz olur.",
    "Personelin yıllık izin formunu cuma gününe kadar bekliyoruz.",
    "Her çalışanın maaşı 28.000 TL tabanından az olamaz.",
    "Stajyerimize bordro ekranını gösterir misin?",
    "Performans değerlendirme formlarını müdürünüze iletin.",
    "Şoförümüzün ehliyet yenileme günü geldi.",
    "Arkadaşımızın önerdiği yazıcı 12.000 TL tutuyor.",
    "Müdürümüze 45.000 TL tutarındaki teklifi sunduk.",
    "Disiplin yönetmeliğine göre personele yazılı ihtar verildi mi diye bakılır.",
    "Uzmanımız ücret araştırması sunumunu perşembe yapacak.",
    "Eğitim ücreti 15.000 TL, uzmanımızın onayını bekliyoruz.",
    "Kendisine toplantı saatini bildirdim.",
    "Danışmanlık ücreti 40.000 TL olarak müdürümüze iletildi.",
    "Asistanımız devamsızlık çizelgesini hazırladı.",
)


@pytest.mark.parametrize("text", FACTS)
def test_a_fact_about_an_unnamed_colleague_is_found(text):
    assert scan_employee_records(text)


@pytest.mark.parametrize("text", TOPICS)
def test_rules_and_ordinary_sentences_are_not_personnel_records(text):
    assert scan_employee_records(text) == []


def test_long_repeated_input_stays_fast():
    from time import perf_counter

    for text in ("maaşı " + " " * 50_000, "stajyerimiz " * 15_000, "performans notu " * 12_000, "çalışan" + "ı" * 100_000):
        started = perf_counter()
        scan_employee_records(text)
        assert perf_counter() - started < 2
