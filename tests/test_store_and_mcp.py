import asyncio
import json
from pathlib import Path

import pytest

from saudi_laws import mcp_server
from saudi_laws.store import Store, build

DATA = Path(__file__).parent / "fixtures" / "data"


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "t.db"
    counts = build(DATA, path)
    assert counts == {"laws": 2, "articles": 3, "delegations": 1, "precedents": 1}
    return path


def test_article_links_decision_and_precedent(db):
    a = Store(db).get_article("demo-law", 2)
    assert a["delegations"][0]["target_title"] == "قرار وزاري تجريبي بتنظيم مزاولة المهنة"
    assert a["delegations"][0]["status"] == "verified"
    assert a["precedents"][0]["id"] == "demo-1"
    assert a["amendments"] and a["changed"] is True


def test_regulation_knows_what_delegates_to_it(db):
    a = Store(db).get_article("demo-regulation", 1)
    assert a["delegated_from"][0]["law"] == "demo-law"


def test_search_ignores_diacritics_and_hamza(db):
    hits = Store(db).search("الالفاظ")
    assert [(h["law"], h["num"]) for h in hits] == [("demo-law", "1")]
    assert Store(db).search("مزاولة المهنة", law="demo-law")[0]["num"] == "2"


def test_law_lists_its_decisions(db):
    law = Store(db).get_law("demo-law")
    assert law["regulations_and_decisions"][0]["slug"] == "demo-regulation"


def test_mcp_tools_end_to_end(db, monkeypatch):
    monkeypatch.setenv("SAUDI_LAWS_DB", str(db))
    monkeypatch.setattr(mcp_server, "_store", Store(db))

    async def run():
        tools = {t.name for t in await mcp_server.mcp.list_tools()}
        assert tools == {
            "list_laws", "get_law", "get_article", "search_articles",
            "find_delegations", "find_precedents", "get_precedent",
            "search_precedents", "search_principles", "verify_citations", "query",
        }
        art = await mcp_server.mcp.call_tool("get_article", {"law": "demo-law", "article": "2"})
        sp = await mcp_server.mcp.call_tool("search_precedents", {"query": "تجريبي"})
        vc = await mcp_server.mcp.call_tool(
            "verify_citations",
            {"text": "استنادًا إلى المادة (2) من نظام تجريبي والمادة (99) من نظام تجريبي والحكم demo-1 والحكم الوهمي moj-000000."},
        )
        return art, sp, vc

    art, sp, vc = asyncio.run(run())
    text = json.dumps(art, ensure_ascii=False, default=str)
    assert "demo-regulation" in text and "demo-1" in text
    sp_text = json.dumps(sp, ensure_ascii=False, default=str)
    assert "demo-1" in sp_text
    vc_text = json.dumps(vc, ensure_ascii=False, default=str)
    assert "verified_in_force" in vc_text and "article_not_found" in vc_text and "precedent_not_found" in vc_text


def test_precedents_from_judgment_text(tmp_path):
    import gzip, json, shutil
    from saudi_laws import precedents
    data = tmp_path / "data"
    shutil.copytree(Path(__file__).parent / "fixtures" / "data", data)
    law = json.loads((data / "laws/demo-law/law.json").read_text(encoding="utf-8"))
    title = law["title"]
    rec = {"id": "abc", "sha256": "0", "fetched_at": "x", "list": {"caseNumber": "1", "courtName": "المحكمة التجارية"},
           "detail": {"judgmentNumber": "9", "judgmentHijriiDate": "1446-01-01",
                      "judgmentTextofRulling": f"<p>واستناداً للمادة (٢) من {title}؛ والمادة الأولى من النظام ذاته.</p>"}}
    src = tmp_path / "shards"; src.mkdir()
    with gzip.open(src / "judgments-0000.jsonl.gz", "wt", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    counts = precedents.import_shards(src, data)
    assert counts["with_cites"] == 1
    p = json.loads((data / "precedents/moj-0000.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert {(c["law"], c["article"]) for c in p["cites"]} == {("demo-law", "2"), ("demo-law", "1")}


def test_consolidate_whole_and_partial():
    from saudi_laws.consolidate import consolidate
    whole = {"text": "النص الأصلي", "amendments": ['عُدلت هذه المادة بموجب المرسوم الملكي رقم (م/1) وتاريخ 1440/1/1هـ، لتكون بالنص الآتي: "يكون للهيئة رئيس تنفيذي يعين بقرار من المجلس."']}
    assert consolidate(whole) == ("يكون للهيئة رئيس تنفيذي يعين بقرار من المجلس.", "auto_ops")
    part = {"text": "x", "amendments": ['عُدلت الفقرة (ب) من هذه المادة لتكون بالنص الآتي: "ب- شيء آخر طويل بما يكفي للاختبار"']}
    assert consolidate(part) == (None, "needs_review")
    assert consolidate({"text": "y", "amendments": []}) == ("y", "original")


def test_committee_decision_cites(tmp_path):
    import gzip, json, shutil
    from saudi_laws import precedents
    data = tmp_path / "data"
    shutil.copytree(Path(__file__).parent / "fixtures" / "data", data)
    title = json.loads((data / "laws/demo-law/law.json").read_text(encoding="utf-8"))["title"]
    src = tmp_path / "committees/gstc/shards"; src.mkdir(parents=True)
    rec = {"id": "x1", "source": "gstc", "kind": "decision", "number": "IR-1", "url": "about:test",
           "text_version": 2, "text": f"في يوم 1441/3/5 ... واستناداً إلى المادة (2) من {title}"}
    with gzip.open(src / "docs-0000.jsonl.gz", "wt", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    c = precedents.import_committees(tmp_path / "committees", data)
    assert c["gstc"]["with_cites"] == 1
    p = json.loads((data / "precedents/gstc-0000.jsonl").read_text(encoding="utf-8"))
    assert p["date_hijri"] == "1441-03-05" and p["cites"][0]["article"] == "2"


def test_apply_notes_partial_amendments():
    """BOE notes applied in order: each operation must land exactly, or nothing is built."""
    from saudi_laws.amend_ops import NotApplied, REPEALED, apply_notes
    orig = "ينتهي عقد العمل في الأحوال الآتية:\n1 - إذا اتفق الطرفان.\n2 - بلوغ العامل ستين سنة.\n3 - القوة القاهرة."
    notes = ['- عُدلت الفقرة (2) من هذه المادة لتكون بالنص الآتي: "بلوغ العامل سن التقاعد"',
             '- وعدلت هذه المادة وذلك بإضافة فقرتين على النحو الآتي:\n\n"1 (مكرر)- الاستقالة"\n\n"4- إغلاق المنشأة نهائيًا"']
    assert apply_notes(orig, notes, "74") == ("ينتهي عقد العمل في الأحوال الآتية:\n1 - إذا اتفق الطرفان.\n1 (مكرر)- الاستقالة"
                                             "\n2 - بلوغ العامل سن التقاعد\n3 - القوة القاهرة.\n4- إغلاق المنشأة نهائيًا")
    t = "توفر وحدة التوظيف خدماتها، وترتبط وحدات التوظيف بالوزارة."
    assert apply_notes(t, ['وعدلت هذه المادة وذلك بإحلال كلمة "قنوات" محل كلمتي "وحدة" و "وحدات" أينما وردت في المادة'], "23") == \
        "توفر قنوات التوظيف خدماتها، وترتبط قنوات التوظيف بالوزارة."
    assert apply_notes("يصدر الوزير القرار.", ['وعدلت هذه المادة وذلك بإضافة عبارة "أو من ينيبه" بعد كلمة "الوزير".'], "x") == \
        "يصدر الوزير أو من ينيبه القرار."
    assert apply_notes("نص", ["- حُذفت هذه المادة وذلك بموجب المرسوم الملكي رقم (م / 5) وتاريخ 7 / 1 / 1442هـ."], "x") is REPEALED
    with pytest.raises(NotApplied):  # the paragraph the note names is not in the text: never guess
        apply_notes("1 - أ.\n2 - ب.", ['عدلت الفقرة (5) من هذه المادة لتكون بالنص الآتي: "جديد"'], "x")
    with pytest.raises(NotApplied):  # the note quotes the new wording only in part
        apply_notes("نص قديم طويل", ['عُدل صدر هذه المادة لتصبح بالنص الآتي: "يكون للهيئة رئيس..."'], "x")
    with pytest.raises(NotApplied):  # the note names the amending decree but not the wording
        apply_notes("نص", ["- عُّدلت هذه المادة وذلك بموجب المرسوم الملكي رقم (م/9) وتاريخ 1397/3/24هـ."], "x")


def test_international_agreements_get_their_own_kind():
    from saudi_laws.kinds import is_international_agreement as agr, kind_of
    assert agr("اتفاقية عامة للتعاون بين حكومتي المملكة وسلوفينيا")
    assert agr("الموافقة على انضمام المملكة إلى اتفاقية الأمم المتحدة بشأن عقود البيع الدولي للبضائع")
    assert agr("مذكرة تفاهم في مجال إدارة المياه")
    assert not agr("الميثاق الاسترشادي للشركات العائلية السعودية")  # domestic
    assert not agr("اللائحة التنفيذية للاتفاقية الدولية لمنع التلوث من السفن")  # a domestic regulation
    assert not agr("نموذج اتفاقية مشارطة التحكيم العام")
    assert kind_of({"kind": "decision", "title": "اتفاقية بين حكومتي المملكة وغانا في مجال خدمات النقل الجوي"}) == "agreement"
    assert kind_of({"kind": "law", "title": "نظام العمل"}) == "law"
