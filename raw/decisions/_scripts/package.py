"""Copy decisions into D:\saudi-laws-data\raw\decisions: every JSON, plus compact raw evidence.
uqn: the <article> element of each page (full page sha256 is in the JSON); mc: the lawData JSON;
hrsd: page.html; PDFs stay local (D:\qarina\data\saudi-laws\decisions\hrsd), listed with sha256."""
import hashlib, json, os, re, shutil
SRC = r"D:\qarina\data\saudi-laws\decisions"; DST = r"D:\saudi-laws-data\raw\decisions"
counts = {}
for issuer in ("hrsd", "mc", "uqn", "moj"):
    jd = os.path.join(SRC, issuer, "json")
    if not os.path.isdir(jd): continue
    out = os.path.join(DST, issuer); os.makedirs(os.path.join(out, "json"), exist_ok=True); os.makedirs(os.path.join(out, "raw"), exist_ok=True)
    n = 0
    for fn in sorted(os.listdir(jd)):
        shutil.copyfile(os.path.join(jd, fn), os.path.join(out, "json", fn)); n += 1
        d = json.load(open(os.path.join(jd, fn), encoding="utf-8")); key = fn[:-5]
        if issuer == "uqn":
            s = open(os.path.join(SRC, "uqn", d["raw"]["page"]), "rb").read()
            i = s.find(b"<article class="); j = s.find(b"</article>", s.find(b'id="article-content"')); j = s.find(b"</article>", j + 10)
            open(os.path.join(out, "raw", key + ".article.html"), "wb").write(s[i:j + 10])
        elif issuer == "mc":
            s = open(os.path.join(SRC, "mc", d["raw"]["page"]), "rb").read().decode("utf-8")
            k = s.find("{", s.find("lawData", s.find("RDV2_CONFIG"))); obj, _ = json.JSONDecoder().raw_decode(s[k:])
            json.dump(obj, open(os.path.join(out, "raw", key + ".lawData.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        elif issuer == "hrsd":
            shutil.copyfile(os.path.join(SRC, "hrsd", d["raw"]["page"]), os.path.join(out, "raw", key + ".page.html"))
    counts[issuer] = n
json.dump(counts, open(os.path.join(DST, "_counts.json"), "w"), indent=1)
print(counts, sum(counts.values()))
