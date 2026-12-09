"""Hide personal data in text people send us (reports, contributed judgments) before it is stored.

Hidden: Saudi national ID / iqama numbers, Saudi mobile numbers, e-mail addresses, Saudi IBANs, and
personal names that follow a party role word («المدعي: …»، «الوكيل …»). Kept: article, decree, case and
judgment numbers, amounts, dates, court and company names.

Names are matched only after a role word and only when the name ends cleanly (punctuation, line end, or a
contact label), so a sentence like «طلب المدعي إلزام المدعى عليها…» is left alone. Every contributed text is
still read by a person before anything is published; this pass is the first line, not the only one.
"""

from __future__ import annotations

import re

D = "[0-9٠-٩]"
_NOT_DIGIT_BEFORE = rf"(?<![0-9٠-٩A-Za-z+])"
_NOT_DIGIT_AFTER = rf"(?![0-9٠-٩])(?!\s?[0-9٠-٩])"

IBAN = re.compile(r"\bSA\d{2}(?:\s?[0-9A-Z]{4}){5}\b", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MOBILE = re.compile(
    rf"(?:(?:\+|00)?[9٩][6٦][6٦][\s-]?[5٥](?:[\s-]?{D}){{8}}\+?|[0٠][5٥](?:[\s-]?{D}){{8}})" + _NOT_DIGIT_AFTER)
NATIONAL_ID = re.compile(_NOT_DIGIT_BEFORE + rf"[12١٢](?:\s?{D}){{9}}" + _NOT_DIGIT_AFTER + r"(?!\s*(?:ريال|ر\.س))")

ROLES = ("المدعى عليها", "المدعى عليهم", "المدعى عليه", "المدعي عليه", "المدعية", "المدعي", "المدعى",
         "الموكلة", "الموكل", "الوكيلة", "الوكيل", "المتهمة", "المتهم", "الشاهدة", "الشاهد", "المستأنفة",
         "المستأنف ضده", "المستأنف", "المعترضة", "المعترض", "الطالب", "المطلوب ضده")
_NOT_NAME = {"شركة", "مؤسسة", "الشركة", "المؤسسة", "بنك", "البنك", "وزارة", "الوزارة", "هيئة", "جهة"}
_LABELS = r"(?:جوال|الجوال|هوية|الهوية|هويته|رقم|بريد|البريد|آيبان|الآيبان|سجل|عنوان|العنوان)"
_WORD = r"[ء-يٱ-ۓ]+"
NAME = re.compile(
    r"(?P<role>" + "|".join(sorted(map(re.escape, ROLES), key=len, reverse=True)) + r")"
    r"(?P<sep>\s*[:/]\s*|\s+)"
    r"(?P<name>" + _WORD + r"(?:[ \t]+" + _WORD + r"){1,3})"
    r"(?=\s*(?:[،,.؛;:\n)]|$)|[ \t]+" + _LABELS + r"\b)")


def _names(text: str) -> str:
    def sub(m: re.Match) -> str:
        words = m.group("name").split()
        if words[0] in _NOT_NAME or any(w in ("عليه", "عليها", "ضده") for w in words[:1]):
            return m.group(0)
        return m.group("role") + m.group("sep") + "[اسم محجوب]"
    return NAME.sub(sub, text)


def redact(text: str) -> str:
    if not text:
        return text
    text = IBAN.sub("[آيبان محجوب]", text)
    text = EMAIL.sub("[بريد محجوب]", text)
    text = MOBILE.sub("[جوال محجوب]", text)
    text = NATIONAL_ID.sub("[هوية محجوبة]", text)
    return _names(text)
