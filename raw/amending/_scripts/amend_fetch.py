"""Fetch the royal decrees and Council of Ministers decisions listed in data/_pending/amending-instruments.json
(task: data/_pending/AMENDING-INSTRUMENTS.md) and save each under raw/amending/<source>/.

Sources, in the task's order, each tried for every instrument:
  boe  - the scan BOE attaches to an amended article (the popup whose note names this instrument links
         /BoeLaws/Laws/Viewer/<id>; its pages are JPEGs). Saved as one PDF of the page images; text by OCR.
  uqn  - the Umm Al-Qura gazette page found with the site's own search (title holds number and date).
         Saved as the HTML page; text is the page's article body.
  ncar - only if neither boe nor uqn found it: the National Center for Archives and Records record matched by
         number and date (raw/regulations/_lists/ncar-catalog.json); its original attachment, text by OCR.
Nothing is typed in: text is only what the page holds or what tesseract reads from the scan.
At least GAP (1 s) between requests to one host. Stops on HTTP 403/429.

Run on the laptop with Python312 (bs4, PyMuPDF):
  PY amend_fetch.py --list <amending-instruments.json> [--only m/115] [--skip-ocr]
Re-runs skip instruments already saved (per source).
"""
import argparse, datetime, hashlib, html as H, json, os, re, subprocess, sys, time, urllib.parse
import fitz  # PyMuPDF
from bs4 import BeautifulSoup

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # raw/amending
REPO = os.path.dirname(os.path.dirname(ROOT))
WORK = os.path.join(ROOT, "_work")                 # cached law pages, viewer pages, search pages (gitignored)
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
TESSDATA = r"C:\Users\abdul\tessdata"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
BOE = "https://laws.boe.gov.sa"
UQN = "https://www.uqn.gov.sa"
NCAR_DOC = "https://ncar.gov.sa/api/index.php/api/documents/document/"
GAP = 1.0  # FETCH-TASK.md: at least one second between requests
_last = {}

AR = "٠١٢٣٤٥٦٧٨٩"; FA = "۰۱۲۳۴۵۶۷۸۹"
DIG = str.maketrans(AR + FA, "0123456789" * 2)


class Refused(Exception):
    pass


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def get(url, dest=None, binary=False, tries=4):
    """GET with curl, polite per host. Returns bytes (and writes dest if given)."""
    host = urllib.parse.urlparse(url).netloc
    for k in range(tries):
        wait = _last.get(host, 0) + GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.time()
        r = subprocess.run(["curl", "-sS", "-L", "--max-time", "180", "-A", UA, "-H", "Accept-Language: ar",
                            "-w", "\n%{http_code}", url], capture_output=True)
        out = r.stdout
        cut = out.rfind(b"\n")
        code = out[cut + 1:].decode().strip() if cut >= 0 else "000"
        body = out[:cut] if cut >= 0 else b""
        if code in ("403", "429"):
            raise Refused(f"{code} {url}")
        if code == "200" and body:
            if dest:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                open(dest, "wb").write(body)
            return body
        if code == "404":
            return None
        time.sleep(10 * (k + 1))
    return None


def cached(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return open(path, "rb").read()
    return get(url, path)


def text_of(node):
    t = node.get_text("\n") if hasattr(node, "get_text") else re.sub(r"<[^>]+>", "\n", node)
    t = H.unescape(t).replace("\xa0", " ")
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", t)).strip()


# ---------- instrument matching ----------

def ndate(s):
    s = (s or "").translate(DIG)
    m = re.findall(r"\d+", s)
    if len(m) < 3:
        return None
    a = [int(x) for x in m[:3]]
    if a[0] > 1300:
        return (a[0], a[1], a[2])
    if a[2] > 1300:
        return (a[2], a[1], a[0])
    return None


def all_dates(s):
    s = (s or "").translate(DIG).replace("\u200f", "")
    out = set()
    for m in re.finditer(r"(\d{1,4})\s*/\s*(\d{1,2})\s*/\s*(\d{1,4})", s):
        d = ndate(m.group(0))
        if d:
            out.add(d)
    return out


def num_re(inst):
    n = inst["number"].translate(DIG).replace(" ", "")
    if n.startswith("م/"):
        return re.compile(r"م\s*/\s*" + re.escape(n[2:]) + r"(?!\d)")
    return re.compile(r"(?:قرار\s*(?:مجلس\s*الوزراء|المجلس)?\s*(?:رقم)?\s*\(?\s*)" + re.escape(n) + r"(?!\d)")


def cites(inst, text):
    t = (text or "").translate(DIG).replace("\u200f", "").replace("\u200e", "")
    if not num_re(inst).search(t):
        return False
    d = ndate(inst["date_hijri"])
    return d is None or d in all_dates(t)


def inst_id(inst):
    n = inst["number"].translate(DIG).replace(" ", "").replace("م/", "m")
    d = ndate(inst["date_hijri"]) or (0, 0, 0)
    pre = "rd" if inst["kind"] == "royal_decree" else "cm"
    return f"{pre}-{n}-{d[0]}-{d[1]:02d}-{d[2]:02d}"


def inst_title(inst):
    d = ndate(inst["date_hijri"])
    ds = f"{d[0]}/{d[1]}/{d[2]}" if d else inst["date_hijri"]
    if inst["kind"] == "royal_decree":
        return f"المرسوم الملكي رقم ({inst['number']}) وتاريخ {ds}هـ"
    return f"قرار مجلس الوزراء رقم ({inst['number']}) وتاريخ {ds}هـ"


# ---------- OCR ----------

def ocr_pdf(pdf_path, zoom):
    doc = fitz.open(pdf_path)
    pages = []
    for i, pg in enumerate(doc):
        png = pdf_path + f".p{i + 1}.png"
        pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY).save(png)
        r = subprocess.run([TESS, png, "-", "-l", "ara", "--tessdata-dir", TESSDATA], capture_output=True)
        os.remove(png)
        pages.append(r.stdout.decode("utf-8", "replace").strip())
    return "\n\f\n".join(pages), len(doc)


def pdf_text_layer(pdf_path):
    doc = fitz.open(pdf_path)
    t = "\n".join(p.get_text() for p in doc).strip()
    return t, len(doc)


# ---------- record ----------

def save_record(src, inst, rec):
    d = os.path.join(ROOT, src)
    os.makedirs(d, exist_ok=True)
    base = {"title": inst_title(inst), "kind": "decision", "instrument_kind": inst["kind"],
            "issuer": "الملك (مرسوم ملكي)" if inst["kind"] == "royal_decree" else "مجلس الوزراء",
            "number": inst["number"], "date": inst["date_hijri"],
            "parent": inst["laws"][0]["slug"],
            "amends": [{"slug": l["slug"], "title": l["title"], "articles": l["articles"], "boe_url": l["source_url"]}
                       for l in inst["laws"]]}
    base.update(rec)
    base["fetched_at"] = now()
    json.dump(base, open(os.path.join(d, inst_id(inst) + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return f"raw/amending/{src}/{inst_id(inst)}.json"


# ---------- BOE ----------

LAW_PAGES = {}


def boe_popups(law):
    """[(article title, note text, viewer url)] for every amendment popup on the law page."""
    url = law["source_url"]
    if url in LAW_PAGES:
        return LAW_PAGES[url]
    lid = re.search(r"LawDetails/([0-9a-f-]{36})", url).group(1)
    raw = cached(url, os.path.join(WORK, "boe-laws", lid + ".html"))
    out = []
    if raw:
        soup = BeautifulSoup(raw.decode("utf-8", "replace"), "html.parser")
        for pop in soup.select("div.article_item_popup"):
            h = pop.find("h3")
            note = " ".join(text_of(c) for c in pop.select("div.HTMLContainer"))
            links = [a["href"] for a in pop.find_all("a", href=True) if "/Laws/Viewer/" in a["href"]]
            out.append((text_of(h) if h else "", note, links))
    LAW_PAGES[url] = out
    return out


def boe_find(inst):
    """Viewer links from popups whose note cites this instrument and no other numbered instrument."""
    found = []
    for law in inst["laws"]:
        for art, note, links in boe_popups(law):
            if not links or not cites(inst, note):
                continue
            n_inst = len(re.findall(r"(?:المرسوم الملكي|مرسوم ملكي|قرار مجلس الوزراء)\s*رقم", note))
            found.append({"law": law["slug"], "article": art, "note": note[:600], "viewer": links[0],
                          "single": n_inst <= 1})
    found.sort(key=lambda f: (not f["single"]))
    return found


def boe_fetch(inst, cand, skip_ocr):
    vurl = urllib.parse.urljoin(BOE, cand["viewer"].split("?")[0])
    vid = vurl.rstrip("/").split("/")[-1]
    page = cached(vurl, os.path.join(WORK, "boe-viewer", vid + ".html"))
    if not page:
        return None
    imgs = re.findall(r"/BoeLaws/Laws/GetViewerImage/\?imageFileName=([^\"'&]+)", page.decode("utf-8", "replace"))
    imgs = list(dict.fromkeys(imgs))
    if not imgs:
        return None
    rawdir = os.path.join(ROOT, "boe", "raw")
    os.makedirs(rawdir, exist_ok=True)
    pdf_path = os.path.join(rawdir, inst_id(inst) + ".pdf")
    doc = fitz.open()
    page_sha = []
    for name in imgs:
        b = cached(f"{BOE}/BoeLaws/Laws/GetViewerImage/?imageFileName={name}", os.path.join(WORK, "boe-img", name))
        if not b:
            return None
        page_sha.append(sha(b))
        img = fitz.open(stream=b, filetype="jpeg")
        rect = img[0].rect
        p = doc.new_page(width=rect.width, height=rect.height)
        p.insert_image(rect, stream=b)
    doc.save(pdf_path)
    doc.close()
    pdf_bytes = open(pdf_path, "rb").read()
    viewer_html = os.path.join(rawdir, inst_id(inst) + ".viewer.html")
    open(viewer_html, "wb").write(page)
    text, n = ("", len(imgs)) if skip_ocr else ocr_pdf(pdf_path, 2.5)
    return save_record("boe", inst, {
        "source": "boe", "source_url": f"{BOE}/BoeLaws/Laws/Viewer/{vid}",
        "source_page": [l["source_url"] for l in inst["laws"] if l["slug"] == cand["law"]][0],
        "found_via": {"article": cand["article"], "note": cand["note"], "only_this_instrument_in_note": cand["single"]},
        "raw": {"file": f"raw/{inst_id(inst)}.pdf", "bytes": len(pdf_bytes), "pages": n,
                "made_from": "the viewer's page images (JPEG), one per PDF page, unchanged",
                "page_images_sha256": page_sha, "viewer_page": f"raw/{inst_id(inst)}.viewer.html",
                "viewer_page_sha256": sha(page)},
        "sha256": sha(pdf_bytes),
        "text_kind": "ocr_pending" if skip_ocr else "ocr (tesseract 5.4 ara, page images at 2.5x)",
        "text": text or None})


# ---------- UQN ----------

def uqn_search(q):
    url = f"{UQN}/search?query=" + urllib.parse.quote(q)
    key = hashlib.md5(q.encode()).hexdigest()
    b = cached(url, os.path.join(WORK, "uqn-search", key + ".html"))
    if not b:
        return []
    s = b.decode("utf-8", "replace")
    res = {}
    for m in re.finditer(r'details\?p=(\d+)"\s*title="([^"]*)"', s):
        res.setdefault(m.group(1), H.unescape(m.group(2)))
    return list(res.items())


def uqn_page(pid):
    b = cached(f"{UQN}/details?p={pid}", os.path.join(WORK, "uqn-pages", pid + ".html"))
    if not b:
        return None, None, None
    s = b.decode("utf-8", "replace")
    soup = BeautifulSoup(s, "html.parser")
    h1 = soup.select_one("h1.article-title")
    sub = soup.select_one(".article-subtitle")
    body = soup.select_one("#article-content")
    head = " ".join(text_of(x) for x in (h1, sub) if x)
    return b, head, (text_of(body) if body else "")


def uqn_find(inst):
    n = inst["number"]
    # the site search matches words, so «(م/115)» finds nothing; the number alone and the law's title do better
    qs = [f"مرسوم ملكي رقم ({n})", "رقم (" + n.replace("م/", "").strip() + ")"] if inst["kind"] == "royal_decree" else \
         [f"قرار رقم ({n})"]
    qs += [f"تعديل {l['title']}" for l in inst["laws"][:2]]
    tried = []
    seen = set()
    fetched = 0
    for q in qs:
        hits = uqn_search(q)
        tried.append(f"{UQN}/search?query={q} ({len(hits)} results)")
        # pages whose title names the instrument first; the rest are opened (body checked), 10 pages at most
        hits.sort(key=lambda h: not cites(inst, h[1]))
        for pid, title in hits[:8]:
            if pid in seen:
                continue
            seen.add(pid)
            if not cites(inst, title) and fetched >= 10:
                continue
            b, head, body = uqn_page(pid)
            fetched += 1
            if not b:
                continue
            if cites(inst, head) or cites(inst, body[:4000]):
                return pid, b, head, body, tried
    return None, None, None, None, tried


def uqn_save(inst, pid, b, head, body):
    rawdir = os.path.join(ROOT, "uqn", "raw")
    os.makedirs(rawdir, exist_ok=True)
    open(os.path.join(rawdir, inst_id(inst) + ".html"), "wb").write(b)
    return save_record("uqn", inst, {
        "source": "uqn", "source_url": f"{UQN}/details?p={pid}", "gazette_title": head,
        "raw": {"file": f"raw/{inst_id(inst)}.html", "bytes": len(b)}, "sha256": sha(b),
        "text_kind": "html", "text": body or None})


# ---------- NCAR ----------

NCAR_ROWS = None


def ncar_find(inst):
    global NCAR_ROWS
    if NCAR_ROWS is None:
        NCAR_ROWS = json.load(open(os.path.join(REPO, "raw", "regulations", "_lists", "ncar-catalog.json"),
                                   encoding="utf-8"))["rows"]
    want_n = inst["number"].translate(DIG).replace(" ", "")
    want_d = ndate(inst["date_hijri"])
    rows = []
    for r in NCAR_ROWS:
        if (r.get("number") or "").translate(DIG).replace(" ", "") != want_n:
            continue
        ds = {ndate(r.get("approve_date"))} | {ndate(a.get("approve_date")) for a in r.get("Approves") or []}
        if want_d in ds:
            rows.append(r)
    if not rows:
        return None

    def score(r):
        t = r.get("title_ar") or ""
        return max(len(set(re.findall(r"\w{3,}", l["title"])) & set(re.findall(r"\w{3,}", t))) for l in inst["laws"])
    rows.sort(key=score, reverse=True)
    return rows[0]


def ncar_fetch(inst, row, skip_ocr):
    meta = get(NCAR_DOC + row["id"])
    if not meta:
        return None
    d = json.loads(meta.decode("utf-8"))["data"]
    url = d.get("originalAttachPath") or d.get("printedAttachPath")
    if not url:
        return None
    rawdir = os.path.join(ROOT, "ncar", "raw")
    os.makedirs(rawdir, exist_ok=True)
    os.makedirs(os.path.join(ROOT, "ncar", "meta"), exist_ok=True)
    json.dump(d, open(os.path.join(ROOT, "ncar", "meta", inst_id(inst) + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    pdf_path = os.path.join(rawdir, inst_id(inst) + ".pdf")
    b = get(url, pdf_path)
    if not b or not b.startswith(b"%PDF"):
        return None
    text, n = pdf_text_layer(pdf_path)
    kind = "pdf text layer"
    if len(text) < 200 and not skip_ocr:
        text, n = ocr_pdf(pdf_path, 300 / 72)
        kind = "ocr (tesseract 5.4 ara, 300 dpi)"
    return save_record("ncar", inst, {
        "source": "ncar", "source_url": url, "source_page": "https://ncar.gov.sa/document-details/" + row["id"],
        "ncar_title": d.get("title_ar") or row.get("title_ar"), "ncar_status": d.get("is_valid"),
        "raw": {"file": f"raw/{inst_id(inst)}.pdf", "bytes": len(b), "pages": n}, "sha256": sha(b),
        "text_kind": kind if text else "ocr_pending", "text": text or None})


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--skip-ocr", action="store_true")
    ap.add_argument("--no-ncar", action="store_true")
    a = ap.parse_args()
    insts = json.load(open(a.list, encoding="utf-8"))["instruments"]
    if a.only:
        insts = [i for i in insts if i["number"] in a.only]
    res_path = os.path.join(ROOT, "_result.json")
    result = json.load(open(res_path, encoding="utf-8")) if os.path.exists(res_path) else {}
    os.makedirs(WORK, exist_ok=True)
    for k, inst in enumerate(insts, 1):
        iid = inst_id(inst)
        r = result.get(iid) or {"instrument": inst_title(inst), "number": inst["number"], "date": inst["date_hijri"],
                                "kind": inst["kind"], "laws": [l["slug"] for l in inst["laws"]],
                                "articles_waiting": inst.get("articles_waiting"), "found": {}, "looked": []}
        try:
            if "boe" not in r["found"]:
                cands = boe_find(inst)
                looked = f"BOE law page(s) {', '.join(l['source_url'] for l in inst['laws'])}: {len(cands)} amendment popup(s) citing it with an attachment"
                for c in cands[:2]:
                    p = boe_fetch(inst, c, a.skip_ocr)
                    if p:
                        r["found"]["boe"] = p
                        break
                r["looked"].append(looked)
            if "uqn" not in r["found"]:
                pid, b, head, body, tried = uqn_find(inst)
                r["looked"] += tried
                if pid:
                    r["found"]["uqn"] = uqn_save(inst, pid, b, head, body)
            if not r["found"] and not a.no_ncar and "ncar" not in r["found"]:
                row = ncar_find(inst)
                r["looked"].append("NCAR catalogue (number+date): " + (row["title_ar"] if row else "no row"))
                if row:
                    p = ncar_fetch(inst, row, a.skip_ocr)
                    if p:
                        r["found"]["ncar"] = p
        except Refused as e:
            print("STOP refused:", e, flush=True)
            result[iid] = r
            break
        r["looked"] = list(dict.fromkeys(r["looked"]))
        r["status"] = "found" if r["found"] else "not found"
        result[iid] = r
        json.dump(result, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"{k}/{len(insts)} {iid} {r['status']} {sorted(r['found'])}", flush=True)
    json.dump(result, open(res_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    c = sum(1 for v in result.values() if v["found"])
    print(f"END found {c} of {len(result)}", flush=True)


if __name__ == "__main__":
    main()
