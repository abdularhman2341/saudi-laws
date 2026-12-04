"""Qadha lawyers-law edition -> JSON (law articles with the regulation/rules printed under each)."""
import hashlib, json, re, sys
from pathlib import Path
from scripts.statutes.actualtext_reader import pdf_glyphs, group_lines, clean_line, _near
from scripts.statutes.boe_to_yaml import parse_title

pdf = Path(sys.argv[1]); out = Path(sys.argv[2])
TAG = re.compile(r"\s*[نلق]\s?\(\s*[\d/]+\s*(?:\s*مكرر)?\s*\)")
HEAD = re.compile(r"^\s*(المادة|القاعدة)\s+([ء-ي ()]{2,60}?)\s*(?::|$)")
LAWHEAD = re.compile(r"^\s*المادة\s+([ء-ي ()]{2,60}?)\s*:?\s*$")
LABELS = {"اللائحة": "regulation", "قواعد السلوك المهني للمحامين": "conduct_rule", "التعاميم ذات الصلة": "circular"}
CHAPTER = re.compile(r"^\s*(الباب|الفصل|الفرع)\s")

def num(kind_word, ordinal):
    try:
        n = parse_title(f"المادة {ordinal.strip()}")
        return f"{n.number}"
    except Exception:
        return ordinal.strip()

law, cur, item, mode, label = [], None, None, None, None
for page, glyphs in pdf_glyphs(pdf):
    if page < 9:  # cover, introductions, amendment register
        continue
    for line in group_lines(page, glyphs):
        full = line.text().strip(); size = line.size
        if not full or size <= 14.5:
            continue
        if _near(size, 17.0) and full in LABELS:
            if cur is not None:
                mode, label, item = "sub", LABELS[full], None
            continue
        if size >= 22:
            if cur is not None and size >= 26:
                mode = None  # part title ends the article block
            continue
        h = TAG.sub("", line.text(20.0)).strip()
        m = LAWHEAD.match(h)
        if m:
            cur = {"law_article_heading": h.rstrip(": ").strip(), "page": page, "_lines": [], "regulation_items": []}
            law.append(cur); mode = "law"; item = None
            continue
        if mode == "law":
            body = clean_line(TAG.sub("", line.text(18.0)))
            if body:
                cur["_lines"].append(body)
        elif mode == "sub":
            t = clean_line(TAG.sub("", line.text(16.0)))
            if not t:
                continue
            m = HEAD.match(t)
            if m:
                rest = t[m.end():].strip()
                item = {"kind": label, "number": num(m.group(1), m.group(2)), "heading": f"{m.group(1)} {m.group(2).strip()}",
                        "page": page, "_lines": [rest] if rest else []}
                cur["regulation_items"].append(item)
            elif CHAPTER.match(t) and len(t) < 120:
                item = None  # a chapter or part title of the regulation: not text
            elif item is None and label == "circular":
                item = {"kind": label, "number": None, "heading": t, "page": page, "_lines": []}
                cur["regulation_items"].append(item)
            elif item is not None:
                item["_lines"].append(t)
            else:
                cur.setdefault("_orphans", []).append(t)

for a in law:
    a["law_text"] = "\n".join(a.pop("_lines"))
    for it in a["regulation_items"]:
        it["text"] = "\n".join(it.pop("_lines"))
raw = pdf.read_bytes()
doc = {"meta": {"title": "نظام المحاماة ولوائحه التنفيذية وقواعد السلوك المهني للمحامين",
                "publisher": "الجمعية العلمية القضائية السعودية (قضاء)",
                "edition_date": "1447/07/25هـ",
                "source_url": "https://qadha.org.sa/files/shares/نظام المحاماة ولوائحه التنفيذية.pdf",
                "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                "extracted_with": "scripts/statutes/actualtext_reader.py (glyph text + ActualText), pdfminer.six"},
       "articles": law}
out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
from collections import Counter
print("law articles", len(law))
print(Counter(i["kind"] for a in law for i in a["regulation_items"]))
print("orphans", sum(len(a.get("_orphans", [])) for a in law))
for a in law: print(a["page"], a["law_article_heading"], len(a["law_text"]), [ (i["kind"][0], i["number"]) for i in a["regulation_items"]])
