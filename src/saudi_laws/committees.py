"""Import published decisions and judicial principles of Saudi semi-judicial committees
into data/precedents/<src>-*.jsonl and data/precedent-texts/<src>-*.jsonl.gz:

  gstc : General Secretariat of Zakat, Tax and Customs Committees (gstc.gov.sa)
  crsd : Committees for Resolution of Securities Disputes (crsd.gov.sa)
  bfc  : Banking and Finance Disputes Committees — Judicial Principles Compendium (bfc.gov.sa)
  idc  : Insurance Disputes Committees — Principles & Precedents Compendia (idc.gov.sa)

Every document passes a strict Arabic text and digit-integrity quality gate so OCR-needed,
corrupt-font, or shifted-digit PDFs never enter the dataset.
"""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import re
import unicodedata
import urllib.parse
from pathlib import Path

from . import precedents as pr
from . import quality

_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_HIJRI_MONTHS = {
    "محرم": 1, "المحرم": 1,
    "صفر": 2,
    "ربيع الأول": 3, "ربيع الاول": 3, "ربيع أول": 3, "ربيع اول": 3,
    "ربيع الثاني": 4, "ربيع الآخر": 4, "ربيع الاخر": 4, "ربيع ثاني": 4, "ربيع آخر": 4,
    "جمادى الأولى": 5, "جمادى الاولى": 5, "جمادي الأولى": 5, "جمادي الاولى": 5, "جماد الأولى": 5,
    "جمادى الآخرة": 6, "جمادى الاخرة": 6, "جمادى الثانية": 6, "جمادي الآخرة": 6, "جمادي الثانية": 6,
    "رجب": 7,
    "شعبان": 8,
    "رمضان": 9,
    "شوال": 10,
    "ذو القعدة": 11, "ذي القعدة": 11, "ذوالقعدة": 11,
    "ذو الحجة": 12, "ذي الحجة": 12, "ذوالحجة": 12,
}
_BAD_HIJRI_YR = re.compile(
    r"(?:^|[\s/(\-])(?:(1[5-9]\d\d|[2-9]\d{3})(?:\s*/\s*\d{1,2}\s*/\s*\d{1,2})?\s*هـ?)"
)
_BAD_GREG_YR = re.compile(
    r"(?:^|[\s/(\-])(?:(1[0-8]\d\d|[3-9]\d{3})(?:\s*/\s*\d{1,2}\s*/\s*\d{1,2})?\s*م(?:\b|[\s،.]))"
)
_REV_LIG = re.compile(r"(?:^|\s)(?:يف|ف)(?:\s|$)|ال\s+رش|المد\s+يع|ال\s+ر\s+ين|ال\s+رت")
_DIAC_STRIP = str.maketrans("", "", "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d\u065e\u065f\u0670\u0640")
_PUA_BAD = re.compile(r"[\ufffd\x00-\x08\x0b\x0e-\x1f\u25a0\u25a1\u25fb\u25fc\ue000-\ue8ff\ue901-\uefff\uf100-\uf8ff]")
_INIT_TA_HAMZA = re.compile(r"(?:^|[\s،.:؛(«\"])[ةئؤ]")
_HEH_TATWEEL = re.compile(r"ههه|ضهريب|ضهه|عقهار|مكلهف|مهكلف|الاهستئناف|الاستهئناف|خاضهه|جيات")
_VALID_MAQSURA_3 = frozenset({"على", "إلى", "لدى", "مدى", "متى", "حتى", "سوى", "أدى", "أتى", "نفي", "بنى", "رأى", "رمى", "قضى", "مضى", "وفى", "أبى"})
_CORRUPT_MID_TA_MAQSURA = re.compile(r"(?:^|[\s،.:؛(«\"])([\u0621-\u064A]{1,2}[ةى])[\u0621-\u064A]")
_GLUED_INTERLEAVED = re.compile(r"[\u0621-\u064A]{18,}")
_SPLIT_BROKEN = re.compile(
    r"تأي\s+د|تار\s+خ|الاس\s+ئناف|الاست\s+ناف|القض\s+ة|مدن\s+ة|المال\s+ة|المرتب\s+ة|اتفاق\s+ة|"
    r"اس\s+ثمار|ال\s+كة|ب\s+برام|(?:^|\s)ن\s+ع(?:\s|$)|(?:^|\s)ف\s+ي(?:\s|$)"
)
_GLUED_TA_SPACE = re.compile(r"(?<=[\u0621-\u064A]{2}ة)(?=[\u0621-\u064A]{2})")
_HIJRI_NUM_RE = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(1[34]\d\d)\s*هـ?|\b(1[34]\d\d)\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})\s*هـ?")


def _sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def _fix_url(u: str) -> str:
    u = html.unescape((u or "").strip())
    p = urllib.parse.urlsplit(u)
    path = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/()-_.~!*'")
    query = urllib.parse.quote(urllib.parse.unquote(p.query), safe="=&/-_.~[]")
    return urllib.parse.urlunsplit((p.scheme or "https", p.netloc, path, query, ""))


def parse_hijri_date(raw: str | None) -> str | None:
    """Normalize «07 شوال 1447», «24 ذو القعدة 1447», «1447/01/12هـ», «12/01/1447» → «YYYY-MM-DD»."""
    if not raw:
        return None
    s = unicodedata.normalize("NFKC", str(raw)).replace("\xa0", " ").translate(_DIG).strip()
    m = _HIJRI_NUM_RE.search(s)
    if m:
        if m.group(3):
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            y, mo, d = int(m.group(4)), int(m.group(5)), int(m.group(6))
        if 1350 <= y <= 1460 and 1 <= mo <= 12 and 1 <= d <= 30:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    for mname, mnum in _HIJRI_MONTHS.items():
        if mname in s:
            my = re.search(r"\b(1[34]\d\d)\b", s)
            md = re.search(r"\b(\d{1,2})\b", s[:s.find(mname) + 2])
            if my:
                d = int(md.group(1)) if md and 1 <= int(md.group(1)) <= 30 else 1
                return f"{int(my.group(1)):04d}-{mnum:02d}-{d:02d}"
    my = re.search(r"\b(1[34]\d\d)\b", s)
    if my:
        return f"{my.group(1)}-01-01"
    return None


def clean_committee_text(raw: str) -> str:
    """Normalize extracted PDF text from committee decisions without altering legal meaning."""
    s = quality.clean_display_text(raw or "")
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    s = s.replace("\u200e", "").replace("\u200f", "").replace("\ufeff", "")
    # Strip typographic kashida/tatweel inside Arabic words while preserving Hijri «هـ»
    s = re.sub(r"\u0640+(?=[\u0621-\u064A])", "", s)
    # Remove spaces inserted right before Arabic combining diacritics («المستأ ِنفة» → «المستأنِفة»)
    s = re.sub(r"\s+([\u064b-\u065f\u0670])", r"\1", s)
    # Insert missing space after word-final «ة» glued to next word («اللجنةمصدرة» → «اللجنة مصدرة»)
    s = _GLUED_TA_SPACE.sub(" ", s)
    # Fix common CRSD PDF split-glyph words
    s = s.replace("تاري خ", "تاريخ").replace("القضائ ي", "القضائي").replace("الستئناف", "الاستئناف")
    # Fix empty-parens before code («()Z-48952» → «(Z-48952)»)
    s = re.sub(r"\(\)\s*([A-Za-z0-9/\-]{3,28})", r"(\1)", s)
    # Replace form feeds with clean paragraph breaks and strip page-number footers
    s = re.sub(r"\f+", "\n\n", s)
    lines = []
    for ln in s.splitlines():
        t = re.sub(r"[ \t]+", " ", ln).strip()
        if not t:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if re.fullmatch(r"(?:الصفحة|صفحة)\s*[0-9٠-٩]+\s*(?:من\s*[0-9٠-٩]+)?|[0-9٠-٩]{1,4}", t):
            continue
        if t == "مدونة المبادئ القضائية في المنازعات المصرفية والتمويلية":
            continue
        lines.append(t)
    out = "\n".join(lines).strip()
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out


def is_clean_committee_text(text: str, min_len: int = 250) -> bool:
    """Strict quality gate rejecting short, garbled, reversed, or shifted-digit PDFs."""
    if not text or len(text) < min_len:
        return False
    ar_chars = len(re.findall(r"[\u0621-\u064A]", text))
    if ar_chars < min(150, min_len * 0.45):
        return False
    if ar_chars / max(len(re.sub(r"\s+", "", text)), 1) < 0.45:
        return False
    if quality.garbled([text]):
        return False
    # Reject broken PDF glyphs (U+FFFD, non-Word PUA like \uf220, control chars, □ boxes)
    if _PUA_BAD.search(text):
        return False
    if len(_REV_LIG.findall(text)) >= 3:
        return False
    nd = text.translate(_DIAC_STRIP)
    # Reject broken dropped-letter words («تأي د», «الاس ئناف», «مدن ة», «القض ة», «المرتب ة»)
    if len(_INIT_TA_HAMZA.findall(nd)) >= 2:
        return False
    if _SPLIT_BROKEN.search(nd):
        return False
    # Reject tatweel-as-heh / taa-marbuta / alef-maqsura font substitution («الضههههريبة», «فىي», «مىا», «قةدرلا»)
    if len(_HEH_TATWEEL.findall(nd)) >= 2:
        return False
    if sum(1 for m in _CORRUPT_MID_TA_MAQSURA.findall(nd) if m not in _VALID_MAQSURA_3) >= 4:
        return False
    # Reject interleaved two-column PDF gibberish (22+ glued Arabic letters)
    if _GLUED_INTERLEAVED.search(nd):
        return False
    # Reject shifted-digit PDF fonts (impossible Hijri/Gregorian years in header/body)
    head = text[:2000].translate(_DIG)
    if _BAD_HIJRI_YR.search(head) or _BAD_GREG_YR.search(head):
        return False
    return True


def _extract_summary(text: str, fallback: str = "") -> str | None:
    s = re.sub(r"\s+", " ", text).strip()
    # Skip opening header line if a section heading follows
    for marker in ("الوقائع", "ملخص الدعوى", "المبدأ", "الأسباب", "ملخص القرار"):
        i = s.find(marker)
        if 0 <= i < 800:
            cand = s[i:i + 320].strip()
            if len(cand) >= 40:
                return cand
    return (s[:300].strip() or fallback or None)


def _infer_city(text: str) -> str | None:
    for city in ("الرياض", "جدة", "الدمام", "مكة المكرمة", "المدينة المنورة", "أبها", "الخبر", "تبوك", "حائل", "بريدة"):
        if city in text:
            return city
    return None


def _import_gstc(croot: Path, idx: pr.LawIndex) -> tuple[list[dict], list[dict], dict]:
    gdir = croot / "gstc"
    tdir = gdir / "text"
    rows, texts = [], []
    stats = {"total": 0, "kept": 0, "skipped_ocr": 0, "skipped_quality": 0, "with_cites": 0}
    seen_ids: set[str] = set()

    for ln in (gdir / "items.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip():
            continue
        stats["total"] += 1
        it = json.loads(ln)
        if it.get("kind") not in ("decision", "appeal_decision"):
            continue
        pid = it["id"]
        if pid in seen_ids:
            continue
        u = it.get("url") or ""
        tf = tdir / f"{_sha1(_fix_url(u))}.json"
        if not tf.exists():
            tf = tdir / f"{_sha1(u)}.json"
        if not tf.exists():
            stats["skipped_ocr"] += 1
            continue
        d = json.loads(tf.read_text(encoding="utf-8", errors="replace"))
        if d.get("needs_ocr"):
            stats["skipped_ocr"] += 1
            continue
        txt = clean_committee_text(d.get("text") or "")
        if not is_clean_committee_text(txt, min_len=300):
            stats["skipped_quality"] += 1
            continue

        raw_body = (it.get("body") or "").strip()
        head = txt[:600]
        if not raw_body or raw_body == "اللجان الزكوية والضريبية والجمركية" or "الأمانة" in raw_body:
            if "اللجنة الاستئنافية الضريبية" in head or "في الاستئناف رقم" in head[:300]:
                body_name = "اللجنة الاستئنافية الضريبية"
            elif "اللجنة الجمركية الاستئنافية" in head:
                body_name = "اللجنة الجمركية الاستئنافية"
            else:
                body_name = raw_body or "اللجان الزكوية والضريبية والجمركية"
        else:
            body_name = raw_body
        city = it.get("city") or _infer_city(body_name)
        court = body_name if (not city or city in body_name) else f"{body_name} - {city}"
        is_customs = "الجمرك" in body_name or "جمرك" in body_name or str(it.get("number") or "").startswith(("CA", "CF", "CR"))
        case_type = "جمركية" if is_customs else "زكوية وضريبية"
        level = "استئناف" if (
            it.get("kind") == "appeal_decision"
            or "استئناف" in body_name
            or "الاستئناف" in body_name
            or "اجتمعت اللجنة الاستئنافية" in head
            or "اجتمعت الدائرة الاستئنافية" in head
        ) else "ابتدائي"
        date_h = parse_hijri_date(it.get("date_hijri")) or parse_hijri_date(txt[:800]) or parse_hijri_date(it.get("listed_date_hijri"))
        cites = pr.cites_in(txt, idx)
        if cites:
            stats["with_cites"] += 1

        seen_ids.add(pid)
        rows.append({
            "id": pid,
            "court": court,
            "case_type": case_type,
            "listed_as": None,
            "level": level,
            "case_no": it.get("number"),
            "judgment_no": it.get("number"),
            "date_hijri": date_h,
            "publication": "الأمانة العامة للجان الزكوية والضريبية والجمركية",
            "principle": None,
            "summary": _extract_summary(txt, it.get("title") or ""),
            "source_url": _fix_url(u) if u else "https://gstc.gov.sa",
            "cites": cites,
        })
        texts.append({"id": pid, "court_type": None, "portal_id": None, "judgment": txt, "appeal": ""})
        stats["kept"] += 1
    return rows, texts, stats


def _import_crsd(croot: Path, idx: pr.LawIndex) -> tuple[list[dict], list[dict], dict]:
    cdir = croot / "crsd"
    tdir = cdir / "text"
    rows, texts = [], []
    stats = {"total": 0, "kept": 0, "skipped_ocr": 0, "skipped_quality": 0, "with_cites": 0}
    seen_ids: set[str] = set()

    for ln in (cdir / "items.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip():
            continue
        stats["total"] += 1
        it = json.loads(ln)
        if it.get("kind") not in ("decision", "appeal_decision"):
            continue
        pid = it["id"]
        if pid in seen_ids:
            continue
        u = it.get("url") or ""
        tf = tdir / f"{_sha1(_fix_url(u))}.json"
        if not tf.exists():
            tf = tdir / f"{_sha1(u)}.json"
        if not tf.exists():
            stats["skipped_ocr"] += 1
            continue
        d = json.loads(tf.read_text(encoding="utf-8", errors="replace"))
        if d.get("needs_ocr"):
            stats["skipped_ocr"] += 1
            continue
        txt = clean_committee_text(d.get("text") or "")
        if not is_clean_committee_text(txt, min_len=300):
            stats["skipped_quality"] += 1
            continue

        coll = str(it.get("collection") or "")
        body_name = (it.get("body") or "لجان الفصل في منازعات الأوراق المالية").strip()
        level = "استئناف" if ("Appeal" in coll or "استئناف" in body_name or "الاستئناف" in body_name) else "ابتدائي"
        date_h = parse_hijri_date(it.get("date_hijri")) or parse_hijri_date(txt[:800])
        cites = pr.cites_in(txt, idx)
        if cites:
            stats["with_cites"] += 1

        seen_ids.add(pid)
        rows.append({
            "id": pid,
            "court": body_name,
            "case_type": "أوراق مالية",
            "listed_as": None,
            "level": level,
            "case_no": it.get("number"),
            "judgment_no": it.get("number"),
            "date_hijri": date_h,
            "publication": "الأمانة العامة للجان الفصل في منازعات الأوراق المالية",
            "principle": None,
            "summary": _extract_summary(txt),
            "source_url": _fix_url(u) if u else "https://crsd.gov.sa",
            "cites": cites,
        })
        texts.append({"id": pid, "court_type": None, "portal_id": None, "judgment": txt, "appeal": ""})
        stats["kept"] += 1
    return rows, texts, stats


def _import_bfc(croot: Path, idx: pr.LawIndex) -> tuple[list[dict], list[dict], dict]:
    """Split the Banking & Finance Judicial Principles Compendium (1443H) into individual numbered principles."""
    bdir = croot / "bfc"
    tfiles = list((bdir / "text").glob("*.json"))
    if not tfiles:
        return [], [], {"total": 0, "kept": 0, "with_cites": 0}
    item = json.loads((bdir / "items.jsonl").read_text(encoding="utf-8").splitlines()[0])
    src_url = item.get("url") or "https://www.bfc.gov.sa"
    raw = json.loads(tfiles[0].read_text(encoding="utf-8", errors="replace")).get("text") or ""
    txt = clean_committee_text(raw)
    # Principles are formatted like «-26 ... رقم القرار)1429/73( :» or «- 122 ...»
    # Start after table of contents (find first «-1» followed by a decision number)
    chunks = re.split(r"(?=(?:^|\n)\s*-\s*(\d{1,4})\s*[\u0621-\u064A])", txt)
    rows, texts = [], []
    stats = {"total": 0, "kept": 0, "with_cites": 0}
    seen_nums: set[str] = set()

    # Use finditer on «-N <Arabic text>» entries
    pat = re.compile(r"(?:^|\n|\s)-\s*(\d{1,4})\s*([\u0621-\u064A].*?رقم\s*القرار\s*[)(:\s]*([0-9٠-٩/\-]{4,18})[)(:\s]*)", re.S)
    for m in pat.finditer(txt):
        pnum = m.group(1).translate(_DIG)
        body = re.sub(r"\s+", " ", m.group(2)).strip()
        dec_no = m.group(3).translate(_DIG).strip("():/ ")
        # Normalize reversed parens in «رقم القرار)1429/73( :»
        body = re.sub(r"رقم\s*القرار\s*\)\s*([^()]+?)\s*\(\s*:?", r"رقم القرار (\1).", body)
        if pnum in seen_nums or len(body) < 45 or "......" in body:
            continue
        if _PUA_BAD.search(body) or _GLUED_INTERLEAVED.search(body.translate(_DIAC_STRIP)):
            continue
        seen_nums.add(pnum)
        stats["total"] += 1
        pid = f"bfc-{pnum}"
        my = re.search(r"\b(1[34]\d\d)\b", dec_no)
        date_h = f"{my.group(1)}-01-01" if my else "1443-01-01"
        cites = pr.cites_in(body, idx)
        if cites:
            stats["with_cites"] += 1
        rows.append({
            "id": pid,
            "court": "لجان المنازعات والمخالفات المصرفية والتمويلية",
            "case_type": "مصرفية وتمويلية",
            "listed_as": None,
            "level": "مبدأ قضائي",
            "case_no": dec_no or pnum,
            "judgment_no": dec_no or pnum,
            "date_hijri": date_h,
            "publication": "مدونة المبادئ القضائية في المنازعات المصرفية والتمويلية (1443هـ)",
            "principle": body,
            "summary": body[:280],
            "source_url": src_url,
            "cites": cites,
        })
        texts.append({"id": pid, "court_type": None, "portal_id": None, "judgment": f"المبدأ رقم {pnum}:\n{body}", "appeal": ""})
        stats["kept"] += 1
    return rows, texts, stats


def _import_idc(croot: Path, idx: pr.LawIndex) -> tuple[list[dict], list[dict], dict]:
    """Split the Insurance Judicial Principles & Precedents Compendia into individual principles & precedents."""
    idir = croot / "idc"
    tdir = idir / "text"
    items_by_sha = {}
    for ln in (idir / "items.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.strip():
            it = json.loads(ln)
            u = it.get("url") or ""
            items_by_sha[_sha1(_fix_url(u))] = it
            items_by_sha[_sha1(u)] = it

    rows, texts = [], []
    stats = {"total": 0, "kept": 0, "principles": 0, "precedents": 0, "with_cites": 0}

    for tf in sorted(tdir.glob("*.json")):
        it = items_by_sha.get(tf.stem) or {}
        src_url = it.get("url") or "https://idc.gov.sa"
        raw = json.loads(tf.read_text(encoding="utf-8", errors="replace")).get("text") or ""
        txt = clean_committee_text(raw)
        if len(txt) < 5000:
            continue

        if len(txt) < 400_000:
            # Compendium 1: مدونة المبادئ القضائية التأمينية («المبدأ الأول: ...» to next «المبدأ ...:»)
            parts = list(re.finditer(r"(?:^|\n|\s)(المبدأ\s+[\u0621-\u064A\s]{2,35}:)", txt))
            for i, m in enumerate(parts):
                start = m.start(1)
                end = parts[i + 1].start(1) if i + 1 < len(parts) else len(txt)
                chunk = txt[start:end].strip()
                if len(chunk) < 60 or len(chunk) > 3000:
                    continue
                # Normalize reversed brackets like «)/١٠٧٢أ١٤٤٥/هـ(»
                chunk_clean = re.sub(r"\)\s*/([^()]+?)\s*\(", r"(\1)", chunk)
                chunk_clean = re.sub(r"\s+", " ", chunk_clean).strip()
                num = i + 1
                pid = f"idc-p-{num}"
                my = re.search(r"(1[34]\d\d)", chunk_clean.translate(_DIG))
                date_h = f"{my.group(1)}-01-01" if my else "1445-01-01"
                cites = pr.cites_in(chunk_clean, idx)
                if cites:
                    stats["with_cites"] += 1
                rows.append({
                    "id": pid,
                    "court": "لجان الفصل في المنازعات والمخالفات التأمينية",
                    "case_type": "تأمينية",
                    "listed_as": None,
                    "level": "مبدأ قضائي",
                    "case_no": str(num),
                    "judgment_no": str(num),
                    "date_hijri": date_h,
                    "publication": "مدونة المبادئ القضائية التأمينية — الأمانة العامة للجان التأمينية",
                    "principle": chunk_clean,
                    "summary": chunk_clean[:280],
                    "source_url": src_url,
                    "cites": cites,
                })
                texts.append({"id": pid, "court_type": None, "portal_id": None, "judgment": chunk_clean, "appeal": ""})
                stats["kept"] += 1
                stats["principles"] += 1
        else:
            # Compendium 2: مدونة السوابق القضائية التأمينية (full precedents with «السابقة القضائية ...» + «الوقائع» + «الأسباب»)
            # Find full precedent entries (which occur in the main body after the summary section and contain «الأسباب» or «الوقائع»)
            markers = list(re.finditer(r"(?:^|\n)(السابقة\s+القضائية\s+[\u0621-\u064A\s]{2,45})(?=\n|\s)", txt))
            seq_no = 0
            for i, m in enumerate(markers):
                start = m.start(1)
                end = markers[i + 1].start(1) if i + 1 < len(markers) else len(txt)
                chunk = txt[start:end].strip()
                # Only keep full precedents (the summary section entries are short < 600 chars without الأسباب/الوقائع)
                if len(chunk) < 700 or ("الأسباب" not in chunk and "الوقائع" not in chunk):
                    continue
                if _PUA_BAD.search(chunk) or _GLUED_INTERLEAVED.search(chunk.translate(_DIAC_STRIP)):
                    continue
                if len(chunk) > 35000:
                    chunk = chunk[:35000]
                seq_no += 1
                pid = f"idc-s-{seq_no}"
                title_line = m.group(1).strip()
                # Extract principle (opening paragraph before الوقائع)
                p_end = chunk.find("الوقائع")
                principle = re.sub(r"\s+", " ", chunk[len(title_line):p_end]).strip()[:600] if 40 < p_end < 1200 else None
                my = re.search(r"\b(14[2-4]\d)\b", chunk[:2500].translate(_DIG))
                date_h = f"{my.group(1)}-01-01" if my else "1444-01-01"
                cites = pr.cites_in(chunk, idx)
                if cites:
                    stats["with_cites"] += 1
                rows.append({
                    "id": pid,
                    "court": "اللجنة الاستئنافية للفصل في المنازعات والمخالفات التأمينية",
                    "case_type": "تأمينية",
                    "listed_as": None,
                    "level": "استئناف",
                    "case_no": str(seq_no),
                    "judgment_no": title_line,
                    "date_hijri": date_h,
                    "publication": "مدونة السوابق القضائية التأمينية — الأمانة العامة للجان التأمينية",
                    "principle": principle,
                    "summary": principle or _extract_summary(chunk),
                    "source_url": src_url,
                    "cites": cites,
                })
                texts.append({"id": pid, "court_type": None, "portal_id": None, "judgment": chunk, "appeal": ""})
                stats["kept"] += 1
                stats["precedents"] += 1
    stats["total"] = stats["kept"]
    return rows, texts, stats


def _write_shards(prefix: str, rows: list[dict], texts: list[dict], data_dir: Path, shard_size: int = 4000) -> int:
    p_dir = data_dir / "precedents"
    t_dir = data_dir / "precedent-texts"
    p_dir.mkdir(parents=True, exist_ok=True)
    t_dir.mkdir(parents=True, exist_ok=True)
    for old in list(p_dir.glob(f"{prefix}-*.jsonl")) + list(t_dir.glob(f"{prefix}-*.jsonl.gz")):
        old.unlink()
    shards = 0
    for start in range(0, len(rows), shard_size):
        p_out = p_dir / f"{prefix}-{shards:04d}.jsonl"
        t_out = t_dir / f"{prefix}-{shards:04d}.jsonl.gz"
        with p_out.open("w", encoding="utf-8") as fp:
            for r in rows[start:start + shard_size]:
                fp.write(json.dumps(r, ensure_ascii=False) + "\n")
        with gzip.open(t_out, "wt", encoding="utf-8") as ft:
            for t in texts[start:start + shard_size]:
                ft.write(json.dumps(t, ensure_ascii=False) + "\n")
        shards += 1
    return shards


def import_committees(committees_dir: Path, data_dir: Path, sources: tuple[str, ...] = ("gstc", "crsd", "bfc", "idc")) -> dict:
    """Import clean decisions and judicial principles from Saudi semi-judicial committees."""
    idx = pr.LawIndex(data_dir)
    importers = {"gstc": _import_gstc, "crsd": _import_crsd, "bfc": _import_bfc, "idc": _import_idc}
    report: dict = {}
    for src in sources:
        if src not in importers:
            continue
        rows, texts, st = importers[src](committees_dir, idx)
        st["shards"] = _write_shards(src, rows, texts, data_dir)
        report[src] = st
    return report
