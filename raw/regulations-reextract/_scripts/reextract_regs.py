"""Re-extract the 48 regulations listed in data/_pending/reextract-regs.json (REEXTRACT-REGS.md).

Per slug: get the PDF (local copy under raw/regulations whose sha256 matches law.json, else source_url),
extract with pdftotext -layout; if the text is still garbled (quality.garbled) or mirrored, OCR it
(tesseract ara, 300 dpi). Split into articles with save_doc.split_articles. No wording is edited.
Writes <out>/<slug>/{text.txt, articles.json} and <out>/_result.json.
Run with a Python that has PyMuPDF (fitz).
"""
import concurrent.futures as cf, datetime, hashlib, json, os, re, subprocess, sys, tempfile, unicodedata, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import save_doc  # noqa: E402
from saudi_laws.ordinals import article_key  # noqa: E402
from quality import garbled  # noqa: E402
save_doc.ORD = article_key
import fitz  # noqa: E402

REPO = r"D:\saudi-laws-data"
OUT = os.path.join(REPO, "raw", "regulations-reextract")
WORK = os.path.join(HERE, "pdfs")
PDFTOTEXT = r"C:\Program Files\Git\mingw64\bin\pdftotext.exe"
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
TD = r"C:\Users\abdul\tessdata"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
AR = re.compile(r"[\u0600-\u06FF]")


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def local_index():
    idx = {}
    for root in (os.path.join(REPO, "raw", "regulations"), r"D:\saudi-laws-raw-large"):
        for d, _, fs in os.walk(root):
            for f in fs:
                if f.lower().endswith(".pdf"):
                    p = os.path.join(d, f)
                    idx.setdefault(sha256(p), p)
    return idx


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=180) as r, open(dest, "wb") as f:
        f.write(r.read())
    with open(dest, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError("not a PDF")


def mirrored(txt):
    rev = len(re.findall(r"\)[^\s()]{1,12}\(", txt))
    fwd = len(re.findall(r"\([^\s()]{1,12}\)", txt))
    return rev > 3 and rev > 2 * fwd


COMMON = {"في", "من", "على", "ما", "هو", "هي", "التي", "الذي", "عن", "أو", "مع", "إلى", "لم", "لا"}


def inserted_ba(txt):
    """Text layers that justify with a stray «ب» inside words («فبي» for «في», «مبن» for «من»)."""
    n = 0
    for w in re.findall(r"[ء-ي]{3,6}", txt):
        if not w.startswith("ب") and "ب" in w and w.replace("ب", "") in COMMON:
            n += 1
    return n


def clean(txt):
    txt = re.sub(r"[‎‏‪-‮⁦-⁩]", "", txt)  # bidi direction marks from the text layer
    txt = unicodedata.normalize("NFKC", txt).replace("ـ", "").replace("\f", "\n")
    txt = re.sub(r"[ \t\u00a0]+", " ", txt)
    return re.sub(r"\n\s*\n+", "\n", "\n".join(l.strip() for l in txt.split("\n"))).strip()


def via_pdftotext(pdf, layout=True):
    r = subprocess.run([PDFTOTEXT] + (["-layout"] if layout else []) + ["-enc", "UTF-8", pdf, "-"], capture_output=True)
    return clean(r.stdout.decode("utf-8", "replace"))


def score(name, txt, title, pages):
    ba = inserted_ba(txt)
    clean_ = (not garbled([txt]) and not mirrored(txt) and len(AR.findall(txt)) >= 50 * pages and ba <= 5
              and "�" not in txt[:20000])
    arts = len(save_doc.split_articles(txt))
    tm = title_match(title, txt)
    # clean text first, then the title found, then more articles; ties keep the earlier (text layer) candidate
    return {"name": name, "txt": txt, "clean": clean_, "arts": arts, "title": tm, "ba": ba,
            "rank": (clean_, tm >= 0.3, arts)}


def ocr_page(args):
    path, i = args
    doc = fitz.open(path)
    with tempfile.TemporaryDirectory() as td:
        png = os.path.join(td, "p.png")
        doc[i].get_pixmap(dpi=300).save(png)
        r = subprocess.run([TESS, png, "stdout", "-l", "ara", "--tessdata-dir", TD, "--psm", "6"], capture_output=True)
    return i, r.stdout.decode("utf-8", "replace")


def via_ocr(pdf, pages):
    with cf.ProcessPoolExecutor(4) as ex:
        out = dict(ex.map(ocr_page, [(pdf, i) for i in range(pages)]))
    return clean("\n".join(out[i] for i in range(pages)))


def title_match(title, txt):
    words = [w for w in re.findall(r"[\u0621-\u064A]{3,}", unicodedata.normalize("NFKC", title))]
    head = unicodedata.normalize("NFKC", txt[:6000])
    hit = [w for w in words if w in head or w.removeprefix("ال") in head]
    return round(len(hit) / max(1, len(words)), 2)


def main():
    spec = json.load(open(os.path.join(HERE, "reextract-regs.json"), encoding="utf-8-sig"))["laws"]
    only = set(sys.argv[1:])
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    res_path = os.path.join(OUT, "_result.json")
    results = json.load(open(res_path, encoding="utf-8")) if os.path.exists(res_path) else {}
    print("indexing local PDFs...", flush=True)
    idx = local_index()
    shas = json.load(open(os.path.join(HERE, "law_sha.json"), encoding="utf-8"))
    for e in spec:
        slug = e["slug"]
        if only and slug not in only:
            continue
        if results.get(slug, {}).get("ok") and not only:
            continue
        rec = {"title": e["title"], "source_url": e["source_url"]}
        try:
            want = shas.get(slug)
            pdf = idx.get(want) if want else None
            rec["pdf_from"] = "local copy (sha256 matches law.json)" if pdf else "source_url"
            if not pdf:
                pdf = os.path.join(WORK, slug + ".pdf")
                if not os.path.exists(pdf):
                    download(e["source_url"], pdf)
            digest = sha256(pdf)
            rec["sha256"] = digest
            rec["same_sha_as_before"] = (digest == want) if want else None
            rec["fetched_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
            pages = fitz.open(pdf).page_count
            rec["pages"] = pages
            # Candidates: pdftotext -layout, then plain pdftotext (reading order, for two-column pages),
            # then OCR when no text-layer candidate is clean, matches the title and splits into articles.
            cands = []
            for name, layout in (("pdftotext -layout (xpdf 4.00)", True), ("pdftotext (xpdf 4.00)", False)):
                cands.append(score(name, via_pdftotext(pdf, layout), e["title"], pages))
            best = max(cands, key=lambda c: c["rank"])
            if not best["clean"] or best["arts"] == 0 or best["title"] < 0.3:
                cands.append(score("ocr (tesseract 5.4 ara, 300 dpi, psm 6)", via_ocr(pdf, pages), e["title"], pages))
                best = max(cands, key=lambda c: c["rank"])
            rec["candidates"] = {c["name"]: {"clean": c["clean"], "articles": c["arts"], "title_words": c["title"],
                                             "inserted_ba": c["ba"]} for c in cands}
            txt, method = best["txt"], best["name"]
            rec["method"] = method
            rec["garbled"] = garbled([txt])
            rec["mirrored"] = mirrored(txt)
            rec["inserted_ba"] = inserted_ba(txt)
            rec["title_words_found"] = title_match(e["title"], txt)
            arts = save_doc.split_articles(txt)
            d = os.path.join(OUT, slug)
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, "text.txt"), "w", encoding="utf-8").write(txt + "\n")
            meta = {k: rec[k] for k in ("source_url", "sha256", "fetched_at", "method", "pages")}
            meta.update(slug=slug, title=e["title"], kind=e.get("kind"), parent=e.get("parent"),
                        ocr=method.startswith("ocr"), articles=arts)
            json.dump(meta, open(os.path.join(d, "articles.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            rec["articles"] = len(arts)
            rec["chars"] = len(txt)
            problems = []
            if not best["clean"]:
                problems.append("no clean text from pdftotext or OCR")
            if rec["title_words_found"] < 0.5:
                problems.append(f"title words found in first pages: {rec['title_words_found']}")
            if not arts:
                problems.append("no articles split")
            rec["ok"] = best["clean"]
            if problems:
                rec["check"] = problems
        except Exception as ex:
            rec["ok"] = False
            rec["why"] = f"{type(ex).__name__}: {ex}"[:300]
        results[slug] = rec
        json.dump(results, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(slug, "OK" if rec["ok"] else "FAILED", rec.get("method", ""), rec.get("articles", ""), rec.get("why", ""), rec.get("check", ""), flush=True)
    print("END", sum(1 for r in results.values() if r.get("ok")), "ok of", len(results), flush=True)


if __name__ == "__main__":
    main()
