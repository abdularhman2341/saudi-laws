import sqlite3

from saudi_laws import launch_check
from saudi_laws.store import SCHEMA


def _db(tmp_path):
    p = tmp_path / "t.db"
    db = sqlite3.connect(p)
    db.executescript(SCHEMA)
    for slug, kind, status, parent in [
        ("a", "law", "ساري", None), ("b", "law", "ساري", None), ("c", "law", "ساري", None),
        ("old", "law", "لاغي", None), ("a-reg", "executive_regulation", "ساري", "a"),
    ]:
        db.execute("INSERT INTO laws(slug,title,kind,status,parent) VALUES (?,?,?,?,?)", (slug, slug.upper(), kind, status, parent))
    arts = [("a", "1", "needs_review"), ("a", "2", "needs_review"), ("a", "3", "original"),
            ("b", "1", "needs_review"), ("b", "2", "auto_whole"), ("old", "1", "needs_review")]
    for i, (law, num, cons) in enumerate(arts):
        db.execute("INSERT INTO articles(law,num,seq,text,consolidation) VALUES (?,?,?,?,?)", (law, num, i, "x", cons))
    for i, (law, dele, st) in enumerate([("a", "executive_regulation", "linked"), ("b", "executive_regulation", "detected"),
                                         ("b", "executive_regulation", "linked"), ("b", "minister", "detected")]):
        db.execute("INSERT INTO delegations(id,law,num,delegate,status) VALUES (?,?,?,?,?)", (f"d{i}", law, "1", dele, st))
    db.execute("INSERT INTO precedents(id) VALUES ('p1')")
    db.execute("INSERT INTO precedent_cites VALUES ('p1','a','1','cites',NULL)")
    db.execute("INSERT INTO precedent_cites VALUES ('p1','a','1','cites',NULL)")
    db.execute("INSERT INTO precedent_cites VALUES ('p1','b','2','cites',NULL)")
    db.commit()
    db.close()
    return p


def test_check_counts_and_verdicts(tmp_path):
    r = launch_check.check(_db(tmp_path))
    assert r["totals"] == {"laws": 3, "articles": 5, "executive_regulations": 1, "decisions": 0, "precedents": 1}
    g1 = r["gate1"]
    assert [(x["slug"], x["count"]) for x in g1["needs_review"]] == [("a", 2), ("b", 1)]
    assert g1["needs_review_total"] == 3
    assert [x["slug"] for x in g1["empty_laws"]] == ["c"]
    assert g1["verdict"].startswith("ناقص") and "3" in g1["verdict"]
    g2 = r["gate2"]
    assert [x["slug"] for x in g2["unlinked_laws"]] == ["b"]
    assert g2["delegations_by_status"] == {"linked": 2, "detected": 1}
    assert g2["verdict"].startswith("ناقص") and "1" in g2["verdict"]
    g3 = r["gate3"]
    assert g3["precedents"] == 1 and g3["cited_articles"] == 2
    assert g3["top_laws"][0] == {"law": "a", "count": 2}
    assert g3["verdict"] == "جاهز"


def test_ready_and_report(tmp_path):
    p = tmp_path / "e.db"
    db = sqlite3.connect(p)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO laws(slug,title,kind,status) VALUES ('a','A','law','ساري')")
    db.execute("INSERT INTO articles(law,num,seq,text,consolidation) VALUES ('a','1',0,'x','original')")
    db.commit()
    db.close()
    r = launch_check.check(p)
    assert r["gate1"]["verdict"] == "جاهز" and r["gate2"]["verdict"] == "جاهز"
    assert r["gate3"]["verdict"].startswith("ناقص")
    md = launch_check.report_markdown(launch_check.check(_db(tmp_path)))
    assert "البوابة 1" in md and "يُستكمل" in md and "ناقص" in md


def test_main(tmp_path, capsys):
    assert launch_check.main([str(_db(tmp_path))]) == 0
    assert "تقرير بوابة الإطلاق" in capsys.readouterr().out
