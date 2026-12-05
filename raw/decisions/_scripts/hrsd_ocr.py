"""OCR the HRSD PDFs listed in _lists/hrsd-ocr-pending.json (tesseract, Arabic best model) and write the text
into each item's JSON, marked text_kind "ocr (tesseract ara)" and ocr: true. PDFs live outside git (PDF_DIR).
Usage: PY hrsd_ocr.py [PDF_DIR]"""
import json, os, re, subprocess, sys, tempfile
import fitz
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDF_DIR = sys.argv[1] if len(sys.argv) > 1 else r"D:\qarina\data\saudi-laws\decisions\hrsd"
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"; TD = r"C:\Users\abdul\tessdata"
sys.path.insert(0, os.path.join(HERE, "..", "regulations", "_scripts"))
from save_doc import split_articles, cited_articles
pend = json.load(open(os.path.join(HERE, "_lists", "hrsd-ocr-pending.json"), encoding="utf-8"))
done = 0
for it in pend:
    jp = os.path.join(HERE, it["json"]); j = json.load(open(jp, encoding="utf-8"))
    if j.get("ocr"): continue
    pages = []
    for f in j.get("raw", {}).get("files", []):
        p = os.path.join(PDF_DIR, f["file"])
        if not p.lower().endswith(".pdf") or not os.path.exists(p): continue
        doc = fitz.open(p)
        for pg in doc:
            with tempfile.TemporaryDirectory() as td:
                png = os.path.join(td, "p.png"); pg.get_pixmap(dpi=300).save(png)
                r = subprocess.run([TESS, png, "stdout", "-l", "ara", "--tessdata-dir", TD, "--psm", "6"], capture_output=True)
                pages.append(r.stdout.decode("utf-8", "replace"))
    if not pages:
        print("NOPDF", it["json"]); continue
    txt = re.sub(r"[ \t]+", " ", "\n".join(pages)); txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
    arts = split_articles(txt)
    j["text"] = txt; j["text_kind"] = "ocr (tesseract 5.4 ara, tessdata_best, 300 dpi)"; j["ocr"] = True
    j.pop("ocr_pending", None)
    if arts: j["articles"] = arts
    j["law_articles"] = sorted(set((j.get("law_articles") or []) + cited_articles(txt)), key=str) if isinstance(j.get("law_articles"), list) and all(isinstance(x, str) for x in (j.get("law_articles") or [])) else j.get("law_articles")
    json.dump(j, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    done += 1; print("OK", it["json"], len(pages), "pages", len(txt), "chars", len(arts), "articles", flush=True)
print("END", done)
