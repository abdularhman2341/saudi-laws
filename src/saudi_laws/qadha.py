"""Import a Qadha (qadha.org.sa) consolidated edition: a law printed with the
regulation articles that belong to each of its articles.

It yields the instruments printed in the edition (executive regulation,
conduct rules, circulars) as laws of their own, and article-level links
law article → instrument article. The law text itself stays from the Bureau
of Experts; the edition's law text is only used to check it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .ordinals import article_key

KINDS = {
    "regulation": ("implementing-regulations", "executive_regulation", "اللائحة التنفيذية"),
    "conduct_rule": ("conduct-rules", "rules", "قواعد السلوك المهني"),
    "circular": ("circulars", "decision", "تعاميم وقرارات ذات صلة"),
}


def import_edition(edition: dict, law_slug: str | None, law_titles: dict[str, str],
                   existing: set[str] = frozenset()) -> tuple[dict[str, dict], list[dict], list[str]]:
    """law_slug: the BOE law for a single-law edition; for multi-law editions each
    article carries its own boe_slug. Articles with no BOE law are skipped and counted.
    An instrument slug that already exists from the Bureau of Experts is linked to, not overwritten."""
    meta = edition["meta"]
    source = {"name": meta.get("publisher", "قضاء"), "url": meta["source_url"], "sha256": meta["sha256"],
              "edition_date": meta.get("edition_date"), "fetched_at": None}
    instruments: dict[str, dict] = {}
    links: list[dict] = []
    skipped: list[str] = []
    for art in edition["articles"]:
        owner = art.get("boe_slug") or law_slug
        if not owner or owner not in law_titles:
            skipped.append(art.get("law_title") or art.get("law_article_heading", ""))
            continue
        law_num = article_key(art["law_article_heading"]) or art["law_article_heading"]
        unnumbered = 0
        for item in art["regulation_items"]:
            suffix, kind, default_title = KINDS.get(item["kind"], ("other-rules", "rules", "ضوابط وقواعد ذات صلة"))
            slug = f"{owner}-{suffix}"
            num = item.get("number")
            if num in (None, "None", ""):
                if item["kind"] == "circular":
                    num = None
                else:
                    unnumbered += 1
                    num = f"{unnumbered}/{law_num}"   # item k printed under law article n
            links.append({"from": {"law": owner, "article": law_num}, "to": {"law": slug, "article": num},
                          "relation": "implements" if kind == "executive_regulation" else "related",
                          "source": "qadha-edition", "status": "linked"})
            if slug in existing:
                continue
            inst = instruments.setdefault(slug, {
                "slug": slug, "title": f"{default_title} — {law_titles[owner]}",
                "kind": kind, "issuer": None, "status": "ساري", "issued_hijri": None, "published_hijri": None,
                "instruments": None, "parent": owner, "source": source,
                "note": f"من نسخة قضاء المجمّعة ({meta.get('edition_date')})، مستخرجة من PDF.",
                "warnings": [], "articles": [], "_seen": {}, "_byhead": {},
            })
            if num is None:  # circulars carry no number: key them by heading
                num = inst["_byhead"].setdefault(item.get("heading"), str(len(inst["_byhead"]) + 1))
                links[-1]["to"]["article"] = num
            num = str(num)
            seen = inst["_seen"]
            if num in seen:
                if seen[num] != item["text"]:
                    inst["warnings"].append(f"article {num} is printed under several law articles with small differences; the first printing is kept")
            else:
                seen[num] = item["text"]
                if not item["text"].strip():
                    inst["warnings"].append(f"article {num}: text not extracted from the PDF")
                inst["articles"].append({"num": num, "seq": 0, "label": item.get("heading") or num,
                                         "text": item["text"], "changed": False, "status": "in_force",
                                         "amendments": [], "page": item.get("page")})
    for inst in instruments.values():
        inst.pop("_seen"); inst.pop("_byhead")
        # the edition prints regulation articles under the law article they implement, so print order is not
        # the regulation's own order: sort numbered articles by number (then sub-number), unnumbered ones last
        def _order(a):
            m = re.match(r"(\d+)(?:\D+(\d+))?", a["num"])
            return (0, int(m.group(1)), int(m.group(2) or 0)) if m else (1, 0, 0)
        inst["articles"].sort(key=_order)
        for i, a in enumerate(inst["articles"], 1):
            a["seq"] = i
    return instruments, links, skipped


def write(instruments: dict[str, dict], links: list[dict], data: Path) -> None:
    for slug, inst in instruments.items():
        p = data / "laws" / slug / "law.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(inst, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    by_law: dict[str, list] = {}
    for k in links:
        by_law.setdefault(k["from"]["law"], []).append(k)
    for slug, ls in by_law.items():
        p = data / "laws" / slug / "links.json"
        old = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        keep = [k for k in old if k.get("source") != "qadha-edition"]
        p.write_text(json.dumps(keep + ls, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
