"""What kind of case a published judgment is (تجارية، عمالية، أحوال شخصية، جزائية، عامة، إدارية).

The MoJ portal's court name is not reliable on its own: some judgments listed under «محكمة الأحوال الشخصية»
or «المحكمة العمالية» say in their own opening that a commercial circuit (الدائرة التجارية) decided them,
and general courts (المحكمة العامة) in smaller cities have commercial circuits. So the circuit the judgment
names for itself wins, then the court it says the case was filed in, then the portal's court name.
"""

from __future__ import annotations

import re

TYPES = ["تجارية", "عمالية", "أحوال شخصية", "جزائية", "عامة", "إدارية", "تحكيم"]
_ARBITRATION = re.compile(r"التحكيم|تحكيم|المحتكم")

_WORD = {"التجارية": "تجارية", "التجاري": "تجارية", "العمالية": "عمالية", "العمالي": "عمالية",
         "الجزائية": "جزائية", "الجزائي": "جزائية", "الأحوال": "أحوال شخصية", "الاحوال": "أحوال شخصية",
         "للأحوال": "أحوال شخصية", "للاحوال": "أحوال شخصية", "الحقوقية": "عامة", "العامة": "عامة",
         "الإدارية": "إدارية", "الادارية": "إدارية"}
_KIND = r"(التجارية|التجاري|العمالية|العمالي|الجزائية|الجزائي|ل?ل?[اأ]حوال|الحقوقية|العامة|الإدارية|الادارية)"
# «فلدى الدائرة التجارية السابعة»، «انعقدت الدائرة الرابعة (التجارية)»، «الدائرة الخامسة العمالية»
_CIRCUIT = re.compile(r"الدائرة\s+(?:[^\s()]+\s+){0,3}?\(?\s*" + _KIND + r"(?![\w])")
# «تقدم للمحكمة التجارية بالرياض»، «لدى محكمة الأحوال الشخصية»
_COURT = re.compile(r"(?:ال|لل)?محكمة\s+" + _KIND + r"(?![\w])")


def _first(pattern: re.Pattern, text: str) -> str | None:
    m = pattern.search(text)
    return _WORD.get(m.group(1)) if m else None


def from_court_name(court: str) -> str | None:
    for word, kind in (("التجاري", "تجارية"), ("العمالية", "عمالية"), ("الأحوال", "أحوال شخصية"),
                       ("الجزائية", "جزائية"), ("الإدارية", "إدارية"), ("العامة", "عامة")):
        if word in (court or ""):
            return kind
    return None


_SELF = re.compile(r"(?:فلدى|لدى|انعقدت|عقدت|اجتمعت|اجتمع\s+قضاة)\s+(?:ال)?دائرة\s+(?:[^\s()]+\s+){0,3}?\(?\s*" + _KIND + r"(?![\w])"
                   r"|انعقدت\s+(?:الدائرة\s+(?:\S+\s+){0,2})?بمقر\s+(?:ال)?محكمة\s+" + _KIND + r"(?![\w])")
# «تقدم … للمحكمة التجارية بالرياض بصحيفة دعوى»، «ورد إلى المحكمة التجارية»: where the case was filed
_FILED = re.compile(r"(?:تقدم|تقدمت|أقام|أقامت|ورد|وردت|قيدت?)[^.]{0,120}?(?:إلى|الى|لدى|في|ل)\s*(?:ال)?محكمة\s+" + _KIND + r"(?![\w])")


_SUBJECT_WORDS = {
    "تجارية": re.compile(r"تجاري|المحاكم التجارية|سجل تجاري|شركة|توريد|مقاولة"),
    "عمالية": re.compile(r"عقد العمل|العامل|الأجر|أجر شهري|مكافأة نهاية الخدمة|نظام العمل"),
    "أحوال شخصية": re.compile(r"زوج|طلاق|حضانة|نفقة|الورثة|تركة|خلع"),
    "جزائية": re.compile(r"جريمة|المتهم|النيابة العامة|عقوبة|سجن|تعزير"),
}


def case_type(court: str, text: str) -> str | None:
    """court = the portal's court name; text = the judgment's own text (plain).

    1. The circuit the judgment names for itself in its opening («فلدى الدائرة التجارية…») wins, because the
       portal sometimes files a judgment under the wrong court.
    2. A commercial court hears only commercial cases.
    3. A labor, personal status or criminal court in the portal is kept unless the text reads as a commercial
       dispute (the portal lists several commercial judgments under those courts with no circuit named).
    4. General courts, appeal courts and the Supreme Court: the court the case was filed in, then any circuit or
       specialised court named near the top (an appeal names the court whose judgment it reviews), then the
       portal's court name, then arbitration (appeal courts hear arbitration enforcement and annulment)."""
    head = re.sub(r"\s+", " ", text[:2500])
    by_name = from_court_name(court)
    own = _first(_SELF, head[:900])
    if own and own != "عامة":
        if by_name == "تجارية" and own == "إدارية":
            return "تجارية"        # commercial cases heard by the Board of Grievances before 1439
        return own
    if by_name == "تجارية" and "العامة" not in (court or ""):
        return "تجارية"
    if by_name in ("عمالية", "أحوال شخصية", "جزائية"):
        body = re.sub(r"\s+", " ", text)
        if own is None and len(_SUBJECT_WORDS["تجارية"].findall(body)) > 2 * len(_SUBJECT_WORDS[by_name].findall(body)):
            return "تجارية"
        return by_name
    return own or _first(_FILED, head[:1500]) or _first(_CIRCUIT, head) or by_name or _first(_COURT, head) \
        or ("تحكيم" if _ARBITRATION.search(head[:1500]) else None)
