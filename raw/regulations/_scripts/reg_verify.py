"""Check each fetched file: what it is (title/first lines) and whether it names the law."""
import html, json, os, re, sys
from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams
OUT = r"D:\qarina\data\saudi-laws\regulations"; IX = json.load(open(r"D:\qarina\data\saudi-laws\boe-all\_index.json", encoding="utf-8"))
def norm(s): return re.sub(r"[ًٌٍَُِّْـ\s]", "", s).replace("أ","ا").replace("إ","ا").replace("آ","ا").replace("ة","ه").replace("ى","ي")
done = json.load(open(os.path.join(OUT, "_fetched.json"), encoding="utf-8")); res = {}
for url, r in done.items():
    if r["status"] != "200" or not r.get("file"): continue
    p = os.path.join(OUT, r["file"]); head = ""; text = ""
    try:
        if p.endswith(".pdf"):
            text = extract_text(p, maxpages=4, laparams=LAParams(char_margin=50, line_margin=0.3, boxes_flow=None)); head = " ".join(text.split())[:220]
        elif p.endswith(".html"):
            s = open(p, encoding="utf-8", errors="replace").read()
            t = re.findall(r"<title>(.*?)</title>", s, re.S); h1 = re.findall(r"<h1[^>]*>(.*?)</h1>", s, re.S)
            body = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S); text = html.unescape(re.sub(r"<[^>]+>", " ", body))
            head = " | ".join(html.unescape(re.sub(r"<[^>]+>|\s+", " ", x)).strip() for x in (t[:1] + h1[:1]))
    except Exception as e: head = "ERR " + str(e)[:60]
    core = norm(re.sub(r"\(.*?\)", "", IX[r["slug"]]["name"]).replace("نظام", "", 1))[:14]
    res[url] = {"slug": r["slug"], "file": r["file"], "head": head[:220], "names_law": core in norm(text[:200000]), "chars": len(text.strip())}
    print(r["slug"], r["file"].split("/")[-1], res[url]["names_law"], res[url]["chars"], head[:110], flush=True)
json.dump(res, open(os.path.join(OUT, "_verify.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
