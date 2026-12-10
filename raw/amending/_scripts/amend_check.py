"""Check each saved instrument against its own text: does the text name the amended law (share >= 60% of the
law title's distinctive words), and does it carry the instrument's number? Writes "check" into each json and
into _result.json. OCR often misreads digits, so a missing number alone is not a mismatch."""
import glob, json, os, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
AR = "٠١٢٣٤٥٦٧٨٩"; DIG = str.maketrans(AR, "0123456789")
STOP = {"نظام", "النظام", "لعام", "في", "من", "على", "الخاص", "الخاصه", "العامه", "العام", "المملكه", "العربيه", "السعوديه", "تنظيم"}
def norm(s):
    s = re.sub("[إأآ]", "ا", s or "").replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[ً-ْـ]", "", s).translate(DIG)
def words(s): return {w for w in re.findall(r"\w{3,}", norm(s)) if w not in STOP and not w.isdigit()}
res_p = os.path.join(ROOT, "_result.json"); res_all = json.load(open(res_p, encoding="utf-8")); res = res_all.get("instruments", res_all)
for src in ("boe", "uqn", "ncar"):
    for jp in glob.glob(os.path.join(ROOT, src, "*.json")):
        j = json.load(open(jp, encoding="utf-8")); t = norm(j.get("text") or "")
        law_hits = []
        for l in j["amends"]:
            w = words(l["title"]); law_hits.append(round(len(w & set(re.findall(r"\w{3,}", t))) / max(1, len(w)), 2))
        n = re.sub(r"\D", "", j["number"].translate(DIG))
        num = bool(re.search(r"(?<!\d)" + n + r"(?!\d)", t))
        ok = max(law_hits) >= 0.6
        j["check"] = {"law_title_words_in_text": law_hits, "number_in_text": num,
                      "verdict": "matches" if ok and num else ("likely (law named; number not read)" if ok else "doubtful")}
        json.dump(j, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        iid = os.path.basename(jp)[:-5]
        res[iid].setdefault("checks", {})[src] = j["check"]["verdict"]
json.dump(res_all, open(res_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
