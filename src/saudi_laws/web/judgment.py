"""How a published judgment is shown, copied and downloaded.

The text is stored as published (one paragraph per line). blocks() reads it the way the page shows it:
source soft line breaks joined back, the section heads («الوقائع»، «الأسباب»، «نص الحكم») as headings even
when the text follows on the same line, and a party label («المدعي:») kept on one line with the name.
word() writes the same text as a right-to-left .docx ending with its source.
"""

from __future__ import annotations

import io
import re

from .. import quality
from ..normalize import search_key


_PUNCT_SPACE_BEFORE = re.compile(r"\s+([،؛:.!؟])")
_PUNCT_SPACE_AFTER = re.compile(r"([،؛.!؟])(?=[\u0621-\u064A])")
_MULTI_WS = re.compile(r"[ \t]{2,}")


def _polish_line(line: str) -> str:
    """Clean font/spacing artifacts for comfortable reading without changing a single legal word."""
    s = quality.clean_display_text(line)
    s = _PUNCT_SPACE_BEFORE.sub(r"\1", s)
    s = _PUNCT_SPACE_AFTER.sub(r"\1 ", s)
    s = _MULTI_WS.sub(" ", s)
    return s.strip()


_HEAD = re.compile(
    r"^[\s.ـ\-–:]*(المرافعة|الوقائع|وقائع الدعوى|الوقائع والإجراءات|ملخص الدعوى|ملخص الوقائع|إجراءات الدعوى|"
    r"الطلبات|الدفوع|"
    r"الأسباب|أسباب الحكم|أسباب القرار|حيثيات القرار|التسبيب|"
    r"الحكم|نص الحكم|منطوق الحكم|منطوق القرار|نص القرار|قرار الدائرة|قرار اللجنة|النتيجة)\s*(?:[:：]\s*(.*)|)$"
)
_INLINE_HEAD = re.compile(
    r"(?<=[\s.،؛:])(المرافعة|الوقائع|وقائع الدعوى|ملخص الدعوى|الأسباب|أسباب الحكم|أسباب القرار|"
    r"نص الحكم|منطوق الحكم|منطوق القرار|نص القرار|قرار اللجنة)\s*[:：]"
    r"|(?<=[.])\s*(الحكم)\s*[:：]"
    r"|(?<=[\s.،؛])(?=فلهذه\s+الأسباب|ولهذه\s+الأسباب)"
)
_INLINE_SESSION = re.compile(
    r"(?<=التوفيق[\s.])\s*(?=وفي جلسة\b|فلدي\s*أنا\b|ففي هذا اليوم\b)"
    r"|(?<=[\s.])(?=وفي جلسة أخرى\b)"
)
_LONG_PARA_SPLIT = re.compile(
    r"(?<=[.؛؟])\s+(?=(?:وحيث إن|وبما أن|ولما كان|ولما كانت|كما أن|وعليه\s+فإن|وبناءً\s+على|واستنادًا\s+إلى|"
    r"وفي\s+جلسة|ومن\s+حيث\s+إن|أولًا\s*[:\-]|ثانيًا\s*[:\-]|ثالثًا\s*[:\-]|رابعًا\s*[:\-]|أولا\s*[:\-]|ثانيا\s*[:\-]|ثالثا\s*[:\-]))"
)
_LABEL = re.compile(r"^([^:：]{2,25})\s*[:：]\s*(.*)$")

_SEC_SLUGS = {
    "المرافعة": "facts",
    "الوقائع": "facts",
    "وقائع الدعوى": "facts",
    "الوقائع والإجراءات": "facts",
    "ملخص الدعوى": "facts",
    "ملخص الوقائع": "facts",
    "إجراءات الدعوى": "facts",
    "الطلبات": "facts",
    "الدفوع": "facts",
    "الأسباب": "reasons",
    "أسباب الحكم": "reasons",
    "أسباب القرار": "reasons",
    "حيثيات القرار": "reasons",
    "التسبيب": "reasons",
    "الحكم": "ruling",
    "نص الحكم": "ruling",
    "منطوق الحكم": "ruling",
    "منطوق القرار": "ruling",
    "نص القرار": "ruling",
    "قرار الدائرة": "ruling",
    "قرار اللجنة": "ruling",
    "النتيجة": "ruling",
}


def section_kind(label: str) -> str:
    """Map a section heading to a semantic slug: facts, reasons, ruling, or ''."""
    return _SEC_SLUGS.get(label.strip(), "")


def _split_inline(line: str) -> list[str]:
    """Split single-paragraph MoJ dumps at inline section headings and session transitions, preserving wording."""
    if len(line) <= 10:
        return [line]
    # 1. Split before inline section heads («المرافعة:», «الوقائع:», «الأسباب:», «نص الحكم:», «منطوق الحكم:», «.الحكم:»)
    chunks: list[str] = []
    pos = 0
    for m in _INLINE_HEAD.finditer(line):
        if m.start() > pos:
            part = line[pos:m.start()].strip()
            if part:
                chunks.append(part)
            pos = m.start()
    tail = line[pos:].strip()
    if tail:
        chunks.append(tail)

    # 2. Split very long narrative paragraphs at court-session transitions & natural Arabic legal breaks
    out: list[str] = []
    for chunk in chunks:
        if len(chunk) > 350:
            parts = [p.strip() for p in _INLINE_SESSION.split(chunk) if p.strip()]
            for pt in parts:
                if len(pt) > 520:
                    subparts = [sp.strip() for sp in _LONG_PARA_SPLIT.split(pt) if sp.strip()]
                    # Merge very tiny fragments (<120 chars) back into previous paragraph so text stays rhythmic
                    merged: list[str] = []
                    for sp in subparts:
                        if merged and len(sp) < 120 and len(merged[-1]) < 480:
                            merged[-1] += " " + sp
                        else:
                            merged.append(sp)
                    out.extend(merged)
                else:
                    out.append(pt)
        else:
            out.append(chunk)
    return out


def _sec_body_key(items: list[tuple[str, str, str]]) -> str:
    return search_key(" ".join(f"{l} {b}" for _, l, b in items))


def _dedupe_blocks(raw: list[tuple[str, str, str]]) -> tuple[list[tuple[str, str, str]], bool]:
    """Remove source-level duplicate sections (e.g. MoJ repeating «المرافعة» verbatim as «الوقائع»,
    or concatenating the whole judgment twice back-to-back)."""
    if not raw:
        return raw, False
    # Group into sections keyed by leading head
    groups: list[tuple[tuple[str, str, str] | None, list[tuple[str, str, str]]]] = []
    cur_head: tuple[str, str, str] | None = None
    cur_items: list[tuple[str, str, str]] = []
    for item in raw:
        if item[0] == "head":
            if cur_head is not None or cur_items:
                groups.append((cur_head, cur_items))
            cur_head = item
            cur_items = []
        else:
            cur_items.append(item)
    if cur_head is not None or cur_items:
        groups.append((cur_head, cur_items))

    removed = False
    # Pass 1: drop redundant «المرافعة» immediately followed by identical «الوقائع»
    step1: list[tuple[tuple[str, str, str] | None, list[tuple[str, str, str]]]] = []
    i = 0
    while i < len(groups):
        hd, items = groups[i]
        if (hd and hd[1] == "المرافعة" and i + 1 < len(groups)
                and groups[i + 1][0] and groups[i + 1][0][1] == "الوقائع"):
            k1 = _sec_body_key(items)
            k2 = _sec_body_key(groups[i + 1][1])
            if len(k1) > 60 and (k1 == k2 or k1[:160] == k2[:160] or k1 in k2 or k2 in k1):
                removed = True
                i += 1
                continue
        step1.append((hd, items))
        i += 1

    # Pass 2: drop exact/near-duplicate repeated sections (e.g. entire judgment doubled in source)
    seen_sigs: set[tuple[str, str]] = set()
    kept: list[tuple[str, str, str]] = []
    for hd, items in step1:
        k = _sec_body_key(items)
        sk = section_kind(hd[1]) if hd else ""
        if sk and k:
            sig = (sk, k[:180])
            if sig in seen_sigs and (len(k) > 80 or sk == "ruling"):
                removed = True
                continue
            seen_sigs.add(sig)
        if hd is not None:
            kept.append(hd)
        kept.extend(items)

    return kept, removed


def dedupe_appeal(judgment_text: str | None, appeal_text: str | None) -> tuple[str | None, bool]:
    """Suppress appeal_text if the source accidentally pasted the identical first-instance judgment into appeal."""
    if not appeal_text or not judgment_text:
        return appeal_text, False
    kj = search_key(judgment_text)
    ka = search_key(appeal_text)
    if len(ka) > 80 and (ka == kj or ka in kj):
        return None, True
    return appeal_text, False


def blocks_with_info(text: str | None) -> tuple[list[tuple[str, str, str]], bool]:
    """Return (deduplicated_blocks, had_source_duplicates)."""
    raw: list[tuple[str, str, str]] = []
    for raw_line in _lines(text):
        for line in _split_inline(raw_line):
            m = _HEAD.match(line)
            if m:
                raw.append(("head", m.group(1), ""))
                rest = (m.group(2) or "").strip()
                if rest:
                    for sub in _split_inline(rest) if len(rest) > 10 else [rest]:
                        m2 = _HEAD.match(sub)
                        if m2:
                            raw.append(("head", m2.group(1), ""))
                            r2 = (m2.group(2) or "").strip()
                            if r2:
                                raw.append(("p", "", r2))
                        else:
                            raw.append(("p", "", sub))
                continue
            m = _LABEL.match(line)
            if m and not re.search(r"[.،؛]", m.group(1)):
                raw.append(("label", m.group(1).strip(), m.group(2).strip()))
                continue
            if raw and raw[-1][0] == "label" and not raw[-1][2] and len(line) < 160:
                raw[-1] = ("label", raw[-1][1], line)   # «المدعي:» on one line, the name on the next
                continue
            raw.append(("p", "", line))
    return _dedupe_blocks(raw)


def clean_text(text: str | None) -> str:
    """Plain deduplicated text suitable for copy/download."""
    out = []
    for kind, label, body in blocks(text):
        if kind == "head":
            out.append(f"{label}:")
        elif kind == "label":
            out.append(f"{label}: {body}".strip())
        else:
            out.append(body)
    return "\n\n".join(out)


def sections(text: str | None, prefix: str = "sec") -> list[dict]:
    """Major section headings present in a judgment text, with stable anchor IDs."""
    seen: dict[str, int] = {}
    out: list[dict] = []
    for kind, label, _ in blocks(text):
        if kind != "head":
            continue
        sk = section_kind(label)
        if not sk:
            continue
        n = seen.get(sk, 0) + 1
        seen[sk] = n
        sid = f"{prefix}-{sk}" if n == 1 else f"{prefix}-{sk}-{n}"
        out.append({"id": sid, "kind": sk, "label": label})
    return out


def parts(p: dict) -> list[dict]:
    """The judgment's parts in reading order, each {id, title, text}."""
    out = []
    if p.get("judgment_text"):
        title = "الحكم الابتدائي" if p.get("appeal_text") else "نص الحكم"
        out.append({"id": "j-1", "title": title, "text": p["judgment_text"]})
    if p.get("appeal_text"):
        out.append({"id": "j-2", "title": "حكم الاستئناف", "text": p["appeal_text"]})
    return out


PARTY = re.compile(r"^(?:ال)?(?:مدع|مستأنف|معترض|طالب|وكيل|ممثل)")   # party labels stay inline even without a name
_BARE = re.compile(r"^[^:：]{2,25}[:：]\s*$")   # a label alone on its line («المدعي:»)
_SOFT_END = re.compile(r"[.:：؛!؟?)\]»\"”]\s*$")
_LIST_START = re.compile(r"^\s*(?:[0-9٠-٩]+\s*[-.)/ـ]|[(\[][0-9٠-٩]+[)\]]|[-*•ـ]|(?:أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا)[ًٌ]?\s*[:\-ـ])")


def _lines(text: str | None) -> list[str]:
    """Published lines, polished for readability with source soft line breaks joined back."""
    out: list[str] = []
    for line in (text or "").split("\n"):
        line = _polish_line(line)
        if not line:
            continue
        if (out and not _SOFT_END.search(out[-1]) and not _LIST_START.match(line)
                and not _HEAD.match(line) and not _LABEL.match(line) and not _BARE.match(out[-1]) and len(out[-1]) > 60):
            out[-1] += " " + line
        else:
            out.append(line)
    return out


def extract_ruling(text: str | None, max_chars: int = 520) -> str:
    """Extract the concise operative holding («منطوق الحكم/القرار») for the top quick-read card."""
    if not text:
        return ""
    blks = blocks(text)
    in_ruling = False
    ruling_parts: list[str] = []
    for kind, label, body in blks:
        if kind == "head":
            sk = section_kind(label)
            if sk == "ruling":
                in_ruling = True
                continue
            if in_ruling:
                break
        elif in_ruling:
            piece = f"{label}: {body}".strip() if kind == "label" else body.strip()
            if piece:
                ruling_parts.append(piece)
    if not ruling_parts:
        # Fallback: locate explicit operative phrase («حكمت الدائرة» / «قررت الدائرة» / «قررت اللجنة»)
        full = clean_text(text)
        m = re.search(r"(?:فلهذه\s+الأسباب|ولهذه\s+الأسباب|حكمت\s+الدائرة|قررت\s+(?:الدائرة|اللجنة)|قضت\s+الدائرة)[^\n]{15,}", full)
        if m:
            ruling_parts = [m.group(0).strip()]
    joined = " ".join(ruling_parts).strip()
    if len(joined) > max_chars:
        joined = joined[:max_chars].rsplit(" ", 1)[0] + "…"
    return joined


def reading_minutes(judgment_text: str | None, appeal_text: str | None = None) -> int:
    """Estimated Arabic reading time in minutes (~180 words/min for legal prose)."""
    words = len((judgment_text or "").split()) + len((appeal_text or "").split())
    if words < 40:
        return 0
    return max(1, round(words / 180))


def blocks(text: str | None) -> list[tuple[str, str, str]]:
    """(kind, label, body) per paragraph: kind is head (a section head), label (a party or field label) or p."""
    blks, _ = blocks_with_info(text)
    return blks


def citation(p: dict, hijri, ar=str) -> str:
    """One line naming the precedent accurately: «حكم المحكمة...» or «قرار لجنة...» or «مبدأ المحكمة العليا...»."""
    court = re.sub(r"\s+-\s+", " في ", (p.get("court") or "").strip())
    pid = (p.get("id") or "").lower()
    if pid.startswith(("sup-", "bogsup-")):
        head = "مبدأ"
    elif pid.startswith(("gstc-", "crsd-", "idc-", "bfc-")) or "لجنة" in court or "العليا" in court:
        head = "قرار"
    else:
        head = "حكم"
    bits = [f"{head} {court}".strip()]
    if p.get("judgment_no"):
        bits.append(f"رقم {ar(p['judgment_no'])}")
    if p.get("date_hijri"):
        bits.append(f"بتاريخ {hijri(p['date_hijri'])}")
    return "، ".join(b for b in bits if b)


def _rtl(paragraph, size=None, bold=False, color=None):
    justify = not bold and not size
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor
    ppr = paragraph._p.get_or_add_pPr()
    ppr.append(OxmlElement("w:bidi"))
    if justify:   # body text justified; headings and notes stay ragged, as in the page
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "both")
        ppr.append(jc)
    for run in paragraph.runs:
        rpr = run._r.get_or_add_rPr()
        rpr.append(OxmlElement("w:rtl"))
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.insert(0, fonts)
        for k in ("w:ascii", "w:hAnsi", "w:cs"):
            fonts.set(qn(k), "Arial")
        if size:
            run.font.size = Pt(size)
            szcs = OxmlElement("w:szCs")
            szcs.set(qn("w:val"), str(int(size * 2)))
            rpr.append(szcs)
        if bold:
            run.font.bold = True
            rpr.append(OxmlElement("w:bCs"))
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
    return paragraph


def word(p: dict, hijri, page_url: str, ar=str, source_desc: str | None = None) -> bytes:
    """The judgment as a right-to-left Word document, ending with where it was published."""
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(13)
    st.element.rPr.rFonts.set(qn("w:cs"), "Arial")
    st.paragraph_format.line_spacing = 1.4
    st.paragraph_format.space_after = Pt(6)
    sect = doc.sections[0]._sectPr
    sect.append(OxmlElement("w:bidi"))

    def para(text, **kw):
        return _rtl(doc.add_paragraph(text), **kw)

    para(citation(p, hijri, ar), size=16, bold=True)
    meta = []
    if p.get("case_no") and p.get("case_no") != p.get("judgment_no"):
        meta.append(f"رقم القضية {ar(p['case_no'])}")
    if meta:
        para("، ".join(meta), size=11, color="555555")
    for part in parts(p):
        para(part["title"], size=14, bold=True)
        for kind, label, body in blocks(part["text"]):
            if kind == "head":
                para(label, size=13, bold=True)
            elif kind == "label":
                para(f"{label}: {body}".strip(), bold=not body)
            else:
                para(body)
    if p.get("cites"):
        para("المواد التي يستشهد بها الحكم", size=13, bold=True)
        for c in p["cites"]:
            para(("" if not c.get("num") else f"{c.get('label') or 'المادة ' + c['num']} من ") + c.get("law_title", c["law"]), size=12)
    src_line = source_desc or p.get("publication") or "منصة الأحكام القضائية، وزارة العدل"
    if p.get("publication") and source_desc and p["publication"] not in source_desc:
        src_line = f"{source_desc} ({p['publication']})"
    para("المصدر الرسمي: " + src_line + ".", size=11, color="555555")
    if p.get("portal_url") or p.get("source_url"):
        para("الحكم في مصدره: " + (p.get("portal_url") or p["source_url"]), size=10, color="555555")
    para("من منصة الأنظمة السعودية: " + page_url + " — للاطلاع والبحث لا يُغني عن الاستشارة القانونية.", size=10, color="555555")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
