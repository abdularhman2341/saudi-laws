"""Fetch HRSD decision/regulation pages and their PDF attachments, one request at a time, 4 s apart."""
import hashlib, json, os, re, subprocess, sys, time, urllib.parse
BASE = "https://www.hrsd.gov.sa/"
PAGE = BASE + "knowledge-centre/decisions-and-regulations/"
OUT = r"D:\qarina\data\saudi-laws\decisions\hrsd"
items = [l.rstrip("\n").split("\t") for l in open(os.path.join(OUT, "_pages", "items.tsv"), encoding="utf-8") if l.strip()]
done_p = os.path.join(OUT, "_pages", "fetched.json")
done = json.load(open(done_p, encoding="utf-8")) if os.path.exists(done_p) else {}
def curl(url, dest):
    r = subprocess.run(["curl", "-sS", "-L", "--max-time", "120", "-A", "Mozilla/5.0", "-o", dest, "-w", "%{http_code} %{content_type}", url], capture_output=True, text=True)
    return r.stdout.strip(), r.stderr.strip()
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
for k, (sec, path) in enumerate(items):
    if path in done: continue
    last = path.split("/")[-1]
    key = last if re.fullmatch(r"\d+", last) else f"{sec}-{k:03d}"
    d = os.path.join(OUT, key); os.makedirs(d, exist_ok=True)
    url = PAGE + urllib.parse.quote(path)
    st, err = curl(url, os.path.join(d, "page.html")); time.sleep(4)
    rec = {"section": sec, "path": path, "url": url, "dir": key, "status": st, "files": []}
    if not st.startswith("200"):
        rec["error"] = err; done[path] = rec; print("FAIL", k, st, err, flush=True)
        json.dump(done, open(done_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if st.startswith(("403", "429")): print("STOP refusal"); sys.exit(2)
        continue
    html = open(os.path.join(d, "page.html"), encoding="utf-8", errors="replace").read()
    links = []
    for m in re.findall(r'(?:https://www\.hrsd\.gov\.sa)?/?(sites/default/files/[^"\'<> ]+?\.(?:pdf|docx?|xlsx?))', html, re.I):
        if m not in links: links.append(m)
    for i, m in enumerate(links[:6]):
        ext = m.rsplit(".", 1)[-1].lower()
        fn = f"file{i+1}.{ext}"
        fu = BASE + (m if "%" in m else urllib.parse.quote(m))
        st2, err2 = curl(fu, os.path.join(d, fn)); time.sleep(4)
        f = {"url": fu, "file": fn, "status": st2}
        if st2.startswith("200"): f["sha256"] = sha(os.path.join(d, fn)); f["bytes"] = os.path.getsize(os.path.join(d, fn))
        rec["files"].append(f)
        if st2.startswith(("403", "429")): done[path] = rec; json.dump(done, open(done_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("STOP refusal file"); sys.exit(2)
    rec["page_sha256"] = sha(os.path.join(d, "page.html"))
    done[path] = rec
    json.dump(done, open(done_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("OK", k, key, st, len(links), flush=True)
print("END", len(done))
