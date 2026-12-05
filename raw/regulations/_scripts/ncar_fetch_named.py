"""Step 2: fetch from NCAR the instruments that delegation sentences name by number and date
(status named_not_held in _lists/delegations-resolved.json). Saved as ncar/dec-<number>-<year>.json, kind decision,
parent = the law whose sentence names it. Re-run resolve_delegations.py afterwards to link them."""
import json, os, re, subprocess, sys, time, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PY = sys.executable; GAP = 3
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
rows = json.load(open(os.path.join(ROOT, "_lists", "ncar-catalog.json"), encoding="utf-8"))["rows"]
idx = collections.defaultdict(list)
for r in rows:
    n = re.sub(r"[^\d]", "", (r.get("number") or "").translate(AR)); y = re.findall(r"\d{4}", (r.get("approve_date") or "").translate(AR))
    if n and y: idx[(n, y[0])].append(r)
res = json.load(open(os.path.join(ROOT, "_lists", "delegations-resolved.json"), encoding="utf-8"))
want = {}
for x in res:
    if x["status"] != "named_not_held": continue
    n = re.sub(r"[^\d]", "", x["named"]["number"].translate(AR)); y = re.findall(r"\d{4}", x["named"]["date"].translate(AR))
    if y and idx.get((n, y[0])): want.setdefault((n, y[0]), x["parent"])
os.makedirs(os.path.join(ROOT, "ncar", "meta"), exist_ok=True)
print(len(want), "instruments", flush=True)
for (n, y), parent in sorted(want.items()):
    for k, row in enumerate(idx[(n, y)]):
        rid = f"dec-{n}-{y}" + (f"-{k+1}" if k else "")
        if os.path.exists(os.path.join(ROOT, "ncar", rid + ".json")): continue
        time.sleep(GAP)
        r = subprocess.run(["curl", "-sS", "-A", "Mozilla/5.0", "--max-time", "60",
                            "https://ncar.gov.sa/api/index.php/api/documents/document/" + row["id"]], capture_output=True)
        try: d = json.loads(r.stdout.decode("utf-8"))["data"]
        except Exception: print("FAILMETA", rid); continue
        json.dump(d, open(os.path.join(ROOT, "ncar", "meta", rid + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        url = d.get("originalAttachPath") or d.get("printedAttachPath")
        note = f"NCAR: {d.get('is_valid')}; {(d.get('Approves') or [{}])[0].get('name_ar')}; issuer {((d.get('releaseOrgnization') or {}).get('name_ar'))}. Summary: {(d.get('summery_ar') or '')[:600]}"
        out = subprocess.run([PY, os.path.join(HERE, "save_doc.py"), "--issuer", "ncar", "--id", rid, "--parent", parent,
                              "--kind", "decision", "--title", d.get("title_ar") or row["title_ar"], "--url", url,
                              "--number", str(d.get("number") or n), "--date", (row.get("approve_date") or "").translate(AR), "--gap", str(GAP),
                              "--source-page", "https://ncar.gov.sa/document-details/" + row["id"], "--note", note],
                             capture_output=True, text=True, encoding="utf-8")
        print(rid, (out.stdout.strip() or out.stderr.strip()[-200:]), flush=True)
        if out.returncode == 2: print("STOP"); sys.exit(2)
print("END")
