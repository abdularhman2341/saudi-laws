"""Fetch every NCAR catalogue row whose title holds a keyword, under a given parent law.
  PY ncar_fetch_titles.py <parent-slug> <kind> <id-prefix> <keyword> [<keyword> ...]
Saved as ncar/<id-prefix>-<number>-<year>.json."""
import json, os, re, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); PY = sys.executable; GAP = 3
AR = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
parent, kind, prefix, kws = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
rows = json.load(open(os.path.join(ROOT, "_lists", "ncar-catalog.json"), encoding="utf-8"))["rows"]
for row in [r for r in rows if any(k in r["title_ar"] for k in kws)]:
    n = re.sub(r"[^\d]", "", (row.get("number") or "").translate(AR)) or "x"
    date = (row.get("approve_date") or "").translate(AR); y = (re.findall(r"\d{4}", date) or ["x"])[0]
    rid = f"{prefix}-{n}-{y}"
    if os.path.exists(os.path.join(ROOT, "ncar", rid + ".json")): continue
    time.sleep(GAP)
    r = subprocess.run(["curl", "-sS", "-A", "Mozilla/5.0", "--max-time", "60",
                        "https://ncar.gov.sa/api/index.php/api/documents/document/" + row["id"]], capture_output=True)
    try: d = json.loads(r.stdout.decode("utf-8"))["data"]
    except Exception: print("FAILMETA", rid); continue
    os.makedirs(os.path.join(ROOT, "ncar", "meta"), exist_ok=True)
    json.dump(d, open(os.path.join(ROOT, "ncar", "meta", rid + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    k2 = "executive_regulation" if row["title_ar"].startswith("اللائحة التنفيذية") else kind
    note = f"NCAR: {d.get('is_valid')}; {(d.get('Approves') or [{}])[0].get('name_ar')}; issuer {((d.get('releaseOrgnization') or {}).get('name_ar'))}. Summary: {(d.get('summery_ar') or '')[:600]}"
    out = subprocess.run([PY, os.path.join(HERE, "save_doc.py"), "--issuer", "ncar", "--id", rid, "--parent", parent, "--kind", k2,
                          "--title", d.get("title_ar") or row["title_ar"], "--url", d.get("originalAttachPath") or d.get("printedAttachPath"),
                          "--number", str(d.get("number") or n), "--date", date, "--gap", str(GAP),
                          "--source-page", "https://ncar.gov.sa/document-details/" + row["id"], "--note", note],
                         capture_output=True, text=True, encoding="utf-8")
    print(rid, out.stdout.strip() or out.stderr.strip()[-200:], flush=True)
print("END")
