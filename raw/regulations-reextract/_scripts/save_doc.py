"""Fetch one regulation or decision from its source and save it under raw/regulations/<issuer>/.

Run with a Python that has bs4 and PyMuPDF (on the laptop: Python312).
  python save_doc.py --issuer moj --id labor-law-er --parent labor-law --kind executive_regulation \
      --title "اللائحة التنفيذية لنظام العمل" --url https://... [--number 178] [--date 1440/08/22] \
      [--selector "div.content"] [--from-file saved.html] [--source-page https://... ]
Writes <issuer>/raw/<id>.<ext> (raw bytes) and <issuer>/<id>.json. The text is only what the source
file holds; nothing is typed in. Requests to one host are spaced at least --gap seconds (default 2).
Exit 2 on 403/429 so the caller stops.
"""
import argparse, datetime, unicodedata, hashlib, json, os, re, subprocess, sys, time, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "..", "src"))
STAMP = os.path.join(ROOT, "_lists", ".last-request.json")

ORD = None
try:
    from saudi_laws.ordinals import article_key as ORD  # main branch has it; data branch may not
except Exception:
    pass


def polite_wait(host, gap):
    try:
        last = json.load(open(STAMP, encoding="utf-8"))
    except Exception:
        last = {}
    wait = last.get(host, 0) + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    last[host] = time.time()
    try:
        json.dump(last, open(STAMP, "w", encoding="utf-8"))
    except Exception:
        pass


def fetch(url, dest, gap):
    host = urllib.parse.urlparse(url).netloc
    polite_wait(host, gap)
    r = subprocess.run(["curl", "-sS", "-L", "--max-time", "180", "-A",
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
                        "-o", dest, "-w", "%{http_code} %{content_type}", url], capture_output=True, text=True)
    return r.stdout.strip(), r.stderr.strip()


ART_RE = re.compile(r"^[ \t]*[\(\[]?[ \t]*(?:المادة|المادّة|مادة)[ \t]*[\(\[]?[ \t]*([^\n:\-–\(\)\[\]]{1,40}?)[ \t]*[\)\]]?[ \t]*(?:[:：\-–]|$)", re.M)
ORD_WORDS = re.compile(r"^(\d+|ال\S+|\S+\s+(و\S+|عشر\S*)|.*مكرر.*)")


def split_articles(text):
    text = unicodedata.normalize("NFKC", text)
    hits = []
    for m in ART_RE.finditer(text):
        lab = m.group(1).strip()
        if not ORD_WORDS.match(lab) or re.search(r"(?:^|\s)(من|في|هذه|النظام|اللائحة)(?:\s|$)", lab):  # whole words: «الثامنة» contains «من»
            continue
        num = None
        if ORD:
            try:
                num = ORD(m.group(0))
            except Exception:
                num = None
        if num is None:
            d = re.search(r"\d+", lab.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
            num = d.group() if d else None
        if num:
            hits.append((m, num))
    if len(hits) < 2:
        return []
    out = []
    for i, (m, num) in enumerate(hits):
        body = text[m.end(): hits[i + 1][0].start() if i + 1 < len(hits) else len(text)].strip()
        out.append({"num": num, "label": m.group(0).strip(), "text": body})
    return out


CITE_RE = re.compile(r"(?:المادة|المواد)\s*\(?\s*([^\)\n]{1,40}?)\s*\)?\s*من\s*(?:هذا\s*)?النظام")


def cited_articles(text):
    out = []
    for m in CITE_RE.finditer(text):
        k = m.group(1).strip()
        if ORD:
            try:
                k = ORD(k) or k
            except Exception:
                pass
        if k not in out:
            out.append(k)
    return out[:200]


def html_text(path, selector):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(open(path, "rb").read(), "lxml")
    for t in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        t.decompose()
    node = soup.select_one(selector) if selector else None
    node = node or soup.find("article") or soup.find("main") or soup.body or soup
    txt = node.get_text("\n")
    txt = re.sub(r"[ \t\u00a0]+", " ", txt)
    return re.sub(r"\n\s*\n+", "\n", txt).strip()


def pdf_text(path):
    import fitz
    doc = fitz.open(path)
    txt = "\n".join(p.get_text("text") for p in doc)
    txt = unicodedata.normalize("NFKC", txt).replace("ـ", "")  # tatweel is display stretching only
    # Some PDFs store each visual line left to right: words come out in reverse order and brackets
    # turned around ("المادة في ورد" for "ورد في المادة"). When reversed brackets dominate, put the
    # words of each line back in reading order.
    rev = len(re.findall(r"\)[^\s()]{1,12}\(", txt)); fwd = len(re.findall(r"\([^\s()]{1,12}\)", txt))
    if rev > 3 and rev > 2 * fwd:
        swap = str.maketrans("()[]", ")(][")
        txt = "\n".join(" ".join(reversed(line.split())).translate(swap) for line in txt.split("\n"))
    return txt.strip(), doc.page_count


def main():
    ap = argparse.ArgumentParser()
    for a in ["issuer", "id", "parent", "kind", "title", "url"]:
        ap.add_argument("--" + a, required=True)
    ap.add_argument("--number"); ap.add_argument("--date"); ap.add_argument("--selector")
    ap.add_argument("--from-file"); ap.add_argument("--source-page"); ap.add_argument("--note")
    ap.add_argument("--gap", type=float, default=2.0)
    a = ap.parse_args()
    d = os.path.join(ROOT, a.issuer); rd = os.path.join(d, "raw"); os.makedirs(rd, exist_ok=True)
    tmp = os.path.join(rd, a.id + ".part")
    if a.from_file:
        import shutil; shutil.copyfile(a.from_file, tmp); st = "200 file"
    else:
        st, err = fetch(a.url, tmp, a.gap)
        if not st.startswith("200"):
            os.path.exists(tmp) and os.remove(tmp)
            print("FAIL", st, err)
            sys.exit(2 if st.startswith(("403", "429")) else 1)
    head = open(tmp, "rb").read(5)
    ext = "pdf" if head.startswith(b"%PDF") else ("docx" if head.startswith(b"PK") else "html")
    raw = os.path.join(rd, f"{a.id}.{ext}"); os.replace(tmp, raw)
    sha = hashlib.sha256(open(raw, "rb").read()).hexdigest()
    rec = {"title": a.title, "kind": a.kind, "issuer": a.issuer, "number": a.number, "date": a.date,
           "parent": a.parent, "source_url": a.url, "source_page": a.source_page,
           "raw": {"file": f"raw/{a.id}.{ext}", "bytes": os.path.getsize(raw)}, "sha256": sha,
           "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    if ext == "pdf":
        txt, pages = pdf_text(raw); rec["raw"]["pages"] = pages
        arabic = len(re.findall(r"[\u0600-\u06FF]", txt))
        rec["text_kind"] = "pdf text layer" if arabic > 200 * max(1, pages) // 4 else "ocr_pending"
    elif ext == "html":
        txt = html_text(raw, a.selector); rec["text_kind"] = "html"
    else:
        txt = ""; rec["text_kind"] = "unextracted " + ext
    arts = split_articles(txt)
    rec["cited_articles"] = cited_articles(txt)
    if arts:
        rec["articles"] = arts
    else:
        rec["text"] = txt
    if a.note:
        rec["note"] = a.note
    json.dump(rec, open(os.path.join(d, a.id + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("OK", a.issuer, a.id, ext, rec["text_kind"], len(arts), "articles", len(txt), "chars")


if __name__ == "__main__":
    main()
