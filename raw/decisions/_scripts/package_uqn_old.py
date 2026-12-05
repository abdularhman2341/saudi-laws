"""Copy the Umm al-Qura old-site build into D:\\saudi-laws-data\\raw\\decisions\\uqn-old only:
json/<id>.json, raw/<id>.article.html for each kept item, and _fetch-index.jsonl (every fetched
page, news included: id, status, crumbs, title, date, sha256). Touches nothing else."""
import json, os, shutil
SRC = r"D:\qarina\data\saudi-laws\decisions"; DST = r"D:\saudi-laws-data\raw\decisions\uqn-old"
os.makedirs(os.path.join(DST, "json"), exist_ok=True); os.makedirs(os.path.join(DST, "raw"), exist_ok=True)
jd = os.path.join(SRC, "uqn-old", "json"); n = 0
for fn in sorted(os.listdir(jd)):
    shutil.copyfile(os.path.join(jd, fn), os.path.join(DST, "json", fn))
    d = json.load(open(os.path.join(jd, fn), encoding="utf-8"))
    shutil.copyfile(os.path.join(SRC, "uqn", d["raw"]["page"]), os.path.join(DST, "raw", fn[:-5] + ".article.html")); n += 1
keep = ("id", "url", "status", "sha256", "crumbs", "title", "date", "subtitle", "attachments", "chars")
with open(os.path.join(DST, "_fetch-index.jsonl"), "w", encoding="utf-8", newline="\n") as w:
    for l in open(os.path.join(SRC, "uqn", "_old", "index.jsonl"), encoding="utf-8"):
        r = json.loads(l); w.write(json.dumps({k: r[k] for k in keep if k in r}, ensure_ascii=False) + "\n")
print("uqn-old:", n)
