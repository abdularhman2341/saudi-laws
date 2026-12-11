"""saudi-laws fetch-boe <boe_id> <slug>   fetch a law from the Bureau of Experts into data/laws/<slug>/
saudi-laws import-boe <file.html> <boe_id> <slug>   same, from a page saved by hand
saudi-laws detect <slug>                 find delegation clauses; keeps the status of ones already reviewed
saudi-laws build                         rebuild build/saudi-laws.db from data/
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


def cmd_import_dir(src: Path, fetched_at: str | None) -> None:
    import hashlib
    ids = dict(line.split()[:2] for line in (src / "laws.txt").read_text(encoding="utf-8").splitlines() if line.strip())
    failed = []
    for slug, boe_id in ids.items():
        f = src / f"boe-{slug}.json"
        if not f.exists():
            failed.append((slug, "no json"))
            continue
        html_file = src / f"boe-{slug}.html"
        sha = hashlib.sha256(html_file.read_bytes()).hexdigest() if html_file.exists() else None
        try:
            law = boe.law_from_parsed(json.loads(f.read_text(encoding="utf-8")), slug, boe_id, sha, fetched_at)
        except ValueError as e:
            failed.append((slug, str(e)))
            continue
        if law["title"].startswith("اللائحة"):
            law["kind"] = "executive_regulation"
        _write(DATA / "laws" / slug / "law.json", law)
        print(f"{slug}: {len(law['articles'])}")
    for slug, why in failed:
        print(f"FAILED {slug}: {why}")


def cmd_link_regulations() -> None:
    """An executive regulation whose slug is <law>-implementing-regulations belongs to <law>.
    Each still-unreviewed delegation in <law> that expects an executive regulation is linked
    to it with status "linked"; a person still has to verify it (and point it at an article)."""
    for reg_file in sorted((DATA / "laws").glob("*-implementing-regulations/law.json")):
        reg = json.loads(reg_file.read_text(encoding="utf-8"))
        parent = reg["slug"].removesuffix("-implementing-regulations")
        parent_dir = DATA / "laws" / parent
        if not (parent_dir / "law.json").exists():
            continue
        reg["parent"], reg["kind"] = parent, "executive_regulation"
        _write(reg_file, reg)
        deleg_file = parent_dir / "delegations.json"
        if not deleg_file.exists():
            continue
        dels = json.loads(deleg_file.read_text(encoding="utf-8"))
        n = 0
        for d in dels:
            if d["status"] == "detected" and d["instrument"] == "executive_regulation":
                d["status"], d["target"] = "linked", {"law": reg["slug"], "article": None}
                n += 1
        _write(deleg_file, dels)
        print(f"{parent} → {reg['slug']}: {n} linked")


def cmd_import_qadha(file: Path, law_slug: str | None) -> None:
    from . import qadha
    titles, existing = {}, set()
    for f in (DATA / "laws").glob("*/law.json"):
        law = json.loads(f.read_text(encoding="utf-8"))
        titles[law["slug"]] = law["title"]
        if (law.get("source") or {}).get("name") == "هيئة الخبراء بمجلس الوزراء":
            existing.add(law["slug"])
    insts, links, skipped = qadha.import_edition(json.loads(file.read_text(encoding="utf-8")), law_slug, titles, existing)
    qadha.write(insts, links, DATA)
    print(f"{file.name}: {len(insts)} instruments, {len(links)} links"
          + (f", {len(skipped)} articles with no BOE law skipped" if skipped else ""))


def main() -> None:
    ap = argparse.ArgumentParser(prog="saudi-laws")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch-boe"); f.add_argument("boe_id"); f.add_argument("slug")
    i = sub.add_parser("import-boe"); i.add_argument("file"); i.add_argument("boe_id"); i.add_argument("slug")
    j = sub.add_parser("import-json", help="parsed JSON from the statute-sources tools")
    j.add_argument("file"); j.add_argument("boe_id"); j.add_argument("slug")
    j.add_argument("--raw-sha256"); j.add_argument("--fetched-at")
    k = sub.add_parser("import-boe-dir", help="a boe-text folder (laws.txt + boe-<slug>.json/.html)")
    k.add_argument("dir"); k.add_argument("--fetched-at")
    d = sub.add_parser("detect"); d.add_argument("slug")
    sub.add_parser("detect-all")
    q = sub.add_parser("import-qadha", help="Qadha consolidated edition JSON (law + its regulation under each article)")
    q.add_argument("file"); q.add_argument("law_slug")
    am = sub.add_parser("import-amending", help="raw/amending folder (amending decrees from AMENDING-INSTRUMENTS.md); clean Umm al-Qura text only unless --include-ocr")
    am.add_argument("src"); am.add_argument("--include-ocr", action="store_true")
    dd = sub.add_parser("import-decisions", help="raw/decisions folder (one JSON per decision)")
    dd.add_argument("dir")
    rg = sub.add_parser("import-regulations", help="raw/ folder: raw/regulations documents + delegations-resolved list (run after import-decisions and detect-all)")
    rg.add_argument("raw_dir")
    pj = sub.add_parser("import-judgments", help="MoJ judgments shards folder (judgments-*.jsonl.gz) → data/precedents/moj-*.jsonl")
    pj.add_argument("dir")
    pt = sub.add_parser("import-judgment-texts", help="full texts of the judgments already in data/precedents, from the same MoJ shards folder")
    pt.add_argument("dir")
    cq = sub.add_parser("consolidate-qadha", help="current wording of partially amended articles from Qadha editions that include the latest amendment")
    cq.add_argument("dir")
    pc = sub.add_parser("import-committees", help="raw/committees folder (<source>/shards/docs-*.jsonl.gz) → data/precedents/<source>-*.jsonl")
    pc.add_argument("dir")
    qd = sub.add_parser("import-qadha-dir", help="every edition listed in <dir>/_map.json")
    qd.add_argument("dir")
    sub.add_parser("link-articles", help="point delegations at the regulation article that implements them (في تنفيذ أحكام، 3/1، Qadha editions)")
    r = sub.add_parser("import-reextract", help="load regulations re-extracted from their PDFs (raw/regulations-reextract)")
    r.add_argument("dir"); r.add_argument("--skip", nargs="*", default=[])
    sub.add_parser("split-missed-headings", help="split article headings the first regulation fetcher missed («المادة الثامنة»)")
    sub.add_parser("link-regulations", help="set each executive regulation's parent law and link that law's regulation delegations to it (status linked)")
    ib = sub.add_parser("import-bog", help="Board of Grievances (ديوان المظالم) compendia folder → data/precedents/bog-*.jsonl")
    ib.add_argument("dir")
    b = sub.add_parser("build"); b.add_argument("--db", default="build/saudi-laws.db")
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
    elif a.cmd == "import-boe-dir":
        cmd_import_dir(Path(a.dir), a.fetched_at)
    elif a.cmd == "detect":
        cmd_detect(a.slug)
    elif a.cmd == "import-reextract":
        from .reextract import load
        print(load(a.dir, DATA, set(a.skip)))
    elif a.cmd == "split-missed-headings":
        from .reextract import fix_all
        print(fix_all(DATA))
    elif a.cmd == "link-articles":
        from .reglinks import link
        print(link(DATA))
    elif a.cmd == "link-regulations":
        cmd_link_regulations()
    elif a.cmd == "import-qadha":
        cmd_import_qadha(Path(a.file), a.law_slug)
    elif a.cmd == "import-decisions":
        from . import decisions
        print(decisions.import_dir(Path(a.dir), DATA))
    elif a.cmd == "import-amending":
        from . import decisions
        print(decisions.import_amending(Path(a.src), DATA, a.include_ocr))
    elif a.cmd == "import-regulations":
        from . import regulations
        raw = Path(a.raw_dir)
        counts, paths = regulations.import_dir(raw / "regulations", DATA)
        print(counts)
        paths.update(regulations.decision_paths(raw / "decisions"))
        resolved = json.loads((raw / "regulations/_lists/delegations-resolved.json").read_text(encoding="utf-8"))
        targets = json.loads((DATA / "_pending/delegation-targets.json").read_text(encoding="utf-8"))
        print(regulations.apply_resolutions(resolved, targets, paths, DATA))
    elif a.cmd == "import-judgments":
        from . import precedents
        print(precedents.import_shards(Path(a.dir), DATA))
    elif a.cmd == "import-judgment-texts":
        from . import precedents
        print(precedents.import_texts(Path(a.dir), DATA))
    elif a.cmd == "consolidate-qadha":
        from .consolidate import from_qadha
        print(from_qadha(Path(a.dir), DATA))
    elif a.cmd == "import-committees":
        from . import precedents
        print(precedents.import_committees(Path(a.dir), DATA))
    elif a.cmd == "import-bog":
        from . import bog
        print(bog.import_bog(Path(a.dir), DATA))
    elif a.cmd == "import-qadha-dir":
        mp = json.loads((Path(a.dir) / "_map.json").read_text(encoding="utf-8"))
        for pdf in mp:
            cmd_import_qadha(Path(a.dir) / pdf.replace(".pdf", ".json"), None)
    elif a.cmd == "detect-all":
        for f in sorted((DATA / "laws").glob("*/law.json")):
            cmd_detect(f.parent.name)
    elif a.cmd == "build":
        db = Path(a.db); db.parent.mkdir(parents=True, exist_ok=True)
        print(build(DATA, db))


if __name__ == "__main__":
    main()
