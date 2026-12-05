"""Record a law whose regulation or decision was searched for and not found.
  python not_found.py --group moj --parent labor-law --kind executive_regulation \
      --searched "hrsd.gov.sa knowledge centre" --searched "uqn.gov.sa search" [--reason "..."]
Appends to _lists/not-found.<group>.json (one file per worker; merged at the end)."""
import argparse, json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("--group", required=True); ap.add_argument("--parent", required=True)
ap.add_argument("--kind", required=True); ap.add_argument("--searched", action="append", default=[])
ap.add_argument("--reason"); ap.add_argument("--title")
a = ap.parse_args()
p = os.path.join(ROOT, "_lists", f"not-found.{a.group}.json")
items = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
items = [i for i in items if not (i["parent"] == a.parent and i["kind"] == a.kind)]
items.append({"parent": a.parent, "title": a.title, "kind": a.kind, "searched": a.searched, "reason": a.reason})
json.dump(items, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("recorded", a.parent)
