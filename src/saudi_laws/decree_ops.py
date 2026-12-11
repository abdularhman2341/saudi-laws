"""Apply an amendment from the amending decree's own text when the BOE note only names the decree.

BOE often notes «عُدلت هذه المادة بموجب المرسوم الملكي رقم (م/16) وتاريخ 1441/1/19هـ» without the new
wording. When that decree is in the dataset (amendment_refs.target), its text says what changed:

  أولاً: الموافقة على تعديل نظام … على النحو الآتي:
  1- تعديل المادة (السادسة عشرة)، لتكون بالنص الآتي: «…»
  2- إحلال عبارة «…» محل عبارة «…» الواردة في الفقرة (2) من المادة (العاشرة).
  3- إحلال كلمة «الوزارة» محل عبارة «الجهة المشرفة» أينما وردت في النظام.

items() splits the decree into such items and finds the article each one is about; for_article() rewrites
an article's items as a note about «هذه المادة», which amend_ops then applies exactly as it applies a BOE note
(same rules: every operation must land exactly, or nothing is applied). Not reviewed by a person.
"""

from __future__ import annotations

import re

from .ordinals import article_key

_ITEM = re.compile(r"^\s*(?:(?:أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا|حادي\s+عشر|ثاني\s+عشر)[ًٌ]?\s*[:：\-–]"
                   r"|\d{1,2}\s*[-–)]|\(\s*\d{1,2}\s*\)|[أ-ي]\s*[-–)])")
_ART = re.compile(r"(?:من\s+|في\s+|إلى\s+)?(?:هذه\s+)?المادة\s*\(\s*([^()]{2,40}?)\s*\)")
_WORD_ART = re.compile(r"المادة\s+((?:ال\S+)(?:\s+و\S+)?(?:\s+مكرر(?:\s*\(\d\))?)?)")
_ART_P = re.compile(r"\s*((?:من|في|إلى)\s+)?(?:هذه\s+)?المادة\s*\(\s*([^()]{2,40}?)\s*\)")
_GLOBAL = re.compile(r"(?:أينما|حيثما)\s+(?:وردت|ورد)\s+في\s+(?:هذا\s+)?(?:النظام|التنظيم|اللائحة)|في\s+جميع\s+مواد\s+النظام")
_OPEN, _CLOSE = "«“\"", "»”\""


def _body(text: str) -> str:
    m = re.search(r"رسمنا\s+بما\s+هو\s+آت\s*[:：]|يقرر\s+ما\s+يلي\s*[:：]|يقرر\s+ما\s+يلى\s*[:：]|قرر\s+ما\s+يلي\s*[:：]", text)
    body = text[m.end():] if m else text
    end = re.search(r"\n\s*(?:ثاني|ثالث|رابع)اً?\s*[:：]\s*على\s+(?:سمو|صاحب|أصحاب|الوزراء|نائب)", body)
    return body[:end.start()] if end else body


def _statement(item: str) -> str:
    """The item with its quoted wording blanked: what it says about where, not the new words."""
    return re.sub(r'«[^«»]*»|“[^“”]*”|"[^"]*"', "«»", item)


def _outside(item: str, fn) -> str:
    """Apply fn to the parts of item outside quotes."""
    parts = re.split(r'(«[^«»]*»|“[^“”]*”|"[^"]*")', item)
    return "".join(p if i % 2 else fn(p) for i, p in enumerate(parts))


_LIST = re.compile(r"(?:في|من)\s+المواد\s*((?:\(\s*[^()]{2,40}?\s*\)\s*[،,]?\s*و?\s*)+)")


def _list_arts(stmt: str) -> list[str]:
    m = _LIST.search(stmt)
    if not m:
        return []
    return [k for x in re.findall(r"\(\s*([^()]{2,40}?)\s*\)", m.group(1)) if (k := article_key("المادة " + x))]


def _arts(stmt: str) -> list[str]:
    keys = []
    for m in _ART.finditer(stmt):
        inner = m.group(1)
        if re.search(r"[،,]|\sو(?:ال)", inner):
            return ["*many*"]
        k = article_key("المادة " + inner)
        if k:
            keys.append(k)
    return keys


def items(text: str) -> list[dict]:
    """[{text, article (key or None), global, header}] in order. An item about one article, or a header
    («تعديل المادة (الأولى) على النحو الآتي:») whose sub-items inherit its article."""
    out: list[dict] = []
    cur: list[str] = []
    depth = 0
    for line in _body(text).split("\n"):
        if depth == 0 and _ITEM.match(line) and cur:
            out.append({"text": "\n".join(cur).strip()})
            cur = []
        cur.append(line)
        for ch in line:
            if ch in "«“":
                depth += 1
            elif ch in "»”":
                depth = max(0, depth - 1)
            elif ch == '"':
                depth = 0 if depth else 1
    if "".join(cur).strip():
        out.append({"text": "\n".join(cur).strip()})
    inherit = None
    for it in out:
        stmt = _statement(it["text"])
        arts = _arts(stmt)
        it["global"] = bool(_GLOBAL.search(stmt))
        it["header"] = bool(re.search(r"(?:على\s+النحو|وفقاً?\s+لل)\s*(?:الآتي|التالي)\s*[:：]?\s*$", stmt.strip())) \
            and "«»" not in stmt
        top = bool(re.match(r"^\s*(?:أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا)", it["text"]))
        if top:
            inherit = None
        listed = _list_arts(stmt)
        it["listed"] = listed
        if listed and not arts:
            it["article"] = None
            continue
        if len(arts) == 1 and arts[0] != "*many*":
            it["article"] = arts[0]
            if it["header"]:
                inherit = arts[0]
        elif not arts and inherit and not it["global"]:
            it["article"] = inherit
        else:
            it["article"] = None
    return out


_TOP = re.compile(r"^\s*(?:أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا)[ًٌ]?\s*[:：\-–]", re.M)
# a top item that changes wording in another instrument «… الواردة في المادة (5) من نظام …»
_OTHER = re.compile(r"(?:الواردة|أينما\s+وردت|حيثما\s+وردت)\s+(?:[^\n]{0,80}?\s)?في\s+(?:[^\n]{0,80}?\s)?(?:من\s+)?(?:نظام|تنظيم|لائحة|اللائحة|قواعد|قرار)\s")
_NAMES = re.compile(r"تعديل\s+(?:بعض\s+(?:مواد|أحكام)\s+)?((?:نظام|تنظيم|لائحة|اللائحة|النظام)\s[^،,\n(–-]{3,120})")


def _key(title: str) -> str:
    from .normalize import normalize
    t = normalize(title or "")
    t = re.sub(r"^(?:ال)?(?:نظام|تنظيم|لائحه|اللائحه)\s+", "", t.strip())
    return re.sub(r"[^\w]+", " ", t).strip()


def section_for(text: str, title: str) -> str | None:
    """The part of the decree about the law titled `title`: a decree can amend several laws, one per top
    item («أولاً: تعديل نظام …», «ثانياً: تعديل نظام …»). None when no part names it and the decree amends
    more than one law."""
    body = _body(text)
    tops = [m.start() for m in _TOP.finditer(body)]
    named = []
    for k, a in enumerate(tops):
        b = tops[k + 1] if k + 1 < len(tops) else len(body)
        m = _NAMES.search(_statement(body[a:b])[:400])
        if m:
            named.append((a, m.group(1)))
    if not named:
        return body if len(_NAMES.findall(_statement(body))) <= 1 else None
    want = _key(title)
    if len({_key(n) for _, n in named}) == 1:
        name = named[0][1]
        if want and (want in _key(name) or _key(name).startswith(want[:25])):
            return body  # one law, perhaps over several top items
        if len(named) == len(tops) and len(_OTHER.findall(_statement(body))) == 0:
            return body  # every top item amends the one law the decree names
        return None  # an omnibus decree: the other top items change other instruments in passing
    for k, (a, name) in enumerate(named):
        if want and (want in _key(name) or _key(name).startswith(want[:25])):
            return body[a:named[k + 1][0] if k + 1 < len(named) else len(body)]
    return None


def amends_one_law(text: str) -> bool:
    body = _body(text)
    return len(re.findall(r"تعديل\s+(?:نظام|تنظيم|لائحة|اللائحة)\s", body)) <= 1 \
        and not re.search(r"بالصيغة\s+المرافقة|بالصيغة\s+المرفقة", body)


def for_article(text: str, num: str) -> str | None:
    """The decree's operations on article `num`, as one note about «هذه المادة»; None if there are none."""
    chunks = []
    for it in items(text):
        if it["header"]:
            continue
        if it["article"] == num or num in it.get("listed", []) or (it["global"] and it["article"] is None):
            t = re.sub(r"^\s*(?:(?:أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا)[ًٌ]?\s*[:：\-–]|\d{1,2}\s*[-–)]|\(\s*\d{1,2}\s*\)|[أ-ي]\s*[-–)])\s*",
                       "", it["text"])
            if num in it.get("listed", []):
                t = _outside(t, lambda p: _LIST.sub(" في هذه المادة", p))
            else:
                t = _outside(t, lambda p: _ART_P.sub(
                    lambda m: f" {m.group(1) or ''}هذه المادة" if article_key("المادة " + m.group(2)) == num else m.group(0), p))
            named_here = it["article"] == num or num in it.get("listed", [])
            chunks.append(("- " + t, it["global"] and not named_here))
    if not chunks or all(g for _, g in chunks):
        return None  # only global replacements: not enough to say the decree is about this article
    return "\n".join(c for c, _ in chunks)


_HEAD = re.compile(r"^\s*(?:\(\s*)?المادة\s+([^\n:：()]{2,40}?)(?:\s*\))?\s*[:：]?\s*$", re.M)


def attached_article(text: str, num: str) -> str | None:
    """«… وذلك بالصيغة المرافقة»: the decree carries the amended articles in full under «المادة …» headings."""
    if not re.search(r"بالصيغة\s+المرافقة|بالصيغة\s+المرفقة", text):
        return None
    heads = list(_HEAD.finditer(text))
    mine = [i for i, h in enumerate(heads) if article_key("المادة " + h.group(1)) == num]
    if len(mine) != 1:
        return None
    i = mine[0]
    end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
    block = text[heads[i].end():end]
    block = re.split(r"\n\s*(?:سلمان|عبدالله|فهد)\s+بن\s+عبد\s*العزيز", block)[0].strip()
    return block if len(block) > 15 else None


def apply(article: dict, decree_text: str, note_index: int, title: str = "") -> str | None:
    """The article's wording with note `note_index` taken from the decree's text, or None if it does not
    land exactly. Notes before and after it are applied from BOE as usual."""
    from .amend_ops import MERGED, REPEALED, NotApplied, _apply_op, _drop_heading, _note_result, apply_notes

    num = article.get("num") or ""
    notes = article.get("amendments") or []
    try:
        cur = apply_notes(article.get("text") or "", notes[:note_index], num) if note_index else (article.get("text") or "")
        if not isinstance(cur, str):
            return None
        whole = attached_article(decree_text, num)
        if whole:
            cur = whole
        else:
            part = section_for(decree_text, title)
            if not part:
                return None
            note = for_article(part, num)
            if not note:
                return None
            pieces = []
            for chunk in re.split(r"\n(?=- )", note):
                # «إحلال X محل Y، وإحلال Z محل W أينما وردت في النظام» / «تعديل عبارة X -الواردة في المادة- إلى Y،
                # وإحلال Z محل W أينما وردت»: each operation on its own, so one with nothing to replace in this
                # article does not drop the others and one handler does not take the line for both. A piece that
                # names where its words are («الواردة في المادة …») stays local: not finding them fails the article.
                parts = re.split(r"[،,]\s*و(?=إحلال)", chunk)
                glob = bool(_GLOBAL.search(chunk))
                if len(parts) == 1 or (not glob and re.match(r"^[-\s]*إحلال", parts[0])):
                    pieces.append(chunk)  # replacements sharing one place («… الواردة في الفقرة (2)») stay together
                    continue
                for p in parts:
                    local = re.search(r"الواردة\s+في\s+(?:المادة|الفقرة|البند|هذه)", p)
                    pieces.append("- " + p.lstrip("- ") + (" أينما وردت في النظام" if glob and not local and not _GLOBAL.search(p) else ""))
            for chunk in pieces:
                glob = bool(_GLOBAL.search(_statement(chunk)))
                whole_new = _note_result(chunk)
                if whole_new:
                    cur = _drop_heading(whole_new, num)
                    continue
                try:
                    cur = _apply_op(cur, chunk, num, "")
                except NotApplied as e:
                    if glob and str(e).startswith("none of"):
                        continue  # a replacement «أينما وردت في النظام» that has nothing to replace here
                    raise
                if cur is REPEALED or cur is MERGED or not isinstance(cur, str):
                    return None
        cur = apply_notes(cur, notes[note_index + 1:], num) if note_index + 1 < len(notes) else cur
        return cur.strip() if isinstance(cur, str) and cur.strip() else None
    except NotApplied:
        return None


def improve(db) -> int:
    """At build: for each article still needs_review whose amendment note names an amending instrument held in
    the dataset, take that amendment from the instrument's own text (consolidation decree_ops)."""
    import json

    rows = db.execute("""SELECT a.law, a.num, a.text, a.amendments, r.target, r.note, l.title
                         FROM articles a JOIN amendment_refs r ON r.law=a.law AND r.num=a.num JOIN laws l ON l.slug=a.law
                         JOIN laws t ON t.slug=r.target
                         WHERE a.consolidation='needs_review' AND r.target IS NOT NULL
                           AND coalesce(t.note, '') NOT LIKE '%OCR%'  -- a scan's OCR misreads words: never build wording from it
                         ORDER BY a.law, a.num, r.note DESC""").fetchall()
    texts: dict[str, str] = {}
    done: set = set()
    for law, num, text, notes, target, note, title in rows:
        if (law, num) in done:
            continue
        if target not in texts:
            texts[target] = "\n".join(t for (t,) in db.execute("SELECT text FROM articles WHERE law=? ORDER BY seq", (target,)))
        if not texts[target].strip():  # an instrument held as a link to its official scan only: no text to apply
            continue
        cur = apply({"num": num, "text": text, "amendments": json.loads(notes)}, texts[target], note, title)
        if cur:
            db.execute("UPDATE articles SET current_text=?, consolidation='decree_ops' WHERE law=? AND num=?", (cur, law, num))
            done.add((law, num))
    return len(done)
