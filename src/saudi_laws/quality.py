"""Records whose text we must not present as clean statute text.

Two classes, found on the live site (2026-12-09):
- garbled: PDF extraction that reversed lam/alef ligature runs («املادة» for «المادة»,
  «احملاسبة» for «المحاسبة»). Detected per instrument: many words starting «امل» and few starting «الم».
- placeholder: a working title left by the fetcher («SOCPA file f48a (to verify)», English or
  «(includes …)» titles, «… نسخة PDF»).

The site and the MCP server withhold the text of these records and point to the official source
until the text is re-extracted and checked by a person.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import unicodedata
from functools import lru_cache

_AR = "ء-ي"
_BAD = re.compile(rf"(?<![{_AR}])[وبفلك]?امل[{_AR}]{{2,}}")
_GOOD = re.compile(rf"(?<![{_AR}])[وبفلك]?الم[{_AR}]{{2,}}")
_PLACEHOLDER = re.compile(r"to verify|\(includes|نسخة PDF|^SOCPA file", re.I)

_DIAC_STRIP = str.maketrans("", "", "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d\u065e\u065f\u0670\u0640")
# Non-Word PUA / binary control / replacement chars (excludes Word Symbol/Wingdings U+F000..F0FF & MOJ Riyal U+E900)
_PUA_GARBAGE = re.compile(r"[\ufffd\x00-\x08\x0b\x0e-\x1f\ue000-\ue8ff\ue901-\uefff\uf100-\uf8ff]")
_REV_ARABIC = re.compile(r"(?:^|\s)(?:ةحئاللا|ماظن|ةداملا|مكحلا|ةمكحملا|عئاقولا|بابسألا|ةيذيفنتلا)(?=\s|$)")
_INIT_TA_HAMZA = re.compile(r"(?:^|[\s،.:؛(«\"])[ةئؤ]")
_SPLIT_WORDS = re.compile(
    r"تأي\s+د|تار\s+خ|الاس\s+ئناف|الاست\s+ناف|القض\s+ة|مدن\s+ة|المال\s+ة|الإدار\s+ة|الادار\s+ة|"
    r"التأم\s+ن|إ\s+ى|(?:^|\s)ن\s+ع(?:\s|$)|(?:^|\s)ف\s+ي(?:\s|$)"
)
_GLUED_24 = re.compile(r"[\u0621-\u064A]{24,}")
_ALONE_AR_LINE = re.compile(r"(?:^|\n)[\u0621-\u064A](?=\n|$)")
# Raw Arabic Presentation Forms (excluding Quranic/Islamic glyphs ﷺ ﷻ ﴿ ﴾ ﷲ)
_PRES_FORMS = re.compile(r"[\ufb50-\ufd3d\ufd40-\ufdf1\ufdf3-\ufdf9\ufdfc-\ufdff\ufe70-\ufefc]+")
_WORD_BULLETS = re.compile(r"[\uf097\uf0a7\uf0b7\uf0d8\uf0fc]")
_WORD_SYMBOL = re.compile(r"[\uf020\uf02d\uf097\uf0a7\uf0b7\uf0d8\uf0fc]")
_RIYAL_GLYPH = re.compile(r"\s*\ue900\s*")
_ALLAH_FIXES: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"(?<![\u0621-\u064A])القضيةوالهل(?![\u0621-\u064A])"), "القضية والله"),
    (re.compile(r"(?<![\u0621-\u064A])عبد\s*الهل(?![\u0621-\u064A])"), "عبد الله"),
    (re.compile(r"(?<![\u0621-\u064A])عبد(?:الهل|لهل|اهلل)(?![\u0621-\u064A])"), "عبدالله"),
    (re.compile(r"(?<![\u0621-\u064A])ووالهل(?![\u0621-\u064A])"), "والله"),
    (re.compile(r"(?<![\u0621-\u064A])وبالهل(?![\u0621-\u064A])"), "وبالله"),
    (re.compile(r"(?<![\u0621-\u064A])بالهل(?![\u0621-\u064A])"), "بالله"),
    (re.compile(r"(?<![\u0621-\u064A])والهل(?![\u0621-\u064A])"), "والله"),
    (re.compile(r"(?<![\u0621-\u064A])فالهل(?![\u0621-\u064A])"), "فالله"),
    (re.compile(r"(?<![\u0621-\u064A])الهل(?![\u0621-\u064A])"), "الله"),
    (re.compile(r"(?<![\u0621-\u064A])ولهل(?![\u0621-\u064A])"), "ولله"),
    (re.compile(r"(?<![\u0621-\u064A])(الحمد|إنا|فالحمد|والحمد|شكرا|شكراً)\s+لهل(?![\u0621-\u064A])"), r"\1 لله"),
    (re.compile(r"(?<![\u0621-\u064A])لهل\s+(الحمد|تعالى|الأمر|سبحانه|عز)(?![\u0621-\u064A])"), r"لله \1"),
    (re.compile(r"(?<![\u0621-\u064A])واهلل(?![\u0621-\u064A])"), "والله"),
    (re.compile(r"(?<![\u0621-\u064A])باهلل(?![\u0621-\u064A])"), "بالله"),
    (re.compile(r"(?<![\u0621-\u064A])اهلل(?![\u0621-\u064A])"), "الله"),
    (re.compile(r"(?<![\u0621-\u064A])االله(?![\u0621-\u064A])"), "الله"),
    (re.compile(r"(?<![\u0621-\u064A])الّله(?![\u0621-\u064A])"), "الله"),
    (re.compile(r"(?<![\u0621-\u064A])وهلل\s+الحمد(?![\u0621-\u064A])"), "ولله الحمد"),
    (re.compile(r"(?<![\u0621-\u064A])الحمد\s+هلل(?![\u0621-\u064A])"), "الحمد لله"),
    (re.compile(r"(?<![\u0621-\u064A])لهلؤاء(?![\u0621-\u064A])"), "لهؤلاء"),
)
_SPACE_BEFORE_TANWEEN_WORD = re.compile(r"([\u0621-\u064A])\s+([\u064b-\u064d])(?=[\u0621-\u064A])")
_SPACE_BEFORE_DIAC = re.compile(r"([\u0621-\u064A])\s+([\u064b-\u065f\u0670])")

# Precision detectors for dropped-letter / font-substitution PDF extraction artifacts in precedents
# (notably GSTC and legacy scanned PDFs), tuned for zero false positives on clean MOJ/BOG/Supreme texts.
_PDF_MID_SINGLE = re.compile(r"[\u0621-\u064A]{2,}\s+(?![وأبجدمهسصع]\s)[\u0621-\u064A]\s+[\u0621-\u064A]{2,}")
_PDF_SPLIT_TA = re.compile(r"[\u0621-\u064A]\s+ة(?:\s|$|[،.؛:])")
_PDF_GSTC_TATWEEL = re.compile(
    r"تتت|بصت+فت|للفصت+ل|الاستت+ئن|ال\s+ت+رك[ةه]|ال\s+ت+ركات|المستت+أنف|الصت+ادر|بمت+وجب|"
    r"المختصت+ة|المتت+علق|الضت+ريب|الفصت+ل|الشركت+ة|الدائرت+ة|اللجنت+ة|الوكالت+ة|المحامات+ة|"
    r"قضت+ت|حكمت+ت|رفضت+ت|تأييت+د|الطعنت+ت"
)
_PDF_TA_NUN = re.compile(
    r"هوية\s+وننية|الربن\s+الضريب|الربن\s+الزكو|الربن\b|بربن\b|منالبة|بنلان|النرف\b|نرفي\b|نلب\s+المدع|الوننية\b"
)
_PDF_OCR_GARBAGE = re.compile(r"[¡¿¬]|الجلضة|مض¡?وؤلية")


def precedent_ocr_warning(text: str | None) -> bool:
    """Return True when extracted precedent text shows dropped letters or PDF font substitution."""
    if not text or len(text) < 40:
        return False
    s = text[:6000].translate(_DIAC_STRIP)
    short = len(s) < 450
    if len(_PDF_GSTC_TATWEEL.findall(s)) >= (1 if short else 2):
        return True
    if len(_PDF_TA_NUN.findall(s)) >= (1 if short else 2):
        return True
    if len(_PDF_SPLIT_TA.findall(s)) >= (1 if short else 2):
        return True
    if len(_PDF_MID_SINGLE.findall(s)) >= (2 if short else 4):
        return True
    if len(_PDF_OCR_GARBAGE.findall(s)) >= 2:
        return True
    return False

REASONS = {
    "garbled": "النص المستخرج من هذه الوثيقة قيد المعالجة الفنية والتحقق، ولا يُعرض حتى استكمال مراجعته.",
    "placeholder": "تخضع هذه الوثيقة للتحقق من بياناتها ونصها قبل إتاحتها للعرض.",
}


def clean_display_text(text: str | None) -> str:
    """Normalize cleanable font artifacts without changing legal meaning:
    - MOJ Saudi Riyal custom glyph (U+E900) → «ريال»
    - Word Symbol/Wingdings bullets & dashes → standard «•» / «-»
    - Raw Arabic Presentation Forms → standard Arabic (NFKC, preserving ﷺ ﷻ ﴿ ﴾ ﷲ)
    - Misspelled/transposed لفظ الجلالة («الهل»/«والهل»/«اهلل»/«االله»/«الّله» → «الله»)
    - Stray spaces before Arabic diacritics/tanween («ولائيا ًبنظر» → «ولائيًا بنظر»)
    - Lossless Lam-Alef transposition («األ»→«الأ», «اإل»→«الإ», «اآل»→«الآ», «الالزم»→«اللازم»)
    """
    if not text:
        return ""
    s = text
    if "\ue900" in s:
        s = _RIYAL_GLYPH.sub(" ريال ", s)
    if _WORD_SYMBOL.search(s):
        s = _WORD_BULLETS.sub("• ", s).replace("\uf02d", "-").replace("\uf020", " ")
    if _PRES_FORMS.search(s):
        s = _PRES_FORMS.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), s)
    if "هل" in s or "االله" in s or "الّله" in s:
        for pat, rep in _ALLAH_FIXES:
            s = pat.sub(rep, s)
    if "لاإله" in s:
        s = s.replace("لاإله", "لا إله")
    if "األ" in s or "اإل" in s or "اآل" in s or "الالزم" in s:
        s = s.replace("األ", "الأ").replace("اإل", "الإ").replace("اآل", "الآ").replace("الالزم", "اللازم")
    if _SPACE_BEFORE_DIAC.search(s):
        s = _SPACE_BEFORE_TANWEEN_WORD.sub(r"\1\2 ", s)
        s = _SPACE_BEFORE_DIAC.sub(r"\1\2", s)
    return s


def garbled(texts: list[str]) -> bool:
    bad = sum(len(_BAD.findall(t)) for t in texts)
    good = sum(len(_GOOD.findall(t)) for t in texts)
    if bad >= 5 and bad > 0.3 * good:
        return True
    joined = "\n".join(t for t in texts if t)
    if not joined:
        return False
    if len(_PUA_GARBAGE.findall(joined)) >= 25:
        return True
    nd = joined.translate(_DIAC_STRIP)
    if len(_REV_ARABIC.findall(nd)) >= 4:
        return True
    inits = len(_INIT_TA_HAMZA.findall(nd))
    if inits >= 25 and (inits * 1000 / max(len(joined), 1)) >= 1.2:
        return True
    if len(_SPLIT_WORDS.findall(nd)) >= 8:
        return True
    glued = [w for w in set(_GLUED_24.findall(nd)) if "ثانيةدقيقة" not in w and "مقدمةتعريفات" not in w]
    if len(glued) >= 4:
        return True
    if len(_ALONE_AR_LINE.findall(nd)) >= 16:
        return True
    return False


def placeholder(title: str) -> bool:
    return bool(_PLACEHOLDER.search(title)) or not re.search(f"[{_AR}]", title)


def scan(db: sqlite3.Connection) -> dict[str, str]:
    """slug → reason for every record whose text must be withheld."""
    out: dict[str, str] = {}
    for slug, title in db.execute("SELECT slug, title FROM laws"):
        if placeholder(title):
            out[slug] = "placeholder"
    texts: dict[str, list[str]] = {}
    for law, text in db.execute("SELECT law, text FROM articles"):
        texts.setdefault(law, []).append(text or "")
    for slug, ts in texts.items():
        if slug not in out and garbled(ts):
            out[slug] = "garbled"
    return out


def _cache_path(db_path: str) -> str:
    return db_path + ".quality.json"


def _cached(db_path: str) -> dict | None:
    """The scan takes seconds on a small server, so the image computes it once at build time
    (`python -m saudi_laws.quality <db>`) and the site starts without it. Ignored if older than the db."""
    p = _cache_path(db_path)
    try:
        if os.path.getmtime(p) >= os.path.getmtime(db_path):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    return None


@lru_cache(maxsize=4)
def withheld_for(db_path: str) -> dict[str, str]:
    c = _cached(db_path)
    if c is not None:
        return dict(c["withheld"])
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return scan(db)
    finally:
        db.close()


def display_title(title: str) -> str:
    """Drop fetcher suffixes such as « |HRSD» or trailing «|», normalize Presentation Forms and whitespace."""
    t = clean_display_text(title or "")
    t = unicodedata.normalize("NFC", t)
    t = re.sub(r"\s*\|\s*(?:[A-Za-z0-9 _-]{0,30})?$", "", t)
    return re.sub(r"\s+", " ", t).strip()


@lru_cache(maxsize=4)
def ocr_for(db_path: str) -> frozenset[str]:
    """Records whose text came from OCR of a scanned PDF: the OCR leaves bidi marks (U+200E/U+200F) behind.
    Their text stays visible but carries a warning, since OCR can swap letters."""
    c = _cached(db_path)
    if c is not None:
        return frozenset(c["ocr"])
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        marks: dict[str, int] = {}
        size: dict[str, int] = {}
        for law, text in db.execute("SELECT law, coalesce(text, '') FROM articles"):
            marks[law] = marks.get(law, 0) + text.count("\u200e") + text.count("\u200f")
            size[law] = size.get(law, 0) + len(text)
        noted = {k for (k,) in db.execute("SELECT slug FROM laws WHERE note LIKE '%(OCR)%'")}  # reextract.OCR_NOTE
        return frozenset({k for k, m in marks.items() if m * 1000 > size[k] * 1} | noted)
    finally:
        db.close()


def precompute(db_path: str) -> str:
    withheld_for.cache_clear(); ocr_for.cache_clear()
    data = {"withheld": withheld_for(db_path), "ocr": sorted(ocr_for(db_path))}
    out = _cache_path(db_path)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return out


if __name__ == "__main__":
    print(precompute(sys.argv[1]))
