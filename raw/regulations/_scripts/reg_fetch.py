"""Fetch each queued regulation URL once (curl, 4 s apart), save under regulations/<slug>/, record status."""
import hashlib, json, os, subprocess, sys, time, urllib.parse
Q = sys.argv[1]; OUT = r"D:\qarina\data\saudi-laws\regulations"; LOG = os.path.join(OUT, "_fetched.json")
done = json.load(open(LOG, encoding="utf-8")) if os.path.exists(LOG) else {}
SKIP = ("wipo.int", "wto.org", "uqu.edu.sa")
for line in open(Q, encoding="utf-8"):
    f = line.rstrip("\n").split("\t")
    if len(f) < 6: continue
    slug, kind, title, issuer, url, fmt = f[:6]
    if url in done or any(s in url for s in SKIP): continue
    p = urllib.parse.urlsplit(url); url_q = urllib.parse.urlunsplit((p.scheme, p.netloc, urllib.parse.quote(p.path, safe="/%"), p.query, ""))
    d = os.path.join(OUT, slug); os.makedirs(d, exist_ok=True)
    n = len([x for x in os.listdir(d) if x.startswith("src")]) + 1
    dest = os.path.join(d, f"src{n}.bin")
    r = subprocess.run(["curl", "-sS", "-L", "--max-time", "180", "-A", "Mozilla/5.0", "-o", dest, "-w", "%{http_code}\t%{content_type}\t%{url_effective}", url_q], capture_output=True, text=True)
    code, ctype, eff = (r.stdout.split("\t") + ["", "", ""])[:3]
    ext = "pdf" if "pdf" in ctype else "html" if "html" in ctype else "doc" if "msword" in ctype else "bin"
    rec = {"slug": slug, "kind": kind, "title": title, "issuer": issuer, "url": url, "status": code, "content_type": ctype, "final_url": eff, "err": r.stderr.strip()[:200]}
    if os.path.exists(dest):
        os.replace(dest, dest[:-4] + "." + ext); dest = dest[:-4] + "." + ext
        rec.update(file=os.path.relpath(dest, OUT).replace("\\", "/"), bytes=os.path.getsize(dest), sha256=hashlib.sha256(open(dest, "rb").read()).hexdigest())
    done[url] = rec; json.dump(done, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(code, ctype[:25], slug, rec.get("bytes"), flush=True)
    if code in ("403", "429"): print("REFUSED", p.netloc, flush=True)
    time.sleep(4)
print("END")
