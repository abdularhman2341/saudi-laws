"""Import a Qadha (qadha.org.sa) consolidated edition: a law printed with the
regulation articles that belong to each of its articles.

It yields the instruments printed in the edition (executive regulation,
conduct rules, circulars) as laws of their own, and article-level links
law article → instrument article. The law text itself stays from the Bureau
of Experts; the edition's law text is only used to check it.
"""

from __future__ import annotations

import json
from pathlib import Path

from .ordinals import article_key

KINDS = {
    "regulation": ("implementing-regulations", "executive_regulation", "اللائحة التنفيذية"),
    "conduct_rule": ("conduct-rules", "rules", "قواعد السلوك المهني"),
    "circular": ("circulars", "decision", "تعاميم وقرارات ذات صلة"),
}


def import_edition(edition: dict, law_slug: str, law_title: str, titles: dict[str, str] | None = None) -> tuple[dict[str, dict], list[dict]]:
    meta = edition["meta"]
    source = {"name": meta.get("publisher", "قضاء"), "url": meta["source_url"], "sha256": meta["sha256"],
              "edition_date": meta.get("edition_date"), "fetched_at": None}
    instruments: dict[str, dict] = {}
    links: list[dict] = []
    for art in edition["articles"]:
        law_num = article_key(art["law_article_heading"])
        for item in art["regulation_items"]:
            suffix, kind, default_title = KINDS[item["kind"]]
            slug = f"{law_slug}-{suffix}"
            inst = instruments.setdefault(slug, {
                "slug": slug, "title": (titles or {}).get(item["kind"], f"{default_title} — {law_title}"),
                "kind": kind, "issuer": None, "status": "ساري", "issued_hijri": None, "published_hijri": None,
                "instruments": None, "parent": law_slug, "source": source,
                "note": f"من نسخة قضاء المجمّعة ({meta.get('edition_date')})، مستخرجة من PDF.",
                "warnings": [], "articles": [], "_seen": {},
            })
            num = str(item["number"]) if item.get("number") is not None else None
            if num is None:  # circulars carry no number: key them by heading
                inst.setdefault("_byhead", {})
                num = inst["_byhead"].setdefault(item.get("heading"), str(len(inst["_byhead"]) + 1))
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
            links.append({"from": {"law": law_slug, "article": law_num}, "to": {"law": slug, "article": num},
                          "relation": "implements" if kind == "executive_regulation" else "related",
                          "source": "qadha-edition", "status": "linked"})
    for inst in instruments.values():
        inst.pop("_seen")
        inst.pop("_byhead", None)
        inst["articles"].sort(key=lambda a: (int(a["num"]) if a["num"].isdigit() else 10**6, a["num"]))
        for i, a in enumerate(inst["articles"], 1):
            a["seq"] = i
    return instruments, links


def write(instruments: dict[str, dict], links: list[dict], law_slug: str, data: Path) -> None:
    for slug, inst in instruments.items():
        p = data / "laws" / slug / "law.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(inst, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    p = data / "laws" / law_slug / "links.json"
    p.write_text(json.dumps(links, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
