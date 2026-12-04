"""Fetch and parse a law page from the Bureau of Experts portal
(laws.boe.gov.sa/BoeLaws/Laws/LawDetails/<id>/1).

Page structure (from earlier parsing work on this portal):
- metadata: <label>name</label> followed by a <span>value</span>
  (الاسم، تاريخ الإصدار، تاريخ النشر، الحالة، أدوات إصدار النظام)
- each article: <div class="article_item ..."> ; amended ones also carry
  the class "changed-article"
- amendment notes: HTMLContainer divs inside a "popup-list" div
- article text: the last HTMLContainer outside the popup

Nested divs are matched with a balanced counter: a lazy regex cuts
paragraphs short.

The portal refuses cloud machines. Run fetching on a normal connection.
"""

from __future__ import annotations

import hashlib
import html
import re
import urllib.request
from datetime import datetime, timezone

from .ordinals import article_key

BASE = "https://laws.boe.gov.sa/BoeLaws/Laws/LawDetails/{id}/1"
_DIV_TAG = re.compile(r"<(/?)div\b[^>]*>", re.I)


def _blocks(page: str, class_pattern: str) -> list[str]:
    """Inner HTML of every <div> whose class attribute matches, nesting-aware."""
    out = []
    opener = re.compile(rf'<div\b[^>]*class="[^"]*{class_pattern}[^"]*"[^>]*>', re.I)
    for m in opener.finditer(page):
        depth, pos = 1, m.end()
        for t in _DIV_TAG.finditer(page, pos):
            depth += -1 if t.group(1) else 1
            if depth == 0:
                out.append((m.group(0), page[m.end():t.start()]))
                break
    return out


def _text(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", fragment, flags=re.I)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    fragment = html.unescape(fragment).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in fragment.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _meta(page: str) -> dict:
    meta = {}
    for m in re.finditer(r"<label[^>]*>(.*?)</label>\s*<span[^>]*>(.*?)</span>", page, re.S | re.I):
        key, val = _text(m.group(1)).rstrip(":： "), _text(m.group(2))
        if key and key not in meta:
            meta[key] = val
    return meta


def _strip_blocks(fragment: str, class_pattern: str) -> str:
    for opening, inner in _blocks(fragment, class_pattern):
        fragment = fragment.replace(opening + inner, "", 1)
    return fragment


def parse(page: str) -> dict:
    meta = _meta(page)
    articles = []
    for opening, inner in _blocks(page, "article_item"):
        changed = "changed-article" in opening
        popups = _blocks(inner, "popup-list")
        amendments = []
        for _, popup in popups:
            amendments += [_text(c) for _, c in _blocks(popup, "HTMLContainer")]
        outside = _strip_blocks(inner, "popup-list")
        containers = _blocks(outside, "HTMLContainer")
        text = _text(containers[-1][1]) if containers else ""
        heads = [_text(h) for h in re.findall(r"<h3[^>]*>(.*?)</h3>", outside, re.S | re.I)]
        title = next((h for h in heads if h.lstrip("( ").startswith("المادة")), heads[-1] if heads else "")
        articles.append({
            "n": len(articles) + 1,
            "label": title,
            "text": text,
            "changed": changed,
            "amendments": [a for a in amendments if a],
        })
    return {"meta": meta, "articles": articles}


REPEALED = re.compile(r"[أا]ُ?لغيت هذه المادة|إلغاء (?:هذا )?الباب|[أا]ُ?لغي (?:هذا )?الباب")


def law_from_parsed(parsed: dict, slug: str, boe_id: str, raw_sha256: str | None = None,
                    fetched_at: str | None = None, url: str | None = None) -> dict:
    """Build a law.json record from a parsed page: our own parse() output, or the
    JSON produced by the statute-sources tools (meta.name/issued/... , articles[].title)."""
    m = parsed["meta"]
    articles = []
    warnings: list[str] = []
    used: set[str] = set()
    prev = 0
    for seq, a in enumerate(parsed["articles"], 1):
        label = (a.get("label") or a.get("title") or "").strip(" :")
        amendments = a.get("amendments", [])
        key = article_key(label) if _is_article_heading(label) else None
        if key is None:
            key = str(prev + 1)
            warnings.append(f"seq {seq}: heading «{label}» is not an article heading; numbered {key} from order")
        if key in used:
            base, k = key, 2
            while f"{base}~{k}" in used:
                k += 1
            key = f"{base}~{k}"
            warnings.append(f"seq {seq}: number {base} appears twice on the source page; stored as {key}")
        used.add(key)
        digits = re.match(r"\d+", key)
        prev = int(digits.group()) if digits else prev
        status = "repealed" if any(REPEALED.search(x) for x in amendments) else "in_force"
        if not a["text"].strip() and status != "repealed":
            warnings.append(f"article {key}: the source page shows no text for this article")
        articles.append({"num": key, "seq": seq, "label": label, "text": a["text"],
                         "changed": bool(a.get("changed")), "status": status, "amendments": amendments})
    return {
        "slug": slug,
        "title": m.get("name") or m.get("الاسم", ""),
        "kind": "law",
        "issuer": None,
        "status": m.get("status") or m.get("الحالة"),
        "issued_hijri": m.get("issued") or m.get("تاريخ الإصدار"),
        "published_hijri": m.get("published") or m.get("تاريخ النشر"),
        "instruments": m.get("instruments") or m.get("أدوات إصدار النظام"),
        "amending_instruments": m.get("amendment_instruments", []),
        "parent": None,
        "source": {
            "name": "هيئة الخبراء بمجلس الوزراء",
            "url": url or BASE.format(id=boe_id),
            "id": boe_id,
            "sha256": raw_sha256,
            "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "note": ("نص المادة كما تعرضه صفحة هيئة الخبراء، وهو في المواد المعدّلة غالبًا النص الأصلي؛ "
                 "النص المعدّل في ملاحظات التعديل (amendments)، والأحدث آخرها."),
        "warnings": warnings,
        "articles": articles,
    }


def _is_article_heading(label: str) -> bool:
    l = label.lstrip("( ")
    return l.startswith("المادة") or l.startswith("مادة") or (label.startswith("(") and "الباب" not in l and "الفصل" not in l)


def to_law(boe_id: str, slug: str, page: str, url: str | None = None) -> dict:
    return law_from_parsed(parse(page), slug, boe_id, hashlib.sha256(page.encode("utf-8")).hexdigest(), url=url)


def fetch(boe_id: str) -> str:
    req = urllib.request.Request(BASE.format(id=boe_id), headers={"User-Agent": "saudi-laws/0.1 (open statutes)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")
