"""Arabic text normalisation for search and matching.

`normalize` returns the normalised string. `normalize_with_map` also returns,
for each output character, the index of the source character it came from, so
a match found in normalised text can be cut back out of the original text.
"""

from __future__ import annotations

import re

_DIACRITICS = set(chr(c) for c in range(0x064B, 0x0653)) | {"ٰ", "ـ"}  # tashkeel, dagger alef, tatweel
_MAP = {
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ة": "ه",
    "ى": "ي",
    "ؤ": "و", "ئ": "ي",
}
_DIGITS = {**{chr(0x0660 + i): str(i) for i in range(10)}, **{chr(0x06F0 + i): str(i) for i in range(10)}}


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    out: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        if ch in _DIACRITICS:
            continue
        ch = _MAP.get(ch, _DIGITS.get(ch, ch))
        if ch.isspace():
            if out and out[-1] == " ":
                continue
            ch = " "
        out.append(ch)
        idx.append(i)
    return "".join(out), idx


def normalize(text: str) -> str:
    return normalize_with_map(text)[0].strip()


_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def search_key(text: str) -> str:
    """Normalised text with punctuation removed, for full-text indexing."""
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", normalize(text))).strip()


_PROCLITICS = ("وال", "فال", "بال", "كال", "لل", "و", "ف", "ب", "ك", "ل")


def index_key(text: str) -> str:
    """search_key plus each word without its leading clitic and article
    («بالألفاظ» is also indexed as «الالفاظ» and «الفاظ»), so a search for a
    bare word finds it inside a prefixed one."""
    words = search_key(text).split()
    out: list[str] = []
    for w in words:
        forms = {w}
        for p in _PROCLITICS:
            if w.startswith(p) and len(w) - len(p) >= 3:
                rest = w[len(p):]
                forms.add(rest if not p.endswith("ال") else "ال" + rest)
                break
        for f in list(forms):
            if f.startswith("ال") and len(f) >= 5:
                forms.add(f[2:])
        out.extend(sorted(forms))
    return " ".join(out)
