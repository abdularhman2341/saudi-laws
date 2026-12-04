import json, glob, os, re, unicodedata, sys
BOE = r"D:\qarina\data\saudi-laws\boe-all"
def norm(s):
    s = re.sub(r"[ً-ٰٟـ]", "", s); s = re.sub(r"[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return re.sub(r"[0-9٠-٩]", "", "".join(c for c in s if not unicodedata.category(c).startswith(("P", "Z", "S", "C"))))
def sh(s, k=6): return {s[i:i+k] for i in range(0, max(1, len(s)-k+1))}
boe = {}
for f in glob.glob(os.path.join(BOE, "boe-*.json")):
    d = json.load(open(f, encoding="utf-8")); slug = os.path.basename(f)[4:-5]
    arts = d["articles"]
    boe[slug] = (d["meta"].get("title") or d["meta"].get("name"), arts, sh(norm(" ".join(a["text"] for a in arts[:4]))))
def groups(d):
    g = []
    for a in d["articles"]:
        if not g or re.match(r"المادة\s+الأولى\s*$", a["law_article_heading"]): g.append([])
        g[-1].append(a)
    return g
out = {}
for f in sorted(glob.glob(sys.argv[1] + "/*.json")):
    ed = os.path.basename(f)[:-5]; d = json.load(open(f, encoding="utf-8")); res = []
    for gi, g in enumerate(groups(d)):
        q = sh(norm(" ".join(a["law_text"] for a in g[:4])))
        best = sorted(((len(q & v[2]) / max(1, len(q | v[2])), s) for s, v in boe.items()), reverse=True)[:2]
        res.append({"group": gi, "first_page": g[0]["page"], "articles": len(g), "best": best[0][1], "score": round(best[0][0], 3),
                    "boe_title": boe[best[0][1]][0], "boe_articles": len(boe[best[0][1]][1]), "runner_up": [best[1][1], round(best[1][0], 3)]})
    out[ed] = res
    for r in res: print(ed[6:40], r["group"], r["articles"], r["first_page"], "->", r["best"], r["score"], r["boe_articles"], r["runner_up"])
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
