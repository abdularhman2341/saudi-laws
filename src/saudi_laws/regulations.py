"""Import implementing regulations and decisions fetched for FETCH-TASK
(raw/regulations/<issuer>/<id>.json) and apply the per-delegation resolution
list (raw/regulations/_lists/delegations-resolved.json).

Each document becomes an instrument (kind executive_regulation | rules | decision,
parent = the law it implements). Delegations are linked automatically
(status "linked"); a person verifies them later.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .decisions import to_law as decision_to_law


def reg_slug(issuer: str, stem: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", f"{issuer}-{stem}".lower()).strip("-")
    return f"reg-{s}"


def to_law(d: dict, issuer: str, stem: str) -> dict:
    dd = dict(d)
    dd["slug"] = reg_slug(issuer, stem)
    dd["law_slug"] = d.get("parent")
    dd["law_articles"] = d.get("cited_articles") or []
    dd["date_hijri"] = d.get("date")
    law = decision_to_law(dd, issuer)
    law["kind"] = d.get("kind") or "decision"
    flags = [str(x) for x in (d.get("flags") or [])]
    note = d.get("note") or ""
    if "draft" in note.lower() or any("draft" in f for f in flags):
        law["status"] = "مشروع"
        law["warnings"].append("draft, not the issued text")
    if d.get("text_kind") == "ocr_pending":
        law["warnings"].append("scanned PDF, OCR pending: no text yet")
    elif d.get("ocr") or str(d.get("text_kind", "")).startswith("ocr"):
        law["warnings"].append("text from OCR: check against the PDF")
    law["warnings"] += flags
    law["note"] = "وثيقة من موقع الجهة المصدرة أو أم القرى أو المركز الوطني للوثائق والمحفوظات." + (f" {note}" if note else "")
    law["source"]["page"] = d.get("source_page")
    return law


def _raw_docs(src: Path):
    for f in sorted(src.glob("*/*.json")):
        if f.parent.name.startswith("_") or f.name.startswith("_"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(d, dict) and "title" in d:
            yield f, d


def import_dir(src: Path, data: Path) -> tuple[dict, dict]:
    """Write instruments; return counts and a map raw path ("regulations/<issuer>/<file>") → slug."""
    counts = {"documents": 0, "with_law": 0, "drafts": 0, "no_text": 0}
    paths: dict[str, str] = {}
    for f, d in _raw_docs(src):
        law = to_law(d, f.parent.name, f.stem)
        if not law["title"] or law["title"] == "None":
            pf = data / "laws" / (law["parent"] or "") / "law.json"
            base = json.loads(pf.read_text(encoding="utf-8"))["title"] if law["parent"] and pf.exists() else f.stem
            kinds = {"executive_regulation": "اللائحة التنفيذية ل", "rules": "قواعد ", "decision": "قرار بشأن "}
            law["title"] = kinds.get(law["kind"], "") + base
            law["warnings"].append("title not on the source: made from the parent law's title")
        if law["parent"] and not (data / "laws" / law["parent"] / "law.json").exists():
            law["warnings"].append(f"law {law['parent']} not in the dataset")
            law["parent"] = None
        p = data / "laws" / law["slug"] / "law.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        paths[f"regulations/{f.parent.name}/{f.name}"] = law["slug"]
        counts["documents"] += 1
        counts["with_law"] += bool(law["parent"])
        counts["drafts"] += law["status"] == "مشروع"
        counts["no_text"] += not any(a["text"].strip() for a in law["articles"])
    return counts, paths


def decision_paths(decisions_dir: Path) -> dict[str, str]:
    """Map raw/decisions files ("decisions/<issuer>/json/<file>") to the slug the decisions importer gives them."""
    out = {}
    for f in sorted(decisions_dir.rglob("*.json")):
        if f.name.startswith("_") or "_lists" in f.parts:
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or "title" not in d:
            continue
        issuer = f.parent.parent.name if f.parent.name == "json" else f.parent.name
        out["decisions/" + f.relative_to(decisions_dir).as_posix()] = decision_to_law(d, issuer)["slug"]
    return out


def apply_resolutions(resolved: list, targets: list, paths: dict[str, str], data: Path) -> dict:
    """targets: data/_pending/delegation-targets.json (the list the resolution idx points into)."""
    tmap = {t["slug"]: t["unlinked_delegations"] for t in targets}
    counts = {"linked_named": 0, "linked_regulation": 0, "named_not_held": 0, "pending": 0, "unmatched": 0}
    by_law: dict[str, list] = {}
    for r in resolved:
        by_law.setdefault(r["parent"], []).append(r)
    for law, rs in by_law.items():
        f = data / "laws" / law / "delegations.json"
        if not f.exists() or law not in tmap:
            counts["unmatched"] += len(rs)
            continue
        dels = json.loads(f.read_text(encoding="utf-8"))
        used: set[str] = set()
        for r in sorted(rs, key=lambda x: x["idx"]):
            u = tmap[law][r["idx"]]
            m = next((d for d in dels if d["id"] not in used and d["num"] == u["article"]
                      and d.get("delegate") == u["delegate"] and (d.get("sentence") or "")[:300] == u["sentence"]), None)
            if m is None:
                counts["unmatched"] += 1
                continue
            used.add(m["id"])
            if m["status"] in ("verified", "rejected", "not_issued"):
                continue
            st = r["status"]
            if st in ("linked", "filled_by_regulation_candidate"):
                cands = r.get("linked") if st == "linked" else r.get("candidates")
                slugs = [paths[c] for c in cands or [] if c in paths and (data / "laws" / paths[c] / "law.json").exists()]
                if st != "linked":
                    slugs = _prefer_issued_regulation(slugs, data)
                if not slugs:
                    counts["pending"] += 1
                    continue
                if st != "linked" and "executive_regulation" not in (m.get("delegate"), m.get("instrument")):
                    # a minister/board decision is not filled by the law's regulation just because one exists:
                    # keep the candidates as a hint for a reviewer, leave the delegation unlinked
                    m["note"] = "candidates (not linked): " + ", ".join(slugs[:4])
                    counts["candidate_only"] = counts.get("candidate_only", 0) + 1
                    continue
                m["status"], m["target"] = "linked", {"law": slugs[0], "article": None}
                m["note"] = ("auto: named instrument" if st == "linked" else "auto: the law's regulation (candidate)") + \
                            (f"; other candidates: {', '.join(slugs[1:4])}" if len(slugs) > 1 else "")
                counts["linked_named" if st == "linked" else "linked_regulation"] += 1
            elif st == "named_not_held":
                n = r.get("named") or {}
                m["note"] = f"names {n.get('instrument', '')} {n.get('number', '')} {n.get('date', '')}: not held".strip()
                counts["named_not_held"] += 1
            else:
                counts["pending"] += 1
        f.write_text(json.dumps(dels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return counts


def _prefer_issued_regulation(slugs: list[str], data: Path) -> list[str]:
    """Issued before draft, executive regulation before other kinds, the regulation of the law itself
    (title «اللائحة التنفيذية ل<law title>») before narrower ones, text before none, longer before shorter."""
    from .normalize import normalize

    def rank(s):
        law = json.loads((data / "laws" / s / "law.json").read_text(encoding="utf-8"))
        parent = data / "laws" / (law.get("parent") or "") / "law.json"
        ptitle = json.loads(parent.read_text(encoding="utf-8"))["title"] if law.get("parent") and parent.exists() else ""
        t = normalize(law["title"])
        own = bool(ptitle) and normalize("اللائحة التنفيذية ل" + re.sub(r"\s*\(.*?\)", "", ptitle)).strip() in t
        has_text = any(a["text"].strip() for a in law["articles"])
        return (law["status"] == "مشروع", law["kind"] != "executive_regulation", not own, not has_text, -len(law["articles"]))
    return sorted(slugs, key=rank)
