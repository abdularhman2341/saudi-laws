"""Apply the amendment notes of a BOE article, in order, to its original wording.

BOE prints an amended article's ORIGINAL wording; each amendment is a note under it, in the order it was made.
apply_notes() rebuilds the current wording from those notes alone (never from any other source), one note at a
time. A note is split into operations; each operation must land exactly where the note says:

  whole       the note replaces the whole article with a quoted text («لتكون بالنص الآتي: "…"»)
  section     a note that rewrites several articles at once: the quoted section headed with this article's number
  repeal      the article is repealed / deleted
  add_article the note adds a NEW article (… مكرر) after this one: this article's wording does not change
  replace     «إحلال كلمة "X" محل كلمة "Y"»: every Y (at a word edge) becomes X; at least one Y must exist
  insert      «إضافة عبارة "X" بعد كلمة "Y"»: Y must occur exactly once (in the named paragraph, when one is named)
  delete      «حذف عبارة "X"»: X must occur exactly once
  paragraph   «عدلت الفقرة (n) … بالنص الآتي: "…"» (also a sub-paragraph «الفقرة الفرعية (أ) من الفقرة (1)»):
              exactly one paragraph numbered n must exist
  lead        «عدل صدر المادة»: the text before the first numbered paragraph
  add_paras   «إضافة فقرة/فقرتين/الفقرات "4- …"»: appended when they continue the numbering, or «3 (مكرر)»
              inserted after paragraph 3
  definition  «تعديل تعريف العامل»: the one definition line that starts with that term

Anything else, or an operation that does not land exactly, raises NotApplied: the caller then shows the
original wording with the notes (needs_review). Nothing here is reviewed by a person.
"""

from __future__ import annotations

import re

from .normalize import normalize
from .ordinals import article_key

Q_OPEN = '"“«'
Q_CLOSE = '"”»'
_Q = r'["“«]([^"“«”»]*)["”»]'


class NotApplied(Exception):
    pass


REPEALED = object()

# ---------- note → operations ----------

_HEADER = re.compile(r"^\s*[-–]?\s*صدر\s+(?:المرسوم|قرار|الأمر).*$", re.M)
_ADD_ARTICLE = re.compile(r"(?:إضافة|أضيفت|أُضيفت|اُضيفت|تم\s+إضافة)\s+(?:مادة|مادتين|مواد)")
_REPEAL_ART = re.compile(r"(?:(?:تم\s+)?(?:إلغاء|الغاء|ألغيت|أُلغيت|حذف|حُذفت|حذفت)\s+(?:نص\s+)?(?:هذه\s+)?المادة|تلغى\s+(?:هذه\s+)?المادة)")
_PARTIAL_WORDS = re.compile(r"الفقرة|الفقرات|فقرة(?!\s+واحدة)|فقرتين|البند|عبارة|كلمة|كلمتي|تعريف|عجز|صدر\s+(?:هذه\s+)?المادة")
_WHOLE_LEAD = re.compile(
    r"(?:تعديل|عدلت|عُدلت|عٌدلت|عُدّلت|يعدل|تعدل|إلغاء\s+نص|تم\s+تعديل)\s+(?:نص\s+)?(?:هذه\s+)?المادة"
    r"|^\s*(?:عدلت|تعديل)\s+(?:هذه\s+)?المادة"
    r"|وإحلال\s+النص\s+الآتي\s+محله|(?:تعديل|عدلت)\s+نص\s+المادة")
_INTRO = re.compile(r"(?:بالنصوص|بالنص|بالصيغة|على\s+النحو|على|كالآتي|كالآتى|كالتالي|كالتالى|كما\s+يلي|كما\s+يلى|نصها|النص\s+الآتي|وفقاً?\s+للآتي)"
                    r"\s*(?:الآتي|الآتى|الآتية|التالي|التالى|التالية)?\s*(?:محله|مكانه)?\s*[:：]?\s*$")


def _strip_header(note: str) -> str:
    return _HEADER.sub("", note).strip()


def _split_ops(body: str) -> list[str]:
    """Split a note body into operation chunks at lines starting with "-", outside quotes."""
    chunks, cur, inq = [], [], False
    for line in body.split("\n"):
        if not inq and re.match(r"^\s*(?:[-–•]|[أ-ي]\u200c?\s*[-–])\s*\S", line) and cur and "".join(cur).strip():
            chunks.append("\n".join(cur))
            cur = []
        cur.append(line)
        for ch in line:
            if ch == '"':
                inq = not inq
            elif ch in "“«":
                inq = True
            elif ch in "”»":
                inq = False
    if "".join(cur).strip():
        chunks.append("\n".join(cur))
    return [c.strip() for c in chunks if c.strip()]


# what may follow the quoted wording without being part of it: «وذلك بموجب المرسوم الملكي رقم (م/9) وتاريخ …»,
# «( الجدول الملحق مدرج في صيغة الPDF )»
_CITE_TAIL = re.compile(r"[،,]?\s*(?:و?ذلك\s+)?(?:بموجب|استنادا|استناداً)\s+(?:ال)?(?:مرسوم|أمر|امر|قرار)[^\"“«”»]{0,160}"
                        r"|\(\s*(?:الجدول|الملحق|الجداول)[^()]{0,80}\)", re.S)


def _quoted_after(s: str) -> str | None:
    """The quoted text that s opens with (after optional spaces)."""
    s = s.lstrip()
    if not s or s[0] not in Q_OPEN:
        return None
    body = s[1:]
    end = max(body.rfind('"'), body.rfind("»"), body.rfind("”"))
    if end <= 0:
        return None
    tail = body[end + 1:].strip(" .\n")
    if tail and len(tail) > 3 and not _CITE_TAIL.fullmatch(tail):
        return None  # more text after the quote: not a simple "replace with this"
    return body[:end].strip()


def _all_quoted(s: str) -> str:
    """Every quoted segment of s, joined by newlines (quotes may hold several paragraphs)."""
    parts = re.findall(r'["“«]([^"“”«»]*)["”»]', s, re.S)
    return "\n".join(p.strip() for p in parts if p.strip())


_INTRO_ANY = re.compile(r"(?:بالنصوص|بالنص|بالصيغة|على\s+النحو|كالآتي|كالآتى|كالتالي|كالتالى|كما\s+يلي|كما\s+يلى|يصبح\s+نصها|ليصبح\s+نصها|النص\s+الآتي)"
                        r"\s*(?:الآتي|الآتى|الآتية|التالي|التالى|التالية)?\s*[:：]")


def _intro_quote(chunk: str) -> tuple[str, str] | None:
    """(statement, new wording) when the chunk is «statement …بالنص الآتي: "…"» (quoted, or the rest of the
    note when BOE left the wording unquoted)."""
    m = re.search(r"[\"“«]", chunk)
    if m and _INTRO.search(chunk[:m.start()].strip()):
        q = _quoted_after(chunk[m.start():])
        if q:
            return chunk[:m.start()], q
        rest = chunk[m.start() + 1:]
        if len(rest) > 20 and not re.search(r"[\"“«”»]", rest):
            return chunk[:m.start()], rest.strip()  # BOE opened the quote and never closed it
    m = _INTRO_ANY.search(chunk)
    if m and len(chunk[:m.start()]) < 400:
        rest = chunk[m.end():].strip()
        if rest and rest[0] in Q_OPEN:
            q = _quoted_after(rest)
            return (chunk[:m.start()], q) if q else None
        if rest.startswith("(") and rest.rstrip(" .").endswith(")"):
            rest = rest.rstrip(" .")[1:-1].strip()
        if len(rest) > 10 and not re.search(r"[\"“«”»]", rest):
            return chunk[:m.start()], rest
    return None


# ---------- paragraphs ----------

_NUM_LINE = re.compile(r"^\s*\(?(\d+)\)?\s*(?:\((مكرر)\)|(مكرر))?\s*[-–ـ):]\s*")
_LET_LINE = re.compile(r"^\s*\(?([أ-ي]{1,2})ـ?\u200c?\)?\s*[-–):]\s*")


def _lines(text: str) -> list[str]:
    return [ln for ln in text.split("\n") if ln.strip()]


def _num_of(line: str) -> str | None:
    m = _NUM_LINE.match(line)
    if not m:
        return None
    return m.group(1) + ("-مكرر" if (m.group(2) or m.group(3)) else "")


def _para_span(lines: list[str], n: str) -> tuple[int, int]:
    idx = [i for i, ln in enumerate(lines) if _num_of(ln) == n]
    if len(idx) != 1:
        raise NotApplied(f"paragraph {n} found {len(idx)} times")
    i = idx[0]
    j = i + 1
    while j < len(lines) and _num_of(lines[j]) is None:
        j += 1
    return i, j


def _sub_span(lines: list[str], lo: int, hi: int, letter: str) -> tuple[int, int]:
    idx = [i for i in range(lo, hi) if (m := _LET_LINE.match(lines[i])) and m.group(1).rstrip("ـ") == letter]
    if len(idx) != 1:
        raise NotApplied(f"sub-paragraph {letter} found {len(idx)} times")
    i = idx[0]
    j = i + 1
    while j < hi and not _LET_LINE.match(lines[j]):
        j += 1
    return i, j


def _prefix(line: str, rx: re.Pattern) -> str:
    m = rx.match(line)
    return line[:m.end()] if m else ""


def _strip_marker(s: str, rx: re.Pattern) -> str:
    m = rx.match(s)
    return s[m.end():] if m else s


def _join(lines: list[str]) -> str:
    return "\n".join(lines)


_LETTERS = "أبجدهوزحطيكلمنسعفصقرشتثخذضظغ"


_ORDW = {"الأولى": 1, "الاولى": 1, "الثانية": 2, "الثالثة": 3, "الرابعة": 4, "الخامسة": 5, "السادسة": 6,
         "السابعة": 7, "الثامنة": 8, "التاسعة": 9, "العاشرة": 10}
_PARA = r"(?:الفقرة|البند|الفقره)"


def _parse_target(stmt: str) -> tuple[str | None, str | None]:
    """«الفقرة (1)», «البند (3)», «الفقرة الثانية», «الفقرة (ب)», «الفقرة الفرعية (أ) من الفقرة (1)»
    → (paragraph number, letter). A top-level lettered paragraph comes back as (None, letter)."""
    m = re.search(_PARA + r"\s+الفرعية\s*\(\s*([أ-ي]{1,2})\s*\)\s*من\s+" + _PARA + r"\s*\(\s*(\d+)\s*\)", stmt)
    if m:
        return m.group(2), m.group(1)
    if re.search(_PARA + r"\s*\(\s*[\dأ-ي]+\s*/\s*[\dأ-ي]+\s*\)", stmt):
        raise NotApplied("numbered sub-paragraph n/m")
    m = re.search(_PARA + r"\s*\(\s*(\d+)\s*\)", stmt)
    if m:
        return m.group(1), None
    m = re.search(_PARA + r"\s*\(\s*([أ-ي]{1,2})\s*\)", stmt)
    if m:
        return None, m.group(1).replace("جـ", "ج")
    m = re.search(_PARA + r"\s+(" + "|".join(_ORDW) + r")(?!\s+و)", stmt)
    if m:
        return str(_ORDW[m.group(1)]), None
    return None, None


def _span(lines: list[str], para: str | None, letter: str | None) -> tuple[int, int, re.Pattern]:
    if para:
        i, j = _para_span(lines, para)
        if letter:
            i, j = _sub_span(lines, i, j, letter)
            return i, j, _LET_LINE
        return i, j, _NUM_LINE
    i, j = _sub_span(lines, 0, len(lines), letter)
    return i, j, _LET_LINE


# ---------- phrase operations ----------

_PREFIX = r"(?:(?<=^)|(?<=[^\w])|(?<=[^\w]و)|(?<=[^\w]ب)|(?<=[^\w]ل)|(?<=[^\w]ف)|(?<=[^\w]ال)|(?<=[^\w]وال)|(?<=[^\w]بال)|(?<=[^\w]لل)|(?<=[^\w]فال))"


def _word_rx(w: str) -> re.Pattern:
    return re.compile(_PREFIX + re.escape(w) + r"(?!\w)", re.M)


def _replace_words(text: str, new: str, olds: list[str]) -> str:
    total = 0
    for old in olds:
        rx = _word_rx(old)
        text, n = rx.subn(new, text)
        total += n
    if not total:
        raise NotApplied(f"none of {olds} found")
    return text


def _scope(text: str, para: str | None, letter: str | None, fn) -> str:
    if not para and not letter:
        return fn(text)
    lines = _lines(text)
    i, j, _ = _span(lines, para, letter)
    new = fn(_join(lines[i:j]))
    return _join(lines[:i] + new.split("\n") + lines[j:])


def _once(text: str, phrase: str) -> int:
    k = text.count(phrase)
    if k != 1:
        raise NotApplied(f"{phrase!r} found {k} times")
    return text.index(phrase)


# ---------- one operation ----------

_QP = r'["“«(]\s*([^"“«”»()]*?)\s*\.?\s*["”»)]'
_QQ = r'["“«]\s*([^"“«”»]*?)\s*\.?\s*["”»]'  # real quotes only: the words may hold «(2)» or «(الثالثة عشرة)»


def _search_q(pattern: str, s: str, flags: int = 0):
    """pattern with {Q} for each quoted phrase: tried with real quotes first (parentheses kept inside the
    words), then with quotes or parentheses."""
    return re.search(pattern.replace("{Q}", _QQ), s, flags) or re.search(pattern.replace("{Q}", _QP), s, flags)
_KW = r"(?:كلمة|عبارة|كلمتي|عبارتي|الرقم|رقم|لفظ|كلمه)?"


def _renumber_after(lines: list[str], start: int, rx: re.Pattern) -> list[str]:
    """After a numbered paragraph is deleted: paragraphs from `start` on lose one from their number."""
    out = lines[:start]
    for ln in lines[start:]:
        m = _NUM_LINE.match(ln)
        if m and not (m.group(2) or m.group(3)):
            k = int(m.group(1)) - 1
            ln = ln[:m.start(1)] + str(k) + ln[m.end(1):]
        out.append(ln)
    return out


_HARAKAT = re.compile(r"[\u064B-\u0652\u0670]")


def _plain_head(c: str) -> str:
    """Strip diacritics from the statement before the first quote (BOE writes «عُّدلت», «حّذفت»)."""
    m = re.search(r"[\"“«]", c)
    k = m.start() if m else len(c)
    return _HARAKAT.sub("", c[:k]).replace("الأتي", "الآتي") + c[k:]


def _drop_heading(t: str, num: str) -> str:
    """«المادة التاسعة والثلاثون:» opening the quoted wording is this article's own heading."""
    m = re.match(r"^\s*(المادة\s[^\n:：]{2,80}?)\s*[:：]\s*\n", t) or re.match(r"^\s*(المادة\s[^\n:：]{2,40}?)\s*[:：]\s*", t)
    if m and (article_key(m.group(1)) == num or (not num and article_key(m.group(1)))):
        return t[m.end():].strip()
    return t


MERGED = object()


def _delete_phrase(t: str, gone: str) -> str:
    k = _once(t, gone)
    a, b = k, k + len(gone)
    if a > 0 and t[a - 1] == "و" and (a == 1 or not t[a - 2].isalpha()):
        a -= 1  # the conjunction attached to the deleted words goes with them
    out = t[:a] + t[b:]
    out = re.sub(r"\s*،\s*،", "،", out)
    out = re.sub(r"\s+([،.؛])", r"\1", out)
    return re.sub(r"[ \t]{2,}", " ", out)


def _apply_op(text: str, chunk: str, num: str, label: str) -> object:
    c = _plain_head(chunk.strip().lstrip("-–•‌ ").strip())
    c = re.sub(r"^[أ-ي]\u200c?\s*[-–]\s*", "", c)  # «أ- تعديل …» list markers inside a note
    hm = re.search(r"(?:الآتي|الآتى|التالي|يلي)\s*[:：]?\s*\n?\s*(المادة\s*\(\s*[^()]{1,40}?\s*\))\s*[:：]\s*(?=[\"“«])", c)
    if hm and article_key(hm.group(1)) == num:
        c = c[:hm.start(1)] + c[hm.end():]  # «لتصبح على النحو الآتي: المادة (72): "…"»: the heading is this article's own
    head_q = _intro_quote(c)
    if head_q and re.search(r"^\s*(?:\.\.|…)|(?:\.\.|…)\s*\.?\s*$", head_q[1]):
        raise NotApplied("the note quotes the new wording only in part («…»)")
    lead = re.split(r"[\"“«]", c)[0]

    if _ADD_ARTICLE.search(lead) and not re.search(r"(?:هذه|ل)\s*المادة", lead.split("مادة")[0] if "مادة" in lead else lead):
        return text  # a new article placed after this one; this article is unchanged

    # several articles rewritten together: take this article's section
    if re.search(r"(?:أحكام\s+)?(?:المواد|المادتين)\s*\(", c[:400]) and re.search(r"[\"“«]\s*المادة\s", c):
        sections = re.findall(r"[\"“«]\s*(المادة\s[^\n:：]{2,80}?)\s*[:：]\s*\n(.*?)[\"”»]", c, re.S)
        mine = [body for head, body in sections if article_key(head) == num]
        if len(mine) == 1:
            return mine[0].strip()
        listed = re.split(r"[\"“«]", c)[0]
        listed = re.split(r"وإعادة\s+صياغت|لتكون\s+في|لتصبح", listed)[0]
        if not mine and sections and num in {article_key(x) for x in re.findall(r"\(([^()]{3,60})\)", listed)} \
                and re.search(r"(?:لتكون|لتصبح)\s+في\s+(?:مادة|مادتين|\S+\s+مواد)", c[:1500]):
            return MERGED  # rewritten into fewer articles: this one no longer stands on its own
        raise NotApplied("multi-article note without a single section for this article")

    if re.search(r"(?:الملف|الجدول)\s+المرفق|جدول\s+المخالفات", c):
        raise NotApplied("wording is in an attached file, not in the note")

    # repeal of the whole article
    if _REPEAL_ART.search(lead) and "وإحلال" not in lead and not _PARTIAL_WORDS.search(lead) and not head_q:
        return REPEALED

    # phrase replacement «إحلال كلمة "X" محل كلمة "Y"» / «بحيث تحل عبارة (X) محل عبارة (Y)»
    m = _search_q(r"(?:إحلال|تحل|يحل|حلت|حلّت)\s+" + _KW + r"\s*{Q}\s*\.?\s*محل\s+" + _KW + r"\s*(.*)$", c, re.S)
    if m:
        new = m.group(1).strip()
        rest = re.split(r"(?:أينما|حيثما)\s+(?:وردت|ورد)|\n|،\s*وذلك|وذلك\s+بموجب|بموجب|[،,]?\s*و?(?:إحلال|تحل|يحل)\s|[،,]\s*و(?:عبارة|كلمة)\s*[\"“«(]", m.group(2).lstrip())[0]
        olds = [o.strip() for o in re.findall(_Q, rest) if o.strip()] or \
            [o.strip() for o in re.findall(_QP, rest) if o.strip() and not re.fullmatch(r"[\d\s،,/]+", o.strip())]
        if not olds:
            raise NotApplied("replacement without the old words")
        if re.search(r"في\s+النظام|في\s+هذا\s+النظام", m.group(2)[:120]) and "المادة" not in m.group(2)[:120]:
            pass  # «أينما وردت في النظام»: applies to this article too
        nxt = re.search(r"[،,]?\s*و?((?:إحلال|تحل|يحل)\s.*)$", m.group(2), re.S) or \
            re.search(r"[،,]\s*(و(?:عبارة|كلمة)\s*[\"“«(][^\"“«”»()]+[\"”»)]\s*محل\s.*)$", m.group(2), re.S)
        first_part = m.group(2)[:nxt.start()] if nxt else m.group(2)
        para, letter = _parse_target(c[:m.start()] + " " + first_part[:200])
        if nxt and not para and not letter:
            para, letter = _parse_target(nxt.group(1)[-200:])  # «… ، وإحلال … الواردة في الفقرة (2)»: shared place
        out = _scope(text, para, letter, lambda t: _replace_words(t, new, olds))
        if nxt:
            more = nxt.group(1)
            if more.startswith("و") and not re.match(r"و?(?:إحلال|تحل|يحل)", more):
                more = "إحلال " + more[1:]  # «… محل عبارة (Y)، وعبارة (Z) محل عبارة (W)»
            out = _apply_op(out, more, num, label)  # «إحلال X محل Y، وإحلال Z محل W»: each in turn
        return out

    # «عُدلت عبارة (X) … لتكون (Y)» / «تعديل عبارة "X" … لتصبح "Y"» / «تعديل عبارة "X" -الواردة في …- إلى "Y"»
    m = _search_q(r"(?:عدلت|عُدلت|عُّدلت|تعديل|بتعديل)\s+(?:عبارة|كلمة)\s*{Q}(.{0,120}?)(?:لتكون|لتصبح|ليكون|ليصبح|إلى|الى)\s*(?:بالنص\s+الآتي|كالآتي|كما\s+يلي)?\s*[:：]?\s*{Q}", c, re.S)
    if m:
        old, new = m.group(1).strip(), m.group(3).strip()
        para, letter = _parse_target(m.group(2))
        if not para and not letter:
            para, letter = _parse_target(c[:m.start()])

        def rep1(t: str) -> str:
            k = _once(t, old)
            return t[:k] + new + t[k + len(old):]
        return _scope(text, para, letter, rep1)

    # insertion «إضافة عبارة "X" بعد كلمة "Y"»
    m = _search_q(r"(?:إضافة|بإضافة)\s+" + _KW + r"\s*{Q}\s*(بعد|قبل)\s+" + _KW + r"\s*{Q}", c, re.S)
    if m:
        add, where, anchor = m.group(1).strip(), m.group(2), m.group(3).strip()
        para, letter = _parse_target(c[:m.start()] + " " + c[m.end():m.end() + 120])

        def ins(t: str) -> str:
            k = _once(t, anchor)
            if where == "بعد":
                e = k + len(anchor)
                return t[:e] + " " + add + t[e:]
            return t[:k] + add + " " + t[k:]
        return _scope(text, para, letter, ins)

    # deletion of quoted words «تم إلغاء العبارة الواردة في الفقرة (د) … والتي جاء فيها "...X"» / «حذف ما يأتي: "X" من الفقرة (2)»
    m = _search_q(r"(?:إلغاء|حذف|بحذف|حذفت|حُذفت|حّذفت)\s+(?:العبارة\s+الواردة|الجملة\s+الواردة|ما\s+يأتي|ما\s+يلي)(.{0,200}?)(?:والتي\s+جاء\s+فيها|ونصها|[:：])\s*{Q}", c, re.S)
    if m:
        gone = re.sub(r"^[.…\s]+|[.…\s]+$", "", m.group(2))
        if len(gone) < 4:
            raise NotApplied("deleted words not identified")
        para, letter = _parse_target(m.group(1) + " " + c[m.end():m.end() + 120])
        return _scope(text, para, letter, lambda t: _delete_phrase(t, gone))

    # deletion of a phrase «حذف عبارة "X"»
    m = _search_q(r"(?:حذف|بحذف|حذفت|حُذفت|حّذفت|تحذف|يحذف)\s+(?:عبارة|كلمة)\s*{Q}", c)
    if m and re.search(r"وكذلك\s+(?:عبارة|كلمة)|[،,]\s*و(?:عبارة|كلمة)\s*[\"“«(]", c):
        return _delete_many(text, c)
    if m:
        gone = m.group(1).strip()
        para, letter = _parse_target(c[:m.start()] + " " + c[m.end():m.end() + 120])

        return _scope(text, para, letter, lambda t: _delete_phrase(t, gone))

    # deletion of a paragraph «حذف الفقرة (6) … وإعادة ترتيب الفقرات» / «إلغاء الفقرة (ب)»
    m = re.search(r"(?:حذف|إلغاء|ألغيت|حُذفت|حذفت)\s+" + _PARA, lead)
    if m and not head_q:
        para, letter = _parse_target(lead[m.start():])
        if not para and not letter:
            raise NotApplied("deleted paragraph not identified")
        lines = _lines(text)
        i, j, rx = _span(lines, para, letter)
        rest = lines[:i] + lines[j:]
        if re.search(r"إعادة\s+ترتيب|ترقيم", c):
            if letter or not para:
                raise NotApplied("re-lettering after a deletion")
            rest = _renumber_after(rest, i, rx)
        return _join(rest)

    # definition «تعديل تعريف العامل … بالنص الآتي: "…"»
    m = re.search(r"تعريف\s*\(?\s*[\"“«]?([^\"“«”»()\n]{2,40}?)[\"”»]?\s*\)?\s*(?:الوارد|في|ليكون|لتكون|وذلك|بموجب|،|;|؛)", lead)
    if m and head_q and not re.search(r"إضافة|تعريفين|تعريفات|التعريفات", lead):
        term = m.group(1).strip()
        lines = _lines(text)
        hits = [i for i, ln in enumerate(lines) if re.match(r"^\s*[-–]?\s*" + re.escape(term) + r"\s*[:：]", ln)]
        if len(hits) != 1:
            raise NotApplied(f"definition {term!r} found {len(hits)} times")
        i = hits[0]
        new = re.sub(r"^\s*" + re.escape(term) + r"\s*[:：]\s*", "", head_q[1])
        k = re.search(r"[:：]", lines[i]).end()
        lines[i] = lines[i][:k] + " " + new
        return _join(lines)

    # lead of the article «عدل صدر هذه المادة» (its opening words before the numbered paragraphs)
    if re.search(r"(?:صدر|ديباجة)\s+(?:هذه\s+)?المادة", lead) and head_q and not re.search(_PARA, lead):
        lines = _lines(text)
        first = next((i for i, ln in enumerate(lines) if _num_of(ln) or _LET_LINE.match(ln)), None)
        if not first:
            raise NotApplied("article has no numbered paragraph after its lead")
        return _join([head_q[1]] + lines[first:])

    # add paragraphs «إضافة فقرة/فقرتين/الفقرات … "4- …"»
    if re.search(r"(?:إضافة|بإضافة|أضيفت|أُضيفت|تضاف)\s+(?:فقرة|فقرتين|الفقرات|فقرات|الفقرتين|بند|البند|الفقرة)", lead):
        items = _lines(_all_quoted(c)) or (_lines(head_q[1]) if head_q else [])
        if not items:
            raise NotApplied("added paragraphs without text")
        lines = _lines(text)
        groups: list[list[str]] = []
        for ln in items:
            if _num_of(ln) or not groups:
                groups.append([ln])
            else:
                groups[-1].append(ln)
        stated = re.search(r"(?:الرقم|برقم|رقم|ترتيبها|جديدة)\s*\(\s*(\d+)\s*(?:\(?\s*(مكرر)\s*\)?)?\s*\)", lead)
        if len(groups) == 1 and not _num_of(groups[0][0]) and not _LET_LINE.match(groups[0][0]) and stated:
            n = stated.group(1) + ("-مكرر" if stated.group(2) else "")
            groups[0][0] = f"{stated.group(1)}{' (مكرر)' if stated.group(2) else ''}- " + groups[0][0].strip()
        if groups and all(_LET_LINE.match(g[0]) and not _num_of(g[0]) for g in groups):
            have = [m.group(1).rstrip("ـ") for ln in lines if (m := _LET_LINE.match(ln))]
            if not have or have[-1] not in _LETTERS:
                raise NotApplied("added lettered paragraph: article has no lettered paragraphs")
            k = _LETTERS.index(have[-1])
            for g in groups:
                k += 1
                if k >= len(_LETTERS) or _LET_LINE.match(g[0]).group(1).rstrip("ـ") != _LETTERS[k]:
                    raise NotApplied("added lettered paragraph does not continue the lettering")
                lines = lines + g
            return _join(lines)
        for g in groups:
            n = _num_of(g[0])
            if not n:
                raise NotApplied("added paragraph without a number")
            nums = [_num_of(ln) for ln in lines]
            if n.endswith("-مكرر"):
                if n in nums:
                    raise NotApplied(f"paragraph {n} already there")
                _, j = _para_span(lines, n.split("-")[0])
                lines = lines[:j] + g + lines[j:]
            else:
                plain = [int(x) for x in nums if x and x.isdigit()]
                if not plain or int(n) != max(plain) + 1:
                    raise NotApplied(f"paragraph {n} does not continue the numbering")
                lines = lines + g
        return _join(lines)

    # paragraph replacement «عدلت الفقرة (n) … بالنص الآتي: "…"»
    if head_q and re.search(_PARA + r"|الفقرات|الفقرتين|البندين|البنود", head_q[0]):
        stmt = head_q[0]
        if re.search(r"الفقرتين|الفقرات|البندين|البنود|الفقرة\s*\(\s*\d+\s*\)\s*و\s*الفقرة\s*\(\s*\d+", stmt) \
                and not re.search(r"وتعديل|وإضافة|ويسمى|الفرعية", stmt):
            try:
                return _replace_paras(text, stmt, head_q[1])
            except NotApplied:
                return _replace_paras(text, stmt, _all_quoted(c))
        if re.search(r"الفقرتين|الفقرات|البنود|وتعديل|وإضافة|و\s*الفقرة|ويسمى", stmt):
            raise NotApplied("several paragraphs in one statement")
        para, letter = _parse_target(stmt)
        if not para and not letter:
            raise NotApplied("paragraph number not found")
        lines = _lines(text)
        i, j, rx = _span(lines, para, letter)
        new_lines = _lines(head_q[1])
        new_lines[0] = _prefix(lines[i], rx) + _strip_marker(new_lines[0], rx).lstrip()
        return _join(lines[:i] + new_lines + lines[j:])

    # the whole article
    if head_q and _WHOLE_LEAD.search(head_q[0]) and not _PARTIAL_WORDS.search(head_q[0]):
        return _drop_heading(head_q[1], num)

    more = _more_ops(text, c, lead, head_q)
    if more is not None:
        return more

    if not head_q and re.search(r"(?:عدلت|عُدلت|عُّدلت|عُدِّلت|تعديل|صدر\s+بشأن)\s+(?:نص\s+)?(?:هذه\s+)?المادة", c) and len(c) < 260:
        raise NotApplied("the note names the amending instrument but not the new wording")
    raise NotApplied("operation not recognised")


_RESULT = re.compile(r"(?:[،,]|^)\s*(?:لتصبح|ليصبح|لتكون|ليكون)\s+(?:نص\s+)?(?:هذه\s+)?المادة\s*(?:كالتالي|كالتالى|كالآتي|كما\s+يلي|كما\s+يلى|بالنص\s+الآتي|على\s+النحو\s+الآتي)\s*[:：]"
                     r"|(?:وبهذا|وبذلك)\s+(?:يصبح|تصبح|أصبح)\s+نص\s*(?:هذه\s+)?المادة\s*(?:كالتالي|كالتالى|كالآتي|كما\s+يلي|كما\s+يلى|على\s+النحو\s+الآتي)?\s*[:：]?", re.M)


def _note_result(note: str) -> str | None:
    """Some notes end with the article's full new wording («وبهذا يصبح نص المادة كالتالي: …»)."""
    m = _RESULT.search(note)
    if not m:
        return None
    rest = note[m.end():].strip()
    if not m.group(0).lstrip().startswith(("وبهذا", "وبذلك")):
        # «…، لتكون المادة بالنص الآتي: "…"»: the first quoted block, and nothing after it but a citation
        if rest[:1] not in Q_OPEN:
            return None
        k = re.search(r'["”»](?=\s*\.?\s*(?:\n|$))', rest[1:])
        if not k:
            return None
        after = rest[1 + k.end():].strip(" .\n")
        if after and not _CITE_TAIL.fullmatch(after):
            return None
        body = rest[1:1 + k.start()].strip()
        return body if len(body) > 10 else None
    if rest[:1] in Q_OPEN + "(":
        body = rest[1:]
        end = max(body.rfind('"'), body.rfind("»"), body.rfind("”"), body.rfind(")"))
        rest = body[:end] if end > 0 else body
    return rest.strip() if len(rest.strip()) > 10 else None


def _whole_of(note: str, num: str) -> str | None:
    """The new wording when a note replaces the whole article, else None."""
    res = _note_result(note)
    if res:
        return res
    ops = _split_ops(_strip_header(note))
    if len(ops) != 1:
        return None
    c = _plain_head(ops[0].strip().lstrip("-–•‌ ").strip())
    hq = _intro_quote(c)
    if hq and _WHOLE_LEAD.search(hq[0]) and not _PARTIAL_WORDS.search(hq[0]) and not re.search(r"^\s*(?:\.\.|…)|(?:\.\.|…)\s*\.?\s*$", hq[1]):
        return _drop_heading(hq[1], num)
    return None


def apply_notes(text: str, notes: list[str], num: str, label: str = "") -> object:
    """The wording after every note, or REPEALED; raises NotApplied."""
    cur: object = text
    start = 0
    for k in range(len(notes) - 1, 0, -1):  # a later whole replacement makes the earlier notes history
        w = _whole_of(notes[k], num)
        if w:
            cur, start = w, k + 1
            break
    for note in notes[start:]:
        if cur is MERGED:
            raise NotApplied("a note after the article was merged")
        res = _note_result(note)
        if res:
            cur = _drop_heading(res, num)
            continue
        body = _strip_header(note)
        body = re.sub(r"^\s*و?(?:عدلت|عُدلت|عُدّلت)\s+هذه\s+المادة\s+(?:على\s+النحو\s+(?:الآتي|التالي)|وفقاً?\s+للآتي)\s*[:：]\s*$", "", body, flags=re.M).strip()
        ops = _split_ops(body)
        if not ops:
            raise NotApplied("empty note")
        for op in ops:
            if cur is REPEALED:
                if _ADD_ARTICLE.search(op):
                    continue
                raise NotApplied("a note after a repeal")
            cur = _apply_op(cur, op, num, label)
    return cur


def added_article_text(text: str) -> str | None:
    """An article BOE prints as the note that added it («- أُضيفت هذه المادة … بالنص الآتي: "…"»): its wording."""
    head = text[:300]
    if not re.match(r"^\s*[-–]?\s*(?:اُضيفت|أُضيفت|أضيفت|إضافة\s+مادة|تم\s+إضافة\s+مادة)", head):
        return None
    m = re.search(r"[\"“«]", text)
    if not m or not _INTRO.search(text[:m.start()].strip()):
        return None
    q = _quoted_after(text[m.start():])
    return q if q and len(q) > 10 else None


def same_text(a: str, b: str) -> bool:
    k = lambda s: re.sub(r"[^\w]", "", normalize(s))
    return k(a) == k(b)


def added_articles(articles: list[dict]) -> list[dict]:
    """The law's articles in page order, with the «… مكرر» articles that BOE shows only as a note under the
    article before them («إضافة مادة … ترتيبها (الرابعة والعشرون بعد المائتين مكرر) بالنص الآتي: "…"»)
    inserted after it, when the law does not already have them. Their wording is the note's quoted text."""
    nums = {a["num"] for a in articles}
    out = []
    for a in articles:
        out.append(a)
        for note in a.get("amendments") or []:
            h = _plain_head(note)
            lead = re.split(r"[\"“«]", h)[0]
            if not _ADD_ARTICLE.search(lead):
                continue
            m = re.search(r"(?:الرقم|ترتيبها|رقم)\s*\(\s*([^()]{3,60}?مكرر[اةه]?)\s*\)", lead)
            k = article_key(m.group(1)) if m else None
            if not k or not k.endswith("-مكرر") or k in nums:
                continue
            q = _intro_quote(h[h.find("مكرر"):]) or _intro_quote(h)
            if not q or len(q[1]) < 10:
                continue
            nums.add(k)
            out.append({"num": k, "label": f"المادة ({m.group(1).strip()})", "text": q[1], "changed": True,
                        "status": "in_force", "amendments": [], "added_by_note": note})
    return out


# ---------- more operations (2026-12-10) ----------

_NO_CHANGE = re.compile(r"^\s*(?:(?:تم\s+)?(?:إضافة|اضافة)\s+هذه\s+المادة|أضيفت\s+هذه\s+المادة|الموافقة\s+على\s+إعمال\s+أحكام|يبدأ\s+(?:العمل|سريان)|تم\s+تغيير\s+ترتيب\s+هذه\s+المادة"
                        r"|(?:تم\s+)?(?:تعديل|تغيير)\s+(?:رقم|ترتيب)\s+هذه\s+المادة)")


def _def_line(lines: list[str], term: str) -> int:
    hits = [i for i, ln in enumerate(lines) if re.match(r"^\s*(?:[-–•]\s*|[أ-ي]\s*[-–)]\s*|\d+\s*[-–)]\s*)?"
                                                      + re.escape(term) + r"\s*[:：]", ln)]
    if len(hits) != 1:
        raise NotApplied(f"definition {term!r} found {len(hits)} times")
    return hits[0]


def _def_prefix(line: str) -> str:
    m = re.match(r"^\s*(?:[-–•]\s*|[أ-ي]\s*[-–)]\s*|\d+\s*[-–)]\s*)?", line)
    return line[:m.end()] if m else ""


def _replace_paras(text: str, stmt: str, new: str) -> str:
    """«تعديل الفقرات (2) و (3) و (4) … لتصبح بالنصوص الآتية: "2- … 3- … 4- …"»: each numbered paragraph replaced."""
    stated = re.findall(r"\(\s*(\d+)\s*\)", stmt)
    groups: list[list[str]] = []
    for ln in _lines(new):
        if _num_of(ln) or not groups:
            groups.append([ln])
        else:
            groups[-1].append(ln)
    got = [_num_of(g[0]) for g in groups]
    if not stated or sorted(got, key=str) != sorted(stated, key=str):
        raise NotApplied(f"paragraphs {stated} vs quoted {got}")
    lines = _lines(text)
    for g in sorted(groups, key=lambda g: -int(_num_of(g[0]).split("-")[0])):
        i, j = _para_span(lines, _num_of(g[0]))
        g = [_prefix(lines[i], _NUM_LINE) + _strip_marker(g[0], _NUM_LINE).lstrip()] + g[1:]
        lines = lines[:i] + g + lines[j:]
    return _join(lines)


def _keep_stop(old: str, new: str) -> str:
    return new + "." if old.rstrip().endswith(".") and not new.rstrip().endswith((".", ":", "؛")) else new


def _delete_many(text: str, c: str) -> str:
    """«حذفت عبارة "X" من الفقرة (1)… وكذلك عبارة "Y"، وعبارة "Z" من الفقرة (2)»: every phrase once in the article."""
    phrases = [p.strip() for p in re.findall(r'(?:عبارة|كلمة)\s*["“«]([^"“«”»]+)["”»]', c) if p.strip()]
    if len(phrases) < 2:
        raise NotApplied("several deleted phrases expected")
    for gone in phrases:
        k = _once(text, gone)
        a, b = k, k + len(gone)
        if a > 0 and text[a - 1] == "و" and (a == 1 or not text[a - 2].isalpha()):
            a -= 1
        text = text[:a] + text[b:]
    text = re.sub(r"\s*،\s*،", "،", text)
    text = re.sub(r"[ \t]+([،.؛])", r"\1", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def _more_ops(text: str, c: str, lead: str, head_q) -> str | None:
    """Operations added after the first pass; None when none applies."""
    # the note changes when the article applies or its number, not its wording
    if _NO_CHANGE.search(lead) and not head_q and not re.search(r"[\"“«]", c):
        return text

    # «حل اسم (X) محل (Y)» / «تعديل اسم (Y) إلى (X)»
    m = re.search(r"(?:حل|يحل|إحلال)\s+(?:اسم|مسمى)\s*" + _QP + r"\s*محل\s*(?:اسم|مسمى)?\s*" + _QP, c)
    if m:
        return _replace_words(text, m.group(1).strip(), [m.group(2).strip()])
    m = re.search(r"(?:تعديل|تغيير|عدل)\s+(?:اسم|مسمى)\s*" + _QP + r"\s*(?:إلى|الى|ليصبح|ليكون|لتكون)\s*" + _QP, c)
    if m:
        return _replace_words(text, m.group(2).strip(), [m.group(1).strip()])

    # definitions: «إحلال تعريف "X: …" محل تعريف "Y"», «حذف تعريف "Y"», «عدل تعريف (Y) ليكون: "X: …"»
    m = re.search(r"(?:إحلال|يحل|تحل)\s+تعريف\s*(?:[\"“«]([^\"“«”»]+)[\"”»]|\(([^\"“«”»()\n:：]{2,40}[:：][^\"“«”»()]+)\))"
                  r"\s*محل\s+تعريف\s*[\"“«(]\s*([^\"“«”»():]+?)\s*(?:[:：][^\"”»)]*)?[\"”»)]", c)
    if m:
        lines = _lines(text)
        i = _def_line(lines, m.group(3).strip())
        lines[i] = _keep_stop(lines[i], _def_prefix(lines[i]) + (m.group(1) or m.group(2)).strip())
        return _join(lines)
    m = re.search(r"(?:حذف|حذفت|إلغاء|ألغي)\s+تعريف\s*[\"“«(]\s*([^\"“«”»()]+?)\s*[\"”»)]", c)
    if m and not head_q:
        lines = _lines(text)
        i = _def_line(lines, m.group(1).strip())
        return _join(lines[:i] + lines[i + 1:])
    m = re.search(r"تعريف\s*[(\"“«]\s*([^\"“«”»()\n]{2,40}?)\s*[)\"”»]", head_q[0]) if head_q else None
    term = re.match(r"^([^:：\n]{2,40}?)\s*[:：]", head_q[1]) if m else None
    # «إضافة عبارة "Z" إلى تعريف (X) … ليكون بالنص الآتي: "X: …"» gives the whole new definition too, but
    # «إضافة تعريف» adds a line, so an addition counts only when the new wording defines the same term
    adds = bool(re.search(r"إضافة|تعريفين|تعريفات|التعريفات", head_q[0])) if m else False
    if m and term and (not adds or (not re.search(r"إضافة\s+تعريف|تعريفين|تعريفات|التعريفات", head_q[0])
                                    and term.group(1).strip() == m.group(1).strip())):
        lines = _lines(text)
        i = _def_line(lines, m.group(1).strip())
        lines[i] = _keep_stop(lines[i], _def_prefix(lines[i]) + head_q[1].strip())
        return _join(lines)

    # several numbered paragraphs deleted «حذف الفقرتين (2) و (3)», «حذفت الفقرات (2) و(3) و(4)»
    m = re.search(r"(?:حذف|حذفت|إلغاء|ألغيت)\s+(?:الفقرتين|الفقرات|البندين|البنود)\s*((?:\(\s*\d+\s*\)\s*(?:و|،|,)?\s*)+)", lead)
    if m and not head_q:
        nums = re.findall(r"\d+", m.group(1))
        lines = _lines(text)
        spans = sorted((_para_span(lines, n) for n in nums), reverse=True)
        for i, j in spans:
            lines = lines[:i] + lines[j:]
        if re.search(r"إعادة\s+ترتيب|ترقيم", c):
            start = min(i for i, _ in spans)
            for _ in nums:
                lines = _renumber_after(lines, start, _NUM_LINE)
        return _join(lines)

    # appended wording «إضافة النص الآتي إلى نهايتها: "…"», «إضافة عبارة "X" إلى عجز الفقرة (5)»
    m = re.search(r"(?:إضافة|بإضافة|أضيفت|تضاف|يضاف)\s+(?:(?:النص|نص|عبارة|كلمة|جملة)\s*(?:الآتي|التالي)?\s*)?(?:[\"“«]([^\"“«”»]*)[\"”»]\s*)?(?:إلى|الى|في)\s+(?:نهاية|نهايتها|آخر|عجز|ختام)", c[:1200], re.S)
    if m:
        para, letter = _parse_target(c[m.start():m.end() + 80])
        if head_q and not para and not letter and m.group(1) \
                and re.search(r"(?:لتصبح|لتكون|ليصبح|ليكون)\s*(?:المادة\s*)?(?:بالنص|كما|$)", head_q[0].strip()):
            return _drop_heading(head_q[1], "")  # the note also gives the whole new wording: take it
        new = m.group(1) or (head_q[1] if head_q else None)
        if not new:
            qs = re.findall(r'["“«]([^"“«”»]{2,})["”»]', c)
            if len(qs) != 1:
                raise NotApplied("appended wording not found")
            new = qs[0]
        new = new.strip()
        if not para and not letter:
            if re.search(r"(?:عبارة|كلمة)", c[:m.end()]):
                t = text.rstrip()
                end = "." if t.endswith(".") else ""
                return t[: len(t) - len(end)].rstrip() + " " + new.rstrip(".") + end
            return text.rstrip() + "\n" + new

        def tail(t: str) -> str:
            t = t.rstrip()
            end = "." if t.endswith(".") else ""
            return t[: len(t) - len(end)].rstrip() + " " + new.rstrip(".") + end
        return _scope(text, para, letter, tail)
    return None
