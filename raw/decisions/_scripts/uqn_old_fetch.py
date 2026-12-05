"""Fetch every old-site Umm al-Qura item (details?p=<id>) listed in the sitemaps, one page every
~4 s, newest first. Keep only the <article> element and its metadata; record the full page's sha256."""
import hashlib, html, json, os, re, subprocess, sys, time
B = r"D:\qarina\data\saudi-laws\decisions\uqn\_old"; os.makedirs(os.path.join(B, "pages"), exist_ok=True)
TMP = os.path.join(B, "tmp.html"); IDX = os.path.join(B, "index.jsonl")
seen = set()
if os.path.exists(IDX):
    for l in open(IDX, encoding="utf-8"): seen.add(json.loads(l)["id"])
ids = [l.strip() for l in open(os.path.join(B, "ids.txt")) if l.strip()]
fails = 0
for i in ids:
    if i in seen: continue
    url = f"https://www.uqn.gov.sa/details?p={i}"
    r = subprocess.run(["curl", "-sS", "-L", "--max-time", "90", "-A", "Mozilla/5.0", "-o", TMP, "-w", "%{http_code}", url], capture_output=True, text=True)
    code = r.stdout.strip(); rec = {"id": i, "url": url, "status": code}
    if code == "200" and os.path.exists(TMP):
        b = open(TMP, "rb").read(); s = b.decode("utf-8", "replace"); rec["sha256"] = hashlib.sha256(b).hexdigest()
        a = s.find("<article class="); j = s.find("</article>", s.find('id="article-content"')); j = s.find("</article>", j + 10)
        frag = s[a:j + 10] if a >= 0 else ""
        rec["crumbs"] = re.findall(r'breadcrumbs-section" title="([^"]*)"', frag)
        h1 = re.findall(r'<h1 class="article-title">(.*?)</h1>', frag, re.S); rec["title"] = html.unescape(re.sub(r"<[^>]+>|\s+", " ", h1[0])).strip() if h1 else None
        d = re.findall(r'date-item">\s*<span>\s*([^<]*)', frag); rec["date"] = d[0].strip() if d else None
        sub = re.findall(r'article-subtitle">(.*?)</p>', frag, re.S); rec["subtitle"] = html.unescape(re.sub(r"<[^>]+>|\s+", " ", sub[0])).strip() if sub else None
        rec["attachments"] = sorted(set(re.findall(r'(https://www\.uqn\.gov\.sa/cdn/\?url=[^"]+?\.pdf)', frag)))
        rec["chars"] = len(re.sub(r"<[^>]+>", "", frag))
        open(os.path.join(B, "pages", f"{i}.article.html"), "w", encoding="utf-8", newline="\n").write(frag)
        fails = 0
    else:
        fails += 1
    with open(IDX, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if code in ("403", "429"): print("REFUSED", code, i, flush=True); sys.exit(2)
    if fails >= 20: print("20 failures in a row, stopping", flush=True); sys.exit(3)
    time.sleep(4)
print("END")
