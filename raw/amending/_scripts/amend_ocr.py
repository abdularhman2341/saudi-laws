"""OCR the scans amend_fetch.py saved with --skip-ocr (text_kind ocr_pending), several pages at once.
Pages are rendered from the saved PDF (the source's own JPEGs) at 2.5x in grey and read by tesseract (ara).
Usage: PY amend_ocr.py [--workers 4] [--src boe ncar]"""
import argparse, glob, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import fitz

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"; TESSDATA = r"C:\Users\abdul\tessdata"
TMP = os.path.join(ROOT, "_work", "ocr-tmp")


def ocr_page(job):
    pdf, i, zoom = job
    png = os.path.join(TMP, f"{os.path.basename(pdf)}.{i}.png")
    with fitz.open(pdf) as d:
        d[i].get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY).save(png)
    r = subprocess.run([TESS, png, "-", "-l", "ara", "--tessdata-dir", TESSDATA], capture_output=True)
    os.remove(png)
    return r.stdout.decode("utf-8", "replace").strip()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--src", nargs="*", default=["boe", "ncar"]); a = ap.parse_args()
    os.makedirs(TMP, exist_ok=True)
    todo = []
    for s in a.src:
        for jp in sorted(glob.glob(os.path.join(ROOT, s, "*.json"))):
            j = json.load(open(jp, encoding="utf-8"))
            if j.get("text_kind") == "ocr_pending" or not j.get("text"):
                todo.append((s, jp, j))
    print("to OCR:", len(todo), flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        for k, (s, jp, j) in enumerate(todo, 1):
            pdf = os.path.join(ROOT, s, j["raw"]["file"])
            zoom = 2.5 if s == "boe" else 300 / 72
            n = fitz.open(pdf).page_count
            pages = list(ex.map(ocr_page, [(pdf, i, zoom) for i in range(n)]))
            j["text"] = "\n\f\n".join(pages) or None
            j["text_kind"] = "ocr (tesseract 5.4 ara, page images at 2.5x)" if s == "boe" else "ocr (tesseract 5.4 ara, 300 dpi)"
            json.dump(j, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print(f"{k}/{len(todo)} {os.path.basename(jp)} {n} pages", flush=True)
    print("END", flush=True)


if __name__ == "__main__":
    main()
