"""For each law in _lists/ncar-matches.json, take the NCAR row in force (newest "سارية", else newest), read its
detail record and save its original attachment through save_doc.py as ncar/<slug>-er.
The detail record (summary, category, issuer, related documents) is kept in ncar/meta/<slug>-er.json.
Skips ids already saved. Usage: PY ncar_fetch.py [slug ...]"""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
PY = sys.executable; GAP = 3
matches = json.load(open(os.path.join(ROOT, "_lists", "ncar-matches.json"), encoding="utf-8"))
only = set(sys.argv[1:])
os.makedirs(os.path.join(ROOT, "ncar", "meta"), exist_ok=True)
for m in matches:
    if not m["ncar"] or (only and m["parent"] not in only): continue
    rid = m["parent"] + "-er"
    if os.path.exists(os.path.join(ROOT, "ncar", rid + ".json")): continue
    valid = [r for r in m["ncar"] if r["is_valid"] == "سارية"]
    row = (valid or m["ncar"])[0]
    time.sleep(GAP)
    r = subprocess.run(["curl", "-sS", "-A", "Mozilla/5.0", "--max-time", "60",
                        "https://ncar.gov.sa/api/index.php/api/documents/document/" + row["id"]], capture_output=True)
    try:
        d = json.loads(r.stdout.decode("utf-8"))["data"]
    except Exception:
        print("FAILMETA", rid, r.stdout[:200]); continue
    json.dump(d, open(os.path.join(ROOT, "ncar", "meta", rid + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    url = d.get("originalAttachPath") or d.get("printedAttachPath")
    note = f"NCAR catalogue: {d.get('is_valid')}; {(d.get('Approves') or [{}])[0].get('name_ar')}; category {[c.get('name_ar') for c in d.get('documentCategory') or []]}; issuer {((d.get('releaseOrgnization') or {}).get('name_ar'))}. Summary: {(d.get('summery_ar') or '')[:400]}"
    res = subprocess.run([PY, os.path.join(HERE, "save_doc.py"), "--issuer", "ncar", "--id", rid, "--parent", m["parent"],
                          "--kind", "executive_regulation", "--title", d.get("title_ar") or row["title"], "--url", url,
                          "--number", str(d.get("number") or ""), "--date", row["approve_date"], "--gap", str(GAP),
                          "--source-page", "https://ncar.gov.sa/document-details/" + row["id"], "--note", note],
                         capture_output=True, text=True, encoding="utf-8")
    print(rid, res.stdout.strip() or res.stderr.strip()[-300:], flush=True)
    if res.returncode == 2: print("STOP refusal"); break
print("END")
