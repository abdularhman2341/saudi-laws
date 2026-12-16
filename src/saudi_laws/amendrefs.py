"""Link instrument references («المرسوم الملكي رقم (م/66) وتاريخ 1443/7/15هـ»,
«قرار مجلس الوزراء رقم (143) وتاريخ 1447/2/18هـ», «الأمر الملكي رقم (أ/76) وتاريخ ...»)
to the held decision, decree, royal order, or promulgating law in the dataset.

Key: (kind, number, hijri year).
  kind "rd" = royal decree (م/N)
  kind "cm" = Council of Ministers decision (قرار مجلس الوزراء رقم N)
  kind "ro" = royal order (أ/N)
"""

from __future__ import annotations

import json
import re

_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_DIAC_SET = frozenset(chr(c) for c in range(0x064B, 0x0660)) | {"\u0670", "\u0640"}
_DIAC = re.compile(r"[\u064b-\u065f\u0670\u0640]")

_RD = re.compile(
    r"(?:المرسوم|مرسوم)\s+(?:ال)?ملك[يى]\s+(?:رقم\s*)?[:：]?\s*\(?\s*م\s*/?\s*(\d+)\s*\)?\s*(?:و?تاري?خ|في|بتاريخ)?\s*[:：]?\s*([\d/\s\-]{6,14})"
)
_CM = re.compile(
    r"قرار\s+مجلس\s+(?:الوزراء|الوزارء|الوزار)\s+(?:</\d+>\s*)?(?:رقم\s*)?[:：]?\s*\(?\s*(\d+)\s*\)?\s*(?:و?تاري?خ|في|بتاريخ)?\s*[:：]?\s*([\d/\s\-]{6,14})"
)
_RO = re.compile(
    r"(?:الأمر|أمر|الامر|امر)\s+(?:ال)?ملك[يى]\s+(?:الكريم\s+)?(?:رقم\s*)?[:：]?\s*\(?\s*[أا]\s*/\s*(\d+)\s*\)?\s*(?:و?تاري?خ|في|بتاريخ)?\s*[:：]?\s*([\d/\s\-]{6,14})"
)

_OPEN_CM = re.compile(
    r"قرار\s+(?:مجلس\s+الوزراء\s+)?رقم\s*[:：]?\s*\(?\s*(\d+)\s*\)?\s*(?:و?تاري?خ|بتاريخ|في)\s*[:：]?\s*([\d/\s\-]{6,16})"
)
_OPEN_RD = re.compile(
    r"(?:ال)?مرسوم\s+(?:ال)?ملك[يى]\s+(?:رقم\s*)?[:：]?\s*\(?\s*م\s*/\s*(\d+)\s*\)?\s*(?:و?تاري?خ|بتاريخ|في)\s*[:：]?\s*([\d/\s\-]{6,16})"
)
_OPEN_RO = re.compile(
    r"(?:ال)?(?:أمر|امر)\s+(?:ال)?ملك[يى]\s+(?:الكريم\s+)?(?:رقم\s*)?[:：]?\s*\(?\s*[أا]\s*/\s*(\d+)\s*\)?\s*(?:و?تاري?خ|بتاريخ|في)\s*[:：]?\s*([\d/\s\-]{6,16})"
)
_WAS_RO = re.compile(
    r"أمر\s+ملك[يى]\s+(?:كريم\s+)?فيما\s+يلي\s+نصه\s*[:：]?\s*الرقم\s*[:：]?\s*أ\s*/\s*(\d+)\s*التاريخ\s*[:：]?\s*([\d/\s\-]{6,16})"
)
_CM_BODY = re.compile(
    r"(?:إن|ان)\s+مجلس\s+الوزراء|قرار\s+مجلس\s+الوزراء|توجيهات\s+مجلس\s+الوزراء|الديوان\s+الملك[يى]|ديوان\s+رئاسة\s+مجلس"
)
_NON_CM_HEAD = re.compile(r"قرار\s+(?:وزير|معالي|محافظ|مجلس\s+إدارة|مجلس\s+هيئة|رئيس)")


def _clean(text: str | None) -> str:
    return _DIAC.sub("", (text or "").translate(_DIG))


def _clean_with_map(text: str) -> tuple[str, list[int]]:
    """Strip diacritics and normalize Arabic-Indic digits while mapping each output char to its original index."""
    chars: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        if ch in _DIAC_SET:
            continue
        chars.append(ch.translate(_DIG))
        idx.append(i)
    return "".join(chars), idx


def _year(date: str) -> str | None:
    m = re.search(r"\b(1[34]\d\d)\b", date.translate(_DIG))
    return m.group(1) if m else None


def _date(date: str) -> str:
    return re.sub(r"\s+", "", date.translate(_DIG)).strip("/-")


def refs(text: str) -> list[dict]:
    t = _clean(text)
    out = []
    for kind, rx in (("rd", _RD), ("cm", _CM), ("ro", _RO)):
        for m in rx.finditer(t):
            y = _year(m.group(2))
            if y:
                out.append({"kind": kind, "number": m.group(1), "year": y, "date": _date(m.group(2)), "pos": m.start()})
    out.sort(key=lambda r: r["pos"])
    return out


def refs_with_spans(text: str) -> list[dict]:
    """Like refs(), but includes exact non-overlapping (start, end) offsets in the ORIGINAL uncleaned text."""
    if not text:
        return []
    t, idx = _clean_with_map(text)
    if not t:
        return []
    out: list[dict] = []
    for kind, rx in (("rd", _RD), ("cm", _CM), ("ro", _RO)):
        for m in rx.finditer(t):
            y = _year(m.group(2))
            if not y:
                continue
            cs, ce = m.start(), m.end()
            # Include trailing «هـ» if immediately following the date
            tail = t[ce:ce + 4]
            mh = re.match(r"\s*هـ?", tail)
            if mh and "ه" in mh.group(0):
                ce += mh.end()
            while ce > cs and t[ce - 1] in " \t\n\r،,.;:؛)":
                ce -= 1
            if cs >= len(idx) or ce <= cs or ce > len(idx):
                continue
            a = idx[cs]
            b = idx[ce - 1] + 1
            # Extend past any trailing combining diacritics belonging to the last character
            while b < len(text) and text[b] in _DIAC_SET:
                b += 1
            out.append({
                "kind": kind,
                "number": m.group(1),
                "year": y,
                "date": _date(m.group(2)),
                "start": a,
                "end": b,
            })
    out.sort(key=lambda r: (r["start"], -(r["end"] - r["start"])))
    dedup: list[dict] = []
    last_end = 0
    for r in out:
        if r["start"] >= last_end:
            dedup.append(r)
            last_end = r["end"]
    return dedup


def title_key(title: str) -> tuple | None:
    """The instrument a decision's title names, if the title starts with it."""
    r = refs((title or "")[:100])
    return (r[0]["kind"], r[0]["number"], r[0]["year"]) if r and r[0]["pos"] < 5 else None


def title_date(title: str) -> str | None:
    r = refs((title or "")[:100])
    if not (r and r[0]["pos"] < 5):
        return None
    parts = [p for p in re.split(r"[/\-]", r[0]["date"]) if p]
    if len(parts) == 3:
        if len(parts[0]) == 4:
            y, mo, d = parts
        else:
            d, mo, y = parts
        return f"{y}/{int(mo):02d}/{int(d):02d}"
    return None


def _parse_instruments(instruments: str | list | None) -> list[str]:
    if isinstance(instruments, str):
        try:
            items = json.loads(instruments) or []
        except ValueError:
            items = [instruments] if instruments else []
    else:
        items = list(instruments or [])
    return [str(x) for x in items if x]


def law_issuing_keys(instruments: str | list | None) -> list[tuple[str, str, str]]:
    """Authoritative (kind, number, year) keys from a promulgated law/regulation's instruments field."""
    keys: list[tuple[str, str, str]] = []
    for raw in _parse_instruments(instruments):
        it = _clean(raw).strip()
        for r in refs(it):
            if r["pos"] < 5:
                k = (r["kind"], r["number"], r["year"])
                if k not in keys:
                    keys.append(k)
    return keys


def decision_keys(
    slug: str,
    title: str,
    instruments: str | list | None,
    issued_hijri: str | None,
    first_text: str | None,
) -> list[tuple[str, str, str]]:
    """Extract all authoritative (kind, number, hijri_year) keys identifying a held decision/decree/order."""
    keys: list[tuple[str, str, str]] = []

    def add(k: tuple[str, str, str] | None) -> None:
        if k and k not in keys:
            keys.append(k)

    # 1. Title starts with the instrument itself
    add(title_key(title))

    clean_title = _clean(title).strip()
    head = _clean(first_text).strip()[:360]

    # 1b. Title is «قرار رقم (N) وتاريخ ...» (without "مجلس الوزراء") and text opens with «إن مجلس الوزراء»
    m_tcm = _OPEN_CM.match(clean_title)
    if m_tcm and re.match(r"(?:إن|ان)\s+مجلس\s+الوزراء", head):
        y = _year(m_tcm.group(2))
        if y:
            add(("cm", m_tcm.group(1), y))

    # 2. Opening header of the document's text (Umm al-Qura CM decisions, decrees, royal orders)
    m_cm = _OPEN_CM.match(head)
    if m_cm:
        y = _year(m_cm.group(2))
        after = head[m_cm.end():m_cm.end() + 140]
        if y and ("مجلس الوزراء" in m_cm.group(0) or re.search(r"(?:إن|ان)\s+مجلس\s+الوزراء", after)):
            add(("cm", m_cm.group(1), y))
    m_rd = _OPEN_RD.match(head)
    if m_rd:
        y = _year(m_rd.group(2))
        if y:
            add(("rd", m_rd.group(1), y))
    m_ro = _OPEN_RO.match(head)
    if m_ro:
        y = _year(m_ro.group(2))
        if y:
            add(("ro", m_ro.group(1), y))
    # 2b. SPA/UQN Royal Order news format: «... أمر ملكي فيما يلي نصه: الرقم: أ/366 التاريخ: 27/ 9/ 1446هـ»
    m_wro = _WAS_RO.search(head)
    if m_wro:
        y = _year(m_wro.group(2))
        if y:
            add(("ro", m_wro.group(1), y))

    # 3. Instruments metadata field
    hy = _year(issued_hijri or "")
    for raw in _parse_instruments(instruments):
        it = _clean(raw).strip()
        if not it:
            continue
        # Full instrument citation at start of item (e.g. "أمر ملكي رقم (أ/190) وتاريخ 1448/06/17هـ")
        for r in refs(it):
            if r["pos"] < 5:
                add((r["kind"], r["number"], r["year"]))
        # "قرار رقم (N) وتاريخ ..." in instruments + Council of Ministers confirmed in text
        m_id = _OPEN_CM.match(it)
        if m_id:
            y = _year(m_id.group(2))
            if y and "مجلس الوزراء" in head and not _NON_CM_HEAD.search(head[:180]):
                add(("cm", m_id.group(1), y))
        # Bare NCAR/decision-style instrument ("رقم 143", "رقم م/134", "رقم أ/240") paired with issued_hijri
        if hy and (slug.startswith("reg-ncar-") or slug.startswith("amending-") or slug.startswith("decision-")):
            m_rd_b = re.fullmatch(r"(?:رقم\s*)?م\s*/\s*(\d+)", it)
            if m_rd_b and not re.search(r"(?:إن|ان)\s+مجلس\s+الوزراء", head[:160]):
                add(("rd", m_rd_b.group(1), hy))
            m_ro_b = re.fullmatch(r"(?:رقم\s*)?[أا]\s*/\s*(\d+)", it)
            if m_ro_b:
                add(("ro", m_ro_b.group(1), hy))
            m_cm_b = re.fullmatch(r"رقم\s+(\d+)", it)
            if m_cm_b and _CM_BODY.search(head):
                add(("cm", m_cm_b.group(1), hy))

    return keys
