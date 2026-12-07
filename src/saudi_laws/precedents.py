"""Import published judgments (Ministry of Justice judgments portal, raw/judgments/moj/shards/*.jsonl.gz)
and link each one to the law articles it cites.

A citation is «المادة (n) من نظام X» / «من اللائحة التنفيذية لنظام X» / «من النظام ذاته».
X is matched to a law in the dataset by its title (longest match), and n must be an article
of that law (or of its executive regulation). Links are automatic (relation "cites");
nothing is verified by a person.

Output: data/precedents/moj-<shard>.jsonl, one judgment per line, only judgments with at least
one matched citation. The judgment text stays in raw/; the record keeps the citing sentence.
"""

from __future__ import annotations

import gzip
import html
import json
import re
from pathlib import Path

from .normalize import normalize
from .ordinals import article_key

API = "https://laws-gateway.moj.gov.sa/apis/legislations/v1/Judgements/get-details?id="
_TAG = re.compile(r"<[^>]+>")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# «المادة (٣٠/١) من نظام …», «للمادة التاسعة عشر من اللائحة التنفيذية لنظام …», «المواد (1، 2) من النظام ذاته»
_CITE = re.compile(
    r"(?:ال|لل|بال|وال|وبال|فال)?(?:مادة|مواد)\s*(?:رقم\s*)?(?P<nums>\([^)]{1,40}\)|[0-9]+(?:\s*/\s*[0-9]+)?|(?:\S+\s+){0,3}?\S+?)"
    r"\s*(?:\S+\s*\(\s*[0-9]+\s*\)\s*)?من\s+(?P<law>(?:اللائحة|لائحة|النظام|نظام)[^\n.:؛\"(]{0,90})")


def _plain(h: str | None) -> str:
    return html.unescape(_TAG.sub(" ", h or "")).translate(_DIGITS)


def _nums(s: str) -> list[str]:
    s = s.strip("() ")
    if not re.search(r"[0-9]", s):
        k = article_key(s)
        return [k] if k else []
    out = []
    for part in re.split(r"[،,]|\s+و\s*", s):
        m = re.match(r"\s*([0-9]+)", part)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


class LawIndex:
    def __init__(self, data: Path):
        self.titles: list[tuple[str, str]] = []
        self.articles: dict[str, set[str]] = {}
        self.regulation: dict[str, list[str]] = {}
        laws = []
        for f in sorted((data / "laws").glob("*/law.json")):
            law = json.loads(f.read_text(encoding="utf-8"))
            laws.append(law)
            self.articles[law["slug"]] = {a["num"] for a in law["articles"]}
        best: dict[str, tuple] = {}
        for law in laws:
            if law["kind"] == "law":
                t = normalize(re.sub(r"\s*\(.*?\)\s*", " ", law["title"])).strip()
                rank = (law.get("status") in ("ملغى", "repealed"), -int(re.sub(r"\D", "", law.get("issued_hijri") or "0")[:8] or 0))
                if t not in best or rank < best[t][0]:
                    best[t] = (rank, law["slug"])
            elif law["kind"] == "executive_regulation" and law.get("parent") and law.get("status") != "مشروع":
                self.regulation.setdefault(law["parent"], []).append(law["slug"])
        self.titles = sorted(((t, s) for t, (_, s) in best.items()), key=lambda x: -len(x[0]))
        for p, regs in self.regulation.items():
            regs.sort(key=lambda s: -len(self.articles[s]))

    def law(self, phrase: str) -> str | None:
        n = normalize(phrase).strip()
        for t, slug in self.titles:
            if n.startswith(t) and (len(n) == len(t) or not n[len(t)].isalnum()):
                return slug
        return None


def cites_in(text: str, idx: LawIndex) -> list[dict]:
    out, last_law = [], None
    for m in _CITE.finditer(text):
        target = m.group("law")
        n = normalize(target)
        reg = n.startswith(("اللائحه", "لائحه"))
        if n.startswith("النظام"):
            slug = last_law
        else:
            rest = re.sub(r"^(اللائحة|لائحة)\s+التنفيذية\s+(ل|في\s+|من\s+)?", "", target) if reg else target
            slug = idx.law(rest if not reg else ("نظام" + rest[len("نظام"):] if rest.startswith("نظام") else rest))
            if slug and not reg:
                last_law = slug
        if not slug:
            continue
        laws = idx.regulation.get(slug, []) if reg else [slug]
        for num in _nums(m.group("nums")):
            hit = next((s for s in laws if num in idx.articles.get(s, ())), None)
            if hit:
                quote = re.sub(r"\s+", " ", text[max(0, m.start() - 120): m.end() + 180]).strip()
                out.append({"law": hit, "article": num, "relation": "cites", "quote": quote})
    seen, uniq = set(), []
    for c in out:
        k = (c["law"], c["article"])
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


def to_precedent(rec: dict, idx: LawIndex) -> dict | None:
    d = rec.get("detail") or {}
    lst = rec.get("list") or {}
    text = _plain(d.get("judgmentTextofRulling")) + "\n" + _plain(d.get("appealTextofRulling"))
    cites = cites_in(text, idx)
    if not cites:
        return None
    jno = d.get("judgmentNumber") or lst.get("judgementNumber")
    appeal = d.get("hasAppeal") and d.get("appealNumber")
    return {
        "id": f"moj-{jno or rec['id'][:16]}",
        "court": " - ".join(x for x in [d.get("judgmentCourtName") or lst.get("courtName"), d.get("judgmentCityName") or lst.get("city")] if x),
        "case_no": lst.get("caseNumber"),
        "judgment_no": jno,
        "date_hijri": d.get("judgmentHijriiDate") or lst.get("judgementDate"),
        "publication": "منصة الأحكام القضائية، وزارة العدل" + (f"؛ حكم الاستئناف {d.get('appealNumber')} في {d.get('appealHijriiDate')}" if appeal else ""),
        "principle": None,
        "summary": None,
        "source_url": API + rec["id"],
        "sha256": rec.get("sha256"),
        "fetched_at": rec.get("fetched_at"),
        "cites": cites,
    }


def import_shards(src: Path, data: Path) -> dict:
    idx = LawIndex(data)
    out_dir = data / "precedents"
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {"judgments": 0, "with_cites": 0, "cites": 0}
    ids: set[str] = set()
    for shard in sorted(src.glob("judgments-*.jsonl.gz")):
        rows = []
        with gzip.open(shard, "rt", encoding="utf-8") as f:
            for line in f:
                counts["judgments"] += 1
                p = to_precedent(json.loads(line), idx)
                if p:
                    if p["id"] in ids:
                        p["id"] += "-" + re.sub(r"[^A-Za-z0-9]", "", p["source_url"].rsplit("=", 1)[-1])[:8]
                    ids.add(p["id"])
                    rows.append(p)
                    counts["cites"] += len(p["cites"])
        counts["with_cites"] += len(rows)
        name = "moj-" + shard.name.removeprefix("judgments-").removesuffix(".jsonl.gz") + ".jsonl"
        (out_dir / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return counts


COMMITTEES = {"gstc": "الأمانة العامة للجان الزكوية والضريبية والجمركية",
              "crsd": "لجان الفصل في منازعات الأوراق المالية",
              "idc": "لجان الفصل في المنازعات والمخالفات التأمينية",
              "bfc": "لجنة المنازعات المصرفية والتمويلية"}
_HDATE = re.compile(r"(1[34]\d\d)\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})|(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(1[34]\d\d)")


def _date_from_text(text: str) -> str | None:
    m = _HDATE.search(text[:3000])
    if not m:
        return None
    y, mo, d = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(6), m.group(5), m.group(4))
    return f"{y}-{int(mo):02d}-{int(d):02d}"


def committee_to_precedent(rec: dict, idx: LawIndex) -> dict | None:
    text = (rec.get("text") or "").translate(_DIGITS)
    cites = cites_in(text, idx)
    if not cites:
        return None
    src = rec.get("source") or ""
    kind = rec.get("kind") or "decision"
    return {
        "id": f"{src}-{rec['id']}",
        "court": " - ".join(x for x in [rec.get("body") or COMMITTEES.get(src, src), rec.get("city")] if x),
        "case_no": None,
        "judgment_no": rec.get("number"),
        "date_hijri": rec.get("date_hijri") or _date_from_text(text),
        "publication": " ؛ ".join(x for x in [COMMITTEES.get(src, src), kind, rec.get("collection"),
                                             f"استئناف للقرار {rec['appeal_of']}" if rec.get("appeal_of") else None,
                                             "نص آلي من PDF" if rec.get("text_method") else None] if x),
        "principle": rec.get("title") if kind == "principles" else None,
        "summary": None,
        "source_url": rec.get("url"),
        "sha256": rec.get("pdf_sha256") or rec.get("html_sha256"),
        "fetched_at": rec.get("fetched_at"),
        "cites": cites,
    }


def import_committees(src: Path, data: Path) -> dict:
    """raw/committees/<source>/shards/docs-*.jsonl.gz → data/precedents/<source>-*.jsonl.
    Compendia (many decisions in one PDF) are kept whole for now: one record citing all the articles it cites."""
    idx = LawIndex(data)
    out_dir = data / "precedents"
    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict = {}
    for shard in sorted(src.glob("*/shards/docs-*.jsonl.gz")):
        source = shard.parent.parent.name
        c = counts.setdefault(source, {"docs": 0, "with_cites": 0, "needs_ocr": 0})
        rows = []
        with gzip.open(shard, "rt", encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                c["docs"] += 1
                if (rec.get("text_version") or 1) < 2:
                    # v1 text extraction reversed digits, lam-alef and word order: skip until re-extracted
                    c["skipped_v1"] = c.get("skipped_v1", 0) + 1
                    continue
                c["needs_ocr"] += bool(rec.get("needs_ocr"))
                p = committee_to_precedent(rec, idx)
                if p:
                    rows.append(p)
        c["with_cites"] += len(rows)
        name = f"{source}-" + shard.name.removeprefix("docs-").removesuffix(".jsonl.gz") + ".jsonl"
        (out_dir / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return counts
