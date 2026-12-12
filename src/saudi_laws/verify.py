"""Deterministic Saudi legal citation verifier over saudi-laws.db.

Extracts every statutory article reference («المادة 77 من نظام العمل», «المادتين (88) و(90) من نظام المحاكم التجارية»,
«المادة السابعة والسبعون من نظام العمل», «المادة 21 مكرر من نظام ...») and precedent ID («moj-35/4/5», «bogsup-v1-ga-1»)
from an Arabic draft and verifies existence, in-force vs repealed status, pending entry-into-force, and optional quote match.
"""

from __future__ import annotations

import re
import sqlite3

from . import quality
from .consolidate import CURRENT
from .normalize import normalize, search_key
from .store import article_num

_ART_SPEC = (
    r"(?:\d{1,4}(?:\s*[/\-]\s*[\u0621-\u064A\d]+)?(?:\s*مكرر[ةه]?)?|"
    r"[٠-٩]{1,4}(?:\s*[/\-]\s*[\u0621-\u064A٠-٩]+)?(?:\s*مكرر[ةه]?)?|"
    r"[\u0621-\u064A]{3,16}(?:\s+و[\u0621-\u064A]{3,16})?(?:\s+عشر[ةه]?)?(?:\s*مكرر[ةه]?)?)"
)

_LAW_TITLE_SPAN = (
    r"((?:اللائح[ةه]\s+التنفيذي[ةه]\s+ل)?(?:نظام|لائح[ةه]|تنظيم|قواعد|اتفاقي[ةه]|النظام\s+الأساسي)"
    r"(?:\s+(?!و?(?:ال)?(?:ماد[ةه]|مادتين|مواد|فقر[ةه]|بند|رقم|حكم|قرار|مبدأ|مبدا|سابقة)\b)[\u0621-\u064A\u064B-\u065F]{2,22}){1,7})"
)

_CITE_MULTI_RE = re.compile(
    rf"(?:المادتين|المواد|الماد[ةه]|ماد[ةه])\s*"
    rf"(?:رقم\s*)?"
    rf"\(?({_ART_SPEC})\)?"
    rf"(?:\s*[،,و]\s*\(?({_ART_SPEC})\)?)?"
    rf"(?:\s*[،,و]\s*\(?({_ART_SPEC})\)?)?"
    rf"\s+من\s+{_LAW_TITLE_SPAN}"
)

_PRECEDENT_ID_RE = re.compile(
    r"\b((?:moj|bog|bogsup|gstc|crsd|bfc|idc|demo)-[A-Za-z0-9/_\-\u0621-\u064A]{1,40})\b"
)

_QUOTE_AFTER_RE = re.compile(
    r"^\s*(?:على\s+أنه?|التي\s+تنص\s+على(?:\s+أنه?)?|تنص\s+على(?:\s+أنه?)?|ونصها|[:،-])?\s*[«\"]([^»\"]{18,500})[»\"]"
)

_TRAILING_STOP_WORDS = (
    "والتي", "الذي", "التي", "تنص", "ينص", "توجب", "يوجب", "تقرر", "يقرر",
    "بأن", "بان", "على", "علي", "في", "من", "إلى", "الي", "بشأن", "وفق", "وفقا",
    "الصادر", "السعودي", "المعدل", "النافذ", "حيث", "كما", "إذ", "لأن", "ولما",
    "والمادة", "والماده", "والمادتين", "والمواد", "والحكم", "والقرار", "وكذلك", "وأيضا", "أيضا",
)


def _trim_law_title(raw_title: str) -> str:
    words = raw_title.strip(" ،.,؛:()«»\"").split()
    while len(words) > 2 and words[-1].strip(" ،.,؛:") in _TRAILING_STOP_WORDS:
        words.pop()
    return " ".join(words)


def _parse_num(raw: str) -> str | None:
    s = normalize(raw)
    mukarrar = "مكرر" in s
    s_clean = re.sub(r"\bمكرر(?:ه)?\b", " ", s).strip()
    m = re.search(r"\b(\d{1,4})\b", s_clean)
    if m:
        n = str(int(m.group(1)))
        return f"{n}-مكرر" if mukarrar else n
    k = article_num(raw)
    return k if k else None


def _token_overlap(snippet: str, reference: str) -> float:
    s_toks = [w for w in search_key(snippet).split() if len(w) >= 2]
    if not s_toks:
        return 0.0
    r_set = set(search_key(reference).split())
    return sum(1 for w in s_toks if w in r_set) / len(s_toks)


def _resolve_law(db: sqlite3.Connection, raw_title: str) -> dict | None:
    key = search_key(raw_title)
    if not key:
        return None
    rows = db.execute(
        "SELECT slug, title, kind, status, source_url, "
        "(SELECT count(*) FROM articles a WHERE a.law=l.slug) AS articles_count "
        "FROM laws l ORDER BY CASE kind WHEN 'law' THEN 0 WHEN 'executive_regulation' THEN 1 ELSE 2 END, "
        "CASE WHEN coalesce(status,'ساري')='ساري' THEN 0 ELSE 1 END, length(title)"
    ).fetchall()

    pref = f"نظام {key}" if not key.startswith(("نظام ", "لائحه ", "اللائحه ", "تنظيم ", "قواعد ")) else key
    q_toks = set(key.split())
    best: tuple[float, dict] | None = None
    for slug, title, kind, status, source_url, n_art in rows:
        disp = quality.display_title(title or "")
        nt = search_key(disp)
        rec = {
            "slug": slug,
            "title": disp,
            "kind": kind,
            "status": status or "ساري",
            "source_url": source_url,
            "articles_count": int(n_art or 0),
        }
        if slug == key or nt == key or nt == pref:
            return rec
        l_toks = set(nt.split())
        if not q_toks or not l_toks:
            continue
        overlap = len(q_toks & l_toks) / len(q_toks)
        if overlap < 0.75:
            continue
        precision = len(q_toks & l_toks) / len(l_toks)
        score = overlap * 0.65 + precision * 0.35
        if kind == "law":
            score += 0.08
        if (status or "ساري") == "ساري":
            score += 0.05
        if best is None or score > best[0]:
            best = (score, rec)
    return best[1] if (best and best[0] >= 0.65) else None


def verify_citations(
    db: sqlite3.Connection,
    text: str,
    *,
    withheld: dict[str, str] | None = None,
    min_quote_overlap: float = 0.55,
) -> dict:
    """Verify every statutory article citation and precedent ID found in `text`."""
    wh = withheld or {}
    checks: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    for m in _CITE_MULTI_RE.finditer(text or ""):
        raw_law = _trim_law_title(m.group(4))
        tail = (text or "")[m.end(): m.end() + 560]
        qm = _QUOTE_AFTER_RE.match(tail)
        quote_str = qm.group(1).strip() if qm else None

        nums = [g for g in (m.group(1), m.group(2), m.group(3)) if g]
        for idx_n, raw_num in enumerate(nums):
            parsed = _parse_num(raw_num)
            if not parsed:
                continue
            dkey = ("article", raw_law, parsed)
            if dkey in seen:
                continue
            seen.add(dkey)
            q_use = quote_str if idx_n == len(nums) - 1 else None
            law = _resolve_law(db, raw_law)
            if not law:
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "law_not_found",
                    "passed": False,
                    "message_ar": f"لم يُعثر على نظام مطابق لـ «{raw_law}» في قاعدة البيانات.",
                })
                continue
            if law["slug"] in wh:
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "withheld_warning",
                    "passed": False,
                    "law_slug": law["slug"],
                    "law_title": law["title"],
                    "source_url": law.get("source_url"),
                    "message_ar": f"نص «{law['title']}» معزول مؤقتًا للمراجعة التحريرية — راجع المصدر الرسمي.",
                })
                continue

            row = db.execute(
                "SELECT num, label, text, current_text, consolidation, status FROM articles WHERE law=? AND num=?",
                (law["slug"], parsed),
            ).fetchone()
            if not row:
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "article_not_found",
                    "passed": False,
                    "law_slug": law["slug"],
                    "law_title": law["title"],
                    "article_num": parsed,
                    "source_url": law.get("source_url"),
                    "message_ar": f"المادة ({parsed}) غير موجودة في «{law['title']}» (إجمالي مواده: {law['articles_count']}).",
                })
                continue

            num, label, orig_text, cur_text, cons, art_status = row
            gone = (art_status == "repealed") or (cons in ("repealed", "merged"))
            use_cur = bool(cur_text and cons in CURRENT)
            eff = quality.clean_display_text(orig_text if gone else (cur_text if use_cur else orig_text))
            canonical = f"{label or f'المادة {num}'} من {law['title']}"
            law_status = law["status"]
            overlap = round(_token_overlap(q_use, eff), 3) if q_use else None

            if gone or law_status in ("ملغى", "منتهي"):
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "repealed_warning",
                    "passed": False,
                    "law_slug": law["slug"],
                    "law_title": law["title"],
                    "article_num": num,
                    "canonical_citation": canonical,
                    "effective_text": eff[:1000],
                    "source_url": law.get("source_url"),
                    "quote_overlap": overlap,
                    "message_ar": f"تحذير: {canonical} ملغاة أو نظامها غير سارٍ ({law_status}).",
                })
            elif law_status == "لم ينفذ بعد":
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "not_yet_in_force",
                    "passed": True,
                    "law_slug": law["slug"],
                    "law_title": law["title"],
                    "article_num": num,
                    "canonical_citation": canonical,
                    "effective_text": eff[:1000],
                    "source_url": law.get("source_url"),
                    "quote_overlap": overlap,
                    "message_ar": f"تنبيه نفاذ: {canonical} صحيحة لكن نظامها لم يدخل حيز النفاذ بعد.",
                })
            elif overlap is not None and overlap < min_quote_overlap:
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "quote_mismatch",
                    "passed": False,
                    "law_slug": law["slug"],
                    "law_title": law["title"],
                    "article_num": num,
                    "canonical_citation": canonical,
                    "effective_text": eff[:1000],
                    "source_url": law.get("source_url"),
                    "quote_overlap": overlap,
                    "message_ar": f"عدم تطابق اقتباس: النص المقتبس لـ {canonical} لا يطابق النص الساري (تطابق {int(overlap * 100)}%).",
                })
            else:
                checks.append({
                    "kind": "article",
                    "raw_citation": m.group(0),
                    "status": "verified_in_force",
                    "passed": True,
                    "law_slug": law["slug"],
                    "law_title": law["title"],
                    "article_num": num,
                    "canonical_citation": canonical,
                    "effective_text": eff[:1000],
                    "source_url": law.get("source_url"),
                    "quote_overlap": overlap,
                    "message_ar": f"موثّق وسارٍ: {canonical}.",
                })

    for m in _PRECEDENT_ID_RE.finditer(text or ""):
        pid = m.group(1).rstrip(".,،؛:)")
        dkey = ("precedent", pid, "")
        if dkey in seen:
            continue
        seen.add(dkey)
        pr = db.execute(
            "SELECT id, court, level, date_hijri, summary, source_url FROM precedents WHERE id=?",
            (pid,),
        ).fetchone()
        if not pr:
            checks.append({
                "kind": "precedent",
                "raw_citation": pid,
                "status": "precedent_not_found",
                "passed": False,
                "precedent_id": pid,
                "message_ar": f"لم يُعثر على الحكم/المبدأ «{pid}» في قاعدة البيانات.",
            })
        else:
            _, court, level, dt, summ, surl = pr
            checks.append({
                "kind": "precedent",
                "raw_citation": pid,
                "status": "verified_in_force",
                "passed": True,
                "precedent_id": pid,
                "canonical_citation": f"{court or 'محكمة'} ({dt or ''}) — {pid}",
                "effective_text": quality.clean_display_text(summ or "")[:500],
                "source_url": surl,
                "message_ar": f"سابقة قضائية موثّقة: {court or 'محكمة'} ({level or ''}).",
            })

    verified = sum(1 for c in checks if c["status"] == "verified_in_force")
    warnings = sum(1 for c in checks if c["status"] in ("not_yet_in_force", "repealed_warning", "withheld_warning"))
    failed = sum(1 for c in checks if not c["passed"])
    issues = [c["message_ar"] for c in checks if not c["passed"] or c["status"] == "not_yet_in_force"]
    return {
        "passed": failed == 0,
        "total_citations": len(checks),
        "verified_count": verified,
        "warning_count": warnings,
        "failed_count": failed,
        "checks": checks,
        "issues_ar": issues,
    }
