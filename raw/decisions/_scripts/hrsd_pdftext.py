"""Extract the text layer of HRSD PDFs: two readers (glyph order right-to-left via the repo's
actualtext_reader, and pdfminer's own layout); keep the one whose words are real Arabic words."""
import json, os, re, sys, unicodedata, collections
from pathlib import Path
sys.path.insert(0, r"D:\ltp-boe-amendments")
import scripts.statutes.actualtext_reader as R
from pdfminer.high_level import extract_text
from pdfminer.layout import LAParams
LP = LAParams(char_margin=50, line_margin=0.3, boxes_flow=None)
B = r"D:\qarina\data\saudi-laws\decisions\hrsd"
COMMON = set("في من على إلى أن التي الذي عن أو المادة وزارة العمل نظام هذه ذلك بناء يقرر ما يلي مع كل وفق الوزارة صاحب العامل المنشأة رقم تاريخ".split())
def score(t):
    w = re.findall(r"[\u0600-\u06FF]+", t)
    return (sum(x in COMMON for x in w) / len(w)) if w else 0
def nf(s):
    s = unicodedata.normalize("NFKC", s)
    return "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n") if l.strip())
def glyph_text(p):
    out = []
    for page, glyphs in R.pdf_glyphs(Path(p)):
        for line in R.group_lines(page, glyphs):
            out.append(R.clean_line(line.text()))
        out.append("")
    return nf("\n".join(out))
res = {}
tl = json.load(open(os.path.join(B, "_pages", "textlayer.json")))
only = sys.argv[1:]
for rel, n in tl.items():
    if n <= 200 or (only and not any(o in rel for o in only)): continue
    p = os.path.join(B, rel); cands = {}
    try: cands["glyph"] = glyph_text(p)
    except Exception as e: cands["glyph"] = ""
    try: cands["pdfminer"] = nf(extract_text(p, laparams=LP))
    except Exception as e: cands["pdfminer"] = ""
    sc = {k: round(score(v), 3) for k, v in cands.items()}
    best = max(sc, key=sc.get)
    res[rel] = {"reader": best, "scores": sc, "chars": len(cands[best]), "low_quality": sc[best] < 0.06}
    open(p[:-4] + ".txt", "w", encoding="utf-8", newline="\n").write(cands[best])
    print(rel, best, sc, len(cands[best]), flush=True)
if not only: json.dump(res, open(os.path.join(B, "_pages", "pdftext.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
