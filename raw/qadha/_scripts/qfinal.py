"""Final Qadha JSON + BOE comparison + _map.json for every edition."""
import json, glob, os, re, hashlib, unicodedata, difflib, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scripts.statutes.boe_to_yaml import parse_title
S = os.path.dirname(os.path.abspath(__file__)); Q = r"D:\qarina\data\saudi-laws\qadha"; BOE = r"D:\qarina\data\saudi-laws\boe-all"
PAGES = os.path.join(Q, "_pages")
books = {l.split("\t")[1]: (l.split("\t")[0], l.split("\t")[2].strip()) for l in open(os.path.join(PAGES, "downloaded.tsv"), encoding="utf-8")}
books["qadha-lawyers-law-with-regulations"] = ("339", "https://qadha.org.sa/files/shares/نظام المحاماة ولوائحه التنفيذية.pdf")
dl = json.load(open(os.path.join(PAGES, "downloadable.json"), encoding="utf-8"))
match = json.load(open(os.path.join(S, "qmatch.json"), encoding="utf-8"))
MANUAL = {("qadha-white-land-and-vacant-property-fees-law", 0): "white-land-and-vacant-property-fees-law",
          ("qadha-white-land-and-vacant-property-fees-law", 1): "white-land-and-vacant-property-fees-law",
          ("qadha-zakat-vat-real-estate-transaction-tax-laws", 7): "white-land-and-vacant-property-fees-law"}
def norm(s):
    s = re.sub(r"[ً-ٰٟـ]", "", s); s = re.sub(r"[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return re.sub(r"[0-9٠-٩]", "", "".join(c for c in s if not unicodedata.category(c).startswith(("P", "Z", "S", "C"))))
def replacement(note):
    m = re.search(r"(?:لتكون|ليكون|لتكونا)\s+بالنص\s+الآتي\s*:?(.*)$", note, re.S); return m.group(1) if m else None
def number(title):
    t = re.sub(r"[()]", " ", title).strip().rstrip(":").strip()
    try: return parse_title(t if t.startswith("المادة") else "المادة " + t).number
    except Exception: return None
def edition_date(dump):
    L = json.load(open(dump, encoding="utf-8"))
    for l in L:
        if l["p"] <= 10:
            m = re.search(r"(?:محدث\w*|تحديث)\D{0,20}(1[34]\d\d/\d{1,2}/\d{1,2})", l["t"])
            if m: return m.group(1) + "هـ"
    for l in L:
        if l["p"] <= 8:
            m = re.fullmatch(r"\s*(14\d\d/\d{1,2}/\d{1,2})\s*هـ?\s*", l["t"])
            if m: return m.group(1) + "هـ"
    MON = r"(?:محرم|صفر|ربيع الأول|ربيع الآخر|ربيع الثاني|جمادى الأولى|جمادى الآخرة|جمادى الثانية|رجب|شعبان|رمضان|شو+ّ?ال|ذو القعدة|ذو الحجة)"
    for l in L:
        if l["p"] <= 8:
            m = re.search(r"(\d{1,2}\s+" + MON + r"\s+14\d\d)\s*هـ", l["t"])
            if m: return m.group(1) + "هـ (date of the editor's introduction)"
    return None
summary = {}
for f in sorted(glob.glob(os.path.join(S, "qx", "*.json"))):
    ed = os.path.basename(f)[:-5]; d = json.load(open(f, encoding="utf-8"))
    bid, url = books[ed]; pdf = os.path.join(Q, ed + ".pdf"); raw = open(pdf, "rb").read()
    arts = d["articles"]; starts = [i for i, a in enumerate(arts) if i == 0 or re.match(r"المادة\s+الأولى\s*$", a["law_article_heading"])]
    groups = []
    for gi, g in enumerate(match[ed]):
        lo, hi = starts[gi], (starts[gi + 1] if gi + 1 < len(starts) else len(arts))
        slug = MANUAL.get((ed, gi)) or (g["best"] if g["score"] >= 0.5 else None)
        for a in arts[lo:hi]: a["group"] = gi; a["boe_slug"] = slug
        rec = {"group": gi, "first_page": g["first_page"], "articles": hi - lo, "boe_slug": slug, "match_score": g["score"]}
        if slug:
            b = json.load(open(os.path.join(BOE, f"boe-{slug}.json"), encoding="utf-8"))
            bymap = {}
            for k, ba in enumerate(b["articles"]):
                bymap.setdefault(number(ba["title"]) or f"#{k}", ba)
            rows, counts = [], {}
            for k, a in enumerate(arts[lo:hi]):
                n = number(a["law_article_heading"]); ba = bymap.get(n)
                if ba is None and len(b["articles"]) == hi - lo: ba = b["articles"][k]
                if ba is None: v = "no BOE article with this number"
                else:
                    qn, notes = norm(a["law_text"]), ba.get("amendments", [])
                    latest = next((replacement(x) for x in reversed(notes) if replacement(x)), None)
                    repealed = any(re.search(r"أُ?لغيت|إلغاء", x) for x in notes[-1:])
                    if qn == norm(ba["text"]): v = "same as BOE text" + (" (BOE has amendment notes)" if notes else "")
                    elif latest and qn == norm(latest): v = "same as BOE latest amendment (full text)"
                    elif repealed and len(qn) < 30: v = "repealed in both"
                    else:
                        r = difflib.SequenceMatcher(None, qn, norm(latest or ba["text"]), autojunk=False).ratio()
                        v = f"differs (ratio {r:.2f}; BOE notes {len(notes)})"
                key = v.split(" (")[0]; counts[key] = counts.get(key, 0) + 1
                rows.append({"qadha": a["law_article_heading"], "number": n, "verdict": v})
            lag = [r for r in rows if r["verdict"].startswith("same as BOE text (BOE has")]
            # articles BOE amended with a full replacement text that Qadha still prints in the old wording
            older = []
            for r in rows:
                ba = bymap.get(r["number"])
                if ba and r["verdict"].startswith("same as BOE text") and any(replacement(x) for x in ba.get("amendments", [])):
                    older.append(r["qadha"])
            rec.update({"boe_title": b["meta"].get("name"), "boe_issued": b["meta"].get("issued"), "boe_status": b["meta"].get("status"),
                        "boe_articles": len(b["articles"]), "boe_latest_amendment": b["meta"].get("latest_amendment"),
                        "verdicts": counts, "older_than_boe_articles": older,
                        "includes_latest_boe_amendment": (not older) if b["meta"].get("latest_amendment") else None})
            json.dump(rows, open(os.path.join(Q, f"{ed}.vs-boe.g{gi}.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        else:
            a0 = arts[lo]; rec["note"] = "no BOE match: " + (a0.get("caption") or "") + " | " + a0["law_text"][:90].replace("\n", " ")
        groups.append(rec)
    meta = {"title": dl.get(bid), "publisher": "الجمعية العلمية القضائية السعودية (قضاء)", "qadha_book_id": bid,
            "book_page": f"https://qadha.org.sa/ar/books/{bid}", "edition_date": edition_date(os.path.join(S, "dumps", ed + ".json")),
            "source_url": url, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
            "extracted_with": "scripts/statutes/actualtext_reader.py glyph reader (pdfminer.six) + qx.py role detection", **d["meta"],
            "groups": groups}
    out = {"meta": meta, "articles": arts}
    json.dump(out, open(os.path.join(Q, ed + ".json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    summary[ed + ".pdf"] = {"title": meta["title"], "edition_date": meta["edition_date"], "sha256": meta["sha256"], "counts": meta["counts"], "groups": groups}
json.dump(summary, open(os.path.join(Q, "_map.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
for k, v in summary.items():
    print(k[6:45], v["edition_date"], v["counts"]["law_articles"])
    for g in v["groups"]:
        print("   ", g["group"], g["articles"], g["boe_slug"], g.get("verdicts"), "older:", len(g.get("older_than_boe_articles", [])), g.get("includes_latest_boe_amendment"))
