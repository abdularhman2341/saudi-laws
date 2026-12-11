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

import json
import os
import re
import sqlite3
import sys
import unicodedata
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


def _cache_path(db_path: str) -> str:
    return db_path + ".quality.json"


def _cached(db_path: str) -> dict | None:
    """The scan takes seconds on a small server, so the image computes it once at build time
    (`python -m saudi_laws.quality <db>`) and the site starts without it. Ignored if older than the db."""
    p = _cache_path(db_path)
    try:
        if os.path.getmtime(p) >= os.path.getmtime(db_path):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    return None


@lru_cache(maxsize=4)
def withheld_for(db_path: str) -> dict[str, str]:
    c = _cached(db_path)
    if c is not None:
        return dict(c["withheld"])
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return scan(db)
    finally:
        db.close()


def display_title(title: str) -> str:
    """Drop fetcher suffixes such as « |HRSD» or trailing «|», normalize NFC and whitespace."""
    t = unicodedata.normalize("NFC", title or "")
    t = re.sub(r"\s*\|\s*(?:[A-Za-z0-9 _-]{0,30})?$", "", t)
    return re.sub(r"\s+", " ", t).strip()


@lru_cache(maxsize=4)
def ocr_for(db_path: str) -> frozenset[str]:
    """Records whose text came from OCR of a scanned PDF: the OCR leaves bidi marks (U+200E/U+200F) behind.
    Their text stays visible but carries a warning, since OCR can swap letters."""
    c = _cached(db_path)
    if c is not None:
        return frozenset(c["ocr"])
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        marks: dict[str, int] = {}
        size: dict[str, int] = {}
        for law, text in db.execute("SELECT law, coalesce(text, '') FROM articles"):
            marks[law] = marks.get(law, 0) + text.count("\u200e") + text.count("\u200f")
            size[law] = size.get(law, 0) + len(text)
        noted = {k for (k,) in db.execute("SELECT slug FROM laws WHERE note LIKE '%(OCR)%'")}  # reextract.OCR_NOTE
        return frozenset({k for k, m in marks.items() if m * 1000 > size[k] * 1} | noted)
    finally:
        db.close()


def precompute(db_path: str) -> str:
    withheld_for.cache_clear(); ocr_for.cache_clear()
    data = {"withheld": withheld_for(db_path), "ocr": sorted(ocr_for(db_path))}
    out = _cache_path(db_path)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return out


if __name__ == "__main__":
    print(precompute(sys.argv[1]))
