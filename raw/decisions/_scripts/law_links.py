"""Per BOE law: the regulations and decisions we hold that name it (law_slug / law_slugs), with
the law articles they cite. Writes inventory/law-links.json and law-links-summary.tsv.
Rerun after each new batch of decisions or regulations."""
import glob, json, os
D = r"D:\qarina\data\saudi-laws"; OUT = os.path.join(D, "inventory")
IX = json.load(open(os.path.join(D, "boe-all", "_index.json"), encoding="utf-8"))
links = {k: {"name": v["name"], "status": v.get("status"), "regulations": [], "decisions": []} for k, v in IX.items()}
unlinked = 0
def add(path, d, bucket, source):
    global unlinked
    slugs = d.get("law_slugs") or ([d["law_slug"]] if d.get("law_slug") else [])
    if not slugs: unlinked += 1; return
    for s in slugs:
        if s not in links: continue
        links[s][bucket].append({"source": source, "file": os.path.relpath(path, D), "title": d.get("title"),
                                 "kind": d.get("kind") or d.get("category") or d.get("section"),
                                 "date": d.get("date_gregorian"), "url": d.get("source_url"),
                                 "law_articles": d.get("law_articles") or [], "primary": s == d.get("law_slug")})
for f in sorted(glob.glob(os.path.join(D, "regulations", "json", "*.json"))):
    d = json.load(open(f, encoding="utf-8")); add(f, d, "regulations", "regulations")
for iss in ("uqn", "hrsd", "mc", "moj", "uqn-old"):
    for f in sorted(glob.glob(os.path.join(D, "decisions", iss, "json", "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        kind = (d.get("kind") or d.get("category") or "") + " " + (d.get("title") or "")
        bucket = "regulations" if ("لائح" in kind or "قواعد" in kind or d.get("lawTypeId") == 1) and "نظام" not in (d.get("title") or "")[:5] else "decisions"
        add(f, d, bucket, iss)
json.dump(links, open(os.path.join(OUT, "law-links.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
with open(os.path.join(OUT, "law-links-summary.tsv"), "w", encoding="utf-8", newline="\n") as w:
    w.write("slug\tname\tstatus\tregulations\tdecisions\n")
    for k, v in sorted(links.items(), key=lambda x: -(len(x[1]["regulations"]) + len(x[1]["decisions"]))):
        w.write(f"{k}\t{v['name']}\t{v['status']}\t{len(v['regulations'])}\t{len(v['decisions'])}\n")
n = sum(1 for v in links.values() if v["regulations"] or v["decisions"])
print("laws with links:", n, "of", len(links), "| items without a law:", unlinked)
