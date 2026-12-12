"""Import published Supreme Administrative Court (المحكمة الإدارية العليا — ديوان المظالم)
principles & decisions compendia PDFs into data/precedents/bogsup-0000.jsonl and
data/precedent-texts/bogsup-0000.jsonl.gz.

Supports:
  - مجموعة مبادئ المحكمة الإدارية العليا - المجلد الأول (1439–1441هـ)
  - مجموعة مبادئ المحكمة الإدارية العليا - المجلد الثاني (1439–1441هـ)
  - مجموعة المبادئ التي قررتها المحكمة الإدارية العليا في دعاوى إلغاء المخالفات والعقوبات الإدارية
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from pathlib import Path

from . import bog
from . import precedents as pr
from . import quality

_LA_FIX = re.compile(
    r"(?<![\u0621-\u064A])([وبفل]?)لا("
    r"ختصاص|ستئناف|عتراض|لتزام|تجاه|ستثناء|ستعجال|ستغناء|متناع|نتهاء|تفاق|"
    r"ستثمار|ستحقاق|ستبعاد|ستخدام|ستدلال|ستقرار|ستلام|ستمرار|شتراط|شتراك|"
    r"صطلاح|عتبار|عتراف|عتماد|قتضاء|لتماس|نتفاع|نتقال|نقطاع|نهاء|جتماعي|داري"
    r")"
)
_ENTRY_START = re.compile(
    r"^(?:قرار\s+الهيئة\s+العامة\s+للمحكمة\s+الإدارية\s+العليا|رقم\s+الحكم\s+في\s+المجموعة\s*[0-9٠-٩]+)\s*$",
    re.M,
)
_RE_NUM = re.compile(r"رقم\s+(?:الحكم\s+في\s+المجموعة|القرار)\s*([0-9٠-٩]+)")
_RE_OBJECTION = re.compile(r"(?:رقم\s+الاعتراض|طلب\s+وقف\s+تنفيذ[^\n]*رقم)\s*([^\n]{2,40})")
_RE_DATE = re.compile(r"تاريخ\s+الجلسة\s*([0-9٠-٩]{4})\s*/\s*([0-9٠-٩]{1,2})\s*/\s*([0-9٠-٩]{1,2})")
_RE_FACTS = re.compile(
    r"^(?:تتلخص|تجمل|تتحصل|وحيث\s+إن\s+الوقائع|الوقائع\s*:|وبما\s+أن\s+الوقائع)",
    re.M,
)
_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _extract_volume_text(pdf_path: Path) -> str:
    """Extract clean logical-order Arabic text from a BOG Supreme Administrative Court PDF."""
    import pymupdf as fitz

    doc = fitz.open(pdf_path)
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
                    eff_x1 = c[1] + 0.5 if (zw and c[4] in "أإآ") else c[1]
                    rank = 0 if (zw and c[4] in "أإآ") else (2 if zw else 1)
                    return (-round(eff_x1, 1), rank, -(c[0] + c[1]) / 2, c[5])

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
                line = bog.clean_bog_line(bog._fix_ltr_runs("".join(buf)))
                line = _clean_sup_line(line)
                if line and not re.fullmatch(r"[0-9٠-٩]{1,4}", line):
                    all_lines.append(line)
        return "\n".join(all_lines)
    finally:
        doc.close()


def _clean_sup_line(line: str) -> str:
    s = _LA_FIX.sub(r"\1الا\2", line)
    # Fix punctuation swapped with tanween («شكلا؛ً» → «شكلًا؛», «عدما؛ً» → «عدمًا؛»)
    s = re.sub(r"([،؛.])([\u064b-\u064d])", r"\2\1", s)
    # Fix common AxT tight-kerning pairs in Supreme Admin volumes
    s = (
        s.replace("المعترضضدها", "المعترض ضدها")
        .replace("المعترضضده", "المعترض ضده")
        .replace("النصصريح", "النص صريح")
        .replace("الإشك لات", "الإشكالات")
        .replace("لشوؤن", "لشؤون")
        .replace("بشوؤن", "بشؤون")
        .replace("شوؤن", "شؤون")
        .replace("؛ الانتهاء الخصومة", "؛ لانتهاء الخصومة")
        .replace("،ً", "ً،")
        .replace("؛ً", "ً؛")
    )
    return re.sub(r"\s+", " ", s).strip()


def _join_wrapped(lines: list[str]) -> str:
    out: list[str] = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if (
            out
            and not re.search(r"[.:：؛!؟?]$", out[-1])
            and not re.match(
                r"^(?:[أبجدهوزحط]\s*-|الوقائع|الأسباب|لذلك|فلهذه|حكمت|قررت|أولا|ثانيا|ثالثا|\d+\s*[-.)])",
                ln,
            )
        ):
            out[-1] += " " + ln
        else:
            out.append(ln)
    return "\n".join(out)


def _parse_volume(pdf_path: Path, vol_tag: str, pub_title: str, src_url: str, idx: pr.LawIndex) -> tuple[list[dict], list[dict]]:
    text = _extract_volume_text(pdf_path)
    matches = list(_ENTRY_START.finditer(text))
    rows: list[dict] = []
    texts: list[dict] = []
    seen_ids: set[str] = set()

    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chunk = text[start:end].strip()
        # Trim trailing index / table-of-contents after last judgment in a volume
        for toc_mark in ("\nفهرس الموضوعات", "\nالفهرس العام", "\nفهرس الأحكام"):
            ti = chunk.find(toc_mark)
            if ti > 500:
                chunk = chunk[:ti].strip()
        if len(chunk) < 350 or quality.garbled([chunk]):
            continue

        is_general_assembly = chunk.startswith("قرار الهيئة العامة")
        head = chunk[:450]
        mn = _RE_NUM.search(head)
        num = mn.group(1).translate(_DIG) if mn else str(i + 1)
        pid = f"bogsup-{vol_tag}-{'ga-' if is_general_assembly else ''}{num}"
        if pid in seen_ids:
            pid = f"{pid}-{i + 1}"
        seen_ids.add(pid)

        md = _RE_DATE.search(head)
        if md:
            y, mo, dy = (int(g.translate(_DIG)) for g in md.groups())
            date_h = f"{y:04d}-{mo:02d}-{dy:02d}" if (1400 <= y <= 1460 and 1 <= mo <= 12 and 1 <= dy <= 30) else "1441-01-01"
        else:
            my = re.search(r"(14[34]\d)", head.translate(_DIG))
            date_h = f"{my.group(1)}-01-01" if my else "1441-01-01"

        m_obj = _RE_OBJECTION.search(head)
        case_no = m_obj.group(1).strip() if m_obj else num

        # Strip opening metadata header lines to separate Principle (المبدأ) and Full Body
        lines = chunk.splitlines()
        body_start = 0
        for li, ln in enumerate(lines[:8]):
            if re.match(
                r"^(?:قرار\s+الهيئة\s+العامة|رقم\s+(?:الحكم|القرار|القضية|الاعتراض|الاستئناف)|طلب\s+وقف\s+تنفيذ|تاريخ\s+الجلسة)",
                ln,
            ):
                body_start = li + 1
        rest = "\n".join(lines[body_start:]).strip()

        principle = None
        body = rest
        m_f = _RE_FACTS.search(rest)
        if m_f and m_f.start() > 40:
            principle = _join_wrapped(rest[:m_f.start()].splitlines()).strip()
            body = _join_wrapped(rest[m_f.start():].splitlines()).strip()
        else:
            body = _join_wrapped(rest.splitlines()).strip()
            # General Assembly decisions lead with bulleted principles أ- ب- ج-
            if is_general_assembly:
                principle = body[:1200]

        if body.startswith(("تتلخص", "تجمل", "تتحصل")):
            body = "الوقائع:\n" + body
        body = re.sub(
            r"(?<=[.\n])\s*(وبما\s+أن\s+الاعتراض|وحيث\s+إنه\s+بدراسة|وحيث\s+إن\s+الاعتراض|ومن\s+حيث\s+إن|الأسباب\s*:)",
            lambda mm: "\nالأسباب:\n" + ("" if mm.group(1).startswith("الأسباب") else mm.group(1)),
            body,
            count=1,
        )
        body = re.sub(
            r"(?<=[.\n])\s*((?:لذلك|فلهذه\s+الأسباب)\s+(?:حكمت|قررت)\s+(?:المحكمة|الدائرة|الهيئة))",
            r"\nمنطوق الحكم:\n\1",
            body,
            count=1,
        )

        # Apply full BOG Arabic cleanup
        if principle:
            principle = bog.fix_bog_arabic(principle)
        body = bog.fix_bog_arabic(body)
        full_for_cites = ((principle or "") + "\n" + body).strip()
        cites = pr.cites_in(full_for_cites, idx)
        summary_src = principle or body
        summary = re.sub(r"\s+", " ", summary_src).strip()
        if len(summary) > 280:
            summary = summary[:280].rsplit(" ", 1)[0].strip(" ،,:-")

        court = "المحكمة الإدارية العليا — الهيئة العامة" if is_general_assembly else "المحكمة الإدارية العليا"
        rows.append({
            "id": pid,
            "court": court,
            "case_type": "إدارية",
            "listed_as": None,
            "level": "المحكمة الإدارية العليا",
            "case_no": case_no,
            "judgment_no": num,
            "date_hijri": date_h,
            "publication": pub_title,
            "principle": principle,
            "summary": summary,
            "source_url": src_url,
            "cites": cites,
        })
        texts.append({
            "id": pid,
            "court_type": None,
            "portal_id": None,
            "judgment": body,
            "appeal": "",
        })
    return rows, texts


def import_supreme_admin(data_dir: Path, raw_root: Path) -> dict:
    """Import all available Supreme Administrative Court principle volumes into bogsup-0000."""
    idx = pr.LawIndex(data_dir)
    volumes = [
        (
            raw_root / "judgments" / "public-archives" / "bog" / "pdf" / "1439-1440-1441-4ccbc03bd8bcbf.pdf",
            "v1",
            "مجموعة مبادئ المحكمة الإدارية العليا — المجلد الأول (1439–1441هـ)",
            "https://www.bog.gov.sa/knowledge-center/JudicialBlogs/Pages/default.aspx",
        ),
        (
            raw_root / "compendia" / "supreme" / "admin-supreme-principles-vol2.pdf",
            "v2",
            "مجموعة مبادئ المحكمة الإدارية العليا — المجلد الثاني (1439–1441هـ)",
            "https://www.bog.gov.sa/knowledge-center/JudicialBlogs/Pages/default.aspx",
        ),
        (
            raw_root / "judgments" / "public-archives" / "bog" / "pdf" / "مبادئ الإدارية العليا - إلغاء المخالفات والعقوبات الإدارية.pdf",
            "pen",
            "مجموعة مبادئ المحكمة الإدارية العليا في دعاوى إلغاء المخالفات والعقوبات الإدارية",
            "https://www.bog.gov.sa/knowledge-center/JudicialBlogs/admin-court-principles-penalties/Pages/default.aspx",
        ),
    ]

    all_rows: list[dict] = []
    all_texts: list[dict] = []
    stats: dict[str, int] = {}
    for pdf, tag, pub, url in volumes:
        if not pdf.exists():
            stats[tag] = 0
            continue
        r, t = _parse_volume(pdf, tag, pub, url, idx)
        stats[tag] = len(r)
        all_rows.extend(r)
        all_texts.extend(t)

    p_out = data_dir / "precedents" / "bogsup-0000.jsonl"
    t_out = data_dir / "precedent-texts" / "bogsup-0000.jsonl.gz"
    with p_out.open("w", encoding="utf-8", newline="\n") as fp:
        for r in all_rows:
            fp.write(json.dumps(r, ensure_ascii=False) + "\n")
    with gzip.open(t_out, "wt", encoding="utf-8", newline="\n") as ft:
        for t in all_texts:
            ft.write(json.dumps(t, ensure_ascii=False) + "\n")

    return {
        "volumes": stats,
        "total": len(all_rows),
        "with_principle": sum(1 for r in all_rows if r.get("principle")),
        "with_cites": sum(1 for r in all_rows if r.get("cites")),
    }
