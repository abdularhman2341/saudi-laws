"""Records whose text we must not present as clean statute text.

Two classes, found on the live site (2026-12-09):
- garbled: PDF extraction that reversed lam/alef ligature runs («املادة» for «المادة»,
  «احملاسبة» for «المحاسبة»). Detected per instrument: many words starting «امل» and few starting «الم».
- placeholder: a working title left by the fetcher («SOCPA file f48a (to verify)», English or
  «(includes …)» titles, «… نسخة PDF»).

The site and the MCP server withhold the text of these records and point to the official source
until the text is re-extracted and checked by a person.
"""

from __future__ import annotations

import re
import sqlite3
from functools import lru_cache

_AR = "ء-ي"
_BAD = re.compile(rf"(?<![{_AR}])[وبفلك]?امل[{_AR}]{{2,}}")
_GOOD = re.compile(rf"(?<![{_AR}])[وبفلك]?الم[{_AR}]{{2,}}")
_PLACEHOLDER = re.compile(r"to verify|\(includes|نسخة PDF|^SOCPA file", re.I)

REASONS = {
    "garbled": "نص هذه الوثيقة مستخرج آليًا من ملف PDF وفيه حروف مقلوبة، فلا نعرضه حتى نعيد استخراجه ونراجعه.",
    "placeholder": "هذه الوثيقة لم يُتحقق بعد من عنوانها ونصها، فلا نعرضها حتى نراجعها.",
}


def garbled(texts: list[str]) -> bool:
    bad = sum(len(_BAD.findall(t)) for t in texts)
    good = sum(len(_GOOD.findall(t)) for t in texts)
    return bad >= 5 and bad > 0.3 * good


def placeholder(title: str) -> bool:
    return bool(_PLACEHOLDER.search(title)) or not re.search(f"[{_AR}]", title)


def scan(db: sqlite3.Connection) -> dict[str, str]:
    """slug → reason for every record whose text must be withheld."""
    out: dict[str, str] = {}
    for slug, title in db.execute("SELECT slug, title FROM laws"):
        if placeholder(title):
            out[slug] = "placeholder"
    texts: dict[str, list[str]] = {}
    for law, text in db.execute("SELECT law, text FROM articles"):
        texts.setdefault(law, []).append(text or "")
    for slug, ts in texts.items():
        if slug not in out and garbled(ts):
            out[slug] = "garbled"
    return out


@lru_cache(maxsize=4)
def withheld_for(db_path: str) -> dict[str, str]:
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return scan(db)
    finally:
        db.close()


def display_title(title: str) -> str:
    """Drop fetcher suffixes such as « |HRSD»."""
    return re.sub(r"\s*\|\s*[A-Z]{2,}\s*$", "", title).strip()


@lru_cache(maxsize=4)
def ocr_for(db_path: str) -> frozenset[str]:
    """Records whose text came from OCR of a scanned PDF: the OCR leaves bidi marks (U+200E/U+200F) behind.
    Their text stays visible but carries a warning, since OCR can swap letters."""
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        marks: dict[str, int] = {}
        size: dict[str, int] = {}
        for law, text in db.execute("SELECT law, coalesce(text, '') FROM articles"):
            marks[law] = marks.get(law, 0) + text.count("\u200e") + text.count("\u200f")
            size[law] = size.get(law, 0) + len(text)
        return frozenset(k for k, m in marks.items() if m * 1000 > size[k] * 1)
    finally:
        db.close()
