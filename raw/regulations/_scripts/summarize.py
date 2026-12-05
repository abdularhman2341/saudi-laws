"""Per-law status for the 240 laws without an implementing regulation, the merged not-found list, and counts.
Out: _lists/regulation-status.json, _lists/not-found.json, _counts.json."""
import glob, json, os, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
laws = [l for l in json.load(open(os.path.join(ROOT, "_lists", "delegation-targets.json"), encoding="utf-8")) if l["needs_executive_regulation"]]
docs = collections.defaultdict(list)
for f in glob.glob(os.path.join(ROOT, "*", "*.json")):
    d = os.path.basename(os.path.dirname(f))
    if d.startswith("_"): continue
    j = json.load(open(f, encoding="utf-8"))
    docs[j.get("parent")].append({"path": f"{d}/{os.path.basename(f)}", "kind": j.get("kind"), "title": j.get("title"),
                                  "flags": j.get("flags") or [], "text_kind": j.get("text_kind")})
existing = collections.defaultdict(list)
for f in glob.glob(os.path.join(ROOT, "_lists", "existing.*.jsonl")):
    for line in open(f, encoding="utf-8"):
        if line.strip():
            e = json.loads(line); existing[e["parent"]].append(e["path"])
nf = {}
for f in glob.glob(os.path.join(ROOT, "_lists", "not-found.*.json")):
    for e in json.load(open(f, encoding="utf-8")):
        nf.setdefault(e["parent"], e)
status, counts, merged = [], collections.Counter(), []
for L in laws:
    s = L["slug"]
    regs = [d for d in docs.get(s, []) if d["kind"] in ("executive_regulation", "rules") and not any("draft" in x for x in d["flags"])]
    drafts = [d for d in docs.get(s, []) if any("draft" in x for x in d["flags"])]
    if regs: st = "found"
    elif existing.get(s): st = "already_held"
    elif drafts: st = "draft_only"
    else: st = "not_found"
    counts[st] += 1
    rec = {"parent": s, "title": L["title"], "status": st, "documents": [d["path"] for d in regs or drafts], "held": existing.get(s, [])}
    if st in ("not_found", "draft_only"):
        e = nf.get(s, {"searched": [], "reason": None}); rec["searched"] = e.get("searched"); rec["reason"] = e.get("reason")
        merged.append({"parent": s, "title": L["title"], "kind": "executive_regulation", "searched": e.get("searched"),
                       "reason": e.get("reason") or ("only a draft found" if st == "draft_only" else None)})
    status.append(rec)
json.dump(status, open(os.path.join(ROOT, "_lists", "regulation-status.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(merged, open(os.path.join(ROOT, "_lists", "not-found.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
res = json.load(open(os.path.join(ROOT, "_lists", "delegations-resolved.json"), encoding="utf-8"))
kinds = collections.Counter(); tk = collections.Counter(); by_iss = collections.Counter()
for lst in docs.values():
    for d in lst: kinds[d["kind"]] += 1; tk[(d["text_kind"] or "").split(" (")[0]] += 1; by_iss[d["path"].split("/")[0]] += 1
out = {"laws_needing_regulation": len(laws), "regulation_status": dict(counts),
       "documents": sum(kinds.values()), "documents_by_kind": dict(kinds), "documents_by_text_kind": dict(tk),
       "documents_by_issuer": dict(by_iss.most_common()),
       "delegations": len(res), "delegations_by_status": dict(collections.Counter(r["status"] for r in res))}
json.dump(out, open(os.path.join(ROOT, "_counts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1))
