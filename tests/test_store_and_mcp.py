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
        assert tools == {"list_laws", "get_law", "get_article", "search_articles", "find_delegations", "get_precedent"}
        return await mcp_server.mcp.call_tool("get_article", {"law": "demo-law", "article": "2"})

    result = asyncio.run(run())
    text = json.dumps(result, ensure_ascii=False, default=str)
    assert "demo-regulation" in text and "demo-1" in text
