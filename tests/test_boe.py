from pathlib import Path

from saudi_laws.boe import parse, to_law

PAGE = (Path(__file__).parent / "fixtures" / "boe_sample.html").read_text(encoding="utf-8")


def test_meta():
    meta = parse(PAGE)["meta"]
    assert meta["الاسم"] == "نظام تجريبي"
    assert meta["الحالة"] == "ساري"


def test_nested_divs_are_kept():
    a1 = parse(PAGE)["articles"][0]
    assert a1["label"] == "المادة الأولى"
    assert "فقرة متداخلة." in a1["text"]
    assert a1["changed"] is False


def test_amended_article():
    a2 = parse(PAGE)["articles"][1]
    assert a2["changed"] is True
    assert a2["text"] == "يُصدر الوزير القرار اللازم لتنظيم ذلك."
    assert len(a2["amendments"]) == 2
    assert "م/1" in a2["amendments"][0]


def test_law_record_has_source_hash():
    law = to_law("0", "test-law", PAGE)
    assert len(law["source"]["sha256"]) == 64
    assert law["title"] == "نظام تجريبي"
