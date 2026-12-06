"""Per BOE law: the regulations and decisions held that name it, with the law articles they cite.
Regulations come from the data repo's raw/regulations/<issuer>/<id>.json (owned by the regulations
session since 2026-12-05; "parent" is the law slug); decisions from decisions/<issuer>/json.
"file" is relative to the data repo (raw/...). Writes inventory/law-links.json and
law-links-summary.tsv. Rerun after each new batch."""
import glob, json, os
D = r"D:\qarina\data\saudi-laws"; R = r"D:\saudi-laws-data"; OUT = os.path.join(D, "inventory")
IX = json.load(open(os.path.join(D, "boe-all", "_index.json"), encoding="utf-8"))
links = {k: {"name": v["name"], "status": v.get("status"), "regulations": [], "decisions": []} for k, v in IX.items()}
unlinked = 0
def add(rel, d, bucket, source):
    global unlinked
    main = d.get("law_slug") or d.get("parent")
    slugs = d.get("law_slugs") or ([main] if main else [])
    if not slugs: unlinked += 1; return
    for s in slugs:
        if s not in links: continue
        links[s][bucket].append({"source": source, "file": rel.replace(os.sep, "/"), "title": d.get("title"),
                                 "kind": d.get("kind") or d.get("category") or d.get("section"),
                                 "date": d.get("date_gregorian") or d.get("date"), "url": d.get("source_url"),
                                 "law_articles": d.get("law_articles") or d.get("cited_articles") or [],
                                 "flags": d.get("flags") or [], "primary": s == main})
for f in sorted(glob.glob(os.path.join(R, "raw", "regulations", "*", "*.json"))):
    if os.path.basename(os.path.dirname(f)).startswith("_"): continue
    add(os.path.relpath(f, R), json.load(open(f, encoding="utf-8")), "regulations", "regulations")
for iss in ("uqn", "hrsd", "mc", "moj", "uqn-old"):
    for f in sorted(glob.glob(os.path.join(D, "decisions", iss, "json", "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        kind = (d.get("kind") or d.get("category") or "") + " " + (d.get("title") or "")
        bucket = "regulations" if ("لائح" in kind or "قواعد" in kind or d.get("lawTypeId") == 1) and "نظام" not in (d.get("title") or "")[:5] else "decisions"
        add(os.path.join("raw", "decisions", iss, "json", os.path.basename(f)), d, bucket, iss)
json.dump(links, open(os.path.join(OUT, "law-links.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
with open(os.path.join(OUT, "law-links-summary.tsv"), "w", encoding="utf-8", newline="\n") as w:
    w.write("slug\tname\tstatus\tregulations\tdecisions\n")
    for k, v in sorted(links.items(), key=lambda x: -(len(x[1]["regulations"]) + len(x[1]["decisions"]))):
        w.write(f"{k}\t{v['name']}\t{v['status']}\t{len(v['regulations'])}\t{len(v['decisions'])}\n")
n = sum(1 for v in links.values() if v["regulations"] or v["decisions"])
print("laws with links:", n, "of", len(links), "| items without a law:", unlinked)
