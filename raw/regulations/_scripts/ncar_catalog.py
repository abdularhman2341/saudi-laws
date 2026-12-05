"""Page through the National Center for Archives and Records catalogue of Saudi laws, regulations and
decisions (ncar.gov.sa/rules-regulations; robots.txt allows /api) and keep the list rows.
Out: raw/regulations/_lists/ncar-catalog.json. One request every 3 s."""
import json, os, subprocess, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://ncar.gov.sa/api/index.php/api/documents/list/{}/200/approveDate/DESC"
rows, page, total = [], 1, None
while True:
    r = subprocess.run(["curl", "-sS", "-A", "Mozilla/5.0", "--max-time", "120", URL.format(page)], capture_output=True)
    j = json.loads(r.stdout.decode("utf-8"))
    total = j.get("dataLength", total); data = j.get("data") or []
    rows += data; print(page, len(data), len(rows), total, flush=True)
    if not data or len(rows) >= int(total): break
    page += 1; time.sleep(3)
json.dump({"source": "https://ncar.gov.sa/api/index.php/api/documents/list", "fetched_pages": page, "total": total, "rows": rows},
          open(os.path.join(ROOT, "_lists", "ncar-catalog.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("END", len(rows))
