"""How a published judgment is shown, copied and downloaded.

The text is stored as published (one paragraph per line). blocks() reads it the way the page shows it:
source soft line breaks joined back, the section heads («الوقائع»، «الأسباب»، «نص الحكم») as headings even
when the text follows on the same line, and a party label («المدعي:») kept on one line with the name.
word() writes the same text as a right-to-left .docx ending with its source.
"""

from __future__ import annotations

import io
import re


_HEAD = re.compile(r"^[\s.ـ\-–:]*(الوقائع|الأسباب|أسباب الحكم|نص الحكم|منطوق الحكم)\s*(?:[:：]\s*(.*)|)$")
_INLINE_HEAD = re.compile(r"(?<=[\s.،؛:])(الوقائع|الأسباب|أسباب الحكم|نص الحكم|منطوق الحكم)\s*[:：]")
_INLINE_SESSION = re.compile(
    r"(?<=التوفيق[\s.])\s*(?=وفي جلسة\b|فلدي\s*أنا\b|ففي هذا اليوم\b)"
    r"|(?<=[\s.])(?=وفي جلسة أخرى\b)"
)
_LABEL = re.compile(r"^([^:：]{2,25})\s*[:：]\s*(.*)$")

_SEC_SLUGS = {
    "الوقائع": "facts",
    "الأسباب": "reasons",
    "أسباب الحكم": "reasons",
    "نص الحكم": "ruling",
    "منطوق الحكم": "ruling",
}


def section_kind(label: str) -> str:
    """Map a section heading to a semantic slug: facts, reasons, ruling, or ''."""
    return _SEC_SLUGS.get(label.strip(), "")


def _split_inline(line: str) -> list[str]:
    """Split single-paragraph MoJ dumps at inline section headings and session transitions, preserving wording."""
    if len(line) <= 100:
        return [line]
    # 1. Split before inline section heads («الأسباب:», «نص الحكم:», «منطوق الحكم:», «الوقائع:»)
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

    # 2. Split very long narrative paragraphs at court-session transitions
    out: list[str] = []
    for chunk in chunks:
        if len(chunk) > 350:
            parts = [p.strip() for p in _INLINE_SESSION.split(chunk) if p.strip()]
            out.extend(parts)
        else:
            out.append(chunk)
    return out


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
    """Published lines, with the source's soft line breaks (a sentence cut mid-way) joined back."""
    out: list[str] = []
    for line in (text or "").split("\n"):
        line = line.strip()
        if not line:
            continue
        if (out and not _SOFT_END.search(out[-1]) and not _LIST_START.match(line)
                and not _HEAD.match(line) and not _LABEL.match(line) and not _BARE.match(out[-1]) and len(out[-1]) > 60):
            out[-1] += " " + line
        else:
            out.append(line)
    return out


def blocks(text: str | None) -> list[tuple[str, str, str]]:
    """(kind, label, body) per paragraph: kind is head (a section head), label (a party or field label) or p."""
    out: list[tuple[str, str, str]] = []
    for raw_line in _lines(text):
        for line in _split_inline(raw_line):
            m = _HEAD.match(line)
            if m:
                out.append(("head", m.group(1), ""))
                rest = (m.group(2) or "").strip()
                if rest:
                    for sub in _split_inline(rest) if len(rest) > 350 else [rest]:
                        out.append(("p", "", sub))
                continue
            m = _LABEL.match(line)
            if m and not re.search(r"[.،؛]", m.group(1)):
                out.append(("label", m.group(1).strip(), m.group(2).strip()))
                continue
            if out and out[-1][0] == "label" and not out[-1][2] and len(line) < 160:
                out[-1] = ("label", out[-1][1], line)   # «المدعي:» on one line, the name on the next
                continue
            out.append(("p", "", line))
    return out


def citation(p: dict, hijri, ar=str) -> str:
    """One line naming the judgment, for copies and the Word file: «حكم المحكمة التجارية في الرياض، رقم …، بتاريخ …»."""
    court = re.sub(r"\s+-\s+", " في ", (p.get("court") or "").strip())
    head = "قرار" if "العليا" in court else "حكم"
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


def word(p: dict, hijri, page_url: str, ar=str) -> bytes:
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
    para("المصدر: " + (p.get("publication") or "منصة الأحكام القضائية، وزارة العدل") + ".", size=11, color="555555")
    if p.get("portal_url") or p.get("source_url"):
        para("الحكم في مصدره: " + (p.get("portal_url") or p["source_url"]), size=10, color="555555")
    para("نُزّل من منصة الأنظمة السعودية: " + page_url + ". للاطلاع، وليس استشارة قانونية.", size=10, color="555555")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
