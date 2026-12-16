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
    """Link every clean executive regulation to its parent law's still-unreviewed regulation delegations.
    Handles both `<law>-implementing-regulations` and `reg-*-er` instruments that carry `parent`."""
    from . import quality

    best_by_parent: dict[str, tuple[tuple[int, int, str], dict]] = {}
    for reg_file in sorted((DATA / "laws").glob("*/law.json")):
        reg = json.loads(reg_file.read_text(encoding="utf-8"))
        slug = reg["slug"]
        parent = reg.get("parent")
        if slug.endswith("-implementing-regulations") and not parent:
            cand_parent = slug.removesuffix("-implementing-regulations")
            if (DATA / "laws" / cand_parent / "law.json").exists():
                reg["parent"], reg["kind"] = cand_parent, "executive_regulation"
                _write(reg_file, reg)
                parent = cand_parent
        if not parent or reg.get("kind") != "executive_regulation":
            continue
        if not (DATA / "laws" / parent / "law.json").exists():
            continue
        texts = [a.get("text") or "" for a in reg.get("articles", [])]
        if not texts or quality.placeholder(reg.get("title") or "") or quality.garbled(texts):
            continue
        import re as _re
        ym = _re.search(r"1[34]\d\d", reg.get("issued_hijri") or "")
        year = int(ym.group(0)) if ym else 0
        # Prefer official *-implementing-regulations, then newest issued year, then non-draft
        is_draft = 1 if "draft" in slug or "مشروع" in (reg.get("title") or "") else 0
        is_boe = 0 if slug.endswith("-implementing-regulations") else 1
        rank = (is_draft, is_boe, -year, slug)
        if parent not in best_by_parent or rank < best_by_parent[parent][0]:
            best_by_parent[parent] = (rank, reg)

    total_linked = 0
    for parent, (_rank, reg) in sorted(best_by_parent.items()):
        deleg_file = DATA / "laws" / parent / "delegations.json"
        if not deleg_file.exists():
            continue
        dels = json.loads(deleg_file.read_text(encoding="utf-8"))
        n = 0
        for d in dels:
            if d["status"] == "detected" and d["instrument"] == "executive_regulation":
                d["status"], d["target"] = "linked", {"law": reg["slug"], "article": None}
                d["method"] = "parent_exec_reg"
                n += 1
        if n:
            _write(deleg_file, dels)
            total_linked += n
            print(f"{parent} → {reg['slug']}: {n} linked")
    print(f"Total executive-regulation delegations newly linked: {total_linked}")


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


def cmd_sync_reviews(*, data_dir: Path | None = None, auto_strict: bool = False) -> dict:
    """Apply unsynced delegation review decisions from D1 or local inbox into data/laws/*/delegations.json."""
    from .web import inbox

    base = data_dir or DATA
    reviews = inbox.list_reviews(unsynced_only=True, limit=5000)
    by_law: dict[str, list[dict]] = {}
    for r in reviews:
        by_law.setdefault(r["law"], []).append(r)

    applied_ids: list[str] = []
    laws_updated = 0
    strict_enabled = 0

    for slug, items in sorted(by_law.items()):
        deleg_file = base / "laws" / slug / "delegations.json"
        if not deleg_file.exists():
            continue
        dels = json.loads(deleg_file.read_text(encoding="utf-8"))
        by_id = {d["id"]: d for d in dels}
        changed = False
        for r in items:
            d = by_id.get(r["delegation_id"])
            if not d:
                continue
            dec = r["decision"]
            if dec == "verified":
                d["status"] = "verified"
                d["note"] = f"verified by {r.get('reviewer', 'admin')}" + (f": {r['note']}" if r.get("note") else "")
            elif dec == "rejected":
                d["status"] = "rejected"
                d["target"] = None
                d["note"] = f"rejected by {r.get('reviewer', 'admin')}" + (f": {r['note']}" if r.get("note") else "")
            elif dec == "retarget" and r.get("target_law"):
                d["status"] = "verified"
                d["target"] = {"law": r["target_law"], "article": r.get("target_article") or None}
                d["method"] = "manual_review"
                d["note"] = f"retargeted & verified by {r.get('reviewer', 'admin')}"
            else:
                continue
            applied_ids.append(r["delegation_id"])
            changed = True
        if changed:
            _write(deleg_file, dels)
            laws_updated += 1
            if auto_strict:
                has_verified = any(x.get("status") == "verified" for x in dels)
                has_unverified_linked = any(x.get("status") == "linked" for x in dels)
                law_file = base / "laws" / slug / "law.json"
                if has_verified and not has_unverified_linked and law_file.exists():
                    law_obj = json.loads(law_file.read_text(encoding="utf-8"))
                    if not law_obj.get("strict_delegations"):
                        law_obj["strict_delegations"] = True
                        _write(law_file, law_obj)
                        strict_enabled += 1

    if applied_ids:
        inbox.mark_reviews_synced(applied_ids)
    return {"fetched": len(reviews), "applied": len(applied_ids), "laws_updated": laws_updated, "strict_enabled": strict_enabled}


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
    rel = sub.add_parser("release", help="build DB + quality + optional clean-data export + compressed archive + optional R2 upload")
    rel.add_argument("--db", default="build/saudi-laws.db")
    rel.add_argument("--skip-build", action="store_true")
    rel.add_argument("--export-clean", action="store_true")
    rel.add_argument("--compress", choices=("auto", "gz", "zst"), default="gz")
    rel.add_argument("--upload-r2", default=None, help="Cloudflare R2 bucket name to upload archive/quality/manifest")
    ld = sub.add_parser("link-delegations", help="cross-model LLM delegation linker (Gemini + OpenAI) for top Saudi laws")
    ld.add_argument("--db", default="build/saudi-laws.db")
    ld.add_argument("--top-laws", type=int, default=35)
    ld.add_argument("--max", dest="max_delegations", type=int, default=120)
    ld.add_argument("--min-conf", type=float, default=0.85)
    ld.add_argument("--checkpoint", default=None)
    ld.add_argument("--dry-run", action="store_true")
    sr = sub.add_parser("sync-reviews", help="pull approved/rejected delegation reviews from D1 or local inbox into data/laws/*/delegations.json")
    sr.add_argument("--auto-strict", action="store_true", help="enable strict_delegations on laws where 100% of linked delegations are verified")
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
        from . import committees
        print(committees.import_committees(Path(a.dir), DATA))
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
    elif a.cmd == "release":
        from .publish import build_release
        m = build_release(
            DATA,
            Path(a.db),
            skip_build=a.skip_build,
            export_clean=a.export_clean,
            compress=a.compress,
            upload_r2_bucket=a.upload_r2,
        )
        print(json.dumps(m, ensure_ascii=False, indent=2))
    elif a.cmd == "link-delegations":
        from .delegation_linker import run_linker
        cp = Path(a.checkpoint) if a.checkpoint else None
        print(run_linker(DATA, Path(a.db), top_laws=a.top_laws, max_delegations=a.max_delegations,
                         min_confidence=a.min_conf, checkpoint_path=cp, dry_run=a.dry_run))
    elif a.cmd == "sync-reviews":
        print(cmd_sync_reviews(auto_strict=a.auto_strict))


if __name__ == "__main__":
    main()
