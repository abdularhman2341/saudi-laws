"""Move raw files over 10 MB out of git to D:/saudi-laws-raw-large/<same path> (the JSON keeps url and sha256,
and gets raw.in_git=false and raw.local_copy). Usage: PY offload_large.py [subdir ...]"""
import glob, json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(ROOT))
OUT = "D:/saudi-laws-raw-large"; LIMIT = 10 * 1024 * 1024
dirs = sys.argv[1:] or [d for d in os.listdir(ROOT) if not d.startswith("_")]
for d in dirs:
    for jp in glob.glob(os.path.join(ROOT, d, "*.json")):
        j = json.load(open(jp, encoding="utf-8")); f = (j.get("raw") or {}).get("file")
        if not f: continue
        p = os.path.join(ROOT, d, f)
        if os.path.exists(p) and os.path.getsize(p) > LIMIT:
            rel = os.path.relpath(p, REPO).replace("\\", "/"); dst = os.path.join(OUT, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.move(p, dst)
            j["raw"]["in_git"] = False; j["raw"]["local_copy"] = dst.replace("\\", "/")
            json.dump(j, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); print("moved", rel, os.path.getsize(dst))
