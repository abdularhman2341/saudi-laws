"""Article-level links from a law to the regulation articles that implement it.

Executive regulations and many ministerial rules open each article with the law article it implements:
«في تنفيذ أحكام (المادة السادسة) من النظام»، «في تنفيذ أحكام الفقرة (2) من (المادة الثانية عشرة) من النظام»،
«في تنفيذ أحكام المواد (الثانية والعشرون، والثالثة والعشرون) من النظام». That sentence is the regulation's own
statement of which law article it fills, so a delegation clause in that law article is linked to that
regulation article (status "linked": automatic, not yet reviewed by a person).

Usage: saudi-laws link-articles  (rewrites data/laws/<law>/delegations.json, prints counts)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .normalize import normalize
from .ordinals import article_key

# «تنفيذ أحكام» … up to «من النظام» / «من نظام …», within the opening of the article
_IMPL = re.compile(r"(?:تنفيذ|تطبيق)\s*(?:ا|أ)?حكا?م?\s*(?P<what>.{0,160}?)\s*من\s*(?:هذا\s+)?(?:ال)?نظا\s*م")
_ARTS = re.compile(r"(?:ال)?(?:ماد\s*ة|مواد|مادتين|المادتين)\s*[)(]?\s*(?P<list>[^)(]{2,140}?)\s*[)(]?\s*(?=$|من\b)")


def implemented(text: str) -> list[str]:
    """Law article numbers a regulation article says it implements (empty when it does not say)."""
    head = re.sub(r"[ـ]", "", re.sub(r"\s+", " ", text[:400]))   # tatweel: «اســـتمر»
    m = _IMPL.search(head)
    if not m:
        return []
    what = re.sub(r"\s*[)(]\s*و\s*[)(]\s*", "، ", m.group("what"))      # «المادتين (أ) و (ب)»
    a = _ARTS.search(what)
    if not a:
        return []
    out = []
    lst = a.group("list")
    parts = re.split(r"\s*[،,]\s*", lst)
    for p in parts:
        p = re.sub(r"^و", "", p.strip())
        k = article_key(p)
        if k and k not in out:
            out.append(k)
    return out


OCR_MARK = re.compile("[\u200e\u200f]")
_SLASH = re.compile(r"^(\d+)\s*/\s*\d+")


def _issued_key(law: dict) -> str:
    y = re.search(r"1[34]\d\d", law.get("issued_hijri") or "")
    return y.group(0) if y else "0"


_MENTION = re.compile(r"(?:ال|لل|بال|وفق\s*ال|حسب\s*ال)?ماد\s*ة\s*[)(]?\s*(?P<n>[0-9٠-٩]{1,3}|[^\s)(]+(?:\s+و[^\s)(]+)?(?:\s+بعد\s+ال\S+)?)\s*[)(]?\s*من\s*(?:هذا\s+)?(?:ال)?نظام(?!\s+[^\s.،:؛]{2,}\s+(?!ال?لائح))")
_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def mentioned(text: str) -> list[str]:
    """Law articles a regulation article cites by number («وفق المادة (12) من النظام»)."""
    out = []
    for m in _MENTION.finditer(re.sub(r"[\u0640]", "", text or "")):
        k = article_key(m.group("n").translate(_DIG))
        if k and k not in out:
            out.append(k)
    return out


def _is_exec_reg(reg: dict) -> bool:
    return reg.get("kind") == "executive_regulation" or normalize(reg["title"]).startswith(("اللايحه التنفيذيه", "اللوايح التنفيذيه"))


_PREAMBLE_CITE = re.compile(
    r"(?:بناء[ًًا]?\s+على|استناد[ًًا]?\s+إلى|عمل[ًًا]?\s+ب|تنفيذ[ًًا]?\s+ل|وفق[ًًا]?\s+ل)"
    r"\s*(?:أحكام\s+)?(?:الفقرة\s*\([^)]+\)\s*من\s+)?(?:ال)?(?:مادة|مادتين|مواد)\s*[)(]?\s*"
    r"(?P<arts>[^)(]{1,80}?)\s*[)(]?\s*من\s+(?P<law>نظام\s+[^\n،.؛:()]{4,90})"
)


def _preamble_matches(text: str, norm_law_titles: dict[str, str]) -> list[tuple[str, str, str]]:
    """Extract explicit statutory basis from a decision/rules preamble:
    «بناءً على المادة (العشرين) من نظام العمل» -> [(law_slug, article_num, matched_quote)]."""
    head = re.sub(r"[\u0640]", "", re.sub(r"\s+", " ", (text or "")[:1200]))
    hits: list[tuple[str, str, str]] = []
    for m in _PREAMBLE_CITE.finditer(head):
        law_phrase = normalize(m.group("law")).strip()
        matched_slug = None
        for nt, slug in norm_law_titles.items():
            if law_phrase.startswith(nt) or nt in law_phrase:
                matched_slug = slug
                break
        if not matched_slug:
            continue
        raw_arts = re.sub(r"\s*[)(]\s*و\s*[)(]\s*", "، ", m.group("arts"))
        for part in re.split(r"\s*[،,]\s*", raw_arts):
            part = re.sub(r"^و", "", part.strip())
            k = article_key(part.translate(_DIG))
            if k:
                hits.append((matched_slug, k, m.group(0)[:180]))
    return hits


def build_map(data: Path, skip: set[str] = frozenset()) -> dict[str, dict[str, tuple[str, str, str]]]:
    """parent law → law article → (regulation slug, regulation article, how), best evidence first:
    1. the regulation article says it implements the law article («في تنفيذ أحكام المادة …»), or is numbered
       after it («3/1»); 2. a Qadha consolidated edition prints it under the law article (links.json);
    3. a ministerial/authority decision explicitly cites the law article in its opening preamble («بناءً على المادة ... من نظام ...»).
    Newest regulation wins within a rank. A regulation article that merely cites a law article by number is not
    enough (tested 2026-12-10: too many wrong links), nor is any regulation OCR'd from a scan."""
    found: dict[str, dict[str, list[tuple]]] = {}

    def add(parent, num, rank, issued, slug, art, how):
        found.setdefault(parent, {}).setdefault(num, []).append((rank, -int(issued), slug, art, how))

    # Build normalized title map for in-force laws (longest titles first to avoid prefix collisions)
    law_titles_list: list[tuple[str, str]] = []
    for f in sorted((data / "laws").glob("*/law.json")):
        obj = json.loads(f.read_text(encoding="utf-8"))
        if obj.get("kind") == "law" and obj.get("title"):
            nt = normalize(obj["title"]).strip()
            if len(nt) >= 8:
                law_titles_list.append((nt, obj["slug"]))
    law_titles_list.sort(key=lambda x: -len(x[0]))
    norm_law_titles = dict(law_titles_list)

    for f in sorted((data / "laws").glob("*/law.json")):
        reg = json.loads(f.read_text(encoding="utf-8"))
        if reg["slug"] in skip or reg.get("kind") == "law":
            continue
        if any(OCR_MARK.search(a.get("text") or "") for a in reg["articles"][:20]):
            continue          # OCR'd from a scanned PDF: its article numbers may be misread
        issued = _issued_key(reg)
        parent = reg.get("parent")
        if parent:
            # regulations numbered «3/1، 3/2» after the law article they implement (المرافعات أمام ديوان المظالم، التنفيذ…)
            slashed = sum(1 for a in reg["articles"] if _SLASH.match(a["num"])) >= max(4, len(reg["articles"]) // 2)
            for a in reg["articles"]:
                nums = implemented(a.get("text") or "")
                if not nums and slashed and _SLASH.match(a["num"]):
                    nums = [_SLASH.match(a["num"]).group(1)]
                for num in nums:
                    add(parent, num, 1, issued, reg["slug"], a["num"], "implements")
        # Rank 3: explicit statutory basis in opening preamble of ministerial/Council decisions & rules
        if reg.get("kind") in ("decision", "rules") and reg.get("articles"):
            first_text = reg["articles"][0].get("text") or ""
            for p_slug, art_num, _quote in _preamble_matches(first_text, norm_law_titles):
                add(p_slug, art_num, 3, issued, reg["slug"], reg["articles"][0]["num"], "preamble_exact")
    for f in sorted((data / "laws").glob("*/links.json")):
        for k in json.loads(f.read_text(encoding="utf-8")):
            if k.get("relation") == "implements" and k["to"].get("article") and k["to"]["law"] not in skip:
                add(k["from"]["law"], k["from"]["article"], 2, "0", k["to"]["law"], k["to"]["article"], "qadha")
    out: dict[str, dict[str, tuple[str, str, str]]] = {}
    for parent, arts in found.items():
        for num, cands in arts.items():
            best = min(cands, key=lambda c: (c[0], c[1]))
            out.setdefault(parent, {})[num] = (best[2], best[3], best[4])
    return out


def link(data: Path, skip: set[str] = frozenset()) -> dict:
    """Point every unlinked delegation (or one linked to a whole regulation with no article) at the
    regulation article that says it implements the delegating law article."""
    m = build_map(data, skip)
    counts = {"laws": 0, "linked": 0, "refined": 0, "law_articles": sum(len(v) for v in m.values())}
    for parent, arts in sorted(m.items()):
        f = data / "laws" / parent / "delegations.json"
        law_file = data / "laws" / parent / "law.json"
        if not f.exists() or not law_file.exists():
            continue
        law = json.loads(law_file.read_text(encoding="utf-8"))
        held = {a["num"] for a in law["articles"]}
        dels = json.loads(f.read_text(encoding="utf-8"))
        changed = False
        for d in dels:
            hit = arts.get(d["num"])
            if not hit or d["num"] not in held or d["status"] in ("verified", "rejected", "not_issued"):
                continue
            t = d.get("target") or {}
            if d["status"] == "linked" and (t.get("article") or (t.get("law") and t["law"] != hit[0])):
                continue          # already points at an article, or at another instrument on purpose
            was = d["status"]
            d["status"], d["target"] = "linked", {"law": hit[0], "article": hit[1]}
            d["method"] = hit[2]
            d["note"] = {"implements": f"auto: {hit[0]} article {hit[1]} says it implements article {d['num']}",
                         "qadha": f"auto: Qadha edition prints {hit[0]} article {hit[1]} under article {d['num']}",
                         "preamble_exact": f"auto: {hit[0]} preamble explicitly cites article {d['num']}",
                         "cites": f"auto: {hit[0]} article {hit[1]} cites article {d['num']}"}[hit[2]]
            counts[hit[2]] = counts.get(hit[2], 0) + 1
            counts["refined" if was == "linked" else "linked"] += 1
            changed = True
        if changed:
            f.write_text(json.dumps(dels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            counts["laws"] += 1
    return counts
