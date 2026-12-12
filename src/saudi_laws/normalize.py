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
_FAST_TRANS = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ة": "ه", "ى": "ي", "ؤ": "و", "ئ": "ي",
    **{chr(c): "" for c in range(0x064B, 0x0653)},
    "\u0670": "", "\u0640": "",
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
})
_FAST_TOK = re.compile(r"[\u0621-\u064A0-9A-Za-z]{2,}")


def strip_ar_prefix(word: str) -> str:
    """Strip Arabic definite article / common proclitic for broader recall (e.g. «التقديريه» → «تقديريه»)."""
    if len(word) >= 5 and word.startswith("ال"):
        return word[2:]
    for p in ("وال", "فال", "بال", "كال", "لل"):
        if word.startswith(p) and len(word) - len(p) >= 3:
            return word[len(p):]
    return word


def fts_match_expr(q: str) -> tuple[list[str], str]:
    """Build an FTS5 MATCH expression where each term matches both its normalized form and bare (non-ال) form."""
    raw = [t for t in search_key(q).split() if t]
    if not raw:
        return [], ""
    clauses: list[str] = []
    terms: list[str] = []
    for t in raw:
        bare = strip_ar_prefix(t)
        if bare != t:
            clauses.append(f'("{t}"* OR "{bare}"*)')
            terms.append(bare)
        else:
            clauses.append(f'"{t}"*')
            terms.append(t)
    return terms, " AND ".join(clauses)


def fast_index_terms(text: str) -> str:
    """C-speed deduplicated Arabic token index (with bare non-ال/non-proclitic forms) for contentless FTS5."""
    words = set(_FAST_TOK.findall((text or "").translate(_FAST_TRANS)))
    if not words:
        return ""
    extra: set[str] = set()
    for w in words:
        if len(w) >= 5 and w.startswith("ال"):
            extra.add(w[2:])
        elif len(w) >= 4:
            for p in _PROCLITICS:
                if w.startswith(p) and len(w) - len(p) >= 3:
                    rest = w[len(p):]
                    extra.add(rest)
                    if p.endswith("ال"):
                        extra.add("ال" + rest)
                    elif rest.startswith("ال") and len(rest) >= 5:
                        extra.add(rest[2:])
                    break
    return " ".join(words | extra)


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
