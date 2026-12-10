"""Current wording of an amended article.

BOE pages show an amended article's ORIGINAL wording; the amendments are notes under it.
consolidate() returns (current_text, method):
  "original"         no amendment: the text is current
  "auto_ops"         every note applied in order to the original wording by amend_ops.apply_notes (whole
                     replacements, paragraph and phrase changes); each step must land exactly or nothing is built
  "auto_whole"       the latest note replaces the whole article with a quoted text, taken from the note
  "added"            an article BOE prints as the note that added it: its wording is the note's quoted text
  "repealed"         the latest note repeals the whole article
  "merged"           a note rewrote several articles into fewer: this one no longer stands on its own
  "qadha_edition"    partial amendment; wording taken from a Qadha consolidated edition that includes the
                     latest amendment (editions carry typos: check against the amendment notes)
  "needs_review"     partial amendment (a paragraph, a phrase, a definition): no automatic consolidation;
                     show the source wording with the amendment notes
Automatic consolidation is not reviewed by a person.
"""

from __future__ import annotations

import re

_WHOLE = re.compile(
    r"(?:تعديل|عدلت|عُدلت|عٌدلت|عُدّلت|يعدل|تعدل)\s+(?:نص\s+)?(?:هذه\s+)?المادة[^\"«“\n]{0,200}?"
    r"(?:لتكون|ليكون|لتصبح|لتقرأ)\s*(?:بالنص|على\s+النحو)\s*(?:الآتي|الآتى|التالي)\s*[:：]?")
_REPEAL = re.compile(r"(?:إلغاء|ألغيت|أُلغيت|تلغى)\s+(?:هذه\s+)?المادة")
_PARTIAL = re.compile(r"الفقرة|البند|عبارة|كلمة|تعريف|إضافة|عجز|صدر\s+المادة")


def _quoted(s: str) -> str | None:
    s = s.strip()
    m = re.match(r'^[«"“]\s*(.*?)\s*[»"”]\s*\.?\s*$', s, re.S)
    if m:
        return m.group(1).strip()
    m = re.match(r'^[«"“](.*)', s, re.S)
    if m:  # opening quote, closing quote missing or followed by other notes
        body = m.group(1)
        end = max(body.rfind('"'), body.rfind("»"), body.rfind("”"))
        return (body[:end] if end > 0 else body).strip()
    return None


CURRENT = ("auto_ops", "auto_whole", "decree_ops", "qadha_edition", "added")  # methods that give a current wording to show


def consolidate(article: dict) -> tuple[str | None, str]:
    from .amend_ops import MERGED, REPEALED, NotApplied, added_article_text, apply_notes

    notes = article.get("amendments") or []
    if article.get("status") == "repealed":
        return None, "repealed"
    if not notes:
        added = added_article_text(article.get("text") or "")
        if added:
            return added, "added"
        return article.get("text") or "", "original"
    try:
        cur = apply_notes(article.get("text") or "", notes, article.get("num") or "", article.get("label") or "")
        if cur is REPEALED:
            return None, "repealed"
        if cur is MERGED:
            return None, "merged"
        if isinstance(cur, str) and cur.strip():
            return cur.strip(), "auto_ops"
    except NotApplied:
        pass
    last = notes[-1]
    m = _WHOLE.search(last)
    if m and not _PARTIAL.search(last[: m.start()]):
        q = _quoted(last[m.end():])
        if q and len(q) > 20:
            return q, "auto_whole"
    if _REPEAL.search(last) and not _PARTIAL.search(last):
        return None, "repealed"
    cur = article.get("current")
    if cur and cur.get("text"):
        return cur["text"], "qadha_edition"
    return None, "needs_review"


def from_qadha(qadha_dir, data_dir) -> dict:
    """For laws whose Qadha edition includes the latest BOE amendment (raw/qadha/_map.json), store the
    edition's wording of each amended article as article["current"] = {text, source}; consolidate() uses
    it for articles a partial amendment left as needs_review. Qadha editions carry typos: flagged."""
    import json
    from pathlib import Path

    from .ordinals import article_key

    qadha_dir, data_dir = Path(qadha_dir), Path(data_dir)
    mp = json.loads((qadha_dir / "_map.json").read_text(encoding="utf-8"))
    counts = {"laws": 0, "articles": 0}
    for pdf, meta in mp.items():
        ok = {g["boe_slug"]: set(g.get("older_than_boe_articles") or []) for g in meta["groups"]
              if g.get("boe_slug") and g.get("includes_latest_boe_amendment")}
        if not ok:
            continue
        ed = json.loads((qadha_dir / pdf.replace(".pdf", ".json")).read_text(encoding="utf-8"))
        texts: dict[str, dict[str, str]] = {}
        for a in ed["articles"]:
            k = article_key(a.get("law_article_heading") or "")
            if a.get("boe_slug") in ok and k and (a.get("law_text") or "").strip():
                texts.setdefault(a["boe_slug"], {}).setdefault(k, a["law_text"].strip())
        for slug, arts in texts.items():
            f = data_dir / "laws" / slug / "law.json"
            if not f.exists():
                continue
            law = json.loads(f.read_text(encoding="utf-8"))
            n = 0
            for a in law["articles"]:
                if a.get("amendments") and a["num"] in arts and a["num"] not in ok[slug]:
                    a["current"] = {"text": arts[a["num"]], "source": f"qadha-edition {pdf}"}
                    n += 1
            if n:
                f.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                counts["laws"] += 1
                counts["articles"] += n
    return counts
