"""Build one JSON per fetched regulation file: text (best of three PDF readers, or the page's
article text), articles when it has article headings, and flags for drafts and wrong documents."""
import html, json, os, re, sys, unicodedata
sys.path.insert(0, r"D:\ltp-boe-amendments"); sys.path.insert(0, r"D:\qarina\tools\decisions")
import scripts.statutes.actualtext_reader as R
from pathlib import Path
from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams
from build import articles_of, law_articles, htext
OUT = r"D:\qarina\data\saudi-laws\regulations"; IX = json.load(open(r"D:\qarina\data\saudi-laws\boe-all\_index.json", encoding="utf-8"))
LP = LAParams(char_margin=50, line_margin=0.3, boxes_flow=None)
COMMON = set("في من على إلى أن التي الذي عن أو المادة اللائحة النظام هذه ذلك وفق رقم تاريخ الوزارة الهيئة يجب كل مع".split())
def score(t):
    w = re.findall(r"[\u0600-\u06FF]+", t); return (sum(x in COMMON for x in w) / len(w)) if w else 0
def nf(s):
    s = unicodedata.normalize("NFKC", s)
    return "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n") if l.strip())
def rev_lines(s): return "\n".join(l[::-1] for l in s.split("\n"))
def brackets(s): return re.sub(r"\)(\S{1,20})\(", r"(\1)", s)
def pdf_text(p):
    c = {}
    try: c["pdfminer"] = nf(extract_text(p, laparams=LP))
    except Exception: c["pdfminer"] = ""
    c["pdfminer-reversed"] = rev_lines(c["pdfminer"]).replace(")", "\0").replace("(", ")").replace("\0", "(")
    try:
        out = []
        for page, glyphs in R.pdf_glyphs(Path(p)):
            out += [R.clean_line(l.text()) for l in R.group_lines(page, glyphs)]
        c["glyph"] = nf("\n".join(out))
    except Exception: c["glyph"] = ""
    sc = {k: round(score(v), 3) for k, v in c.items()}; best = max(sc, key=sc.get)
    return brackets(c[best]) if best != "pdfminer-reversed" else c[best], best, sc
def uqn_text(s):
    i = s.find('id="article-content"'); j = s.find("</article>", i)
    if i < 0: return None
    return htext(s[s.find(">", i) + 1:j])
fetched = json.load(open(os.path.join(OUT, "_fetched.json"), encoding="utf-8"))
verify = json.load(open(os.path.join(OUT, "_verify.json"), encoding="utf-8"))
os.makedirs(os.path.join(OUT, "json"), exist_ok=True); n = 0
for url, r in fetched.items():
    if r["status"] != "200" or not r.get("file") or r.get("bytes", 0) < 500: continue
    p = os.path.join(OUT, r["file"]); v = verify.get(url, {}); rec = {"law_slug": r["slug"], "law_name": IX[r["slug"]]["name"], "kind": r["kind"],
         "title": None, "issuer": r["issuer"], "source_url": url, "final_url": r["final_url"], "sha256": r["sha256"], "bytes": r["bytes"], "raw": r["file"]}
    if p.endswith(".pdf"):
        t, reader, sc = pdf_text(p); rec.update(text_reader=reader, reader_scores=sc)
        rec["title"] = r["title"]; rec["title_source"] = "search result (confirm against the PDF's first page)"
    elif p.endswith(".html"):
        s = open(p, encoding="utf-8", errors="replace").read()
        tt = re.findall(r'<h1 class="article-title">(.*?)</h1>', s, re.S) or re.findall(r"<title>(.*?)</title>", s, re.S)
        rec["title"] = html.unescape(re.sub(r"<[^>]+>|\s+", " ", tt[0])).split(" | ")[0].strip() if tt else r["title"]; rec["title_source"] = "page"
        t = uqn_text(s) if "uqn.gov.sa" in r["final_url"] else htext(re.sub(r"<script.*?</script>|<style.*?</style>|<nav.*?</nav>|<header.*?</header>|<footer.*?</footer>", "", s, flags=re.S))
        if "Request Rejected" in s[:400]: t = None; rec["refused"] = True
    else:
        t = None; rec["note"] = "Word file kept raw; not converted"
    flags = []
    if t and score(t) < 0.03: flags.append("text unreadable")
    title = rec["title"] or ""
    if "مشروع" in title or "المشاركة الإلكترونية" in title: flags.append("draft (public consultation), not the issued text")
    if v and not v.get("names_law") and rec.get("text_reader") != "pdfminer-reversed" and "uqn" in (r["final_url"] or "") : flags.append("page does not name the law: check it is the right document")
    rec["flags"] = flags
    arts = articles_of(t) if t else None
    rec["articles"], rec["text"] = (arts, None) if arts else (None, t)
    rec["law_articles"] = law_articles((t or "")[:8000])
    key = f"{r['slug']}__{os.path.basename(p).split('.')[0]}"
    json.dump(rec, open(os.path.join(OUT, "json", key + ".json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1); n += 1
    print(key, rec.get("text_reader", "html"), len(arts or []), len(t or ""), flags, flush=True)
print("built", n)
