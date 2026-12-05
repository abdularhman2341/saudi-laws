"""Build one JSON per decision under D:\\qarina\\data\\saudi-laws\\decisions\\<issuer>\\json\\."""
import hashlib, html, json, os, re, sys
ROOT = r"D:\qarina\data\saudi-laws\decisions"
BOE = json.load(open(r"D:\qarina\data\saudi-laws\boe-all\_index.json", encoding="utf-8"))
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
def norm(s): return re.sub(r"[ًٌٍَُِّْـ\s]", "", s).replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
LAWS = sorted(((norm(v["name"]), k, v["status"]) for k, v in BOE.items() if v["name"].startswith("نظام")), key=lambda x: -len(x[0]))
def law_slugs(text):
    t = norm(text); found = []
    for n, k, st in LAWS:
        if n in t and not any(n in norm(BOE[f]["name"]) and n != norm(BOE[f]["name"]) for f in found):
            found.append(k)
    # prefer in-force when two share a name
    out = []
    for k in found:
        same = [x for x in found if norm(BOE[x]["name"]) == norm(BOE[k]["name"])]
        if len(same) > 1 and BOE[k]["status"] != "ساري": continue
        if k not in out: out.append(k)
    return out
ART = re.compile(r"(?:المادة|المواد)\s*\(?([^()،.\n]{1,60}?)\)?\s+من\s+(?:ال)?(نظام\s+[^،.\n(]{3,60})")
def law_articles(text):
    out = []
    for m in ART.finditer(text):
        s = law_slugs(m.group(2)); out.append({"article": m.group(1).strip(), "law": m.group(2).strip()[:60], "law_slug": s[0] if s else None})
    return out
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
def htext(fragment):
    fragment = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</tr>|</h\d>", "\n", fragment)
    t = html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\u200f", "").replace("\xa0", " ")
    return "\n".join(l.strip() for l in t.split("\n") if l.strip())
HM = {"محرم":1,"صفر":2,"ربيع الأول":3,"ربيع الاول":3,"ربيع الآخر":4,"ربيع الثاني":4,"جمادى الأولى":5,"جمادى الأول":5,"جمادى الآخرة":6,"جمادى الثانية":6,"رجب":7,"شعبان":8,"رمضان":9,"شوال":10,"ذو القعدة":11,"ذو الحجة":12}
GM = {"يناير":1,"فبراير":2,"مارس":3,"ابريل":4,"أبريل":4,"مايو":5,"يونيو":6,"يوليو":7,"اغسطس":8,"أغسطس":8,"سبتمبر":9,"اكتوبر":10,"أكتوبر":10,"نوفمبر":11,"ديسمبر":12}
def articles_of(text):
    parts = re.split(r"\n(?=(?:المادة|مادة)\s+[^\n]{1,40}\n|(?:المادة|مادة)\s*[^\n:]{1,30}:)", "\n" + text)
    arts = []
    for p in parts[1:]:
        p = p.strip(); first, _, rest = p.partition("\n")
        arts.append({"num": len(arts) + 1, "label": first.strip()[:80], "text": rest.strip() or first})
    return arts if len(arts) >= 2 else None
def write(issuer, key, rec):
    d = os.path.join(ROOT, issuer, "json"); os.makedirs(d, exist_ok=True)
    json.dump(rec, open(os.path.join(d, f"{key}.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)

def hrsd():
    tlp = os.path.join(ROOT, "hrsd", "_pages", "textlayer.json"); TL = json.load(open(tlp)) if os.path.exists(tlp) else {}
    ptp = os.path.join(ROOT, "hrsd", "_pages", "pdftext.json"); PT = json.load(open(ptp, encoding="utf-8")) if os.path.exists(ptp) else {}
    base = os.path.join(ROOT, "hrsd"); done = json.load(open(os.path.join(base, "_pages", "fetched.json"), encoding="utf-8")); n = 0
    for path, r in done.items():
        if not r["status"].startswith("200"): continue
        p = os.path.join(base, r["dir"], "page.html"); s = open(p, encoding="utf-8").read()
        title = html.unescape(re.findall(r"<title>(.*?)</title>", s, re.S)[0]).replace("| HRSD", "").split(" | وزارة")[0].strip()
        fields = {}
        for m in re.finditer(r'field__label">(.*?)</div>\s*<div[^>]*field__item[^>]*>(.*?)</div>', s, re.S):
            fields.setdefault(m.group(1).strip(), htext(m.group(2)))
        b = re.sub(r"<script.*?</script>|<style.*?</style>", "", s, flags=re.S)
        i = b.find("<h1"); body = htext(b[i:i + 60000]) if i >= 0 else ""
        summary = body.split("\n", 1)[1].split("\n" + title.split()[0])[0].strip() if "\n" in body else ""
        pub = fields.get("تاريخ النشر", "")
        mh = re.match(r"(\d+)-(.+?)-(\d{4})-(\d+)-(.+?)-(\d{4})", pub.replace("\n", ""))
        dh = dg = None
        if mh:
            dh = f"{mh.group(3)}/{HM.get(mh.group(2).strip(), 0):02d}/{int(mh.group(1)):02d}"; dg = f"{mh.group(6)}-{GM.get(mh.group(5).strip(), 0):02d}-{int(mh.group(4)):02d}"
        num = re.findall(r"\d{3,7}", (body.split("\n")[0] + " " + title).translate(AR))
        files = [f for f in r["files"] if f.get("sha256")]
        rec = {"title": title, "issuer": "وزارة الموارد البشرية والتنمية الاجتماعية", "section": r["section"],
               "number": num[0] if num and r["section"] == "decision" else None, "date_hijri": dh, "date_gregorian": dg, "date_kind": "publication on hrsd.gov.sa",
               "source_url": r["url"], "sha256": r.get("page_sha256"), "raw": {"page": f"{r['dir']}/page.html", "files": [{"file": f"{r['dir']}/{f['file']}", "url": f["url"], "sha256": f["sha256"], "bytes": f["bytes"], "text_layer_chars": TL.get(f"{r['dir']}/{f['file']}")} for f in files]},
               "law_slug": (law_slugs(title + "\n" + summary) or ["labor-law"] if r["section"] in ("decision", "violations", "procedure") else law_slugs(title + "\n" + summary) or [None])[0],
               "law_slug_basis": "named in title/summary" if law_slugs(title + "\n" + summary) else ("default: HRSD labor-sector page" if r["section"] in ("decision", "violations", "procedure") else None),
               "law_articles": law_articles(summary), "articles": None, "text": summary or None,
               "text_kind": "page summary (the instrument itself is the attached PDF; see text_layer_chars: 0 means scanned)",
               "summary": summary or None, "fields": fields}
        pdf_texts = []
        for f in files:
            rel = f"{r['dir']}/{f['file']}"; info = PT.get(rel)
            if info and not info["low_quality"]:
                pdf_texts.append((rel, info, re.sub(r"\)(\S{1,20})\(", r"(\1)", open(os.path.join(base, rel[:-4] + ".txt"), encoding="utf-8").read())))
        if pdf_texts:
            full = "\n\n".join(t for _, _, t in pdf_texts)
            rec["text_kind"] = "pdf text layer"
            rec["pdf_text"] = [{"file": rel, "reader": info["reader"], "word_score": info["scores"][info["reader"]], "chars": len(t)} for rel, info, t in pdf_texts]
            arts = articles_of(full)
            if arts: rec["articles"], rec["text"] = arts, None
            else: rec["text"] = full
            rec["law_articles"] = law_articles(full[:6000]) or rec["law_articles"]
        elif files:
            rec["ocr_pending"] = True
            rec["ocr_reason"] = "scanned (no text layer)" if all((TL.get(f"{r['dir']}/{f['file']}") or 0) <= 200 for f in files) else "text layer unreadable (broken font map)"
        write("hrsd", r["dir"], rec); n += 1
    return n

def uqn_rec(p, raw_page, url):
    s = open(p, encoding="utf-8").read()
    h1 = re.findall(r'<h1 class="article-title">(.*?)</h1>', s, re.S)
    if not h1: return None
    crumbs = re.findall(r'breadcrumbs-section" title="([^"]*)"', s)
    date = re.findall(r'date-item">\s*<span>\s*([^<]*)', s)
    sub = re.findall(r'article-subtitle">(.*?)</p>', s, re.S)
    i = s.find('id="article-content"'); j = s.find("</article>", i)
    body = htext(s[s.find(">", i) + 1:j]) if i >= 0 else ""
    att = re.findall(r'(?:href|src)="(https://www\.uqn\.gov\.sa/cdn/\?url=[^"]+)"', s[i:j] if i >= 0 else "")
    subtitle = htext(sub[0]) if sub else ""
    dh = dg = None
    if date:
        m = re.match(r"\s*(\d{4})-(\d+)-(\d+)\s+الموافق\s+(\d+)-(\d+)-(\d{4})", date[0])
        if m: dh = f"{m.group(1)}/{int(m.group(2)):02d}/{int(m.group(3)):02d}"; dg = f"{m.group(6)}-{int(m.group(5)):02d}-{int(m.group(4)):02d}"
    m = re.search(r"^(.*?)\s+رقم\s*\(?\s*([^)\s]+)\s*\)?\s*(?:و?تاريخ|في)\s*([0-9/‏ ]+)", (subtitle or htext(h1[0])).translate(AR))
    title = htext(h1[0]); cat = crumbs[-1] if crumbs else None
    ls = law_slugs(title + chr(10) + body[:3000])
    return {"title": title, "issuer": m.group(1).strip() if m else None, "instrument": subtitle or None, "category": cat, "crumbs": crumbs,
            "number": m.group(2) if m else None, "date_hijri": dh, "date_gregorian": dg, "date_kind": "gazette publication",
            "instrument_date_hijri": re.sub(r"[^0-9/]", "", m.group(3)) if m else None,
            "source_url": url, "sha256": sha(p), "raw": {"page": raw_page, "attachments": att},
            "law_slug": ls[0] if ls else None, "law_slugs": ls, "law_articles": law_articles(body), "articles": articles_of(body), "text": body or None}

def uqn():
    base = os.path.join(ROOT, "uqn"); n = 0; cats = {}
    for fn in sorted(os.listdir(os.path.join(base, "_pages", "pages"))):
        id_ = fn[:-5]
        if not id_.isdigit(): continue
        rec = uqn_rec(os.path.join(base, "_pages", "pages", fn), f"_pages/pages/{fn}", f"https://www.uqn.gov.sa/decisions-and-regulations/{id_}")
        if not rec: continue
        rec.pop("crumbs"); cats[rec["category"]] = cats.get(rec["category"], 0) + 1
        write("uqn", id_, rec); n += 1
    return n, cats

LEGAL_CRUMBS = ("قرارات وأنظمة",)
LEGAL_NEWS = ("أوامر ملكية",)
def uqn_old():
    """Old-site items (details?p=<id>): keep the decisions-and-regulations section and royal orders."""
    base = os.path.join(ROOT, "uqn", "_old"); n = 0; cats = {}; skipped = 0
    for fn in sorted(os.listdir(os.path.join(base, "pages"))):
        id_ = fn.split(".")[0]
        p = os.path.join(base, "pages", fn); s = open(p, encoding="utf-8").read()
        crumbs = re.findall(r'breadcrumbs-section" title="([^"]*)"', s)
        if not crumbs or not (crumbs[0] in LEGAL_CRUMBS or crumbs[-1] in LEGAL_NEWS): skipped += 1; continue
        rec = uqn_rec(p, f"_old/pages/{fn}", f"https://www.uqn.gov.sa/details?p={id_}")
        if not rec: skipped += 1; continue
        k = " > ".join(rec["crumbs"]); cats[k] = cats.get(k, 0) + 1
        write("uqn-old", id_, rec); n += 1
    return n, skipped, cats

def mc():
    base = os.path.join(ROOT, "mc"); n = 0
    TITLES = {}
    for line in open(os.path.join(base, "_pages", "list.tsv"), encoding="utf-8"):
        a, b = line.rstrip("\n").split("\t"); TITLES[a] = b
    for line in open(os.path.join(base, "_pages", "list.tsv"), encoding="utf-8"):
        id_, t = line.rstrip("\n").split("\t"); p = os.path.join(base, "_pages", "pages", f"{id_}.html")
        if not os.path.exists(p): continue
        s = open(p, encoding="utf-8").read(); m = re.search(r"window\.RDV2_CONFIG\s*=\s*", s)
        if not m: continue
        dec = json.JSONDecoder(); cfg, _ = dec.raw_decode(s[m.end():].replace("lawData:", '"lawData":', 1)) if False else (None, 0)
        k = s.find("lawData", m.end()); k = s.find("{", k); law, _ = dec.raw_decode(s[k:])
        v = law.get("value", law); arts = []; nver = 1
        if isinstance(v, list):
            nver = len(v); v = next((x for x in v if x.get("isLastVersion")), v[0])
        def walk(o):
            if isinstance(o, dict):
                if "articleContent" in o and isinstance(o["articleContent"], dict):
                    arts.append({"num": len(arts) + 1, "label": (o.get("displayNameAr") or "").strip(), "text": htext(o["articleContent"].get("arabicText") or "")})
                    return
                for x in o.values(): walk(x)
            elif isinstance(o, list):
                for x in o: walk(x)
        walk(v.get("parts") or v.get("articles") or [])
        name = v.get("nameAr") or t
        if v.get("lawTypeId") == 2 or name.startswith("نظام"): kind = "law"
        else: kind = "regulation"
        rel = TITLES.get(v.get("relatedLawId") or "", "")
        ls = law_slugs(rel) or law_slugs(name)
        rec = {"title": name, "issuer": "وزارة التجارة", "related_mc_law": rel or None, "kind": kind, "lawTypeId": v.get("lawTypeId"), "number": None,
               "date_hijri": None, "date_gregorian": "-".join(reversed((v.get("issueDate") or " ").split()[-1].split("/"))) if v.get("issueDate") else None, "date_kind": "issueDate on mc.gov.sa",
               "source_url": f"https://mc.gov.sa/ar/Regulations/pages/details.aspx?lawId={id_}", "sha256": sha(p), "raw": {"page": f"_pages/pages/{id_}.html"},
               "law_slug": ls[0] if ls else None, "law_articles": [], "articles": arts or None, "text": None, "isLastVersion": v.get("isLastVersion"), "versions_on_page": nver}
        write("mc", id_, rec); n += 1
    return n

def moj():
    d = json.load(open(r"D:\qarina\data\saudi-laws\qadha\qadha-lawyers-law-with-regulations.json", encoding="utf-8")); n = 0; seen = set()
    for a in d["articles"]:
        for it in a.get("regulation_items", []):
            if it["kind"] != "circular" or it["heading"] in seen: continue
            seen.add(it["heading"]); h = it["heading"].translate(AR)
            m = re.search(r"\((\d+)\)\s*وتاريخ\s*([\d/]+)", h)
            rec = {"title": it["heading"], "issuer": "وزير العدل", "number": m.group(1) if m else None, "date_hijri": m.group(2) if m else None, "date_gregorian": None,
                   "source_url": d["meta"]["source_url"], "source": "Qadha edition of the Lawyers Law, " + d["meta"]["edition_date"] + ", page " + str(it["page"]),
                   "sha256": d["meta"]["sha256"], "law_slug": "lawyers-law", "law_articles": law_articles(it["text"]) or [{"article": a.get("law_article_heading"), "law": "نظام المحاماة", "law_slug": "lawyers-law"}],
                   "articles": None, "text": it["text"]}
            write("moj", f"decision-{rec['number'] or len(seen)}", rec); n += 1
    return n

if __name__ == "__main__":
    for f in sys.argv[1:]: print(f, globals()[f]())
