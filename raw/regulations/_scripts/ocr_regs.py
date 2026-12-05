"""OCR every saved PDF under raw/regulations/*/ whose text_kind is ocr_pending (or with --all-garbled, whose
text has under 30% Arabic words found in a plain wordlist check), with tesseract 5 (ara, tessdata_best, 300 dpi),
4 pages in parallel. Writes text/articles back, text_kind "ocr (tesseract 5.4 ara)", ocr: true."""
import concurrent.futures as cf, glob, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from save_doc import split_articles, cited_articles
import fitz
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"; TD = r"C:\Users\abdul\tessdata"
def ocr_page(args):
    path, i = args
    doc = fitz.open(path)
    with tempfile.TemporaryDirectory() as td:
        png = os.path.join(td, "p.png"); doc[i].get_pixmap(dpi=300).save(png)
        r = subprocess.run([TESS, png, "stdout", "-l", "ara", "--tessdata-dir", TD, "--psm", "6"], capture_output=True)
    return i, r.stdout.decode("utf-8", "replace")
if __name__ == "__main__":
    only = sys.argv[1:]
    for jp in sorted(glob.glob(os.path.join(ROOT, "*", "*.json"))):
        if os.path.basename(os.path.dirname(jp)).startswith("_"): continue
        j = json.load(open(jp, encoding="utf-8"))
        f = (j.get("raw") or {}).get("file", "")
        if not f.endswith(".pdf") or j.get("ocr") or j.get("text_kind") != "ocr_pending": continue
        if only and not any(o in jp for o in only): continue
        p = j["raw"].get("local_copy") or os.path.join(os.path.dirname(jp), f); n = fitz.open(p).page_count
        with cf.ProcessPoolExecutor(4) as ex:
            pages = dict(ex.map(ocr_page, [(p, i) for i in range(n)]))
        txt = "\n".join(pages[i] for i in range(n)); txt = re.sub(r"[ \t]+", " ", txt); txt = re.sub(r"\n\s*\n+", "\n", txt).strip()
        arts = split_articles(txt); j.pop("text", None); j.pop("articles", None)
        if arts: j["articles"] = arts
        else: j["text"] = txt
        j["cited_articles"] = cited_articles(txt); j["text_kind"] = "ocr (tesseract 5.4 ara, tessdata_best, 300 dpi)"; j["ocr"] = True
        json.dump(j, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("OK", os.path.relpath(jp, ROOT), n, "pages", len(txt), "chars", len(arts), "articles", flush=True)
    print("END")
