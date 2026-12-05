r"""Import the 64 regulation files fetched earlier on this laptop into D:\qarina\data\saudi-laws\regulations
(handed over 2026-12-05) into raw/regulations/<issuer>/<slug>-q<N>.json with the raw file under raw/.
issuer = site code from the source host. Flags (draft, wrong document, unreadable) are kept in "flags"."""
import datetime, glob, hashlib, json, os, re, shutil, urllib.parse
SRC = r"D:\qarina\data\saudi-laws\regulations"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def code(url):
    h = urllib.parse.urlparse(url).netloc.lower().replace("www.", "")
    return re.sub(r"\.(gov|org|com|edu)?\.?sa$|\.(org|com|net)$", "", h).split(".")[-1] or "web"
n = 0
for f in sorted(glob.glob(os.path.join(SRC, "json", "*.json"))):
    j = json.load(open(f, encoding="utf-8"))
    slug, src = os.path.basename(f)[:-5].split("__")
    iss = code(j.get("final_url") or j["source_url"]); rid = f"{slug}-q{src.replace('src', '')}"
    raw = os.path.join(SRC, j["raw"]); ext = raw.rsplit(".", 1)[-1]
    d = os.path.join(ROOT, iss); os.makedirs(os.path.join(d, "raw"), exist_ok=True)
    dst = os.path.join(d, "raw", f"{rid}.{ext}"); shutil.copyfile(raw, dst)
    sha = hashlib.sha256(open(dst, "rb").read()).hexdigest()
    flags = j.get("flags") or []
    if isinstance(flags, str):
        flags = [x for x in re.findall(r"'([^']+)'", flags)]
    kind = "executive_regulation" if j.get("kind") == "regulation" else (j.get("kind") or "rules")
    rec = {"title": j.get("title"), "kind": kind, "issuer": iss, "issuer_name": j.get("issuer"), "number": None, "date": None,
           "parent": slug, "source_url": j.get("final_url") or j["source_url"], "source_page": None,
           "raw": {"file": f"raw/{rid}.{ext}", "bytes": os.path.getsize(dst)}, "sha256": sha,
           "fetched_at": datetime.datetime.fromtimestamp(os.path.getmtime(raw), datetime.timezone.utc).isoformat(timespec="seconds"),
           "text_kind": "pdf text layer" if ext == "pdf" else ext, "flags": flags,
           "cited_articles": [x.get("article") if isinstance(x, dict) else x for x in (j.get("law_articles") or [])],
           "note": "Fetched on this laptop by the earlier inventory session (D:/qarina/tools/inventory/reg_fetch.py); imported."}
    if sha != j.get("sha256"): rec["note"] += f" Raw sha256 differs from the record ({j.get('sha256')})."
    if j.get("articles"): rec["articles"] = j["articles"]
    else: rec["text"] = j.get("text") or ""
    json.dump(rec, open(os.path.join(d, rid + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n += 1; print(iss, rid, ext, len(j.get("articles") or []), flags)
print("imported", n)
