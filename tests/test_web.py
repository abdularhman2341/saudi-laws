"""The site and the MCP endpoint over a tiny store built from the test fixtures."""
import json
import sqlite3

import pytest
from starlette.testclient import TestClient

from saudi_laws.store import SCHEMA


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    d = tmp_path_factory.mktemp("web")
    db_path = d / "t.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("labor-law", "نظام العمل", "law", None, "ساري", "1426/08/23 هـ", None,
                json.dumps(["مرسوم ملكي رقم م/51 بتاريخ 23 / 8 / 1426"], ensure_ascii=False), None,
                "https://laws.boe.gov.sa/x", None, "2026-12-04", None))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("labor-law-er", "اللائحة التنفيذية لنظام العمل", "executive_regulation", None, "ساري", None, None,
                "[]", "labor-law", "https://hrsd.gov.sa/x", None, "2026-12-04", None))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("decision-uqn-x", "اتفاقية بين حكومتي المملكة وغانا في مجال خدمات النقل الجوي", "agreement", None, None, None,
                None, "[]", None, "https://www.uqn.gov.sa/x", None, "2026-12-04", None))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("new-law", "نظام جديد", "law", None, "ساري", "1448/06/17", None, "[]", None,
                "https://laws.boe.gov.sa/y", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("new-law", "3", 1, "المادة الثالثة", "تصدر اللائحة التنفيذية لهذا النظام.", 0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO delegations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               ("new-law/3/1", "new-law", "3", "تصدر اللائحة", "تصدر اللائحة التنفيذية لهذا النظام.", "board",
                "executive_regulation", "detected", None, None, None))
    arts = [
        ("labor-law", "1", 1, "المادة الأولى", "يسمى هذا النظام نظام العمل.", 0, "in_force", "[]", None, "original"),
        ("labor-law", "77", 2, "المادة السابعة والسبعون", "ما لم يتضمن العقد تعويضا محددا مقابل إنهائه.", 1, "in_force",
         json.dumps(['عدلت بموجب المرسوم الملكي رقم (م/46) وتاريخ 5 / 6 / 1436 هـ ؛ لتكون بالنص الآتي: "ما لم يتضمن العقد تعويضًا محددًا مقابل إنهائه من أحد الطرفين لسبب غير مشروع"'], ensure_ascii=False),
         "ما لم يتضمن العقد تعويضًا محددًا مقابل إنهائه من أحد الطرفين لسبب غير مشروع", "auto_whole"),
        ("labor-law", "109", 3, "المادة التاسعة بعد المائة", "يستحق العامل إجازة سنوية لا تقل عن واحد وعشرين يوما.", 1, "in_force",
         json.dumps(["عدلت الفقرة (1) بموجب المرسوم الملكي رقم (م/44) لتكون: \"يستحق العامل عن كل عام إجازة سنوية مدفوعة الأجر\""], ensure_ascii=False),
         None, "needs_review"),
        ("labor-law-er", "1", 1, "المادة الأولى", "تطبق هذه اللائحة على المنشآت.", 0, "in_force", "[]", None, "original"),
    ]
    from saudi_laws.normalize import index_key
    for a in arts:
        db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)", a)
        db.execute("INSERT INTO articles_fts VALUES (?,?,?)", (a[0], a[1], index_key(a[4] + " " + (a[8] or ""))))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("labor-law", "7", 4, "المادة السابعة", "يصدر الوزير لائحة للعمالة المنزلية. وتضع الوزارة قواعد الوساطة.", 0,
                "in_force", "[]", None, "original"))
    db.execute("INSERT INTO delegations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               ("labor-law/7/1", "labor-law", "7", "يصدر الوزير", "يصدر الوزير لائحة للعمالة المنزلية.", "minister",
                "executive_regulation", "linked", "labor-law-er", None, None))
    db.execute("INSERT INTO delegations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               ("labor-law/7/2", "labor-law", "7", "تضع الوزارة", "وتضع الوزارة قواعد الوساطة.", "ministry",
                "rules", "detected", None, None, None))
    db.execute("INSERT INTO delegations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               ("labor-law/7/3", "labor-law", "7", "تضع الوزارة", "وتضع الوزارة قواعد الوساطة وقواعد أخرى لم تعد في المادة.", "ministry",
                "rules", "detected", None, None, None))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-1", "المحكمة العمالية - الرياض", "1", "1", "1445-01-01", "وزارة العدل", None, None, "https://moj.gov.sa/x",
                "عمالية", None, "ابتدائي"))
    db.execute("INSERT INTO precedent_cites VALUES (?,?,?,?,?)", ("moj-1", "labor-law", "77", "cites", "استنادا إلى المادة 77"))
    import zlib
    body = ("الوقائع:\nتتلخص الوقائع في أن المدعي يطلب التعويض عن إنهاء عقده دون سبب مشروع، وقد قدم ما يثبت ذلك أمام الدائرة. "
            "وحيث إن العقد غير محدد المدة، واستنادًا إلى المادة السابعة والسبعين من نظام العمل فإن للعامل تعويضًا عن كل سنة من خدمته. "
            "ولذلك حكمت الدائرة بإلزام المدعى عليها.")
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-2", "المحكمة العمالية - جدة", "2", "2", "1446-02-02", "وزارة العدل", None, None, "https://moj.gov.sa/y",
                "عمالية", None, "ابتدائي"))
    line = body.split("\n")[1]
    at = line.index("المادة السابعة")
    db.execute("INSERT INTO precedent_cites VALUES (?,?,?,?,?)", ("moj-2", "labor-law", "77", "cites", line[at - 120: at + 180]))
    db.execute("INSERT INTO precedent_cites VALUES (?,?,?,?,?)", ("moj-2", "labor-law", "1", "cites", "استنادا إلى المادة 1 من نظام العمل"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("moj-2", "3", "AbC-1", zlib.compress(body.encode()), zlib.compress(b"")))
    body3 = ("الحمد لله وحده، أما بعد:\nالمدعي:\nشركة (...)\nالمدعى عليه:\n(...)\n"
             "الوقائع: تتلخص وقائع هذه الدعوى في أن المدعي طلب التعويض عن إنهاء العقد وفق\nالمادة السابعة والسبعين من نظام العمل.\n"
             "الأسباب:\nاستنادا إلى ذلك تنتهي الدائرة إلى الحكم.\nنص الحكم:\nحكمت الدائرة بإلزام المدعى عليها بالتعويض.")
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-3", "الدائرة التجارية - الرياض", "3", "3", "1445-01-01", "منصة الأحكام القضائية، وزارة العدل", None,
                "أن المدعي طلب التعويض عن إنهاء العقد", None, "تجارية", "محكمة الأحوال الشخصية", "ابتدائي"))
    db.execute("INSERT INTO precedent_aliases VALUES (?,?)", ("moj-3-old", "moj-3"))
    db.execute("INSERT INTO precedent_cites VALUES (?,?,?,?,?)", ("moj-3", "labor-law", "77", "cites", "وفق المادة السابعة والسبعين من نظام العمل"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("moj-3", "1", "XyZ", zlib.compress(body3.encode()), zlib.compress("قررت الدائرة تأييد الحكم.".encode())))
    db.commit()
    db.close()
    import os
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    os.environ["SAUDI_LAWS_INBOX"] = str(d / "inbox")
    from saudi_laws.web.app import create_app
    with TestClient(create_app()) as c:
        yield c


def test_pages(client):
    for path in ["/", "/laws", "/law/labor-law", "/law/labor-law/1", "/connect", "/about", "/report", "/contribute",
                 "/judgment/moj-1", "/law/labor-law/77/judgments", "/sitemap.xml", "/robots.txt"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/law/nope").status_code == 404
    assert client.get("/law/labor-law/999").status_code == 404


def test_every_page_has_disclaimer_source_and_qarina(client):
    html = client.get("/law/labor-law/1").text
    assert "للاطلاع والبحث لا يُغني عن الاستشارة القانونية" in html
    assert "https://laws.boe.gov.sa/x" in html
    assert "من قرينة" in html
    assert "مفتوحة المصدر" not in html


def test_amended_article_shows_current_text_flagged(client):
    html = client.get("/law/labor-law/77").text
    assert "لسبب غير مشروع" in html and "طبّقناها آليًا" in html and "النص الأصلي" in html
    assert "يُستكمل" in html and "المحكمة العمالية" in html


def test_unconsolidated_amendment_is_not_shown_as_current(client):
    html = client.get("/law/labor-law/109").text
    assert "لم نستطع دمج التعديل" in html
    assert "مدفوعة الأجر" in html  # the amendment wording is on the page


def test_search_goes_straight_to_article(client):
    r = client.get("/search", params={"q": "نظام العمل ٧٧"}, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/law/labor-law/77"
    r = client.get("/search", params={"q": "إجازة سنوية"})
    assert r.status_code == 200 and "<mark>" in r.text


def test_report_is_redacted_and_saved(client, tmp_path):
    r = client.post("/report", data={"law": "labor-law", "num": "77", "type": "text",
                                      "details": "النص خطأ، جوالي 0551234567", "email": ""})
    assert r.status_code == 200 and "وصلنا" in r.text
    from saudi_laws.web import inbox
    listing = inbox.weekly_list()
    assert "0551234567" not in listing and "[جوال محجوب]" in listing


def test_mcp_endpoint(client):
    h = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
    r = client.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})
    assert r.status_code == 200 and "saudi" in r.text.lower()
    r = client.post("/mcp", headers={**h, "mcp-protocol-version": "2025-06-18"}, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_article", "arguments": {"law": "labor-law", "article": "77"}}})
    assert "غير مشروع" in r.json()["result"]["content"][0]["text"]


def test_garbled_pdf_text_is_withheld():
    from saudi_laws.quality import display_title, garbled, placeholder
    assert garbled(["مهنة احملاسبة واملراجعة: املادة األولى، املادة الثانية، واملحاسب املرخص له، واملراجعة"])
    assert not garbled(["المادة الأولى: يسمى هذا النظام نظام العمل، والمراجعة والمحاسبة"])
    assert placeholder("SOCPA file f48a (to verify)") and not placeholder("نظام العمل")
    assert display_title("ضوابط الإعلان |HRSD") == "ضوابط الإعلان"


def test_mcp_query_tool_is_read_only_and_bounded():
    from saudi_laws import mcp_server as m
    assert m.query("select count(*) n from laws")["rows"][0]["n"] > 0
    assert "error" in m.query("delete from laws")
    assert "error" in m.query("select 1; drop table laws")
    assert "error" in m.query("select * from pragma_table_info('laws')")
    assert m.query("with recursive c(x) as (select 1 union all select x+1 from c) select count(*) from c")["error"] == "interrupted"
    assert len(m.query("select slug from laws", 500)["rows"]) <= 200


def test_issued_instrument_is_shown_right_under_the_text(client):
    html = client.get("/law/labor-law/7").text
    box = html.index("ما صدر تنفيذًا لهذه المادة")
    assert html.index("يصدر الوزير لائحة للعمالة المنزلية. وتضع") < box < html.index("طبّقتها المحاكم")
    assert "اللائحة التنفيذية لنظام العمل" in html[box:box + 3000] and "تطبق هذه اللائحة على المنشآت." in html[box:]
    assert "لم نجد بعد القرار أو اللائحة الصادرة بها" in html  # the unlinked clause says so plainly
    assert "لم تعد في المادة" not in html  # a clause of a superseded wording is not listed


def test_agreements_have_their_own_section(client):
    html = client.get("/laws?kind=agreement").text
    assert "الاتفاقيات الدولية" in html and "وغانا" in html
    assert "وغانا" not in client.get("/laws?kind=decision").text
    assert "/laws?kind=agreement" in client.get("/").text


def test_judgment_full_text_copy_download_and_cited_article_link(client):
    html = client.get("/judgment/moj-2").text
    assert "<h3>الوقائع</h3>" in html and "حكمت الدائرة" in html
    assert 'class="cite" href="/law/labor-law/77"' in html          # the cited article is a link inside the text
    assert "https://laws.moj.gov.sa/ar/JudicialDecisionsList/3/AbC-1" in html   # the portal page, not the API
    assert 'id="jcopy"' in html and "رقم الحكم: 2" in html           # copy carries the judgment's data and source
    r = client.get("/judgment/moj-2/download")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.text.startswith("حكم المحكمة العمالية - جدة") and "حكمت الدائرة" in r.text
    old = client.get("/judgment/moj-1").text                          # no stored text: says so and shows the citing passages
    assert "لم نحفظ نص هذا الحكم بعد" in old and client.get("/judgment/moj-1/download").status_code == 404


def test_home_has_my_laws_and_law_page_has_pin(client):
    home = client.get("/").text
    assert "أنظمتي" in home and "الأكثر رجوعًا" not in home and "مادةً مادة" not in home


def test_judgment_sections_parties_and_soft_breaks(client):
    html = client.get("/judgment/moj-3").text
    for h in ("الوقائع", "الأسباب", "نص الحكم"):
        assert f"<h3>{h}</h3>" in html                                   # heads, also when the text follows on the same line
    assert "<h3>الوقائع</h3><p>تتلخص وقائع" in html
    assert '<b class="jlab">المدعي:</b> شركة (...)' in html             # party label and name on one line
    assert '<b class="jlab">المدعى عليه:</b> (...)' in html
    assert "عن إنهاء العقد وفق المادة السابعة والسبعين" in html.replace('<a class="cite" href="/law/labor-law/77">', "").replace("</a>", "")
    assert "قررت الدائرة تأييد الحكم." in html
    assert 'href="/judgment/moj-3/word"' in html


def test_judgment_word_file(client):
    import io
    import docx
    r = client.get("/judgment/moj-3/word")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument.wordprocessingml")
    assert "attachment" in r.headers["content-disposition"]
    d = docx.Document(io.BytesIO(r.content))
    text = [p.text for p in d.paragraphs]
    assert text[0] == "حكم الدائرة التجارية في الرياض، رقم ٣، بتاريخ ١٤٤٥/٠١/٠١ هـ"
    assert {"الحكم الابتدائي", "الوقائع", "حكم الاستئناف", "المدعي: شركة (...)"} <= set(text)
    assert "المادة السابعة والسبعون من نظام العمل" in text
    assert "الحكم في مصدره: https://laws.moj.gov.sa/ar/JudicialDecisionsList/1/XyZ" in text
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    assert d.paragraphs[0]._p.pPr.find(w + "bidi") is not None             # right-to-left paragraphs
    assert client.get("/judgment/moj-1/word").status_code == 404           # no stored text, no file


def test_judgments_by_case_type(client):
    # the tab for a type lists only that type, with counts; the old ?court= links still work
    r = client.get("/judgments?type=" + "أحوال شخصية")
    assert r.status_code == 200 and "moj-3" not in r.text
    r = client.get("/judgments?type=" + "تجارية")
    assert "/judgment/moj-3" in r.text and "/judgment/moj-1" not in r.text
    assert "تجارية <span>" in r.text
    r = client.get("/judgments?court=" + "العمالية")
    assert "/judgment/moj-1" in r.text and "/judgment/moj-3" not in r.text
    # a judgment the portal lists under the wrong court says so, and is filed under its own type
    r = client.get("/judgment/moj-3")
    assert "نوع القضية" in r.text and "تعرضه منصة وزارة العدل تحت «محكمة الأحوال الشخصية»" in r.text
    # facts search reaches judgments by their summary
    assert "/judgment/moj-3" in client.get("/judgments?q=" + "إنهاء العقد").text
    # an address dropped as a duplicate redirects to the copy kept
    r = client.get("/judgment/moj-3-old", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/judgment/moj-3"


def test_law_without_its_regulations_says_so(client):
    r = client.get("/law/new-law")
    assert "صدر هذا النظام حديثًا" in r.text and "مادة واحدة" in r.text
    assert "لم نجدها بعد" not in client.get("/law/labor-law").text  # it has its regulation


def test_single_paragraph_judgment_splits_sections_and_links_arabic_indic_digits():
    from saudi_laws.web import app as webapp, judgment as jud
    one_line = (
        "الوقائع: افتتحت الجلسة الأولى بحضور المدعي وطلب التعويض عن إنهاء عقده. "
        "وعليه تقرر رفع الجلسة وبالله التوفيق . وفي جلسة أخرى حضر المدعي وقدم البينة ورفعت الجلسة "
        "الأسباب: وبما أن إنهاء العقد تم دون سبب مشروع واستنادًا إلى المادة (٧٧) من نظام العمل "
        "تنتهي الدائرة لما يلي نص الحكم: حكمت الدائرة بإلزام المدعى عليها بالتعويض."
    )
    blks = jud.blocks(one_line)
    heads = [lab for kind, lab, _ in blks if kind == "head"]
    assert heads == ["الوقائع", "الأسباب", "نص الحكم"]
    secs = jud.sections(one_line)
    assert [s["id"] for s in secs] == ["sec-facts", "sec-reasons", "sec-ruling"]
    cites = [{"law": "labor-law", "num": "77", "law_title": "نظام العمل", "label": "المادة السابعة والسبعون",
              "quote": "واستنادا إلى المادة (77) من نظام العمل تنتهي الدائرة"}]
    html = str(webapp.jblocks(one_line, cites))
    assert 'id="sec-facts"' in html and 'id="sec-reasons"' in html and 'id="sec-ruling"' in html
    assert 'class="jsec jsec-ruling"' in html
    assert '<a class="cite" href="/law/labor-law/77">' in html


def test_api_article_preview_and_suggest(client):
    r = client.get("/api/article/labor-law/77")
    assert r.status_code == 200
    d = r.json()
    assert d["law"] == "labor-law" and d["num"] == "77" and d["auto_merged"] is True
    assert d["status"] == "amended" and d["url"] == "/law/labor-law/77"
    assert any("غير مشروع" in p for p in d["paragraphs"])
    assert client.get("/api/article/labor-law/999").status_code == 404

    s = client.get("/api/suggest", params={"q": "نظام العمل ٧٧"})
    assert s.status_code == 200
    sd = s.json()
    assert sd["direct"] and sd["direct"]["url"] == "/law/labor-law/77"
    s2 = client.get("/api/suggest", params={"q": "العمل"})
    assert s2.status_code == 200 and any(x["url"] == "/law/labor-law" for x in s2.json()["laws"])


def test_precedents_cites_same_law_and_paired_articles():
    from saudi_laws.precedents import LawIndex, cites_in
    idx = LawIndex.__new__(LawIndex)
    idx.titles = [("نظام المرافعات الشرعيه", "sharia-proc"), ("نظام الاثبات", "evidence")]
    idx.articles = {"sharia-proc": {"41", "57", "67"}, "evidence": {"21", "29", "93", "105"}}
    idx.regulation = {}
    sample = (
        "وفق أحكام المادة (57 الفقرة 2) من نظام المرافعات الشرعية، واستناداً للمادة (67) من ذات النظام، "
        "واستناداً للمادة (21) من نظام الاثبات، وفق المادة (29) من نظام الاثبات، "
        "وفقًا لمنطوق المادة (93) والمادة (105) من ذات النظام."
    )
    found = [(c["law"], c["article"]) for c in cites_in(sample, idx)]
    assert found == [
        ("sharia-proc", "57"),
        ("sharia-proc", "67"),
        ("evidence", "21"),
        ("evidence", "29"),
        ("evidence", "93"),
        ("evidence", "105"),
    ]


def test_clean_titles_diff_faceted_judgments_and_unified_search(client):
    from saudi_laws.quality import display_title
    assert display_title("قرار قصر العمل في منافذ البيع |") == "قرار قصر العمل في منافذ البيع"
    assert display_title("نظام  السجل   التجاري  |HRSD ") == "نظام السجل التجاري"

    # Article diff tab for amended article 77
    art77 = client.get("/law/labor-law/77").text
    assert "مقارنة التعديل" in art77 and 'id="art-diff"' in art77 and '<ins class="dins">' in art77

    # Faceted judgments filters (level, year, city, appeal)
    r_app = client.get("/judgments?appeal=1").text
    assert "/judgment/moj-3" in r_app and "/judgment/moj-2" not in r_app
    r_city = client.get("/judgments?city=الرياض").text
    assert "/judgment/moj-3" in r_city and "/judgment/moj-2" not in r_city
    r_yr = client.get("/judgments?year=1446").text
    assert "/judgment/moj-2" in r_yr and "/judgment/moj-3" not in r_yr

    # Laws sorting
    assert client.get("/laws?sort=newest").status_code == 200
    assert client.get("/laws?sort=articles").status_code == 200

    # Unified search shows matching judgments alongside statutes
    sr = client.get("/search", params={"q": "إنهاء العقد"}).text
    assert "من الأحكام القضائية" in sr and "/judgment/moj-3" in sr


def test_judgment_deduplication_and_bog_source():
    from saudi_laws.web import judgment as jud
    from saudi_laws import bog

    # Reproduces moj-4630775946: المرافعة duplicates الوقائع AND entire judgment doubles after «رد الدعوى.»
    facts = "استنادًا إلى قرار المجلس الأعلى للقضاء بشأن الجلسات عن بعد حضر المدعي وكالة وادعى بوجود أجور ساعات إضافية بقيمة كبيرة."
    reasons = "فبناء على ما تقدم من وقائع الدعوى وبعد الاطلاع على الأوراق والمادة السادسة والثلاثين من نظام العمل تنتهي الدائرة إلى رفض الدعوى."
    dup_text = (
        f"المرافعة:\n{facts}\nالوقائع:\n{facts}\nالأسباب:\n{reasons}\nالحكم:\nرد الدعوى."
        f"المرافعة:\n{facts}\nالوقائع:\n{facts}\nالأسباب:\n{reasons}\nالحكم:\nرد الدعوى."
    )
    blks, removed = jud.blocks_with_info(dup_text)
    assert removed is True
    heads = [lab for kind, lab, _ in blks if kind == "head"]
    assert heads == ["الوقائع", "الأسباب", "الحكم"]
    assert sum(1 for _, _, b in blks if "ساعات إضافية" in b) == 1

    # BOG cleaner fixes Adobe/AxT font tooth & ligature artifacts cleanly
    assert bog.clean_bog_line("اخت|صا8ص املحكمة لاإدارية 9ِ ضدَّ الق¦ضية ال{شكلية اال6ستئناف") != ""
    assert "القضية" in bog.clean_bog_line("الق¦ضية")
    assert "الإدارية" in bog.clean_bog_line("المحكمة لاإدارية")
    assert "الاستئناف" in bog.clean_bog_line("الا6ستئناف")


def test_amendment_decision_linking_and_preview(tmp_path):
    from saudi_laws.amendrefs import decision_keys, refs
    from saudi_laws.store import SCHEMA, _amendment_refs
    from saudi_laws.web.app import create_app

    # 1. Regex parsing: colons after date, diacritics, and Royal Orders
    r_col = refs("تم تعديل هذه المادة بموجب المرسوم الملكي رقم: (م / 69) وتاريخ: 6/ 11/ 1437هـ")
    assert r_col and (r_col[0]["kind"], r_col[0]["number"], r_col[0]["year"]) == ("rd", "69", "1437")
    r_ro = refs("عدلت بموجب الأمر الملكي رقم (أ/76) وتاريخ 1447/2/10هـ")
    assert r_ro and (r_ro[0]["kind"], r_ro[0]["number"], r_ro[0]["year"]) == ("ro", "76", "1447")

    # 2. UQN subject-titled decision with shadda+fatha on «إنَّ مجلس الوزراء» matches,
    #    and UQN decision mentioning an older amended decree in instruments does NOT mislink
    uqn_text = "قرار رقم (143) وتاريخ 18 /02/ 1447هـ\nإنَّ مجلس الوزراء\nيقرر:\nأولاً: حذف المادة (السابعة)."
    assert ("cm", "143", "1447") in decision_keys(
        "decision-uqn-old-259447f246", "تعديل تنظيم الهيئة السعودية للمحامين",
        '["2025-08-22"]', "1447/02/28", uqn_text,
    )
    old_dec_keys = decision_keys(
        "decision-uqn-old-22b7bc39b2",
        "تعديل الفقرة (5) من المرسوم الملكي رقم (م/43) وتاريخ 29/11/1377هـ",
        '["رقم م/43", "2022-06-17"]', "1443/11/18",
        "قرار رقم (608) وتاريخ 08 /11/ 1443هـ\nإن مجلس الوزراء يقرر تعديل المرسوم.",
    )
    assert ("cm", "608", "1443") in old_dec_keys
    assert ("rd", "43", "1443") not in old_dec_keys

    # 3. End-to-end DB + web rendering: prefers clean UQN over OCR NCAR, renders repeal banner + inline preview + reverse link,
    #    links issuing instruments on law page, inline instrument citations in body text, and promulgating-law fallback
    db_path = tmp_path / "amend.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("sba-org", "تنظيم الهيئة السعودية للمحامين", "law", None, "ساري", "1436/07/08", None,
                json.dumps(["قرار مجلس الوزراء رقم (317) وتاريخ 1436/7/8هـ"], ensure_ascii=False), None,
                "https://laws.boe.gov.sa/sba", None, "2026-12-04", None))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("dec-317-1436", "قرار رقم (317) وتاريخ 1436/07/08هـ", "decision", None, "ساري", "1436/07/08", None,
                '["2015-04-27"]', None, "https://www.uqn.gov.sa/details?p=317", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("dec-317-1436", "1", 1, "نص القرار", "إن مجلس الوزراء يقرر الموافقة على تنظيم الهيئة السعودية للمحامين.",
                0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("sba-org", "7", 1, "المادة السابعة",
                "نص المادة السابعة الأصلي الصادر بقرار مجلس الوزراء رقم (317) وتاريخ 1436/7/8هـ قبل الحذف.", 1, "repealed",
                json.dumps(["حُذفت هذه المادة وذلك بموجب قرار مجلس الوزراء رقم (143) وتاريخ 1447/2/18هـ."], ensure_ascii=False),
                None, "repealed"))
    # Promulgating-law fallback test: old-law amended by new-proc-law's Royal Decree م/1 of 1435 (no standalone decision)
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("new-proc-law", "نظام المرافعات الشرعية", "law", None, "ساري", "1435/01/22", None,
                json.dumps(["مرسوم ملكي رقم (م/1) وتاريخ 1435/1/22هـ"], ensure_ascii=False), None,
                "https://laws.boe.gov.sa/proc", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("new-proc-law", "1", 1, "المادة الأولى", "تطبق المحاكم أحكام هذا النظام.", 0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("old-comm-law", "نظام المحكمة التجارية", "law", None, "ساري", "1350/01/15", None,
                "[]", None, "https://laws.boe.gov.sa/comm", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("old-comm-law", "2", 1, "المادة الثانية", "نص قديم.", 1, "repealed",
                json.dumps(["أُلغيت هذه المادة بموجب المرسوم الملكي رقم (م/1) وتاريخ 22/1/1435هـ."], ensure_ascii=False),
                None, "repealed"))
    # OCR duplicate (reg-ncar) AND clean digital UQN version of the exact same decision
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("reg-ncar-dec-143-1447", "حذف المادة (7) من تنظيم المحامين", "decision", None, "ساري", "1447/02/18", None,
                '["رقم 143"]', None, "https://ncar.gov.sa/x", None, "2026-12-04", "(OCR)"))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("reg-ncar-dec-143-1447", "1", 1, "نص القرار", "إن مجلس الوزراء\u200e يقرر حذف المادة السابعة.", 0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("decision-uqn-old-259447f246", "تعديل تنظيم الهيئة السعودية للمحامين", "decision", None, "ساري", "1447/02/28", None,
                '["2025-08-22"]', None, "https://www.uqn.gov.sa/details?p=27367", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("decision-uqn-old-259447f246", "1", 1, "نص القرار", uqn_text, 0, "in_force", "[]", None, "original"))
    _amendment_refs(db)
    db.commit()
    target = db.execute("SELECT target FROM amendment_refs WHERE law='sba-org' AND num='7'").fetchone()[0]
    prom_target = db.execute("SELECT target FROM amendment_refs WHERE law='old-comm-law' AND num='2'").fetchone()[0]
    db.close()
    assert target == "decision-uqn-old-259447f246"
    assert prom_target == "new-proc-law"

    import os
    old_db = os.environ.get("SAUDI_LAWS_DB")
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c:
            art = c.get("/law/sba-org/7").text
            assert "/law/decision-uqn-old-259447f246" in art
            assert "اطّلع على القرار" in art
            assert "عرض نص القرار هنا" in art
            assert "أولاً: حذف المادة (السابعة)." in art
            assert "أُلغيت هذه المادة" in art
            # Inline decision link inside article text
            assert 'class="instcite" href="/law/dec-317-1436"' in art
            # Issuing instrument linked on law page
            law_html = c.get("/law/sba-org").text
            assert 'href="/law/dec-317-1436"' in law_html
            # Promulgating law fallback badge & CTA
            old_art = c.get("/law/old-comm-law/2").text
            assert "نظام صادر بالأداة" in old_art and "اطّلع على النظام" in old_art and "/law/new-proc-law" in old_art
            dec = c.get("/law/decision-uqn-old-259447f246").text
            assert "ما عدّله في" in dec and "/law/sba-org/7" in dec
            assert "٢٠٢٥-٠٨-٢٢ هـ" not in dec
    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db


def test_three_tier_statutory_classification(tmp_path):
    from saudi_laws.store import SCHEMA
    from saudi_laws.web.app import create_app, law_tier

    assert law_tier("basic-law-of-governance", "law", "النظام الأساسي للحكم") == "basic"
    assert law_tier("council-of-ministers-law", "law", "نظام مجلس الوزراء") == "basic"
    assert law_tier("labor-law", "law", "نظام العمل") == "ordinary"
    assert law_tier("saudi-bar-association-organization", "law", "تنظيم الهيئة السعودية للمحامين") == "org"
    assert law_tier("some-dec", "decision", "قرار") == ""

    db_path = tmp_path / "tiers.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    for slug, title, hijri in [
        ("basic-law-of-governance", "النظام الأساسي للحكم", "1412/08/27"),
        ("labor-law", "نظام العمل", "1426/08/23"),
        ("sba-org", "تنظيم الهيئة السعودية للمحامين", "1436/07/08"),
    ]:
        db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (slug, title, "law", None, "ساري", hijri, None, "[]", None, "https://laws.boe.gov.sa/x", None, "2026-12-04", None))
        db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (slug, "1", 1, "المادة الأولى", "نص المادة.", 0, "in_force", "[]", None, "original"))
    db.commit()
    db.close()

    import os
    old_db = os.environ.get("SAUDI_LAWS_DB")
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c:
            h_basic = c.get("/laws?tier=basic").text
            assert "/law/basic-law-of-governance" in h_basic and "/law/labor-law" not in h_basic
            h_ord = c.get("/laws?tier=ordinary").text
            assert "/law/labor-law" in h_ord and "/law/sba-org" not in h_ord and "/law/basic-law-of-governance" not in h_ord
            h_org = c.get("/laws?tier=org").text
            assert "/law/sba-org" in h_org and "/law/labor-law" not in h_org
            assert "نظام أساسي" in c.get("/law/basic-law-of-governance").text
            assert "نظام عادي" in c.get("/law/labor-law").text
            assert "تنظيم" in c.get("/law/sba-org").text
    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db


def test_pending_effective_date_status(tmp_path):
    import datetime
    from saudi_laws.store import SCHEMA
    from saudi_laws.web.app import create_app, parse_effective_delay

    assert parse_effective_delay("يعمل بهذا النظام بعد مضي (مائة وثمانين) يومًا من تاريخ نشره في الجريدة الرسمية.") == 180
    assert parse_effective_delay("يُعمل بالنظام بعد (تسعين) يومًا من تاريخ نشره.") == 90
    assert parse_effective_delay("يعمل به من تاريخ نشره.") is None

    pub_future = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
    pub_past = (datetime.date.today() - datetime.timedelta(days=400)).isoformat()

    db_path = tmp_path / "eff.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("pending-law", "نظام المعاملات التجارية", "law", None, "ساري", "1448/05/21", "1448/06/03",
                json.dumps([pub_future]), None, "https://www.uqn.gov.sa/x", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("pending-law", "271", 1, "المادة 271", "يعمل بهذا النظام بعد مضي (مائة وثمانين) يومًا من تاريخ نشره في الجريدة الرسمية.",
                0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("active-law", "نظام ساري قديم", "law", None, "ساري", "1446/01/01", None,
                json.dumps([pub_past]), None, "https://www.uqn.gov.sa/y", None, "2026-12-04", None))
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("active-law", "10", 1, "المادة 10", "يعمل بهذا النظام بعد مضي (مائة وثمانين) يومًا من تاريخ نشره في الجريدة الرسمية.",
                0, "in_force", "[]", None, "original"))
    db.commit()
    db.close()

    import os
    old_db = os.environ.get("SAUDI_LAWS_DB")
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c:
            pl = c.get("/law/pending-law").text
            assert "لم ينفذ بعد" in pl and "ولم يدخل حيز النفاذ بعد" in pl
            al = c.get("/law/active-law").text
            assert "ولم يدخل حيز النفاذ بعد" not in al
            idx = c.get("/laws").text
            assert "لم ينفذ بعد" in idx
    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db


def test_committees_quality_gate_and_arab_agreements_filter(tmp_path):
    from saudi_laws.committees import clean_committee_text, is_clean_committee_text, parse_hijri_date
    from saudi_laws.store import SCHEMA
    from saudi_laws.web.app import agreement_region, create_app

    # 1. Committee date parser, cleaner, and shifted-digit rejection gate
    assert parse_hijri_date("07 شوال 1447") == "1447-10-07"
    assert parse_hijri_date("24 ذو القعدة 1447") == "1447-11-24"
    assert parse_hijri_date("1447/01/12هـ") == "1447-01-12"
    cleaned = clean_committee_text("المستأن ِفة رقم ()Z-48952-2021 تاري خ صدور القرار ١٤٤٧هـ يخــرج عــن")
    assert "المستأنِفة" in cleaned and "(Z-48952-2021)" in cleaned and "تاريخ" in cleaned
    assert "١٤٤٧هـ" in cleaned and "يخرج عن" in cleaned
    # Reject shifted-digit CRSD PDFs (e.g. 1623هـ / 3111م), U+FFFD broken glyphs, and reversed-ligature PDFs
    bad_pdf = "تاريخ صدور القرار 1623/10/32هـ الموافق 3111/14/38م " + ("نص قرار لجنة الفصل في منازعات الأوراق المالية " * 12)
    assert not is_clean_committee_text(bad_pdf)
    bad_fffd = "قرار لجنة الفصل في منازعات الأوراق المال\ufffdة " + ("الوقائع تتلخص في أن المدعي تقدم بدعوى " * 12)
    assert not is_clean_committee_text(bad_fffd)
    bad_lig = "تتلخص وقائع هذه الدعوى يف أن المد يع تقدم ضد ال رشكة يف منازعات الأوراق المالية " + ("وتقدمت ال رشكة بمذكرة جوابية " * 12)
    assert not is_clean_committee_text(bad_lig)
    # Reject PUA boxes + dropped letters (exact crsd-a-3590 regression from screenshot)
    bad_crsd = "\uf220\uf220 تأي د لجنة الاس ئناف لقرار لجنة الفصل تار خ صدور القرار 1446/05/02هـ ن ع الدعوى مدن ة رقم القض ة " + ("الوقائع تتلخص في أن المدعي " * 10)
    assert not is_clean_committee_text(bad_crsd)
    # Reject GSTC tatweel-as-heh font corruption («الضههههريبة المرتب ة»)
    bad_gstc_heh = "الدائرة الاستئنافية الأولى الضههههريبة المرتب ة بتوريهدات عقهاريهة خاضهه " + ("قررت الدائرة قبول الاستئناف " * 10)
    assert not is_clean_committee_text(bad_gstc_heh)
    # Reject CRSD tatweel-as-maqsura / taa-marbuta («فىي مىا قةدرلا عشةرون ألفةا»)
    bad_crsd_mid = "عليه جاء فيهىا مىا قةدرلا عشةرون ألفةا بةىاء على إعىا فىي أحىهم " + ("تتلخص وقائع هذه الدعوى " * 10)
    assert not is_clean_committee_text(bad_crsd_mid)
    # Reject interleaved two-column gibberish (bfc-8289)
    bad_interleaved = "المبدأ رقم 8289 إثبذاوكتانتتسلالمعاللماقديةنبيالنمقالتبرنضك " + ("تخرج عن اختصاص اللجنة " * 12)
    assert not is_clean_committee_text(bad_interleaved)
    good_pdf = "تاريخ صدور القرار 1447/01/12هـ الموافق 2025/07/07م " + ("الدائرة الاستئنافية الأولى لمخالفات ومنازعات ضريبة الدخل " * 10)
    assert is_clean_committee_text(good_pdf)

    # 1b. Platform-wide clean_display_text & upgraded quality.garbled & BOG Allah/ligature fixes
    from saudi_laws import quality as qmod
    from saudi_laws import bog as bogmod
    assert qmod.clean_display_text("ألفان \ue900 سعودي") == "ألفان ريال سعودي"
    assert qmod.clean_display_text("الباب األول واإلجراءات واآلخر") == "الباب الأول والإجراءات والآخر"
    assert qmod.display_title("ﻗﺮار وزير الطاقة رﻗﻢ (15)") == "قرار وزير الطاقة رقم (15)"
    assert qmod.garbled(["ةيذيفنتلا ةحئاللا تايعمجلا ماظن عئاقولا بابسألا"])
    assert not qmod.garbled(["المادة الأولى: يسمى هذا النظام نظام المعاملات المدنية."])
    bog_fixed = bogmod.fix_bog_arabic(
        "لذلك حكمت الدائرة بعدم إدانة المتهم مبـ ِا نسب إليه اإلى اأن والهل الموفق وصلى الهل وسلم على نبينا محمد واآله."
    )
    assert "والله الموفق وصلى الله وسلم" in bog_fixed
    assert "ممّا نسب إليه" in bog_fixed
    assert "إلى أن" in bog_fixed and "وآله" in bog_fixed
    assert "الهل" not in bog_fixed and "اإلى" not in bog_fixed

    # 2. Agreement region classification
    assert agreement_region("treaty-arab-abc", "اتفاقية الرياض العربية للتعاون القضائي") == "arab"
    assert agreement_region("treaty-gcc-abc", "الاتفاقية الموحدة لضريبة القيمة المضافة لدول مجلس التعاون") == "gcc"
    assert agreement_region("decision-uqn-x", "اتفاقية عامة للتعاون بين حكومتي المملكة العربية السعودية وجمهورية غانا") == "intl"

    # 3. End-to-end web filtering for committees and Arab agreements
    import zlib
    db_path = tmp_path / "comm.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    for slug, title in [
        ("treaty-arab-1", "اتفاقية الرياض العربية للتعاون القضائي"),
        ("treaty-gcc-1", "الاتفاقية الموحدة لضريبة القيمة المضافة لدول مجلس التعاون"),
        ("agr-ghana", "اتفاقية بين حكومتي المملكة العربية السعودية وغانا"),
    ]:
        db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (slug, title, "agreement", None, "ساري", "1420/08/12", None, "[]", None, "https://ncar.gov.sa/x", None, "2026-12-04", None))
        db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (slug, "1", 1, "نص الاتفاقية", "نص.", 0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("gstc-1", "الدائرة الاستئنافية لمخالفات ومنازعات ضريبة الدخل", "1", "IR-2024-1", "1446-05-01",
                "الأمانة العامة للجان الزكوية والضريبية والجمركية", None, "نزاع ضريبي حول الإقرار.", "https://gstc.gov.sa/1.pdf",
                "زكوية وضريبية", None, "استئناف"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("gstc-1", None, None, zlib.compress("الوقائع:\nنزاع ضريبي حول الإقرار الضريبي.\nالأسباب:\nقررت الدائرة رفض الاستئناف.".encode()), zlib.compress(b"")))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-10", "المحكمة التجارية - الرياض", "10", "10", "1446-05-01", "وزارة العدل", None, "نزاع تجاري.",
                "https://moj.gov.sa/10", "تجارية", None, "ابتدائي"))
    db.commit()
    db.close()

    import os
    old_db = os.environ.get("SAUDI_LAWS_DB")
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c:
            h_comm = c.get("/judgments?source=committees").text
            assert "/judgment/gstc-1" in h_comm and "/judgment/moj-10" not in h_comm
            gstc_html = c.get("/judgment/gstc-1").text
            assert "اللجان الزكوية والضريبية والجمركية" in gstc_html
            assert "<h1>قرار الدائرة الاستئنافية لمخالفات ومنازعات ضريبة الدخل</h1>" in gstc_html
            h_arab = c.get("/laws?kind=agreement&region=arab").text
            assert "/law/treaty-arab-1" in h_arab and "/law/agr-ghana" not in h_arab
            h_gcc = c.get("/laws?kind=agreement&region=gcc").text
            assert "/law/treaty-gcc-1" in h_gcc and "/law/treaty-arab-1" not in h_gcc
            # Supreme Judicial Principles dedicated section (/principles)
            r_prin = c.get("/principles")
            assert r_prin.status_code == 200 and "المبادئ القضائية العليا" in r_prin.text

    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db

    # 4. Appeal-only / Supreme Court MOJ judgment + apex-only /principles verification
    db = sqlite3.connect(db_path)
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-app-only", "محكمة الاستئناف - الرياض", "99", "99", "1446-06-01", "وزارة العدل", None,
                "تتلخص وقائع الدعوى في عقد امتياز تجاري.", "https://moj.gov.sa/99", "تجارية", None, "استئناف"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("moj-app-only", "2", "App99", zlib.compress(b""),
                zlib.compress("الوقائع:\nعقد امتياز تجاري.\nالأسباب:\nالاختصاص منعقد لدوائر الاستئناف.".encode())))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-sup-1", "المحكمة العليا - الرياض", "11", "11", "1446-05-10", "وزارة العدل", None,
                "قرار المحكمة العليا في الاختصاص الولائي.", "https://moj.gov.sa/11", "عامة", None, "المحكمة العليا"))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("bogsup-1", "المحكمة الإدارية العليا - الدائرة الأولى", "22", "22", "1444-04-01", "ديوان المظالم",
                "المبدأ: تلتزم جهة الإدارة بتعليل قراراتها التأديبية.", "مبدأ للمحكمة الإدارية العليا.",
                "https://bog.gov.sa/sup/1", "إدارية", None, "مبدأ قضائي"))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("bog-1", "محكمة الاستئناف الإدارية - الرياض", "33", "33", "1443-02-01", "ديوان المظالم",
                "المبدأ: مدونة ديوان المظالم لا تندرج ضمن المحكمة الإدارية العليا.", "ملخص ديوان المظالم.",
                "https://bog.gov.sa/1", "إدارية", None, "مبدأ قضائي"))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-35/4/5", "المحكمة العليا - الرياض", "35/4/5", "35/4/5", "1441-03-14", "وزارة العدل", None,
                "قرار الدائرة بالمحكمة العليا رقم 35/4/5.", "https://moj.gov.sa/35", "تجارية", "المحكمة التجارية - الرياض", "المحكمة العليا"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("moj-35/4/5", "1", "35-4-5", zlib.compress("قرار الدائرة بالمحكمة العليا رقم 35/4/5.".encode()), zlib.compress(b"")))
    db.commit()
    db.close()
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c2:
            h_app = c2.get("/judgment/moj-app-only").text
            assert "لم نحفظ نص هذا الحكم بعد" not in h_app
            assert "عقد امتياز تجاري" in h_app and "حكم الاستئناف" in h_app
            assert c2.get("/judgment/moj-app-only/download").status_code == 200
            assert c2.get("/judgment/moj-app-only/word").status_code == 200
            # /principles strictly includes apex courts (المحكمة العليا + المحكمة الإدارية العليا) and excludes regular BOG/committees
            h_prin = c2.get("/principles").text
            assert "/judgment/moj-sup-1" in h_prin and "/judgment/bogsup-1" in h_prin
            assert "/judgment/bog-1" not in h_prin and "/judgment/gstc-1" not in h_prin
            h_sup = c2.get("/principles?court=supreme").text
            assert "/judgment/moj-sup-1" in h_sup and "/judgment/bogsup-1" not in h_sup
            h_adm = c2.get("/principles?court=admin_supreme").text
            assert "/judgment/bogsup-1" in h_adm and "/judgment/moj-sup-1" not in h_adm
            r_bog_redir = c2.get("/principles?court=bog", follow_redirects=False)
            assert r_bog_redir.status_code == 302 and r_bog_redir.headers["location"] == "/judgments?source=bog"
            # Breadcrumb on judgment page includes الرئيسية
            assert '<li><a href="/">الرئيسية</a></li>' in h_app
            # City facet excludes non-city circuit/court suffixes while keeping real cities
            h_jud = c2.get("/judgments").text
            assert '<option value="الرياض">' in h_jud
            assert '<option value="الدائرة الأولى">' not in h_jud
            # Slash-containing judgment IDs (2,115 MOJ judgments like moj-35/4/5) must route cleanly
            assert c2.get("/judgment/moj-35/4/5").status_code == 200
            assert c2.get("/judgment/moj-35/4/5/download").status_code == 200
            assert c2.get("/judgment/moj-35/4/5/word").status_code == 200
            # CSS defines --brand, --brand-h, --brand-soft so active tiernav pills never render invisible
            css = c2.get("/static/site.css").text
            assert "--brand:" in css and "--brand-h:" in css and "--brand-soft:" in css
    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db


def test_gstc_homepage_exclusion_and_pdf_warning(tmp_path):
    import os, zlib
    from saudi_laws import quality as qmod
    from saudi_laws.store import SCHEMA
    from saudi_laws.web.app import create_app

    # 1. Precision checks on precedent_ocr_warning
    assert qmod.precedent_ocr_warning("بصتتفته وكيلا عن ال تتركة المستأنفة على قرار الدائرة الثانية للفصتتل في مخالفات")
    assert qmod.precedent_ocr_warning("هوية وننية رقم 12345 تقدم بالاعتراض على الربن الضريبي لعام 2025م الصادر عن الهيئة")
    assert not qmod.precedent_ocr_warning(
        "الوقائع: تقدم المدعي محمد بن يحيى ال رفيع بدعوى تجارية ضد الشركة المدعى عليها وفق المادة الأولى من النظام، أ- الطلب الأول، ب- الطلب الثاني."
    )

    # 2. Homepage excludes GSTC even when GSTC has a newer Hijri date; judgment page shows PDF notice + official PDF button
    db_path = tmp_path / "gstc_warn.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("gstc-bad-1", "الدائرة الاستئنافية لمخالفات ومنازعات ضريبة الدخل", "1", "Z-2026-1", "1448-06-23",
                "الأمانة العامة للجان الزكوية والضريبية والجمركية", None,
                "الوقائع بصتتفته وكيلا عن ال تتركة المستأنفة على قرار الدائرة الثانية للفصتتل.",
                "https://gstc.gov.sa/Z-2026-1.pdf", "زكوية وضريبية", None, "استئناف"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("gstc-bad-1", None, None,
                zlib.compress("الوقائع: بصتتفته وكيلا عن ال تتركة المستأنفة على قرار الدائرة الثانية للفصتتل في مخالفات ضريبة الدخل.".encode()),
                zlib.compress(b"")))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-clean-1", "المحكمة التجارية - الرياض", "2", "2", "1446-05-01", "وزارة العدل", None,
                "تتلخص وقائع الدعوى في مطالبة بمستحقات عقد توريد تجاري.",
                "https://laws.moj.gov.sa/2", "تجارية", None, "ابتدائي"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("moj-clean-1", "1", "2",
                zlib.compress("الوقائع:\nتقدم المدعي بدعوى مطالبة بمستحقات عقد توريد تجاري.\nالأسباب:\nثبت استحقاق المدعي.".encode()),
                zlib.compress(b"")))
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("moj-dots-1", "محكمة الأحوال الشخصية - مكة المكرمة", "3", "3", "1441-07-01", "وزارة العدل", None,
                None, "https://laws.moj.gov.sa/3", "أحوال شخصية", None, "ابتدائي"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("moj-dots-1", "1", "3", zlib.compress("...".encode()), zlib.compress(b"")))
    db.commit()
    db.close()

    old_db = os.environ.get("SAUDI_LAWS_DB")
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c:
            h_home = c.get("/").text
            assert "/judgment/moj-clean-1" in h_home
            assert "/judgment/gstc-bad-1" not in h_home

            h_gstc = c.get("/judgment/gstc-bad-1").text
            assert "تنبيه على الاستخراج الآلي" in h_gstc
            assert "افتح ملف PDF الرسمي" in h_gstc
            assert "https://gstc.gov.sa/Z-2026-1.pdf" in h_gstc

            h_moj = c.get("/judgment/moj-clean-1").text
            assert "تنبيه على الاستخراج الآلي" not in h_moj

            # Dots-only stub text must never render as a real judgment or expose Word/text downloads
            h_dots = c.get("/judgment/moj-dots-1").text
            assert "لم نحفظ نص هذا الحكم بعد" in h_dots
            assert c.get("/judgment/moj-dots-1/download").status_code == 404
            assert c.get("/judgment/moj-dots-1/word").status_code == 404

            h_list = c.get("/judgments?source=gstc").text
            assert "/judgment/gstc-bad-1" in h_list and "استخراج PDF" in h_list
    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db


def test_admin_inbox_auth_and_workflow(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SAUDI_LAWS_INBOX", str(tmp_path / "inbox"))
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)

    # Disabled (404) when ADMIN_TOKEN is not configured
    assert client.get("/admin/inbox").status_code == 404
    assert "Disallow: /admin/" in client.get("/robots.txt").text

    # Submit a report and a contribution with attachment
    r_rep = client.post("/report", data={"law": "labor-law", "num": "77", "type": "text", "details": "يوجد خطأ مطبعي في الفقرة الثانية.", "email": "u@example.com"})
    assert r_rep.status_code == 200
    r_con = client.post("/contribute", data={"type": "judgment", "text": "مساهمة بحكم قضائي منشور."}, files={"file": ("sample.txt", b"hello-legal", "text/plain")})
    assert r_con.status_code == 200

    # Enable ADMIN_TOKEN
    monkeypatch.setenv("ADMIN_TOKEN", "s3cr3t-admin-pass")
    r_login_page = client.get("/admin/inbox")
    assert r_login_page.status_code == 200
    assert "تسجيل الدخول للإدارة" in r_login_page.text
    assert r_login_page.headers.get("x-robots-tag") == "noindex, nofollow"
    assert "يوجد خطأ مطبعي" not in r_login_page.text

    # Wrong token rejected
    r_bad = client.post("/admin/inbox", data={"token": "wrong"})
    assert r_bad.status_code == 200 and "رمز الإدارة غير صحيح" in r_bad.text

    # Correct token sets HttpOnly cookie and unlocks inbox
    r_ok = client.post("/admin/inbox", data={"token": "s3cr3t-admin-pass"}, follow_redirects=False)
    assert r_ok.status_code == 303 and "sl_admin=" in r_ok.headers.get("set-cookie", "")

    h_inbox = client.get("/admin/inbox").text
    assert "يوجد خطأ مطبعي في الفقرة الثانية" in h_inbox
    assert "مساهمة بحكم قضائي منشور" in h_inbox
    assert "/admin/inbox/file/" in h_inbox

    # Download attached file & block path traversal
    import re as _re
    m = _re.search(r'href="(/admin/inbox/file/[^"]+)"', h_inbox)
    assert m is not None
    r_dl = client.get(m.group(1))
    assert r_dl.status_code == 200 and r_dl.content == b"hello-legal"
    assert client.get("/admin/inbox/file/..%2Finbox.db").status_code == 404

    # Mark item #1 as done
    r_done = client.post("/admin/inbox/status", data={"id": "1", "status": "done", "tab": "new"}, follow_redirects=False)
    assert r_done.status_code == 303
    assert "يوجد خطأ مطبعي" not in client.get("/admin/inbox?tab=new").text
    assert "يوجد خطأ مطبعي" in client.get("/admin/inbox?tab=done").text

    # Logout clears cookie
    r_out = client.post("/admin/inbox/logout", follow_redirects=False)
    assert r_out.status_code == 303
    assert "تسجيل الدخول للإدارة" in client.get("/admin/inbox").text


def test_fulltext_precedent_search_and_arabic_typo_correction(tmp_path):
    import os, zlib
    from saudi_laws.normalize import index_key
    from saudi_laws.store import SCHEMA, rebuild_precedents_fts
    from saudi_laws.web.app import create_app

    db_path = tmp_path / "search_fts.db"
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("admin-law", "نظام القضاء الإداري", "law", None, "ساري", "1428/09/19", None, "[]", None, "https://laws.boe.gov.sa/x", None, "2026-12-04", None))
    # Article uses indefinite «سلطة تقديرية» (without ال)
    art_txt = "تتمتع جهة الإدارة عند تقدير الجزاء بسلطة تقديرية في حدود النظام."
    db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
               ("admin-law", "1", 1, "المادة الأولى", art_txt, 0, "in_force", "[]", None, "original"))
    db.execute("INSERT INTO articles_fts VALUES (?,?,?)", ("admin-law", "1", index_key("نظام القضاء الإداري المادة الأولى " + art_txt)))
    # Judgment mentions «السلطة التقديرية» ONLY deep inside full text (NOT in summary!)
    db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               ("bogsup-99", "المحكمة الإدارية العليا - الدائرة الأولى", "99", "99", "1444-05-01", "ديوان المظالم",
                "مبدأ إداري حول رقابة القضاء على قرارات الإدارة.", "دعوى إلغاء قرار إداري.",
                "https://bog.gov.sa/99", "إدارية", None, "مبدأ قضائي"))
    db.execute("INSERT INTO precedent_texts VALUES (?,?,?,?,?)",
               ("bogsup-99", None, None,
                zlib.compress("الأسباب: استقر قضاء المحكمة الإدارية العليا على أن السلطة التقديرية لجهة الإدارة مقيدة بغاية المصلحة العامة.".encode()),
                zlib.compress(b"")))
    db.commit()
    db.close()

    assert rebuild_precedents_fts(db_path) == 1

    old_db = os.environ.get("SAUDI_LAWS_DB")
    os.environ["SAUDI_LAWS_DB"] = str(db_path)
    try:
        with TestClient(create_app()) as c:
            # 1. Definite query «السلطة التقديرية» finds indefinite article «بسلطة تقديرية» AND full-text judgment + Supreme principle
            r_exact = c.get("/search", params={"q": "السلطة التقديرية"})
            assert r_exact.status_code == 200
            assert "/law/admin-law/1" in r_exact.text
            assert "/judgment/bogsup-99" in r_exact.text

            # 2. Misspelled query «السلطة التقدرية» (missing ي) auto-corrects and returns results across /search, /judgments, and /principles!
            r_typo = c.get("/search", params={"q": "السلطة التقدرية"})
            assert r_typo.status_code == 200
            assert "السلطة التقديرية" in r_typo.text
            assert "/law/admin-law/1" in r_typo.text
            assert "/judgment/bogsup-99" in r_typo.text

            r_j = c.get("/judgments", params={"q": "السلطة التقدرية"})
            assert r_j.status_code == 200 and "/judgment/bogsup-99" in r_j.text

            r_p = c.get("/principles", params={"q": "السلطة التقدرية"})
            assert r_p.status_code == 200 and "/judgment/bogsup-99" in r_p.text
    finally:
        if old_db is not None:
            os.environ["SAUDI_LAWS_DB"] = old_db











def test_trial_crawler_block(client):
    gpt = {"user-agent": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.4; +https://openai.com/gptbot)"}
    r = client.get("/law/labor-law", headers=gpt)
    assert r.status_code == 403 and "تحت التجربة" in r.text and "trial" in r.text
    robots = client.get("/robots.txt", headers=gpt)
    assert robots.status_code == 200
    assert "User-agent: GPTBot\nDisallow: /" in robots.text and "Disallow: /admin/" in robots.text
    for ip_headers in ({"cf-connecting-ip": "35.206.120.133"}, {"x-forwarded-for": "35.209.90.187, 10.0.0.1"}):
        assert client.get("/laws", headers=ip_headers).status_code == 403
    for ua in ("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
               "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; OAI-SearchBot/1.3; +https://openai.com/searchbot)",
               "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"):
        assert client.get("/laws", headers={"user-agent": ua, "cf-connecting-ip": "203.0.113.9"}).status_code == 200
