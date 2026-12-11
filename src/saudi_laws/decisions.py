"""Import ministerial / council / authority decisions and link them to the
delegation clauses they fill.

Input: one JSON per decision (from raw/decisions/<issuer>/):
  {title, issuer, number, date_hijri, date_gregorian, source_url, sha256,
   law_slug, law_articles: [..], articles: [{num, label, text}] | text}

A decision becomes an instrument (kind "decision", parent = law_slug). When it
names the law articles it implements, each still-unreviewed delegation in those
articles is linked to it with status "linked"; a person verifies it later.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .ordinals import article_key


def slugify(issuer: str, number, date: str | None, title: str, url: str | None = None) -> str:
    base = url or f"{issuer}-{number or ''}-{date or ''}-{title}"
    h = hashlib.sha1(base.encode("utf-8")).hexdigest()[:10]
    iss = re.sub(r"[^a-z0-9]+", "-", (issuer or "decision").lower()).strip("-") or "decision"
    return f"decision-{iss}-{h}"


def to_law(d: dict, issuer_dir: str) -> dict:
    arts = d.get("articles") or []
    if not arts and d.get("text"):
        arts = [{"num": "1", "label": "نص القرار", "text": d["text"]}]
    articles = []
    seen = set()
    for i, a in enumerate(arts, 1):
        num = str(a.get("num") or article_key(a.get("label") or "") or i)
        while num in seen:
            num += "~2"
        seen.add(num)
        articles.append({"num": num, "seq": i, "label": a.get("label") or num, "text": a.get("text") or "",
                         "changed": False, "status": "in_force", "amendments": []})
    return {
        "slug": d.get("slug") or slugify(issuer_dir, d.get("number"), d.get("date_hijri"), d.get("title", ""), d.get("source_url")),
        "title": d.get("title", ""),
        "kind": "decision",
        "issuer": d.get("issuer"),
        "status": d.get("status") or "ساري",
        "issued_hijri": _title_date(d) or d.get("date_hijri"),
        "published_hijri": d.get("date_hijri") if _title_date(d) else None,
        "instruments": [x for x in [d.get("instrument") or (d.get("number") not in (None, "None") and f"رقم {d['number']}"),
                                    d.get("date_gregorian")] if x],
        "parent": d.get("law_slug"),
        "law_articles": _articles(d),
        "source": {"name": d.get("issuer") or issuer_dir, "url": d.get("source_url"), "sha256": d.get("sha256"),
                   "fetched_at": d.get("fetched_at")},
        "note": "قرار من موقع الجهة المصدرة أو أم القرى.",
        "warnings": ([] if any(a["text"].strip() for a in articles) else ["decision text not extracted"]
                     + ([] if articles else ["article 1: no text on the source page"]))
                    + [f"article {a['num']}: no text on the source page" for a in articles if not a["text"].strip()],
        "articles": articles or [{"num": "1", "seq": 1, "label": "نص القرار", "text": "", "changed": False,
                                  "status": "in_force", "amendments": []}],
    }


def _title_date(d: dict) -> str | None:
    from .amendrefs import title_date
    return title_date(d.get("title") or "")


def is_new_law(d: dict) -> bool:
    """A law published in Umm al-Qura that the BOE catalogue does not hold yet (no parent law, title «نظام …», articles)."""
    return (not d.get("law_slug") and re.match(r"^\s*نظام\s", d.get("title") or "") is not None
            and len(d.get("articles") or []) >= 5)


def _articles(d: dict) -> list[str]:
    """law_articles may be plain numbers or {article: «الثامنة والعشرين», law, law_slug}.
    Keep those that belong to the decision's own law."""
    out = []
    for x in d.get("law_articles") or []:
        if isinstance(x, dict):
            if x.get("law_slug") not in (None, d.get("law_slug")):
                continue
            k = article_key(str(x.get("article", "")))
        else:
            k = article_key(str(x)) or str(x)
        if k and k not in out:
            out.append(k)
    return out


def import_dir(src: Path, data: Path) -> dict:
    counts = {"decisions": 0, "with_law": 0, "linked_delegations": 0}
    new_laws: set[str] = set()
    for f in sorted(src.rglob("*.json")):
        if f.name.startswith("_"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or "title" not in d:
            continue
        law = to_law(d, f.parent.parent.name if f.parent.name == "json" else f.parent.name)
        if is_new_law(d):
            law["kind"] = "law"
            law["note"] = "نظام منشور في أم القرى ولم يظهر بعد في هيئة الخبراء."
            key = re.sub(r"\s+", " ", law["title"]).strip() + "|" + str(law.get("issued_hijri"))
            if key in new_laws:
                continue
            new_laws.add(key)
        if law["parent"] and not (data / "laws" / law["parent"] / "law.json").exists():
            law["warnings"].append(f"law {law['parent']} not in the dataset")
            law["parent"] = None
        p = data / "laws" / law["slug"] / "law.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        counts["decisions"] += 1
        if law["parent"]:
            counts["with_law"] += 1
            counts["linked_delegations"] += _link(law, data)
    return counts


def _link(decision: dict, data: Path) -> int:
    f = data / "laws" / decision["parent"] / "delegations.json"
    if not f.exists() or not decision["law_articles"]:
        return 0
    dels = json.loads(f.read_text(encoding="utf-8"))
    n = 0
    for d in dels:
        if d["status"] == "detected" and d["num"] in decision["law_articles"]:
            d["status"], d["target"] = "linked", {"law": decision["slug"], "article": None}
            n += 1
    f.write_text(json.dumps(dels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return n


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def wrong_instrument(d: dict) -> str | None:
    """Why the fetched text is not the instrument it is filed under, or None. A gazette search can land on a later
    instrument that only cites this one (its number then shows in the text as a reference), so: a Council of
    Ministers decision must open with its own «قرار رقم (N) وتاريخ … Y», and no instrument can cite a date later
    than its own."""
    text = (d.get("text") or "").translate(_DIGITS)
    num = str(d.get("number") or "").translate(_DIGITS).strip()
    try:
        year = int(str(d.get("date") or "").translate(_DIGITS).split("/")[0])
    except ValueError:
        return None
    if year < 1000:  # a date written day/month/year
        year = int(str(d.get("date")).translate(_DIGITS).split("/")[-1])
    if "council" in str(d.get("instrument_kind", "")) or str(d.get("issuer", "")) == "مجلس الوزراء":
        head = re.search(r"قرار\s*رقم\s*\(\s*([^)]+?)\s*\)\s*وتاريخ\s*[\d\s/]*?(1[34]\d\d)", text[:400])
        if head and (head.group(1) != num or int(head.group(2)) != year):
            return f"the text opens with decision {head.group(1)} of {head.group(2)}"
    later = sorted({int(y) for y in re.findall(r"/\s*(1[34]\d\d)\s*هـ", text) if int(y) > year})
    if later:
        return f"the text cites dates of {later[0]}, after the instrument's own year {year}"
    return None


def import_amending(src: Path, data: Path, include_ocr: bool = False) -> dict:
    """raw/amending (data/_pending/AMENDING-INSTRUMENTS.md): the royal decrees and Council of Ministers decisions
    that BOE's notes name as amending an article. Each becomes a decision whose title starts with the instrument,
    so amendment_refs finds it and decree_ops can apply its items.

    Only clean text is loaded by default: the Umm al-Qura page (uqn/). BOE and NCAR copies are OCR of scans and
    misread words and digits, so they are skipped unless include_ocr, and even then decree_ops leaves them alone
    (the note says OCR)."""
    counts = {"loaded": 0, "skipped_ocr": 0, "skipped_empty": 0, "skipped_wrong": []}
    best: dict[str, Path] = {}
    for folder in ("uqn", "boe", "ncar"):
        for f in sorted((src / folder).glob("*.json")):
            best.setdefault(f.stem, f)
    for iid, f in sorted(best.items()):
        d = json.loads(f.read_text(encoding="utf-8"))
        ocr = str(d.get("text_kind", "")).startswith("ocr")
        if ocr and not include_ocr:
            counts["skipped_ocr"] += 1
            continue
        if len((d.get("text") or "").strip()) < 200:
            counts["skipped_empty"] += 1
            continue
        why = wrong_instrument(d)
        if why:
            counts["skipped_wrong"].append(f"{iid}: {why}")
            continue
        law = to_law({"title": d["title"], "issuer": d.get("issuer"), "number": d.get("number"),
                      "date_hijri": d.get("date"), "source_url": d.get("source_url"), "sha256": d.get("sha256"),
                      "fetched_at": d.get("fetched_at"), "text": d["text"], "law_slug": d.get("parent"),
                      "slug": f"amending-{iid}"}, f.parent.name)
        amended = "، ".join(a["title"] for a in d.get("amends") or [])
        law["note"] = (f"صك معدِّل ({amended})." if amended else "صك معدِّل.") + (
            " نص مستخرج آليًا (OCR) من صورة الصك؛ قد يحوي أخطاء قراءة، والمرجع هو الأصل." if ocr
            else " النص من جريدة أم القرى.")
        law["source"]["name"] = {"uqn": "أم القرى", "boe": "هيئة الخبراء", "ncar": "المركز الوطني للوثائق والمحفوظات"}.get(
            f.parent.name, f.parent.name)
        if law["parent"] and not (data / "laws" / law["parent"] / "law.json").exists():
            law["parent"] = None
        p = data / "laws" / law["slug"] / "law.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        counts["loaded"] += 1
    return counts


def import_amending_links(src: Path, data: Path) -> dict:
    """The amending instruments that import_amending leaves out because no clean copy exists (only OCR of a scan,
    or a gazette page that turned out to be another instrument): each becomes a decision with no text, whose title
    starts with the instrument (so amendment_refs links the articles it amends to it) and whose source is the
    official scan: the BOE viewer page BOE attaches to the amended article, else the NCAR document page
    (sha256 = the scan as fetched into raw/amending).

    The OCR text is never stored. An instrument already in data/laws (clean text) is left as it is."""
    counts = {"loaded": 0, "kept_existing": 0, "no_source": []}
    ids = sorted({f.stem for folder in ("uqn", "boe", "ncar") for f in (src / folder).glob("*.json")})
    for iid in ids:
        p = data / "laws" / f"amending-{iid}" / "law.json"
        if p.exists():
            counts["kept_existing"] += 1
            continue
        d, url, name = None, None, None
        for folder, key, label in (("boe", "source_url", "هيئة الخبراء"),
                                   ("ncar", "source_page", "المركز الوطني للوثائق والمحفوظات")):
            f = src / folder / f"{iid}.json"
            if f.exists():
                d = json.loads(f.read_text(encoding="utf-8"))
                url, name = d.get(key), label
                if url:
                    break
        if not d or not url or not str(url).startswith("https://") or not d.get("sha256"):
            counts["no_source"].append(iid)
            continue
        law = to_law({"title": d["title"], "issuer": d.get("issuer"), "number": d.get("number"),
                      "date_hijri": d.get("date"), "source_url": url, "sha256": d.get("sha256"),
                      "fetched_at": d.get("fetched_at"), "law_slug": d.get("parent"), "slug": f"amending-{iid}"}, name)
        amended = "، ".join(a["title"] for a in d.get("amends") or [])
        law["note"] = (f"صك معدِّل ({amended})." if amended else "صك معدِّل.") + (
            " نسخته الرسمية صورة ممسوحة، فلم ننشر نصه هنا؛ اقرأه في مصدره الرسمي.")
        law["source"]["name"] = name
        law["published_hijri"] = None
        law["text_source_only"] = True
        law["warnings"] = []
        law["articles"] = []
        if law["parent"] and not (data / "laws" / law["parent"] / "law.json").exists():
            law["parent"] = None
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(law, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        counts["loaded"] += 1
    return counts
