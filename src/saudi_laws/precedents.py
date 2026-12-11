"""Import published judgments (Ministry of Justice judgments portal, raw/judgments/moj/shards/*.jsonl.gz)
and link each one to the law articles it cites.

A citation is «المادة (n) من نظام X» / «من اللائحة التنفيذية لنظام X» / «من النظام ذاته».
X is matched to a law in the dataset by its title (longest match), and n must be an article
of that law (or of its executive regulation). Links are automatic (relation "cites");
nothing is verified by a person.

Output: data/precedents/moj-<shard>.jsonl, one judgment per line, only judgments with at least
one matched citation. The record keeps the citing sentence.
The full text of each kept judgment (and its appeal) goes to data/precedent-texts/moj-<shard>.jsonl.gz,
paragraph by paragraph as the portal published it, so the site can show, copy and download it.
"""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import re
from pathlib import Path

from .classify import case_type, from_court_name
from .normalize import normalize
from .ordinals import article_key

PORTAL = "https://laws.moj.gov.sa/ar/JudicialDecisionsList/"   # + <courtType>/<id>: the portal's page for one judgment
API = "https://laws-gateway.moj.gov.sa/apis/legislations/v1/Judgements/get-details?id="
_TAG = re.compile(r"<[^>]+>")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# «المادة (٣٠/١) من نظام …», «للمادة التاسعة عشر من اللائحة التنفيذية لنظام …», «المواد (1، 2) من النظام ذاته», «المادة (93) والمادة (105) من ذات النظام»
_CITE = re.compile(
    r"(?:ال|لل|بال|وال|وبال|فال)?(?:مادة|مواد)\s*(?:رقم\s*)?"
    r"(?P<nums>(?:\([^)]{1,40}\)|[0-9]+(?:\s*/\s*[0-9]+)?|(?:\S+\s+){0,3}?\S+?)"
    r"(?:\s*و\s*(?:ال|لل|بال)?مادة\s*(?:رقم\s*)?(?:\([^)]{1,40}\)|[0-9]+))*)"
    r"\s*(?:\S+\s*\(\s*[0-9]+\s*\)\s*)?من\s+(?P<law>(?:اللائحة|لائحة|ذات\s+النظام|نفس\s+النظام|النظام|نظام)[^\n.:؛،,\"(]{0,90})")


def _plain(h: str | None) -> str:
    return html.unescape(_TAG.sub(" ", h or "")).translate(_DIGITS)


_BREAK = re.compile(r"(?i)<\s*(?:br\s*/?|/p|/div|/li|/h\d)\s*>")


def paragraphs(h: str | None) -> str:
    """Published HTML → plain paragraphs, one per line, digits and wording exactly as published."""
    t = html.unescape(_TAG.sub(" ", _BREAK.sub("\n", h or "")))
    lines = (re.sub(r"[ \t\u00a0]+", " ", x).strip() for x in t.split("\n"))
    return "\n".join(x for x in lines if x)


def text_record(rec: dict, pid: str) -> dict:
    d = rec.get("detail") or {}
    lst = rec.get("list") or {}
    return {"id": pid, "court_type": str(lst.get("courtType") or ""), "portal_id": rec["id"],
            "judgment": paragraphs(d.get("judgmentTextofRulling")),
            "appeal": paragraphs(d.get("appealTextofRulling"))}


def write_texts(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
        f.write(body)


def _nums(s: str) -> list[str]:
    s = s.strip("() ")
    if not re.search(r"[0-9]", s):
        k = article_key(s)
        return [k] if k else []
    out = []
    for part in re.split(r"[،,]|\s+و\s*(?:(?:ال|لل|بال)?مادة\s*(?:رقم\s*)?)?", s):
        m = re.match(r"\s*\(?\s*([0-9]+)", part)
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
        if n.startswith(("النظام", "ذات النظام", "نفس النظام")):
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


CIRCUIT_NAME = {"تجارية": "الدائرة التجارية", "عمالية": "الدائرة العمالية", "أحوال شخصية": "دائرة الأحوال الشخصية",
                "جزائية": "الدائرة الجزائية", "عامة": "الدائرة العامة", "إدارية": "الدائرة الإدارية", "تحكيم": "دائرة التحكيم"}
COURT_LEVEL = {"1": "ابتدائي", "2": "استئناف", "3": "المحكمة العليا"}


def clean_court(name: str | None) -> str:
    """«المحكمة العليا -  الهيئة الدائمة » → «المحكمة العليا - الهيئة الدائمة»; «التجاري - القديم» → «المحكمة التجارية»."""
    n = re.sub(r"\s+", " ", name or "").strip()
    return "المحكمة التجارية" if n.startswith("التجاري") else n


def to_precedent(rec: dict, idx: LawIndex, keep_uncited: bool = True) -> dict | None:
    """One portal record → one precedent. Judgments that cite no article we hold are kept too (the site lists
    every published judgment); keep_uncited=False restores the old behaviour."""
    d = rec.get("detail") or {}
    lst = rec.get("list") or {}
    judgment, appeal_text = _plain(d.get("judgmentTextofRulling")), _plain(d.get("appealTextofRulling"))
    if not (judgment.strip() or appeal_text.strip()):
        return None
    cites = cites_in(judgment + "\n" + appeal_text, idx)
    if not cites and not keep_uncited:
        return None
    jno = d.get("judgmentNumber") or lst.get("judgementNumber")
    appeal = d.get("hasAppeal") and d.get("appealNumber")
    court = clean_court(d.get("judgmentCourtName") or lst.get("courtName"))
    kind = case_type(court, judgment or appeal_text)
    listed = from_court_name(court)
    # the portal lists it under a specialised court whose kind the judgment's own text contradicts:
    # name the circuit the text points to, and keep the portal's court name beside it
    listed_as = court if listed in ("عمالية", "أحوال شخصية", "جزائية", "إدارية") and kind and kind != listed else None
    shown = CIRCUIT_NAME.get(kind, court) if listed_as else court
    return {
        "id": f"moj-{jno or rec['id'][:16]}",
        "court": " - ".join(x for x in [shown, (d.get("judgmentCityName") or lst.get("city") or "").strip()] if x),
        "case_type": kind,
        "listed_as": listed_as,
        "level": COURT_LEVEL.get(str(lst.get("courtType") or "")),
        "case_no": lst.get("caseNumber"),
        "judgment_no": jno,
        "date_hijri": d.get("judgmentHijriiDate") or lst.get("judgementDate"),
        "publication": "منصة الأحكام القضائية، وزارة العدل" + (f"؛ حكم الاستئناف {d.get('appealNumber')} في {d.get('appealHijriiDate')}" if appeal else ""),
        "principle": None,
        "summary": facts_snippet(judgment or appeal_text),
        "source_url": API + rec["id"],
        "sha256": rec.get("sha256"),
        "fetched_at": rec.get("fetched_at"),
        "cites": cites,
    }


_FACTS = re.compile(r"(?:الوقائع|الوقائـع|وقائع الدعوى|وقائع هذه)\s*[:：]?\s*")
_OPENING = re.compile(r"^.{0,40}?(?:الحمد\s*لله|الحمدلله)[^:]{0,120}?(?:بعد|وبعد)\s*[:؛،]?\s*")


def facts_snippet(text: str, size: int = 260) -> str | None:
    """The opening of the facts («الوقائع: تتلخص وقائع هذه الدعوى في أن…»), for lists and search."""
    t = re.sub(r"\s+", " ", text or "").strip()
    m = _FACTS.search(t[:4000])
    t = t[m.end():] if m else _OPENING.sub("", t)
    t = re.sub(r"^(?:تتلخص|تتحصل|تتلخّص)\s+(?:وقائع|واقعات)\s+(?:هذه\s+)?(?:القضية|الدعوى|الطلب)\s+(?:[^،]{0,60}?\s)?(?:في|بأن|بما)\s+", "", t)
    if len(t) < 40:
        return None
    if len(t) > size:
        t = t[:size].rsplit(" ", 1)[0]
    return t.strip(" ،,:-")


def _existing_ids(data: Path) -> dict[str, str]:
    """portal id → precedent id already published, so links people saved keep working after a reload."""
    out = {}
    for pf in sorted((data / "precedents").glob("moj-*.jsonl")):
        for line in pf.read_text(encoding="utf-8").splitlines():
            if line.strip():
                p = json.loads(line)
                out[p["source_url"].rsplit("=", 1)[-1]] = p["id"]
    return out


def import_shards(src: Path, data: Path, keep_uncited: bool = True) -> dict:
    """Every judgment in the MoJ shards → data/precedents/moj-NNNN.jsonl + full texts in data/precedent-texts.
    The portal lists some judgments twice (same text under two records): the second copy is dropped."""
    idx = LawIndex(data)
    known = _existing_ids(data)
    out_dir = data / "precedents"
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {"judgments": 0, "kept": 0, "with_cites": 0, "cites": 0, "duplicates": 0, "empty": 0, "case_types": {}}
    ids: set[str] = set(known.values())
    seen_text: dict[str, str] = {}
    aliases: dict[str, str] = {}
    for shard in sorted(src.glob("judgments-*.jsonl.gz")):
        rows, texts = [], []
        with gzip.open(shard, "rt", encoding="utf-8") as f:
            for line in f:
                counts["judgments"] += 1
                rec = json.loads(line)
                p = to_precedent(rec, idx, keep_uncited)
                if not p:
                    counts["empty"] += 1
                    continue
                t = text_record(rec, p["id"])
                h = hashlib.sha256((t["judgment"] + "\0" + t["appeal"]).encode("utf-8")).hexdigest()
                if h in seen_text:
                    counts["duplicates"] += 1
                    if rec["id"] in known and known[rec["id"]] != seen_text[h]:
                        aliases[known[rec["id"]]] = seen_text[h]   # an address already published now points to the copy kept
                    continue
                if rec["id"] in known:
                    p["id"] = known[rec["id"]]
                elif p["id"] in ids:
                    p["id"] += "-" + re.sub(r"[^A-Za-z0-9]", "", rec["id"])[:8]
                seen_text[h] = p["id"]
                ids.add(p["id"])
                t["id"] = p["id"]
                rows.append(p)
                texts.append(t)
                counts["cites"] += len(p["cites"])
                counts["with_cites"] += bool(p["cites"])
                ct = counts["case_types"]
                ct[p["case_type"] or "غير محدد"] = ct.get(p["case_type"] or "غير محدد", 0) + 1
        counts["kept"] += len(rows)
        name = "moj-" + shard.name.removeprefix("judgments-").removesuffix(".jsonl.gz") + ".jsonl"
        (out_dir / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        write_texts(data / "precedent-texts" / (name + ".gz"), texts)
    old = json.loads((out_dir / "_aliases.json").read_text(encoding="utf-8")) if (out_dir / "_aliases.json").exists() else {}
    old.update(aliases)
    (out_dir / "_aliases.json").write_text(json.dumps(dict(sorted(old.items())), ensure_ascii=False, indent=0), encoding="utf-8")
    counts["aliases"] = len(old)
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


def import_texts(src: Path, data: Path) -> dict:
    """Full texts for the judgments already in data/precedents/moj-*.jsonl (matched by portal id), without
    re-running the citation matcher: shard N of src feeds data/precedent-texts/moj-N.jsonl.gz."""
    counts = {"shards": 0, "texts": 0}
    for pf in sorted((data / "precedents").glob("moj-*.jsonl")):
        want = {}
        for line in pf.read_text(encoding="utf-8").splitlines():
            if line.strip():
                p = json.loads(line)
                want[p["source_url"].rsplit("=", 1)[-1]] = p["id"]
        shard = src / ("judgments-" + pf.name.removeprefix("moj-").removesuffix(".jsonl") + ".jsonl.gz")
        if not shard.exists():
            continue
        texts = []
        with gzip.open(shard, "rt", encoding="utf-8") as f:
            for line in f:
                rec = json.loads(line)
                if rec["id"] in want:
                    texts.append(text_record(rec, want.pop(rec["id"])))
        write_texts(data / "precedent-texts" / (pf.name + ".gz"), texts)
        counts["shards"] += 1
        counts["texts"] += len(texts)
    return counts
