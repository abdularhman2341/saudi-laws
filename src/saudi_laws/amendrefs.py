"""Link amendment notes («عُدلت بموجب المرسوم الملكي رقم (م/66) وتاريخ 1443/7/15هـ») to the amending
instrument held in the dataset (a royal decree or Council of Ministers decision from Umm al-Qura).

Key: (kind, number, hijri year). kind "rd" = royal decree (م/N), "cm" = Council of Ministers decision.
"""

from __future__ import annotations

import re

_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_RD = re.compile(r"(?:المرسوم|مرسوم)\s+(?:ال)?ملكي\s+(?:رقم\s*)?[:：]?\s*\(?\s*م\s*/\s*(\d+)\s*\)?\s*(?:و?تاريخ|في|بتاريخ)?\s*([\d/\s\-]{6,14})")
_CM = re.compile(r"قرار\s+مجلس\s+الوزراء\s+(?:رقم\s*)?[:：]?\s*\(?\s*(\d+)\s*\)?\s*(?:و?تاريخ|في|بتاريخ)?\s*([\d/\s\-]{6,14})")


def _year(date: str) -> str | None:
    m = re.search(r"\b(1[34]\d\d)\b", date.translate(_DIG))
    return m.group(1) if m else None


def _date(date: str) -> str:
    return re.sub(r"\s+", "", date.translate(_DIG)).strip("/-")


def refs(text: str) -> list[dict]:
    t = (text or "").translate(_DIG)
    out = []
    for kind, rx in (("rd", _RD), ("cm", _CM)):
        for m in rx.finditer(t):
            y = _year(m.group(2))
            if y:
                out.append({"kind": kind, "number": m.group(1), "year": y, "date": _date(m.group(2)), "pos": m.start()})
    out.sort(key=lambda r: r["pos"])
    return out


def title_key(title: str) -> tuple | None:
    """The instrument a decision's title names, if the title starts with it."""
    r = refs((title or "")[:80])
    return (r[0]["kind"], r[0]["number"], r[0]["year"]) if r and r[0]["pos"] < 5 else None


def title_date(title: str) -> str | None:
    r = refs((title or "")[:80])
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
