"""Step 2: classify the 5,013 unlinked delegations (data/_pending/delegation-targets.json on main) and link
what can be linked to documents we hold.
  named   : the sentence names an instrument (decision/decree/order number + date). Matched against
            raw/decisions/*/json and raw/regulations/*/*.json by number and Hijri year -> "linked" or "named_not_held".
  generic : "بقرار من الوزير", "تحدده اللائحة" ... with no instrument named. If the law's implementing regulation
            (or rules) is held, the delegation is "filled_by_regulation_candidate" (a person checks the article);
            otherwise "pending".
Output: raw/regulations/_lists/delegations-resolved.json + counts on stdout.
Usage: PY resolve_delegations.py <path to delegation-targets.json>"""
import glob, json, os, re, sys, collections
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.dirname(ROOT)
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
NAMED = re.compile(r"(قرار\s+مجلس\s+الوزراء|المرسوم\s+الملكي|مرسوم\s+ملكي|الأمر\s+الملكي|أمر\s+ملكي|القرار\s+الوزاري|قرار\s+(?:معالي\s+)?(?:الوزير|وزير\s+\S+)|قرار\s+مجلس\s+(?:إدارة\s+)?\S+)\s*(?:ذي|ذو)?\s*(?:الرقم|رقم)?\s*\(?\s*([م/أ\s\d]+?)\s*\)?\s*(?:و?تاريخ|بتاريخ)\s*(\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4}|\d{4}\s*/\s*\d{1,2}\s*/\s*\d{1,2})")

def norm_num(s): return re.sub(r"[^\d]", "", s.translate(AR))
def year(s):
    s = s.translate(AR); m = re.findall(r"\d{4}", s); return m[0] if m else None

def held_docs():
    docs = []
    for f in glob.glob(os.path.join(RAW, "decisions", "*", "json", "*.json")):
        j = json.load(open(f, encoding="utf-8"))
        docs.append({"path": os.path.relpath(f, RAW).replace("\\", "/"), "parent": j.get("law_slug"),
                     "number": norm_num(str(j.get("number") or "")), "year": year(str(j.get("instrument_date_hijri") or j.get("date_hijri") or "")),
                     "title": j.get("title", ""), "kind": "decision"})
    for f in glob.glob(os.path.join(ROOT, "*", "*.json")):
        if os.path.basename(os.path.dirname(f)).startswith("_"): continue
        j = json.load(open(f, encoding="utf-8"))
        docs.append({"path": os.path.relpath(f, RAW).replace("\\", "/"), "parent": j.get("parent"),
                     "number": norm_num(str(j.get("number") or "")), "year": year(str(j.get("date") or "")),
                     "title": j.get("title", ""), "kind": j.get("kind")})
    for f in glob.glob(os.path.join(ROOT, "_lists", "existing.*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                e = json.loads(line); docs.append({"path": e.get("path"), "parent": e.get("parent"), "number": "", "year": None,
                                                   "title": e.get("title", ""), "kind": e.get("kind")})
    return docs

def main(src):
    laws = json.load(open(src, encoding="utf-8"))
    docs = held_docs()
    by_num = collections.defaultdict(list)
    for d in docs:
        if d["number"]: by_num[(d["number"], d["year"])].append(d)
    regs = collections.defaultdict(list)
    for d in docs:
        if d["parent"] and (d["kind"] in ("executive_regulation", "rules") or "لائح" in d["title"]):
            regs[d["parent"]].append(d["path"])
    out, c = [], collections.Counter()
    for law in laws:
        for i, u in enumerate(law["unlinked_delegations"]):
            rec = {"parent": law["slug"], "idx": i, "article": u["article"], "delegate": u["delegate"],
                   "instrument": u["instrument"]}
            m = NAMED.search(u["sentence"])
            if m:
                num, yr = norm_num(m.group(2)), year(m.group(3))
                rec["named"] = {"instrument": m.group(1), "number": m.group(2).strip(), "date": m.group(3).replace(" ", "")}
                hit = by_num.get((num, yr))
                if hit:
                    rec["status"], rec["linked"] = "linked", [h["path"] for h in hit]
                else:
                    rec["status"] = "named_not_held"
            elif regs.get(law["slug"]):
                rec["status"], rec["candidates"] = "filled_by_regulation_candidate", regs[law["slug"]]
            else:
                rec["status"] = "pending"
            c[rec["status"]] += 1; out.append(rec)
    json.dump(out, open(os.path.join(ROOT, "_lists", "delegations-resolved.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(dict(c), "total", len(out))

if __name__ == "__main__":
    main(sys.argv[1])
