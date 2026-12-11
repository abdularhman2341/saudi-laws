"""Amending instruments fetched from Umm al-Qura (claude/load-amending): which texts load, and the definition
wordings decree_ops met in them (each case is real gazette wording)."""

import json

from saudi_laws.amend_ops import _apply_op
from saudi_laws.decisions import import_amending, wrong_instrument


def _cm(number, date, text):
    return {"title": f"قرار مجلس الوزراء رقم ({number}) وتاريخ {date}هـ", "instrument_kind": "council_of_ministers_decision",
            "issuer": "مجلس الوزراء", "number": number, "date": date, "text": text, "text_kind": "html"}


BODY = "\nإن مجلس الوزراء\n" + "بعد الاطلاع على المعاملة الواردة من الديوان الملكي. " * 6 + "\nيقرر ما يلي:\nأولاً: تعديل المادة."


def test_decision_must_open_with_its_own_number_and_year():
    assert wrong_instrument(_cm("123", "1443/2/21", "قرار رقم (123) وتاريخ 21 /02 /1443هـ" + BODY)) is None
    # the gazette search for decision 259 of 1428 landed on decision 539 of 1443, which amends what 259 issued
    why = wrong_instrument(_cm("259", "7/8/1428", "قرار رقم (539) وتاريخ 18 /09/ 1443هـ" + BODY))
    assert why and "539" in why


def test_decree_cannot_cite_a_later_date():
    d = {"title": "المرسوم الملكي رقم (م/115) وتاريخ 1439/12/5هـ", "instrument_kind": "royal_decree", "number": "م/115",
         "date": "1439/12/5", "text": "بعون الله تعالى\nوبعد الاطلاع على قرار مجلس الوزراء رقم (829) بتاريخ 23 /9 /1445هـ."}
    assert "1445" in wrong_instrument(d)
    d["text"] = "بعون الله تعالى\nوبعد الاطلاع على قرار مجلس الوزراء رقم (600) بتاريخ 23 /9 /1439هـ."
    assert wrong_instrument(d) is None


def test_import_loads_clean_text_and_skips_ocr_and_wrong_instruments(tmp_path):
    src, data = tmp_path / "amending", tmp_path / "data"
    for folder in ("uqn", "boe"):
        (src / folder).mkdir(parents=True)
    (data / "laws" / "some-law").mkdir(parents=True)
    (data / "laws" / "some-law" / "law.json").write_text("{}", encoding="utf-8")
    good = _cm("123", "1443/2/21", "قرار رقم (123) وتاريخ 21 /02 /1443هـ" + BODY) | {
        "parent": "some-law", "amends": [{"slug": "some-law", "title": "نظام ما"}], "source_url": "https://www.uqn.gov.sa/x"}
    wrong = _cm("259", "7/8/1428", "قرار رقم (539) وتاريخ 18 /09/ 1443هـ" + BODY)
    ocr = _cm("77", "1440/1/1", "قرار رقم (77) وتاريخ 1 /1 /1440هـ" + BODY) | {"text_kind": "ocr"}
    for folder, name, d in (("uqn", "cm-123-1443-02-21", good), ("uqn", "cm-259-1428-08-07", wrong),
                            ("boe", "cm-123-1443-02-21", ocr), ("boe", "cm-77-1440-01-01", ocr)):
        (src / folder / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    counts = import_amending(src, data)
    assert counts["loaded"] == 1 and counts["skipped_ocr"] == 1 and len(counts["skipped_wrong"]) == 1
    law = json.loads((data / "laws" / "amending-cm-123-1443-02-21" / "law.json").read_text(encoding="utf-8"))
    assert law["parent"] == "some-law" and "أم القرى" in law["note"] and "OCR" not in law["note"]
    assert not (data / "laws" / "amending-cm-77-1440-01-01").exists()


def test_definition_replaced_in_parentheses():
    text = "المحافظ : محافظ الهيئة.\nالمجلس: مجلس إدارة الهيئة."
    op = "- إحلال تعريف (الرئيس التنفيذي: الرئيس التنفيذي للهيئة) محل تعريف (المحافظ: محافظ الهيئة) الوارد في هذه المادة."
    assert _apply_op(text, op, "1", "") == "الرئيس التنفيذي: الرئيس التنفيذي للهيئة.\nالمجلس: مجلس إدارة الهيئة."


def test_words_added_to_a_definition_with_its_whole_new_wording():
    text = "الوزارة: وزارة البيئة.\nالجهة المختصة: الوزارة، كل بحسب اختصاصه."
    op = ("- إضافة عبارة «أو المؤسسة العامة» إلى تعريف (الجهة المختصة) الوارد في هذه المادة، "
          "ليكون بالنص الآتي: «الجهة المختصة: الوزارة، أو المؤسسة العامة، كل بحسب اختصاصه».")
    out = _apply_op(text, op, "1", "")
    assert out == "الوزارة: وزارة البيئة.\nالجهة المختصة: الوزارة، أو المؤسسة العامة، كل بحسب اختصاصه."


OMNIBUS = """قرار رقم (586) وتاريخ 22 /8/ 1444هـ
إن مجلس الوزراء
يقرر ما يلي:
أولاً: إحلال عبارة «الهيئة العامة للطرق» محل عبارة «وزارة النقل» الواردة في المادة (الرابعة) من نظام نزع ملكية العقارات للمنفعة العامة.
ثانياً: تعديل تنظيم الهيئة العامة للنقل، وذلك على النحو الآتي:
1- تعديل الفقرة (1) من المادة (الخامسة)، لتكون بالنص الآتي: «1- يكون للهيئة مجلس إدارة برئاسة الوزير».
ثالثاً: إحلال عبارة «الهيئة العامة للطرق» محل عبارة «وزارة النقل» الواردة في الفقرة (1) من المادة (الخامسة) من اللائحة التنفيذية لنظام نزع ملكية العقارات للمنفعة العامة."""


def test_omnibus_decree_gives_no_section_to_a_law_it_does_not_name_as_amended():
    from saudi_laws.decree_ops import section_for
    # only «ثانياً» amends a law by name (the transport authority's); its article 5 is not the regulation's article 5
    assert section_for(OMNIBUS, "اللائحة التنفيذية لنظام نزع ملكية العقارات للمنفعة العامة") is None
    assert "مجلس إدارة" in section_for(OMNIBUS, "تنظيم الهيئة العامة للنقل")


def test_located_replacement_beside_a_global_one_is_not_skipped():
    from saudi_laws.decree_ops import apply
    decree = """قرار رقم (539) وتاريخ 18 /09/ 1443هـ
إن مجلس الوزراء
يقرر ما يلي:
أولاً: تعديل تنظيم هيئة تنمية الصادرات السعودية على النحو الآتي:
1- تعديل عبارة "الأمين العام: أمين عام الهيئة" -الواردة في المادة (الأولى)- إلى "الرئيس التنفيذي: الرئيس التنفيذي للهيئة"، وإحلال عبارة "الرئيس التنفيذي" محل عبارة "الأمين العام"، أينما وردت في التنظيم."""
    title = "تنظيم هيئة تنمية الصادرات السعودية"
    ok = apply({"num": "1", "text": "الأمين العام: أمين عام الهيئة.", "amendments": ["n"]}, decree, 0, title)
    assert ok == "الرئيس التنفيذي: الرئيس التنفيذي للهيئة."
    # BOE spaced the colon, so the located wording is not found: the article is left for review, not half-amended
    assert apply({"num": "1", "text": "الأمين العام : أمين عام الهيئة.", "amendments": ["n"]}, decree, 0, title) is None


def test_links_only_for_instruments_without_clean_text(tmp_path):
    """An instrument with only an OCR copy (or a gazette page that is another instrument) becomes an entry with no
    text whose source is the official scan; one already held with clean text is left as it is."""
    from saudi_laws.decisions import import_amending_links
    src, data = tmp_path / "amending", tmp_path / "data"
    for folder in ("uqn", "boe", "ncar"):
        (src / folder).mkdir(parents=True)
    (data / "laws" / "some-law").mkdir(parents=True)
    (data / "laws" / "some-law" / "law.json").write_text("{}", encoding="utf-8")
    held = data / "laws" / "amending-cm-123-1443-02-21" / "law.json"
    held.parent.mkdir(parents=True)
    held.write_text('{"kept": true}', encoding="utf-8")
    amends = {"parent": "some-law", "amends": [{"slug": "some-law", "title": "نظام ما"}]}
    boe = _cm("77", "1/1/1440", "قراءة آلية مشوهة") | amends | {
        "text_kind": "ocr", "source_url": "https://laws.boe.gov.sa/BoeLaws/Laws/Viewer/abc", "sha256": "aa"}
    ncar = _cm("88", "1/1/1441", "قراءة آلية") | amends | {
        "text_kind": "ocr", "source_url": "https://ncar.gov.sa/api/x/OriginalAttachPath",
        "source_page": "https://ncar.gov.sa/document-details/y", "sha256": "bb"}
    for folder, name, d in (("boe", "cm-77-1440-01-01", boe), ("ncar", "cm-88-1441-01-01", ncar),
                            ("boe", "cm-123-1443-02-21", boe), ("uqn", "cm-123-1443-02-21", boe)):
        (src / folder / f"{name}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    counts = import_amending_links(src, data)
    assert counts == {"loaded": 2, "kept_existing": 1, "no_source": []}
    assert held.read_text(encoding="utf-8") == '{"kept": true}'
    law = json.loads((data / "laws" / "amending-cm-77-1440-01-01" / "law.json").read_text(encoding="utf-8"))
    assert law["title"].startswith("قرار مجلس الوزراء رقم (77)") and law["parent"] == "some-law"
    assert law["articles"] == [] and "قراءة" not in json.dumps(law, ensure_ascii=False)
    assert law["source"]["url"] == "https://laws.boe.gov.sa/BoeLaws/Laws/Viewer/abc" and "صورة ممسوحة" in law["note"]
    law = json.loads((data / "laws" / "amending-cm-88-1441-01-01" / "law.json").read_text(encoding="utf-8"))
    assert law["source"]["url"] == "https://ncar.gov.sa/document-details/y"
