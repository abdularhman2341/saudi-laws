"""Match the 240 laws without an implementing regulation to NCAR catalogue rows titled
"اللائحة التنفيذية ل<law>" (or "اللائحة التنظيمية/القواعد التنفيذية"). Writes _lists/ncar-matches.json:
[{parent, law_title, ncar: [{title, number, approve_date, is_valid, id}]}] sorted newest first."""
import json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
def norm(s):
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    s = re.sub(r"\(.*?\)", " ", s); s = re.sub(r"لعام\s*\d+\s*ه?ـ?|\d{4}\s*ه?ـ?", " ", s.translate(AR))
    s = re.sub(r"[^\w\s]", " ", s); return " ".join(s.split())
def core(t):
    t = norm(t)
    for p in ("نظام ", "تنظيم ", "قانون ", "الترتيبات التنظيميه ل", "النظام الاساس ل", "النظام الاساسي ل", "التنظيم الخاص ب"):
        if t.startswith(p): t = t[len(p):]
    return t.strip()
rows = json.load(open(os.path.join(ROOT, "_lists", "ncar-catalog.json"), encoding="utf-8"))["rows"]
regs = []
for r in rows:
    t = norm(r["title_ar"])
    m = re.match(r"^(اللائحه التنفيذيه|اللائحه التنظيميه|القواعد التنفيذيه|اللائحه)\s+(?:ل|الخاصه ب)(.*)$", t)
    if m and not t.startswith(("تعديل", "الغاء")):
        regs.append((core(m.group(2)), r))
laws = json.load(open(sys.argv[1], encoding="utf-8"))
out = []
for L in laws:
    if not L["needs_executive_regulation"]: continue
    c = core(L["title"])
    hits = [r for rc, r in regs if rc == c or rc == "نظام " + c or rc.startswith(c + " ") and len(rc) - len(c) < 12]
    hits.sort(key=lambda r: r.get("approve_date", "").translate(AR), reverse=True)
    out.append({"parent": L["slug"], "law_title": L["title"], "ncar": [
        {"title": r["title_ar"], "number": r.get("number"), "approve_date": r.get("approve_date", "").translate(AR),
         "is_valid": r.get("is_valid"), "approve": (r.get("Approves") or [{}])[0].get("name_ar"), "id": r["id"]} for r in hits]})
json.dump(out, open(os.path.join(ROOT, "_lists", "ncar-matches.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("laws", len(out), "with ncar match", sum(1 for o in out if o["ncar"]))
