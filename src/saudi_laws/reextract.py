"""Load regulations re-extracted from their PDFs (raw/regulations-reextract on branch data/boe-all), and
split articles whose heading the first extraction missed.

The first regulation fetcher (save_doc.py) skipped any heading containing the letters «من», so «المادة
الثامنة» (8, 18, 28 …) was never a heading and its text stayed inside the article before it. split_missed()
finds such heading lines inside an article and splits them out, but only when the heading's number is the
one missing from the sequence (the article before + 1), so a reference to another article is never split.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import difflib

from .normalize import normalize
from .ordinals import _HUNDREDS, _TENS, _UNITS, article_key

# a line that is only a heading: «المادة الثامنة:», «:المادة الثامنة» (PDF text runs reversed), «النظام/ المادة الثانية:»
_HEADING = re.compile(r"^\s*[:：]?\s*(?:النظام\s*/\s*)?(المادة\s+[^\n:：()\d]{2,40}?)\s*[:：]?\s*$")

OCR_NOTE = "نص مستخرج بالتعرف الضوئي (OCR) من ملف PDF مصوّر، وقد تتبدّل فيه بعض الحروف أو الأرقام."


def _int(num: str) -> int | None:
    return int(num) if num and num.isdigit() else None


def split_missed(articles: list[dict]) -> tuple[list[dict], int]:
    """Articles with every missed «المادة N» heading split out. Returns (articles, how many were split)."""
    out: list[dict] = []
    added = 0
    nums = {a.get("num") for a in articles}
    for a in articles:
        out.append(a)
        n = _int(a.get("num") or "")
        if n is None:
            continue
        lines = (a.get("text") or "").split("\n")
        cur, buf = out[-1], []
        for ln in lines:
            m = _HEADING.match(ln)
            k = article_key(m.group(1)) if m else None
            if k and _int(k) == _int(cur["num"]) + 1 and k not in nums and "\n".join(buf).strip():
                cur["text"] = "\n".join(buf).strip()
                cur = {**{x: a[x] for x in a if x not in ("num", "label", "text", "seq")},
                       "num": k, "label": m.group(1).strip() + ":", "text": ""}
                out.append(cur)
                nums.add(k)
                buf = []
                added += 1
            else:
                buf.append(ln)
        cur["text"] = "\n".join(buf).strip()
        if cur is not out[-1] or cur is a or cur["text"]:
            continue
        # a heading with nothing after it (end of a page): not an article, put it back
        out.pop()
        nums.discard(cur["num"])
        added -= 1
        out[-1]["text"] = (out[-1]["text"] + "\n" + cur["label"].rstrip(":")).strip()
    if any("seq" in a for a in articles):
        for i, a in enumerate(out, 1):
            a["seq"] = i
    return out, added


def split_text(text: str) -> list[dict]:
    """Split a whole text at heading lines «المادة …» / «النظام/ المادة …» numbered 1, 2, 3 … in order."""
    parts: list[dict] = []
    expect = 1
    buf: list[str] = []
    lead: list[str] = []
    for ln in text.split("\n"):
        m = _HEADING.match(ln)
        k = article_key(m.group(1)) if m else None
        if k and _int(k) == expect:
            if parts:
                parts[-1]["text"] = "\n".join(buf).strip()
            else:
                lead = buf
            parts.append({"num": k, "label": m.group(1).strip() + ":", "text": ""})
            buf = []
            expect += 1
        else:
            buf.append(ln)
    if parts:
        parts[-1]["text"] = "\n".join(buf).strip()
    return parts if len(parts) >= 3 else []


_VOCAB = [*_UNITS, *_TENS, "عشره", *_HUNDREDS]


def fuzzy_key(label: str) -> str | None:
    """article_key() of an OCR'd heading whose words have a letter or two wrong («الخايسة والخمسون»)."""
    if not label or re.search(r"\d", label):
        return None
    words = []
    for w in re.sub(r"[^\w\s]", " ", normalize(label)).split():
        if w in ("الماده", "ماده"):
            continue
        lead = "و" if w.startswith("و") and len(w) > 4 else ""
        best = difflib.get_close_matches(w[len(lead):], _VOCAB, n=1, cutoff=0.75)
        if not best:
            return None
        words.append(lead + best[0])
    return article_key(" ".join(words)) if words else None


def renumber(articles):
    """In an extracted text, fix a number read wrongly from its heading: where an article's number repeats an
    earlier one or goes backwards, read the heading again with fuzzy_key() and keep that if it fits the order."""
    used, prev, out = set(), 0, []
    for a in articles:
        n = _int(a["num"])
        if n is not None and (a["num"] in used or n <= prev):
            k = fuzzy_key(a.get("label") or "")
            if k and _int(k) and _int(k) > prev and k not in used:
                a = dict(a, num=k)
        used.add(a["num"])
        prev = max(prev, _int(a["num"]) or 0)
        out.append(a)
    return out


_TOC = re.compile(r"\.{8,}|…{3,}")


def tidy(articles):
    """Drop table-of-contents entries and give repeated numbers a ~2, ~3 suffix."""
    keep = [a for a in articles if not (len(a["text"]) < 400 and _TOC.search(a["text"]))]
    seen, out = {}, []
    for a in keep:
        n = seen.get(a["num"], 0) + 1
        seen[a["num"]] = n
        out.append(dict(a, num=a["num"] if n == 1 else f"{a['num']}~{n}"))
    return out


def rough(articles) -> str | None:
    """Why a re-extracted article list is too unreliable to show (numbers repeat or most are missing)."""
    if len(articles) < 5:
        return None
    rep = sum("~" in a["num"] for a in articles) / len(articles)
    nums = {int(a["num"]) for a in articles if a["num"].isdigit()}
    cover = len(nums) / max(nums) if nums else 1
    empty = sum(not a["text"].strip() for a in articles) / len(articles)
    if empty >= 0.1:
        return f"{empty:.0%} of articles have no text"
    if rep >= 0.15:
        return f"{rep:.0%} of article numbers repeat"
    if cover < 0.7:
        return f"only {cover:.0%} of article numbers found"
    return None


def load(reextract_dir, data_dir, skip: set[str] | None = None) -> dict:
    """Replace the articles of each re-extracted regulation in data/laws/<slug>/law.json."""
    rdir, data_dir = Path(reextract_dir), Path(data_dir)
    result = json.loads((rdir / "_result.json").read_text(encoding="utf-8"))
    counts = {"loaded": 0, "one_text": 0, "skipped": [], "ocr": 0, "held": {}}
    for slug, r in sorted(result.items()):
        f = data_dir / "laws" / slug / "law.json"
        if not r.get("ok") or not f.exists() or slug in (skip or set()):
            counts["skipped"].append(slug)
            continue
        ex = json.loads((rdir / slug / "articles.json").read_text(encoding="utf-8"))
        arts = [{"num": a["num"], "label": a.get("label"), "text": a["text"]} for a in ex.get("articles") or []]
        if not arts:
            arts = split_text((rdir / slug / "text.txt").read_text(encoding="utf-8"))
        if not arts:
            arts = [{"num": "1", "label": "النص", "text": (rdir / slug / "text.txt").read_text(encoding="utf-8").strip()}]
            counts["one_text"] += 1
        arts, _ = split_missed(arts)
        arts = renumber(arts)
        arts = tidy(arts)
        why = rough(arts) or (r.get("hold") and "hold")
        if why:
            counts["held"][slug] = why
            continue
        law = json.loads(f.read_text(encoding="utf-8"))
        law["articles"] = [{"num": a["num"], "seq": i + 1, "label": a.get("label"), "text": a["text"], "changed": False,
                            "status": "in_force", "amendments": []} for i, a in enumerate(arts)]
        src = law.setdefault("source", {})
        src["sha256"] = ex.get("sha256") or r.get("sha256") or src.get("sha256")
        src["fetched_at"] = ex.get("fetched_at") or r.get("fetched_at")
        law["extraction"] = {"method": r.get("method"), "ocr": bool(ex.get("ocr")), "reextracted": "2026-12-10"}
        if ex.get("ocr"):
            law["note"] = OCR_NOTE
            counts["ocr"] += 1
        f.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        counts["loaded"] += 1
    return counts


def fix_all(data_dir) -> dict:
    """split_missed() over every regulation and decision in data/laws."""
    data_dir = Path(data_dir)
    out = {"instruments": 0, "articles": 0}
    for f in sorted((data_dir / "laws").glob("*/law.json")):
        law = json.loads(f.read_text(encoding="utf-8"))
        if law.get("kind") in (None, "law"):
            continue
        arts, n = split_missed(law["articles"])
        if n:
            law["articles"] = arts
            f.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            out["instruments"] += 1
            out["articles"] += n
    return out
