"""Turn an Arabic article heading («المادة الحادية والعشرون:»، «( الحادية والعشرون مكرر )»)
into an article number key: "21", "21-مكرر"."""

from __future__ import annotations

import re

from .normalize import normalize

_UNITS = {
    "الاولي": 1, "الحاديه": 1, "الحادي": 1, "الاول": 1,
    "الثانيه": 2, "الثاني": 2, "الثالثه": 3, "الثالث": 3, "الرابعه": 4, "الرابع": 4,
    "الخامسه": 5, "الخامس": 5, "السادسه": 6, "السادس": 6, "السابعه": 7, "السابع": 7,
    "الثامنه": 8, "الثامن": 8, "التاسعه": 9, "التاسع": 9, "العاشره": 10, "العاشر": 10,
}
_TENS = {
    "العشرون": 20, "العشرين": 20, "الثلاثون": 30, "الثلاثين": 30, "الاربعون": 40, "الاربعين": 40,
    "الخمسون": 50, "الخمسين": 50, "الستون": 60, "الستين": 60, "السبعون": 70, "السبعين": 70,
    "الثمانون": 80, "الثمانين": 80, "التسعون": 90, "التسعين": 90,
}
_HUNDREDS = {"مايه": 100, "ميه": 100, "مايتان": 200, "مايتين": 200, "ميتان": 200, "ميتين": 200,
             "ثلاثمايه": 300, "اربعمايه": 400, "خمسمايه": 500, "ستمايه": 600, "سبعمايه": 700,
             "ثمانمايه": 800, "تسعمايه": 900}
_SUFFIXES = ("مكرر", "مكررا", "مكرره")


def article_key(heading: str) -> str | None:
    h = re.sub(r"[^\w\s]", " ", normalize(heading))
    words = [w for w in h.split() if w not in ("الماده", "ماده")]
    m = re.search(r"\d+", h)
    value = int(m.group()) if m else 0
    if not value:
        for w in words:
            w2 = w[1:] if w.startswith("و") and w[1:] in _TENS else w
            if w2 in _UNITS and value % 100 == 0:
                value += _UNITS[w2]
            elif w2 in ("عشره", "عشر"):
                value += 10
            elif w2 in _TENS:
                value += _TENS[w2]
            elif (w2[2:] if w2.startswith("ال") else w2) in _HUNDREDS:
                value += _HUNDREDS[w2[2:] if w2.startswith("ال") else w2]
    if not value:
        return None
    suffix = next((s for s in _SUFFIXES if s in words), None)
    return f"{value}-مكرر" if suffix else str(value)
