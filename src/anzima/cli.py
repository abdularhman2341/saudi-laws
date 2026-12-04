"""anzima fetch-boe <boe_id> <slug>   fetch a law from the Bureau of Experts into data/laws/<slug>/
anzima import-boe <file.html> <boe_id> <slug>   same, from a page saved by hand
anzima detect <slug>                 find delegation clauses; keeps the status of ones already reviewed
anzima build                         rebuild build/anzima.db from data/
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import boe
from .delegations import detect
from .store import build

DATA = Path("data")


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _save_law(boe_id: str, slug: str, page: str) -> None:
    law = boe.to_law(boe_id, slug, page)
    _write(DATA / "laws" / slug / "law.json", law)
    print(f"{slug}: {law['title']} — {len(law['articles'])} مادة، "
          f"{sum(a['changed'] for a in law['articles'])} معدلة")


def cmd_detect(slug: str) -> None:
    law = json.loads((DATA / "laws" / slug / "law.json").read_text(encoding="utf-8"))
    out_path = DATA / "laws" / slug / "delegations.json"
    old = {d["id"]: d for d in json.loads(out_path.read_text(encoding="utf-8"))} if out_path.exists() else {}
    out = []
    for a in law["articles"]:
        if a.get("status") == "repealed":
            continue
        # the amended wording lives in the amendment notes, so scan those too
        hits = [(d, "text") for d in detect(a["text"])]
        for k, note in enumerate(a.get("amendments", [])):
            hits += [(d, f"amendment:{k}") for d in detect(note)]
        for i, (d, where) in enumerate(hits, 1):
            did = f"{slug}/{a['num']}/{i}"
            rec = {"id": did, "num": a["num"], "found_in": where, **{k: v for k, v in d.to_dict().items() if k not in ("start", "end")},
                   "status": "detected", "target": None, "note": None}
            prev = old.get(did)
            if prev and prev["sentence"] == rec["sentence"]:
                rec.update(status=prev["status"], target=prev.get("target"), note=prev.get("note"))
            out.append(rec)
    _write(out_path, out)
    print(f"{slug}: {len(out)} إحالة ({sum(d['status'] == 'detected' for d in out)} تنتظر المراجعة)")


def main() -> None:
    ap = argparse.ArgumentParser(prog="anzima")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch-boe"); f.add_argument("boe_id"); f.add_argument("slug")
    i = sub.add_parser("import-boe"); i.add_argument("file"); i.add_argument("boe_id"); i.add_argument("slug")
    j = sub.add_parser("import-json", help="parsed JSON from the statute-sources tools")
    j.add_argument("file"); j.add_argument("boe_id"); j.add_argument("slug")
    j.add_argument("--raw-sha256"); j.add_argument("--fetched-at")
    d = sub.add_parser("detect"); d.add_argument("slug")
    b = sub.add_parser("build"); b.add_argument("--db", default="build/anzima.db")
    a = ap.parse_args()
    if a.cmd == "fetch-boe":
        _save_law(a.boe_id, a.slug, boe.fetch(a.boe_id))
    elif a.cmd == "import-boe":
        _save_law(a.boe_id, a.slug, Path(a.file).read_text(encoding="utf-8"))
    elif a.cmd == "import-json":
        parsed = json.loads(Path(a.file).read_text(encoding="utf-8"))
        law = boe.law_from_parsed(parsed, a.slug, a.boe_id, a.raw_sha256, a.fetched_at)
        _write(DATA / "laws" / a.slug / "law.json", law)
        print(f"{a.slug}: {law['title']} — {len(law['articles'])} مادة")
    elif a.cmd == "detect":
        cmd_detect(a.slug)
    elif a.cmd == "build":
        db = Path(a.db); db.parent.mkdir(parents=True, exist_ok=True)
        print(build(DATA, db))


if __name__ == "__main__":
    main()
