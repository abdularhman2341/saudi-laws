"""Offline tests for tools/committees/committees_fetch.py (parsers, listing with a fake server, packaging)."""
import gzip, importlib.util, json, os, subprocess
from pathlib import Path

spec = importlib.util.spec_from_file_location("cf", Path(__file__).parents[1] / "tools" / "committees" / "committees_fetch.py")
cf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cf)

# Real card markup from gstc.gov.sa (2026-12-06), icons removed.
CARD = """<div class="col-12 col-sm-6 col-md-4 pagingItem">
 <div class="about-card">
  <h3 class="about-card-title mb-4">{t}</h3>
  <p class="about-card-date mb-3">04 ذو القعدة 1441</p>
  <span class="tag mb-4">اللجنة الابتدائية الأولى- 1438/1434هـ</span>
  <a href="https://gstc.gov.sa/ar/Decisions/Documents/1434هـ/الدمام/اللجنة الابتدائية الأولى/{t}.pdf" class="app-btn secondary mt-auto" target="_blank"><span>تحميل</span></a>
 </div></div>"""
COMP = """<div class="col-12 col-sm-6 col-md-4 pagingItem" data-search="x" data-cat="الجمارك"><div class="about-card"><h3 class="about-card-title mb-4">مدونة الدفوع المثارة أمام اللجان الجمركية 2025م</h3><a href="https://gstc.gov.sa/ar/DocumentsLb/DecisionsRules/Documents/CustomsDefenses2025.pdf" title="اضغط للتحميل" class="app-btn">x</a></div></div>"""


class FakePolite:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url):
        self.calls.append(url)
        for k, v in self.pages.items():
            if k in url:
                return 200, v.encode("utf-8")
        return 404, b""


def test_gstc_cards_and_paths():
    cards = cf.gstc_cards("<div>" + CARD.format(t="القرار رقم 13 لعام 1434هـ") + CARD.format(t="القرار رقم 18 لعام 1434هـ") + "</div>")
    assert [c["title"] for c in cards] == ["القرار رقم 13 لعام 1434هـ", "القرار رقم 18 لعام 1434هـ"]
    assert cards[0]["tag"].startswith("اللجنة الابتدائية الأولى")
    u = cf.fix_url(cards[0]["href"])
    assert " " not in u and "%D8" in u
    folders, fname = cf.gstc_path_parts(u)
    assert folders == ["1434هـ", "الدمام", "اللجنة الابتدائية الأولى"] and fname.endswith(".pdf")
    assert cf.gstc_number(cards[0]["title"], fname) == "13"
    assert cf.gstc_number("(115177-2022 -W)", "x.pdf") == "115177-2022-W"
    assert cf.fix_url(u) == u  # idempotent


def test_list_gstc_pages_until_repeat(tmp_path):
    p1 = "".join(CARD.format(t=f"القرار رقم {i} لعام 1434هـ") for i in range(1, 4))
    p2 = "".join(CARD.format(t=f"القرار رقم {i} لعام 1434هـ") for i in range(4, 6))
    pages = {
        "new_decisions.aspx": '<a href="decisions.aspx?year=2021">2021</a>',
        "old_decisions.aspx": '<a href="decisions.aspx?year=1434">1434</a>',
        "year=1434&PageIndex=1&": p1, "year=1434&PageIndex=2&": p2, "year=1434&PageIndex=3&": p2,
        "DecisionsRules/Pages": COMP,
        "Decisions-rules.aspx": "<a href=\"decisions.aspx?year=مدونة القرارات 2020م\">x</a>",
        "year=%D9%85": COMP.replace("CustomsDefenses2025", "code2020"),
        "PageIndex=": "",
    }
    fp = FakePolite(pages)
    items = cf.list_gstc(fp, str(tmp_path), False)
    dec = [i for i in items if i["kind"] == "decision"]
    assert [i["number"] for i in dec] == ["1", "2", "3", "4", "5"]
    assert dec[0]["city"] == "الدمام" and dec[0]["date_hijri"] is None and dec[0]["listed_date_hijri"] == "04 ذو القعدة 1441"
    comp = [i for i in items if i["kind"] == "compendium"]
    assert len(comp) == 2 and all(c["number"] is None for c in comp)
    assert {c["collection"] for c in comp} == {"مدونة القرارات 2020م", "مدونة القرارات والمبادئ"}
    assert not any("PageIndex=4" in c for c in fp.calls)
    # second run uses the cache: no new requests
    n = len(fp.calls)
    cf.list_gstc(fp, str(tmp_path), False)
    assert len(fp.calls) == n


def test_list_crsd(tmp_path):
    page = lambda rows, total: json.dumps({"Items": rows, "TotalCount": total}, ensure_ascii=False)
    mag = r'{"FileRef":"/ar/OpenData/Magazines/Documents/النشرة - العدد الأول.pdf"}'
    pages = {
        "ResolutionDecisions/Documents&camelQuery=[]&pageSize=15&pageNumber=1&": page([{"LinkFilename": "6652.pdf", "DecisionDate": "24 ذو القعدة 1447"}], 2),
        "ResolutionDecisions/Documents&camelQuery=[]&pageSize=15&pageNumber=2&": page([{"LinkFilename": "26-05.pdf", "DecisionDate": None}], 2),
        "AppealDecisions/Documents&camelQuery=[]&pageSize=15&pageNumber=1&": page([{"LinkFilename": "4298.pdf", "DecisionDate": "06 ذو الحجة 1447"}], 1),
        "Magazines/Pages": mag,
    }
    items = cf.list_crsd(FakePolite(pages), str(tmp_path), False)
    kinds = [i["kind"] for i in items]
    assert kinds.count("decision") == 2 and kinds.count("appeal_decision") == 1 and kinds.count("bulletin") == 1
    assert kinds.count("principles") == 5
    a = next(i for i in items if i["kind"] == "appeal_decision")
    assert a["id"] == "crsd-a-4298" and a["url"].endswith("/ar/OpenData/AppealDecisions/Documents/4298.pdf")
    b = next(i for i in items if i["kind"] == "bulletin")
    assert "Magazines/Documents/" in b["url"] and b["title"].startswith("النشرة")


def test_idc_bfc(tmp_path):
    fp = FakePolite({"CommitteesDecisions": "القرارات قيد النشر", "VersionsOfSec.aspx": '<a href="/ar-sa/VersionsOfSec/مدونة المبادىء.pdf">x</a>'})
    idc = cf.list_idc(fp, str(tmp_path / "i"), False)
    assert len(idc) == 2 and all(i["kind"] == "compendium" for i in idc)
    bfc = cf.list_bfc(fp, str(tmp_path / "b"), False)
    assert len(bfc) == 1 and bfc[0]["url"].startswith("https://www.bfc.gov.sa/ar-sa/VersionsOfSec/")


def test_ar_score_prefers_logical_order():
    good = "وحيث إن المدعي قدم الدعوى في الموعد فإن اللجنة قررت قبول الدعوى"
    rev = "\n".join(l[::-1] for l in good.split("\n"))
    assert cf.ar_score(good) > cf.ar_score(rev)


def test_package_writes_shards(tmp_path):
    d, repo = tmp_path / "out" / "crsd", tmp_path / "repo"
    (d / "text").mkdir(parents=True)
    items = []
    done = {}
    for n in range(5):
        it = {"id": f"crsd-a-{n}", "source": "crsd", "kind": "appeal_decision", "number": str(n), "date_hijri": None,
              "body": "x", "city": None, "collection": "AppealDecisions", "title": None, "url": f"https://crsd.gov.sa/{n}.pdf"}
        items.append(it)
        text = "قرار لجنة الاستئناف\nبشأن القرار رقم (123/2020) الصادر من لجنة الفصل\nبتاريخ 5/3/2021م" + "\f" + "الصفحة الثانية"
        json.dump({"text": text, "text_method": "pdfminer", "text_quality": 0.2, "pages": 2, "needs_ocr": False},
                  open(d / "text" / (cf.sha1(it["url"]) + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        if n < 4:
            done[it["id"]] = {"id": it["id"], "status": 200, "sha256": "ab", "fetched_at": "t"}
    f, t = cf.package("crsd", str(d), str(repo), 2, items, done, final=False)
    assert (f, t) == (4, 5)
    shards = sorted((repo / "raw/committees/crsd/shards").iterdir())
    assert [s.name for s in shards] == ["docs-0000.jsonl.gz", "docs-0001.jsonl.gz"]
    rec = json.loads(gzip.open(shards[0], "rt", encoding="utf-8").readline())
    assert rec["appeal_of"] == "123/2020" and rec["date_gregorian"] == "2021-03-05" and rec["pages"] == 2
    assert rec["text"].count("\f") == 1 and rec["pdf_sha256"] == "ab"
    prog = json.load(open(repo / "raw/committees/crsd/progress.json", encoding="utf-8"))
    assert prog["fetched"] == 4 and prog["listed_by_kind"] == {"appeal_decision": 5}


def test_pdf_text_on_real_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "PDFTOTEXT", None)
    import pytest
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    pytest.importorskip("pdfminer")
    f = tmp_path / "a.pdf"
    c = canvas.Canvas(str(f)); c.drawString(72, 720, "Decision 6652 of the Committee"); c.showPage()
    c.drawString(72, 720, "Second page"); c.save()
    text, method, q, pages = cf.pdf_text(str(f))
    assert method == "pdfminer_glyphs" and pages == 2 and "\f" in text
    assert text.split("\f")[0] == "Decision 6652 of the Committee"


def _word_like_pdf(path, lines):
    """Mimic Word's Arabic PDFs: one glyph per character placed at its visual x (left to right), words drawn
    in a scrambled order, lam-alef as one ligature glyph. lines: list of visual strings (left to right)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as cv
    pdfmetrics.registerFont(TTFont("DV", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    c = cv.Canvas(str(path))
    y = 760
    for vis in lines:
        xs, x = [], 60
        for ch in vis:
            xs.append((x, ch)); x += pdfmetrics.stringWidth(ch, "DV", 12) + (14 if ch == "|" else 0)
        for x, ch in reversed(xs):  # drawing order must not matter
            if ch != "|":
                c.setFont("DV", 12); c.drawString(x, y, ch)
        y -= 20
    c.save()


def test_pdf_text_reads_word_style_arabic(tmp_path, monkeypatch):
    import pytest
    pytest.importorskip("reportlab"); pytest.importorskip("pdfminer")
    f = tmp_path / "w.pdf"
    # logical: «اللجنة الاستئنافية برقم CP-2022-142440 في 15/06/2023م» ; «المادتين 3 و 12»
    lam_alef = "ﻻ"
    word = lambda w: w[::-1]
    line1 = " ".join(["م15/06/2023", word("في"), "|", "CP-2022-142440", word("برقم"),
                      word("ا" + lam_alef + "ستئنافية"), "|", word("اللجنة")])
    line2 = " ".join(["12", word("و"), "3", word("المادتين")])
    _word_like_pdf(f, [line1, line2])
    monkeypatch.setattr(cf, "PDFTOTEXT", None)  # the pdfminer fallback (pdftotext may be missing)
    text, method, q, pages = cf.pdf_text(str(f))
    lines = text.split("\n")
    assert method == "pdfminer_glyphs" and pages == 1
    assert lines[0] == "اللجنة الاستئنافية برقم CP-2022-142440 في 15/06/2023م", lines[0]
    assert lines[1] == "المادتين 3 و 12", lines[1]


def test_old_text_is_redone_and_shards_rewritten(tmp_path, monkeypatch):
    monkeypatch.setattr(cf, "PDFTOTEXT", None)
    import pytest
    pytest.importorskip("reportlab"); pytest.importorskip("pdfminer")
    from reportlab.pdfgen import canvas
    d, repo = tmp_path / "out" / "gstc", tmp_path / "repo"
    for sub in ("pdf", "text"):
        (d / sub).mkdir(parents=True)
    items, done = [], {}
    for n in range(2):
        it = {"id": f"gstc-{n}", "source": "gstc", "kind": "appeal_decision", "number": str(n), "date_hijri": None,
              "body": "x", "city": None, "collection": "c", "title": None, "url": f"https://gstc.gov.sa/{n}.pdf"}
        items.append(it)
        c = canvas.Canvas(str(cf.file_path(str(d), it))); c.drawString(72, 720, f"Decision {n} of 2023"); c.save()
        json.dump({"text": "OLD", "text_method": "pdfminer", "text_quality": 0.1, "pages": 1, "needs_ocr": False},
                  open(d / "text" / (cf.sha1(it["url"]) + ".json"), "w", encoding="utf-8"))
        done[it["id"]] = {"id": it["id"], "status": 200, "sha256": "ab", "fetched_at": "t"}
    cf.package("gstc", str(d), str(repo), 2, items, done, final=True)
    shard = repo / "raw/committees/gstc/shards/docs-0000.jsonl.gz"
    assert json.loads(gzip.open(shard, "rt", encoding="utf-8").readline())["text"] == "OLD"
    assert cf.retext_old(str(d), items, done) == 2
    assert cf.retext_old(str(d), items, done) == 0  # done once
    cf.package("gstc", str(d), str(repo), 2, items, done, final=True)
    rec = json.loads(gzip.open(shard, "rt", encoding="utf-8").readline())
    assert rec["text"] == "Decision 0 of 2023" and rec["text_version"] == cf.TEXT_VERSION


def test_read_jsonl_skips_a_cut_line(tmp_path):
    f = tmp_path / "index.jsonl"
    f.write_bytes(b'{"id": "a", "status": 200}\n{"id": "b", "status": 200}\n{"id": "c", "sta')
    assert [r["id"] for r in cf.read_jsonl(str(f))] == ["a", "b"]
    assert f.read_bytes().endswith(b"\n")  # the next append starts on its own line


def test_shards_follow_fetch_order(tmp_path):
    """A document fetched late (second pass) goes to the end; earlier complete shards keep their content."""
    d, repo = tmp_path / "out", tmp_path / "repo"
    (d / "text").mkdir(parents=True)
    items = [{"id": f"x{i}", "source": "gstc", "kind": "decision", "url": f"https://e/{i}.pdf"} for i in range(5)]
    for it in items:
        (d / "text" / (cf.sha1(it["url"]) + ".json")).write_text(json.dumps({"text": "نص"}), encoding="utf-8")
    fetched = ["x0", "x2", "x3", "x4", "x1"]  # x1 came back empty first, fetched in the second pass
    (d / "index.jsonl").write_text("".join(json.dumps({"id": i, "status": 200}) + "\n" for i in fetched), encoding="utf-8")
    done = cf.load_index(str(d))
    cf.package("gstc", str(d), str(repo), 2, items, done, final=True)
    shard = lambda n: [json.loads(l)["id"] for l in gzip.open(repo / "raw/committees/gstc/shards" / f"docs-{n:04d}.jsonl.gz", "rt", encoding="utf-8")]
    assert [shard(0), shard(1), shard(2)] == [["x0", "x2"], ["x3", "x4"], ["x1"]]


def test_gregorian_date_both_orders():
    it = {"id": "a", "source": "gstc", "kind": "appeal_decision", "url": "https://e/a.pdf"}
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "text"))
        for txt, want in [("إنه في يوم الاربعاء 2023/11/08م، اجتمعت", "2023-11-08"), ("في يوم 8/11/2023م", "2023-11-08")]:
            json.dump({"text": txt}, open(os.path.join(d, "text", cf.sha1(it["url"]) + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
            assert cf.record(it, {}, d)["date_gregorian"] == want
