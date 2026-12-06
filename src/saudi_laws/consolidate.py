"""Current wording of an amended article.

BOE pages show an amended article's ORIGINAL wording; the amendments are notes under it.
consolidate() returns (current_text, method):
  "original"         no amendment: the text is current
  "auto_whole"       the latest note replaces the whole article with a quoted text, taken from the note
  "repealed"         the latest note repeals the whole article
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


def consolidate(article: dict) -> tuple[str | None, str]:
    notes = article.get("amendments") or []
    if article.get("status") == "repealed":
        return None, "repealed"
    if not notes:
        return article.get("text") or "", "original"
    last = notes[-1]
    m = _WHOLE.search(last)
    if m and not _PARTIAL.search(last[: m.start()]):
        q = _quoted(last[m.end():])
        if q and len(q) > 20:
            return q, "auto_whole"
    if _REPEAL.search(last) and not _PARTIAL.search(last):
        return None, "repealed"
    return None, "needs_review"
