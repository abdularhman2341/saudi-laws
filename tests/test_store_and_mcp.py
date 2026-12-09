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
    monkeypatch.setattr(mcp_server, "_store", Store(db))

    async def run():
        tools = {t.name for t in await mcp_server.mcp.list_tools()}
        assert tools == {"list_laws", "get_law", "get_article", "search_articles", "find_delegations", "find_precedents", "get_precedent", "query"}
        return await mcp_server.mcp.call_tool("get_article", {"law": "demo-law", "article": "2"})

    result = asyncio.run(run())
    text = json.dumps(result, ensure_ascii=False, default=str)
    assert "demo-regulation" in text and "demo-1" in text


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
    assert consolidate(whole) == ("يكون للهيئة رئيس تنفيذي يعين بقرار من المجلس.", "auto_whole")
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
