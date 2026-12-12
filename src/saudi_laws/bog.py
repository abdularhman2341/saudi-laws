"""Import published Board of Grievances (ديوان المظالم — BOG) judicial compendia PDFs
into data/precedents/bog-*.jsonl and data/precedent-texts/bog-*.jsonl.gz.

BOG PDFs (1408H–1435H) use Adobe/AxT Arabic fonts with two quirks solved cleanly here:
1. PyMuPDF decomposes 2-letter Arabic ligatures with the second letter at zero-width x1,
   while initial أ/إ/آ glyphs are zero-width before the following letter. Sorting by
   (-x1, rank) preserves exact logical Arabic order without mid-word spaces.
2. Extra tooth/hamza helper glyphs ([6z] next to س, [7{] next to ش, [8|] next to ص,
   [9¦}] next to ض, [*b] next to أ/إ/آ/ؤ/ئ) are stripped deterministically.

Scanned or legacy-encoded PDFs that fail the strict Arabic quality gate are skipped so
no garbled text ever enters the dataset.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from . import precedents as pr
from . import quality

_LTR = re.compile(r"[0-9A-Za-z]")
_NEUTRAL = re.compile(r"[0-9A-Za-z./:\-+%]")
_DIAC = r"[\u064B-\u065F\u0670\s]*"
_AR_LETTER = re.compile(r"[\u0621-\u064A]")


def _fix_ltr_runs(line: str) -> str:
    out, i, n = [], 0, len(line)
    while i < n:
        if not _LTR.match(line[i]):
            out.append(line[i])
            i += 1
            continue
        j, last = i, i
        while j < n and (_LTR.match(line[j]) or _NEUTRAL.match(line[j])):
            if _LTR.match(line[j]):
                last = j
            j += 1
        run = line[i:last + 1]
        if re.search(r"[A-Za-z]", run):
            out.append(run[::-1])
        else:
            out.append(re.sub(r"\S+", lambda m: m.group(0)[::-1], run))
        i = last + 1
    return "".join(out)


def clean_bog_line(s: str) -> str:
    """Clean BOG Adobe/AxT Arabic font tooth and hamza artifacts from one extracted line."""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(rf"[6z]{_DIAC}(?=س)|(?<=س){_DIAC}[6z]", "", s)
    s = re.sub(rf"[7\{{]{_DIAC}(?=ش)|(?<=ش){_DIAC}[7\{{]", "", s)
    s = re.sub(rf"[8\|]{_DIAC}(?=ص)|(?<=ص){_DIAC}[8\|]", "", s)
    s = re.sub(rf"[9¦\}}]{_DIAC}(?=ض)|(?<=ض){_DIAC}[9¦\}}]", "", s)
    s = re.sub(rf"[\*b\ufffd]{_DIAC}(?=[أإآؤئ])|(?<=[أإآؤئ]){_DIAC}[\*b\ufffd]", "", s)
    s = re.sub(r"[¦\{\}\|\ufffd]", "", s)
    s = re.sub(r"(?<=[\u0621-\u064A])\*+(?=[\u0621-\u064A\s])", "", s)
    # Stray tooth/hamza markers left between Arabic letters (with optional diacritics)
    s = re.sub(r"(?<=[\u0621-\u064A])[\u064B-\u065F]*[6789z\{\|\}¦b\*](?=[\u064B-\u065F]*[\u0621-\u064A])", "", s)
    s = re.sub(r"(?<![0-9])6(?=إس|س)", "", s)
    # Fix ligature-edge «لاإدارية» → «الإدارية», «لاأصل» → «الأصل»
    s = re.sub(r"(?<!\S)لا([إأآ])", r"ال\1", s)
    s = fix_bog_arabic(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


_BOG_MBA = re.compile(r"مب[\u0640\s]*[\u064b-\u065f]+[\u0640\s]*ا(?![\u0621-\u064A])")
_BOG_QAILAN = re.compile(r"قائال\s*ً")
_BOG_PAGE_LINE = re.compile(r"^\s*[0-9٠-٩]{1,6}(?:\s+[0-9٠-٩]{1,4})*\s*$", re.M)


def fix_bog_arabic(text: str) -> str:
    """Fix deterministic BOG Adobe/AxT font ligature bugs across all BOG compendia:
    - Transposed لفظ الجلالة («الهل»/«والهل»/«بالهل»/«لهل»/«عبدالهل» → «الله»/«والله»/«بالله»/«لله»/«عبدالله»)
    - Phantom extra alef before hamza («اأن»→«أن», «اإلى»→«إلى», «الاأول»→«الأول», «اآله»→«آله»)
    - Broken «مبـ ِا» → «ممّا» and «قائال ً» → «قائلًا»
    - Stray spaces before Arabic combining diacritics/tanween («ولائيا ًبنظر» → «ولائيًا بنظر»)
    - Stray standalone page-number lines inside judgment text («5 5», «110010»)
    """
    if not text:
        return ""
    s = text.replace("لاإله", "لا إله")
    # BOG font emits phantom extra «ا» right before «أ»/«إ»/«آ» (must run BEFORE quality Lam-Alef swap)
    s = re.sub(r"ا([أإآ])", r"\1", s)
    # Fix broken «مب َِا» / «مبـ ِا» → «ممّا» and «قائال ً» → «قائلًا»
    s = _BOG_MBA.sub("ممّا", s)
    s = _BOG_QAILAN.sub("قائلًا", s)
    # Apply platform-wide Allah, diacritic-spacing, bullet, and NFKC fixes (+ BOG «لهل»→«لله» ligature)
    s = re.sub(r"(?<![\u0621-\u064A])لهل(?![\u0621-\u064A])", "لله", s)
    s = quality.clean_display_text(s)
    # Strip stray standalone page-number lines
    s = _BOG_PAGE_LINE.sub("", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def extract_bog_pdf(path: Path) -> str:
    """Extract clean logical-order Arabic text from a BOG judgment PDF using PyMuPDF."""
    import fitz

    doc = fitz.open(path)
    try:
        all_lines: list[str] = []
        for pg in doc:
            d = pg.get_text("rawdict")
            chars = []
            idx = 0
            for blk in d.get("blocks", []):
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        sz = sp.get("size", 12)
                        for ch in sp.get("chars", []):
                            c = ch.get("c", "")
                            x0, y0, x1, y1 = ch["bbox"]
                            if c:
                                chars.append((x0, x1, (y0 + y1) / 2, sz, c, idx))
                                idx += 1
            rows = []
            for c in sorted(chars, key=lambda c: c[2]):
                if rows and abs(rows[-1]["y"] - c[2]) <= 0.45 * max(rows[-1]["sz"], c[3]):
                    rows[-1]["cs"].append(c)
                else:
                    rows.append({"y": c[2], "sz": c[3], "cs": [c]})
            for r in rows:
                def _key(c):
                    zw = (c[0] == c[1])
                    rank = 0 if (zw and c[4] in "أإآ") else (2 if zw else 1)
                    return (-round(c[1], 1), rank, -(c[0] + c[1]) / 2, c[5])

                cs = sorted(r["cs"], key=_key)
                buf: list[str] = []
                prev_x0 = None
                prev_sz = 12.0
                for c in cs:
                    t = unicodedata.normalize("NFKC", c[4])
                    if not t:
                        continue
                    zw = (c[0] == c[1])
                    if (prev_x0 is not None and not zw and prev_x0 - c[1] > 0.28 * max(prev_sz, c[3])
                            and buf and not buf[-1].isspace() and not t.isspace()):
                        buf.append(" ")
                    buf.append(t)
                    if not zw:
                        prev_x0 = c[0] if prev_x0 is None else min(prev_x0, c[0])
                        prev_sz = c[3]
                line = clean_bog_line(_fix_ltr_runs("".join(buf)))
                if line and not re.fullmatch(r"[0-9٠-٩]{1,4}", line):
                    all_lines.append(line)
        return "\n".join(all_lines)
    finally:
        doc.close()


def is_clean_arabic(text: str) -> bool:
    """Reject scanned/empty/legacy-encoded PDFs so only high-quality Arabic enters the site."""
    compact = re.sub(r"\s+", "", text or "")
    if len(compact) < 280:
        return False
    ar_n = len(_AR_LETTER.findall(compact))
    if ar_n / len(compact) < 0.62:
        return False
    if quality.garbled([text]):
        return False
    # Reject Mojibake / AxT raw Latin-encoded fonts
    latin_n = len(re.findall(r"[A-Za-z]", compact))
    if latin_n > ar_n * 0.15:
        return False
    return True


_RE_CASE = re.compile(r"رقم\s+القضية(?:\s+الابتدائية)?\s*[:：]?\s*([^\n]{3,45})")
_RE_JUDG = re.compile(r"رقم\s+الحكم\s+الابتدائي\s*[:：]?\s*([^\n]{3,45})")
_RE_APPEAL = re.compile(r"رقم\s+حكم\s+(?:الاستئناف|التدقيق)\s*[:：]?\s*([^\n]{3,45})")
_RE_DATE = re.compile(r"تاريخ\s+الجلسة\s*[:：]?\s*(\d{4})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})")
_RE_YEAR = re.compile(r"(1[34]\d\d)")
_RE_FACTS_START = re.compile(
    r"^(?:الوقائع\s*[:：]?|(?:تتلخص|تتحصل|تتلخّص)\s+(?:وقائع|واقعات)|"
    r"الحمد\s*لله\s+وحده|وقائع\s+(?:هذه\s+)?(?:الدعوى|القضية)\s*:)",
    re.M,
)


def _norm_date(y: str, m: str, d: str) -> str:
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def _bog_category(folder: str, text: str) -> tuple[str, str]:
    """Return (case_type, court_name) from the BOG compendium folder path."""
    f = folder or ""
    if "الجزائية" in f or "الرشوة" in f or "التزوير" in f:
        return "جزائية", "ديوان المظالم - الدائرة الجزائية"
    if "التجارية" in f:
        return "تجارية", "ديوان المظالم - الدائرة التجارية"
    if "التأديبية" in f:
        return "إدارية", "ديوان المظالم - الدائرة التأديبية"
    return "إدارية", "ديوان المظالم - المحكمة الإدارية"


def _join_wrapped(lines: list[str]) -> str:
    """Re-join hard PDF line wraps into clean readable paragraphs."""
    out: list[str] = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if out and not re.search(r"[.:：؛!؟?]$", out[-1]) and not re.match(r"^(?:الوقائع|الأسباب|لذلك|فلهذه|حكمت|قررت|أولا|ثانيا|ثالثا|\d+\s*[-.)])", ln):
            out[-1] += " " + ln
        else:
            out.append(ln)
    return "\n".join(out)


def parse_bog_judgment(text: str, meta: dict, edition: str, sha: str, idx: pr.LawIndex) -> tuple[dict, dict]:
    """Build (precedent_record, text_record) from one clean BOG PDF text."""
    head = text[:900]
    m_case = _RE_CASE.search(head)
    m_judg = _RE_JUDG.search(head)
    m_app = _RE_APPEAL.search(head)
    m_date = _RE_DATE.search(head)

    date_h = _norm_date(*m_date.groups()) if m_date else None
    if not date_h:
        ym = _RE_YEAR.search(edition)
        if ym:
            date_h = f"{ym.group(1)}-01-01"

    folder = meta.get("folder") or ""
    case_type, court = _bog_category(folder, text)
    level = "استئناف" if m_app else "ابتدائي"

    # Separate header metadata + Principle (المبدأ) + Full Judgment Body (الوقائع/الأسباب/الحكم)
    lines = text.splitlines()
    body_start_line = 0
    for i, ln in enumerate(lines[:10]):
        if re.match(r"^(?:رقم\s+(?:القضية|الحكم|قضية|حكم)|القضية\s+رقم|الحكم\s+الابتدائي|حكم\s+التدقيق|تاريخ\s+الجلسة)", ln):
            body_start_line = i + 1
    rest = "\n".join(lines[body_start_line:]).strip()

    principle = None
    judgment_body = rest
    m_fs = _RE_FACTS_START.search(rest)
    if m_fs and m_fs.start() > 40:
        cand_p = _join_wrapped(rest[:m_fs.start()].splitlines()).strip()
        if len(cand_p) <= 3500:
            principle = cand_p
        judgment_body = _join_wrapped(rest[m_fs.start():].splitlines()).strip()
    else:
        judgment_body = _join_wrapped(rest.splitlines()).strip()

    # Add explicit «الوقائع:» heading if body starts with «تتلخص وقائع»
    if judgment_body.startswith(("تتلخص", "تتحصل", "تتلخّص")):
        judgment_body = "الوقائع:\n" + judgment_body
    # Insert clear «الأسباب:» and «نص الحكم:» breaks where BOG transitions naturally
    judgment_body = re.sub(
        r"(?<=[.\n])\s*(ومن حيث إن|وحيث إنه عن الموضوع|ولما كانت هذه الدائرة|الأسباب\s*[:：])",
        lambda m: "\nالأسباب:\n" + ("" if m.group(1).startswith("الأسباب") else m.group(1)),
        judgment_body,
        count=1,
    )
    judgment_body = re.sub(
        r"(?<=[.\n])\s*((?:فلهذه الأسباب|لذلك)\s+حكمت\s+(?:الدائرة|المحكمة))",
        r"\nنص الحكم:\n\1",
        judgment_body,
        count=1,
    )

    pid = f"bog-{re.sub(r'[^0-9A-Za-z-]', '', edition) or 'ed'}-{sha[:10]}"
    cites = pr.cites_in(text, idx)
    summary_src = principle or judgment_body
    summary = re.sub(r"\s+", " ", summary_src).strip()
    if len(summary) > 260:
        summary = summary[:260].rsplit(" ", 1)[0].strip(" ،,:-")

    ed_label = re.sub(r"^Blog", "", edition)
    pub = f"مدونة الأحكام والمبادئ، ديوان المظالم (مجموعة {ed_label} هـ)"
    if m_app:
        pub += f"؛ حكم الاستئناف/التدقيق {m_app.group(1).strip()}"

    prec = {
        "id": pid,
        "court": court,
        "case_type": case_type,
        "listed_as": None,
        "level": level,
        "case_no": m_case.group(1).strip() if m_case else None,
        "judgment_no": (m_app.group(1).strip() if m_app else (m_judg.group(1).strip() if m_judg else None)),
        "date_hijri": date_h,
        "publication": pub,
        "principle": principle,
        "summary": summary or None,
        "source_url": meta.get("url") or "https://www.bog.gov.sa/ScientificContent/JudicialBlogs/",
        "sha256": sha,
        "fetched_at": meta.get("at"),
        "cites": cites,
    }
    trec = {
        "id": pid,
        "court_type": None,
        "portal_id": None,
        "judgment": judgment_body,
        "appeal": "",
    }
    return prec, trec


def _load_meta(compendia_dir: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    by_path: dict[str, dict] = {}
    by_file: dict[str, dict] = {}
    man = compendia_dir / "manifest.jsonl"
    if man.exists():
        for line in man.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("source") != "bog":
                continue
            m = dict(r.get("meta") or {})
            m["url"] = r.get("url")
            m["at"] = r.get("at")
            m["sha256"] = r.get("sha256")
            if r.get("path"):
                by_path[str(Path(r["path"])).lower()] = m
                by_file[Path(r["path"]).name.lower()] = m
    lst = compendia_dir / "bog" / "_list.jsonl"
    if lst.exists():
        for line in lst.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            fn = (r.get("file") or "").lower()
            if fn and fn not in by_file:
                by_file[fn] = {"folder": r.get("folder", ""), "url": r.get("url", ""), "site": r.get("site", "")}
    return by_path, by_file


def import_bog(compendia_dir: Path, data_dir: Path, shard_size: int = 1000) -> dict:
    """Extract clean BOG administrative/criminal/commercial judgments into data/precedents/bog-*.jsonl."""
    bog_dir = compendia_dir / "bog"
    idx = pr.LawIndex(data_dir)
    by_path, by_file = _load_meta(compendia_dir)

    stats = {"pdfs": 0, "kept": 0, "skipped_quality": 0, "skipped_error": 0, "with_cites": 0, "by_type": {}}
    rows: list[dict] = []
    texts: list[dict] = []
    seen_sha: set[str] = set()

    for pdf in sorted(bog_dir.rglob("*.pdf")):
        stats["pdfs"] += 1
        rel = pdf.relative_to(bog_dir)
        edition = rel.parts[0]
        # Skip known whole-book scanned / legacy-encoded folders fast
        if edition in ("1402", "1402-1427", "Blog1428"):
            stats["skipped_quality"] += 1
            continue
        try:
            raw_bytes = pdf.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()
            if sha in seen_sha:
                continue
            seen_sha.add(sha)
            txt = extract_bog_pdf(pdf)
        except Exception:
            stats["skipped_error"] += 1
            continue
        if not is_clean_arabic(txt):
            stats["skipped_quality"] += 1
            continue
        meta = by_path.get(str(pdf).lower()) or by_file.get(pdf.name.lower()) or {"folder": str(pdf.parent)}
        prec, trec = parse_bog_judgment(txt, meta, edition, sha, idx)
        rows.append(prec)
        texts.append(trec)
        stats["kept"] += 1
        if prec["cites"]:
            stats["with_cites"] += 1
        ct = prec["case_type"] or "other"
        stats["by_type"][ct] = stats["by_type"].get(ct, 0) + 1

    # Remove old bog shards if re-importing
    p_dir = data_dir / "precedents"
    t_dir = data_dir / "precedent-texts"
    p_dir.mkdir(parents=True, exist_ok=True)
    t_dir.mkdir(parents=True, exist_ok=True)
    for old in p_dir.glob("bog-*.jsonl"):
        old.unlink()
    for old in t_dir.glob("bog-*.jsonl.gz"):
        old.unlink()

    for s in range(0, len(rows), shard_size):
        k = s // shard_size
        chunk_p = rows[s:s + shard_size]
        chunk_t = texts[s:s + shard_size]
        (p_dir / f"bog-{k:04d}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in chunk_p),
            encoding="utf-8",
        )
        pr.write_texts(t_dir / f"bog-{k:04d}.jsonl.gz", chunk_t)
    stats["shards"] = (len(rows) + shard_size - 1) // shard_size
    return stats
