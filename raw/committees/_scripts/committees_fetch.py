"""Fetch the published decisions of Saudi dispute-resolution committees.

Sources (checked 2026-12-06 from a machine in Saudi Arabia; government sites refuse cloud IPs):
  gstc : General Secretariat of Zakat, Tax and Customs Committees (gstc.gov.sa).
         Individual decision PDFs: 1434H-1439H, 2020, 2021 and "النشر الفوري للقرارات" (immediate publication),
         listed on decisions.aspx?year=<collection>&PageIndex=<n>&pageSize=100 (server-rendered cards).
         Yearly compendia (مدونات القرارات والمبادئ، الدفوع) on DocumentsLb/DecisionsRules.
  crsd : Committees for Resolution of Securities Disputes (crsd.gov.sa).
         First-instance and appeal decisions (PDF) via the site's own paged JSON list (PortalHandler LoadItemsPaged,
         15 per page), judicial bulletins (PDF), and the principles pages (HTML).
  idc  : Insurance disputes committees (idc.gov.sa): decisions are marked "under publication"; only the two
         compendia (principles, precedents) are published.
  bfc  : Banking and finance disputes committees (bfc.gov.sa, SAMA): only the principles compendium is published.
Labor amicable settlements (التسوية الودية، وزارة الموارد البشرية) are not published, so there is nothing to fetch.

Resumable: stop it any time and run the same command again; it skips what is already saved.
Polite: one request every --delay seconds (+ jitter); waits and retries on network errors, 429 and 5xx;
stops a source after repeated refusals (403 or the WAF "Access Error" page).

Phases, per source:
  1. list    : list pages are cached under <out>/<source>/lists/ ; the item list is <out>/<source>/items.jsonl
  2. files   : each PDF is saved to <out>/<source>/pdf/<sha1(url)>.pdf, its text (pdftotext, else pdfminer)
               to <out>/<source>/text/<sha1(url)>.json ; one line per attempt in <out>/<source>/index.jsonl
  3. push    : completed shards of --shard documents go gzipped to
               <repo>/raw/committees/<source>/shards/docs-NNNN.jsonl.gz with list.jsonl.gz and progress.json,
               committed (only raw/committees) and pushed to --branch.

Usage (PowerShell):
  python committees_fetch.py                         # every source
  python committees_fetch.py --sources crsd,idc,bfc  # some sources
  python committees_fetch.py --limit 5 --no-push     # quick test
  python committees_fetch.py --push-only             # package + push what is already fetched
  python committees_fetch.py --refresh-lists         # list again (new decisions since the last run)
"""
import argparse, gzip, hashlib, html, json, os, random, re, subprocess, sys, time, unicodedata
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
GSTC, CRSD, IDC, BFC = "https://gstc.gov.sa", "https://crsd.gov.sa", "https://idc.gov.sa", "https://www.bfc.gov.sa"
SOURCES = ["gstc", "crsd", "idc", "bfc"]


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha1(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


def fix_url(u):
    """Percent-encode a URL whose path may hold raw Arabic and spaces (SharePoint hrefs)."""
    u = html.unescape(u.strip())
    p = urllib.parse.urlsplit(u)
    path = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/()-_.~!*'")
    query = urllib.parse.quote(urllib.parse.unquote(p.query), safe="=&/-_.~[]")
    return urllib.parse.urlunsplit((p.scheme or "https", p.netloc, path, query, ""))


def http(url, timeout=120):
    """Return (status, bytes). status 0 = network error."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ar,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read()
        except Exception:
            return e.code, b""
    except Exception as e:  # URLError, timeout, reset
        log("network error:", type(e).__name__, str(e)[:120])
        return 0, b""


def is_waf_page(raw):
    head = raw[:3000]
    return b"Access Error" in head or "خطأ في الوصول".encode() in head


class Refused(Exception):
    pass


class Polite:
    def __init__(self, delay):
        self.delay, self.last, self.refused = delay, 0.0, 0

    def get(self, url):
        wait = 30
        while True:
            gap = self.delay + random.uniform(0, self.delay * 0.3) - (time.time() - self.last)
            if gap > 0:
                time.sleep(gap)
            self.last = time.time()
            code, raw = http(url)
            if code == 200 and not is_waf_page(raw):
                self.refused = 0
                return code, raw
            if code in (400, 404, 410):
                return code, raw
            if code == 403 or (code == 200 and is_waf_page(raw)):
                self.refused += 1
                if self.refused >= 5:
                    raise Refused(url)
            log(f"status {code}{' (WAF page)' if code == 200 else ''}, waiting {wait}s then retrying")
            time.sleep(wait)
            wait = min(wait * 2, 600)


def cached(p, path, url, refresh=False):
    """GET url once and keep the body at path (list pages)."""
    if os.path.exists(path) and not refresh:
        return open(path, "rb").read()
    code, raw = p.get(url)
    if code != 200:
        log(f"list page {code}: {url}")
        return b""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path + ".tmp", "wb").write(raw)
    os.replace(path + ".tmp", path)
    return raw


def strip_tags(s):
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return "\n".join(re.sub(r"[ \t\u00a0]+", " ", l).strip() for l in s.split("\n") if l.strip())


AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


# ----------------------------------------------------------------------------------------------- GSTC
def gstc_cards(page_html):
    """One dict per decision card: title (h3), date, tag (circuit name), href of the PDF."""
    out = []
    for chunk in re.split(r'class="[^"]*\bpagingItem\b[^"]*"', page_html)[1:]:
        g = lambda rx: (lambda m: m.group(1) if m else "")(re.search(rx, chunk, re.S))
        href = g(r'<a[^>]+href="([^"]+\.pdf)"')
        if not href:
            continue
        out.append({"title": strip_tags(g(r"<h3[^>]*>(.*?)</h3>")), "date": strip_tags(g(r'<p[^>]*about-card-date[^>]*>(.*?)</p>')),
                    "tag": strip_tags(g(r'<span[^>]*class="tag[^"]*"[^>]*>(.*?)</span>')), "href": html.unescape(href)})
    return out


def gstc_path_parts(url):
    """/ar/Decisions/Documents/<collection>/<city>/<circuit>/<file>.pdf (immediate publication has no city)."""
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
    parts = path.split("/Decisions/Documents/", 1)[-1].split("/")
    return parts[:-1], parts[-1]


def gstc_kind(body):
    return "appeal_decision" if "استئناف" in (body or "") else "decision"


def gstc_number(title, fname):
    t = (title or "").translate(AR_DIGITS)
    m = re.search(r"القرار رقم\s*(\d+)", t)
    if m:
        return m.group(1)
    t = re.sub(r"[()\s]", "", t) or os.path.splitext(fname)[0]
    return t


def list_gstc(p, d, refresh):
    items, seen = [], set()
    cols = []
    for page in ["/ar/Decisions/Pages/new_decisions.aspx", "/ar/Decisions/Pages/old_decisions.aspx",
                 "/ar/Decisions/Pages/Decisions-rules.aspx"]:
        raw = cached(p, os.path.join(d, "lists", sha1(page) + ".html"), GSTC + page, refresh).decode("utf-8", "replace")
        for y in re.findall(r'decisions\.aspx\?year=([^"&]+)', raw):
            y = urllib.parse.unquote(html.unescape(y)).strip()
            if y not in cols:
                cols.append(y)
    if "النشر الفوري للقرارات" not in cols:
        cols.insert(0, "النشر الفوري للقرارات")
    log("gstc collections:", cols)
    for col in cols:
        n, before = 1, len(items)
        while n < 3000:
            url = f"{GSTC}/ar/Decisions/Pages/decisions.aspx?year={urllib.parse.quote(col)}&PageIndex={n}&pageSize=100"
            again = refresh and (n == 1 or col.startswith("النشر"))  # the immediate-publication list grows
            raw = cached(p, os.path.join(d, "lists", f"{sha1(col)}-p{n:04d}.html"), url, again).decode("utf-8", "replace")
            cards = gstc_cards(raw)
            new = 0
            for c in cards:
                u = fix_url(urllib.parse.urljoin(GSTC + "/ar/Decisions/Pages/", c["href"]))
                if u in seen:
                    continue
                seen.add(u); new += 1
                folders, fname = gstc_path_parts(u)
                city = folders[1] if len(folders) >= 3 else None
                body = folders[-1] if len(folders) >= 2 else c["tag"]
                book = col.startswith(("مدونة", "أبرز"))  # compendia listed among the years
                items.append({"id": "gstc-" + sha1(u)[:16], "source": "gstc", "kind": "compendium" if book else gstc_kind(c["tag"] or body),
                              # the card date is when the PDF was posted (1434H decisions show 1441H), not the decision date
                              "number": None if book else gstc_number(c["title"], fname), "date_hijri": None, "listed_date_hijri": c["date"] or None,
                              "body": c["tag"] or body, "city": city, "collection": col, "title": c["title"], "url": u})
            if not new:  # past the last page the site repeats the last page
                break
            n += 1
        log(f"gstc {col}: {len(items) - before} decisions")
    # compendia (same card layout, no date)
    raw = cached(p, os.path.join(d, "lists", "decisionsrules.html"), GSTC + "/ar/DocumentsLb/DecisionsRules/Pages/default.aspx", refresh).decode("utf-8", "replace")
    for c in gstc_cards(raw):
        u = fix_url(urllib.parse.urljoin(GSTC, c["href"]))
        if u in seen:
            continue
        seen.add(u)
        items.append({"id": "gstc-" + sha1(u)[:16], "source": "gstc", "kind": "compendium", "number": None,
                      "date_hijri": None, "listed_date_hijri": None, "body": "الأمانة العامة للجان الزكوية والضريبية والجمركية",
                      "city": None, "collection": "مدونة القرارات والمبادئ",
                      "title": c["title"] or urllib.parse.unquote(u.rsplit("/", 1)[-1]), "url": u})
    return items


# ----------------------------------------------------------------------------------------------- CRSD
CRSD_LISTS = {"ResolutionDecisions": ("decision", "لجنة الفصل في منازعات الأوراق المالية"),
              "AppealDecisions": ("appeal_decision", "لجنة الاستئناف في منازعات الأوراق المالية")}
CRSD_PRINCIPLES = ["DocumentingPrinciples", "PublicPrinciples", "CivilPrinciples", "PenaltyPrinciples", "AdministrativePrinciples"]


def crsd_list_url(lst, n, size=15):
    return (f"{CRSD}/ar/_LAYOUTS/15/CRSD.Internet/PortalHandler.ashx?op=LoadItemsPaged&listUrl=/ar/OpenData/{lst}/Documents"
            f"&camelQuery=[]&pageSize={size}&pageNumber={n}&viewName=Archive&lang=ar&calType=hijri&df=dd%20MMMM%20yyyy")


def list_crsd(p, d, refresh):
    items, seen = [], set()
    for lst, (kind, body) in CRSD_LISTS.items():
        n, total, got = 1, None, 0
        while total is None or got < total:
            path = os.path.join(d, "lists", f"{lst}-p{n:04d}.json")
            raw = cached(p, path, crsd_list_url(lst, n), refresh and n <= 3)
            try:
                j = json.loads(raw.decode("utf-8-sig"))
            except ValueError:
                log(f"crsd {lst} page {n}: not JSON, stopping this list"); os.path.exists(path) and os.remove(path); break
            total = j.get("TotalCount") or 0
            rows = j.get("Items") or []
            if not rows:
                break
            for r in rows:
                fn = r.get("LinkFilename") or ""
                u = fix_url(f"{CRSD}/ar/OpenData/{lst}/Documents/{fn}")
                if not fn or u in seen:
                    continue
                seen.add(u)
                items.append({"id": f"crsd-{'a' if kind == 'appeal_decision' else 'r'}-{os.path.splitext(fn)[0]}", "source": "crsd",
                              "kind": kind, "number": os.path.splitext(fn)[0], "date_hijri": r.get("DecisionDate"),
                              "body": body, "city": None, "collection": lst, "title": r.get("Title") or None, "url": u})
            got += len(rows)
            if n % 20 == 0:
                log(f"crsd {lst}: {got}/{total}")
            n += 1
        log(f"crsd {lst}: {got} listed (site says {total})")
    raw = cached(p, os.path.join(d, "lists", "magazines.html"), CRSD + "/ar/OpenData/Magazines/Pages/default.aspx", refresh).decode("utf-8", "replace")
    mags = []
    for m in re.finditer(r'((?:\\u002f|/)ar(?:\\u002f|/)OpenData(?:\\u002f|/)Magazines(?:\\u002f|/)Documents(?:\\u002f|/)[^"<>]+?\.pdf)', raw):
        s = m.group(1)
        try:
            s = json.loads('"' + s + '"')
        except ValueError:
            pass
        u = fix_url(CRSD + s)
        if u not in mags:
            mags.append(u)
    for u in mags:
        t = urllib.parse.unquote(u.rsplit("/", 1)[-1])[:-4]
        items.append({"id": "crsd-m-" + sha1(u)[:12], "source": "crsd", "kind": "bulletin", "number": None, "date_hijri": None,
                      "body": "الأمانة العامة للجان الفصل في منازعات الأوراق المالية", "city": None, "collection": "Magazines",
                      "title": t, "url": u})
    for pg in CRSD_PRINCIPLES:
        u = f"{CRSD}/ar/OpenData/Principles/Pages/{pg}.aspx"
        items.append({"id": "crsd-p-" + pg, "source": "crsd", "kind": "principles", "number": None, "date_hijri": None,
                      "body": "الأمانة العامة للجان الفصل في منازعات الأوراق المالية", "city": None, "collection": "Principles",
                      "title": None, "url": u, "format": "html"})
    return items


# ----------------------------------------------------------------------------------------------- IDC / BFC
IDC_KNOWN = ["/ar-sa/DocLib1/مدونة المبادئ القضائية التأمينية.pdf", "/ar-sa/DocLib1/مدونة السوابق القضائية التأمينية.pdf"]
IDC_BODY = "الأمانة العامة للجان الفصل في المنازعات والمخالفات التأمينية"
BFC_BODY = "الأمانة العامة للجان المنازعات والمخالفات المصرفية والتمويلية"


def list_idc(p, d, refresh):
    urls = [fix_url(IDC + k) for k in IDC_KNOWN]
    raw = cached(p, os.path.join(d, "lists", "decisions.html"), IDC + "/ar-sa/Pages/CommitteesDecisions.aspx", refresh).decode("utf-8", "replace")
    if "قيد النشر" not in raw:
        log("idc: the decisions page no longer says 'under publication'. Check https://idc.gov.sa/ar-sa/Pages/CommitteesDecisions.aspx")
    return [{"id": "idc-" + sha1(u)[:12], "source": "idc", "kind": "compendium", "number": None, "date_hijri": None, "body": IDC_BODY,
             "city": None, "collection": "المبادئ ومدونة السوابق القضائية التأمينية",
             "title": urllib.parse.unquote(u.rsplit("/", 1)[-1])[:-4], "url": u} for u in urls]


def list_bfc(p, d, refresh):
    raw = cached(p, os.path.join(d, "lists", "versions.html"), BFC + "/ar-sa/Pages/VersionsOfSec.aspx", refresh).decode("utf-8", "replace")
    urls = []
    for h in re.findall(r'href="([^"]*VersionsOfSec/[^"]+\.pdf)"', raw):
        u = fix_url(urllib.parse.urljoin(BFC + "/ar-sa/Pages/", h))
        if u not in urls:
            urls.append(u)
    if not urls:
        urls = [fix_url(BFC + "/ar-sa/VersionsOfSec/مدونة المبادىء القضائية في المنازعات المصرفية والتمويلية.pdf")]
    return [{"id": "bfc-" + sha1(u)[:12], "source": "bfc", "kind": "compendium", "number": None, "date_hijri": None, "body": BFC_BODY,
             "city": None, "collection": "إصدارات الأمانة العامة", "title": urllib.parse.unquote(u.rsplit("/", 1)[-1])[:-4], "url": u}
            for u in urls]


LISTERS = {"gstc": list_gstc, "crsd": list_crsd, "idc": list_idc, "bfc": list_bfc}


# ----------------------------------------------------------------------------------------------- text
COMMON = set("في من على إلى أن التي الذي عن أو المادة نظام هذه ذلك بناء ما يلي مع كل وفق رقم تاريخ اللجنة الدائرة "
              "المدعي المدعى عليه القرار الدعوى وحيث لذلك قررت الهيئة الزكاة الضريبة".split())


def ar_score(t):
    w = re.findall(r"[\u0600-\u06FF]+", t)
    return round(sum(x in COMMON for x in w) / len(w), 3) if w else 0.0


def nf(s):
    s = unicodedata.normalize("NFKC", s)
    return "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n") if l.strip())


TEXT_VERSION = 2  # 1 = pdfminer layout text (wrong for Word-made Arabic PDFs: digits and word order reversed)
LTR = re.compile(r"[0-9A-Za-z\u0660-\u0669\u06F0-\u06F9]")
NEUTRAL = re.compile(r"[\s/\\\-.:,%+_#&*'\"=]")
ARABIC_LETTER = re.compile(r"[\u0621-\u064A]")


def fix_ltr_runs(line):
    """Glyphs were read right to left; numbers and Latin are laid out left to right, so their runs come out
    reversed. Reverse each maximal run that starts and ends with an LTR character and holds no Arabic letter."""
    out, i, n = [], 0, len(line)
    while i < n:
        if not LTR.match(line[i]):
            out.append(line[i]); i += 1; continue
        j, last = i, i
        while j < n and (LTR.match(line[j]) or NEUTRAL.match(line[j])):
            if LTR.match(line[j]):
                last = j
            j += 1
        run = line[i:last + 1]
        if re.search(r"[A-Za-z]", run):  # Latin joins the whole run into one left-to-right unit
            out.append(run[::-1])
        else:  # in Arabic text, numbers separated by spaces stay separate units in reading order
            out.append(re.sub(r"\S+", lambda m: m.group(0)[::-1], run))
        i = last + 1
    return "".join(out)


def fix_kashida(t):
    # Word maps the kashida (tatweel) glyph to «ت»: «الاستتتتئنافية», «هتتتت»
    t = re.sub(r"هت{2,}(?![\u0621-\u064A])", "هـ", t)
    return re.sub(r"ت{3,}", "ت", t)


def page_lines(chars):
    """chars: (x0, x1, y_center, size, text). Group into lines by baseline, each line read right to left."""
    lines = []
    for c in sorted(chars, key=lambda c: -c[2]):
        if lines and abs(lines[-1]["y"] - c[2]) <= 0.45 * max(lines[-1]["size"], c[3]):
            lines[-1]["chars"].append(c)
        else:
            lines.append({"y": c[2], "size": c[3], "chars": [c]})
    out = []
    for ln in lines:
        cs = sorted(ln["chars"], key=lambda c: -(c[0] + c[1]) / 2)
        buf, prev = [], None
        for c in cs:
            if prev is not None and prev[0] - c[1] > 0.25 * max(prev[3], c[3]) and buf and not buf[-1].isspace() and not c[4].isspace():
                buf.append(" ")
            buf.append(c[4]); prev = c
        t = re.sub(r"[ \t\u00a0]+", " ", "".join(buf)).strip()
        if t:
            out.append(fix_kashida(fix_ltr_runs(t)))
    return out


BIDI = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def find_pdftotext():
    """poppler's pdftotext: on PATH, or the copy that ships with Git for Windows."""
    import shutil
    for c in (shutil.which("pdftotext"), r"C:\Program Files\Git\mingw64\bin\pdftotext.exe",
              r"C:\Program Files\Git\usr\bin\pdftotext.exe"):
        if c and os.path.exists(c):
            return c
    return None


PDFTOTEXT = find_pdftotext()


def pdf_text_poppler(path):
    """pdftotext applies the bidi algorithm: Arabic words, lam-alef, numbers and dates come out in reading
    order (checked on a real GSTC PDF). Bidi control marks are removed."""
    if not PDFTOTEXT:
        return None
    try:
        r = subprocess.run([PDFTOTEXT, "-q", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=180)
    except Exception as e:
        log("pdftotext failed:", type(e).__name__, str(e)[:100])
        return None
    if r.returncode != 0:
        return None
    pages = [nf(BIDI.sub("", pg)) for pg in r.stdout.decode("utf-8", "replace").split("\f")]
    while pages and not pages[-1]:
        pages.pop()
    return pages


def pdf_text(path):
    """Text layer of a PDF (pages joined by form feed): pdftotext when installed, else pdfminer read glyph by
    glyph (lines by baseline, right to left, LTR runs restored). Returns (text, method, quality, pages)."""
    pages = pdf_text_poppler(path)
    if pages and len(re.sub(r"\s", "", "".join(pages))) >= 200:
        text = fix_kashida("\f".join(pages))
        return text, "pdftotext", ar_score(text), len(pages)
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LTChar, LTContainer
    except ImportError:
        return None, "none", None, None

    def walk(o, acc):
        if isinstance(o, LTChar):
            t = unicodedata.normalize("NFKC", o.get_text())
            if t:
                acc.append((o.x0, o.x1, (o.y0 + o.y1) / 2, o.size or (o.y1 - o.y0), t))
        elif isinstance(o, LTContainer):
            for x in o:
                walk(x, acc)

    pages = []
    try:
        for page in extract_pages(path, laparams=None):
            acc = []
            walk(page, acc)
            pages.append("\n".join(page_lines(acc)))
    except Exception as e:
        log("pdfminer failed:", type(e).__name__, str(e)[:100])
        return None, "none", None, None
    while pages and not pages[-1]:
        pages.pop()
    text = "\f".join(pages)
    return text, "pdfminer_glyphs", ar_score(text), len(pages)


def html_text(raw):
    s = raw.decode("utf-8", "replace")
    m = re.search(r"(?is)<main\b.*?</main>", s)
    return strip_tags(m.group(0) if m else s)


# ----------------------------------------------------------------------------------------------- fetch
def read_jsonl(f):
    """Records of a JSONL file. A line cut off by a crash or power loss is skipped (and the file is ended
    with a newline so the next append starts on its own line)."""
    if not os.path.exists(f):
        return []
    with open(f, "rb") as fh:
        data = fh.read()
    if data and not data.endswith(b"\n"):
        with open(f, "ab") as fh:
            fh.write(b"\n")
    out = []
    for line in data.decode("utf-8", "replace").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                log("skipping a broken line in", os.path.basename(f))
    return out


def load_items(d):
    return read_jsonl(os.path.join(d, "items.jsonl"))


def save_items(d, items):
    f = os.path.join(d, "items.jsonl")
    with open(f + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        for it in items:
            fh.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(f + ".tmp", f)


def load_index(d):
    """Saved documents, in the order they were fetched (that order fixes the shards)."""
    done = {}
    for r in read_jsonl(os.path.join(d, "index.jsonl")):
        if r.get("status") == 200 and r["id"] not in done:
            done[r["id"]] = r
    return done


def file_path(d, it):
    h = sha1(it["url"])
    return os.path.join(d, "html", h + ".html") if it.get("format") == "html" else os.path.join(d, "pdf", h + ".pdf")


def make_text(d, it):
    """Take the text of a saved file and write <d>/text/<sha1>.json (also used to redo old extractions)."""
    f = file_path(d, it)
    if it.get("format") == "html":
        t = {"text": html_text(open(f, "rb").read()), "text_method": "html", "text_quality": None, "pages": None}
    else:
        text, method, q, pages = pdf_text(f)
        t = {"text": text, "text_method": method, "text_quality": q, "pages": pages}
    t["needs_ocr"] = t["text_method"] == "none" or not t["text"] or (
        t["text_method"] not in ("html", "none") and (len(re.sub(r"\s", "", t["text"])) < 200 or (t["text_quality"] or 0) < 0.03))
    t["text_version"] = TEXT_VERSION
    tf = os.path.join(d, "text", sha1(it["url"]) + ".json")
    with open(tf + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(t, fh, ensure_ascii=False)
    os.replace(tf + ".tmp", tf)
    return t


def retext_old(d, items, done):
    """Redo the text of files saved by an older version of this script (no download needed)."""
    old = []
    for it in items:
        if it["id"] in done:
            try:
                v = json.load(open(os.path.join(d, "text", sha1(it["url"]) + ".json"), encoding="utf-8")).get("text_version", 1)
            except (OSError, ValueError):
                v = 0
            if v < TEXT_VERSION and os.path.exists(file_path(d, it)):
                old.append(it)
    if not old:
        return 0
    log(f"{items[0]['source']}: redoing the text of {len(old)} saved files (no download)")
    for k, it in enumerate(old, 1):
        done[it["id"]]["needs_ocr"] = make_text(d, it)["needs_ocr"]
        if k % 500 == 0:
            log(f"  text redone {k}/{len(old)}")
    return len(old)


def fetch_files(p, d, items, done, after_each, limit_left):
    for sub in ("pdf", "text", "html"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    todo = [it for it in items if it["id"] not in done]
    log(f"{items[0]['source'] if items else ''}: {len(done)} saved, {len(todo)} to go of {len(items)}")
    for k, it in enumerate(todo, 1):
        if limit_left is not None and limit_left[0] <= 0:
            raise KeyboardInterrupt
        is_html = it.get("format") == "html"
        code, raw = p.get(it["url"])
        rec = {"id": it["id"], "url": it["url"], "status": code, "fetched_at": now()}
        if code == 200 and not is_html and not raw.startswith(b"%PDF"):
            rec["status"] = "not_pdf"
            log(f"not a PDF: {it['url'][:120]}")
        elif code == 200:
            rec["sha256"] = hashlib.sha256(raw).hexdigest()
            rec["bytes"] = len(raw)
            f = file_path(d, it)
            open(f + ".tmp", "wb").write(raw); os.replace(f + ".tmp", f)
            t = make_text(d, it)
            rec["needs_ocr"] = t["needs_ocr"]
        with open(os.path.join(d, "index.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if rec["status"] == 200:
            done[it["id"]] = rec
        if limit_left is not None:
            limit_left[0] -= 1
        if k % 50 == 0:
            log(f"{it['source']} files {len(done)}/{len(items)}")
        after_each(len(done))


# ----------------------------------------------------------------------------------------------- push
def git(repo, *args, check=True):
    r = None
    for attempt in range(6):
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 or not check:
            return r
        if "index.lock" in r.stderr:
            time.sleep(10 * (attempt + 1)); continue
        return r
    return r


# «ضد القرار الابتدائي رقم (1270/3) لعام 1443هـ، الصادر عن اللجنة…», «قرار رقم (VJ-2021-123) الصادر من الدائرة…»
APPEAL_OF = re.compile(r"(?:القرار|قرار)\s+(?:الابتدائي\s+)?(?:رقم\s*)?[(:]?\s*([A-Za-z]{0,4}-?[0-9]{1,7}(?:\s*[/-]\s*[0-9A-Za-z]{1,6}){0,3})\s*\)?"
                       r"[^\n]{0,40}?(?:الصادر|الصادرة)\s+(?:من|عن)")
GREG = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d\d|19\d\d)\s*م")
GREG_YMD = re.compile(r"\b(20\d\d|19\d\d)\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})\s*م")  # GSTC: 2023/11/08م


def record(it, rec, d):
    t = json.load(open(os.path.join(d, "text", sha1(it["url"]) + ".json"), encoding="utf-8"))
    text = t.get("text") or ""
    head = text[:4000].translate(AR_DIGITS)
    out = {k: it.get(k) for k in ("id", "source", "kind", "number", "date_hijri", "listed_date_hijri", "body", "city", "collection", "title", "url")}
    out["date_gregorian"] = None
    if it["kind"] in ("decision", "appeal_decision"):
        g, y = GREG.search(head), GREG_YMD.search(head)
        if g and (not y or g.start() < y.start()):
            out["date_gregorian"] = f"{g.group(3)}-{int(g.group(2)):02d}-{int(g.group(1)):02d}"
        elif y:
            out["date_gregorian"] = f"{y.group(1)}-{int(y.group(2)):02d}-{int(y.group(3)):02d}"
    a = APPEAL_OF.search(head) if it["kind"] == "appeal_decision" else None
    out["appeal_of"] = re.sub(r"\s", "", a.group(1)) if a else None
    out.update({"pdf_sha256": rec.get("sha256") if it.get("format") != "html" else None,
                "html_sha256": rec.get("sha256") if it.get("format") == "html" else None,
                "pages": t.get("pages"), "text": text, "text_method": t.get("text_method"),
                "text_quality": t.get("text_quality"), "needs_ocr": t.get("needs_ocr"),
                "text_version": t.get("text_version", 1), "fetched_at": rec.get("fetched_at")})
    return out


def package(src, d, repo, shard, items, done, final):
    dest = os.path.join(repo, "raw", "committees", src)
    os.makedirs(os.path.join(dest, "shards"), exist_ok=True)
    # Fetch order, not list order: a document fetched late (second pass, or a later --refresh-lists)
    # goes to the end instead of shifting every later shard. Complete shards never change.
    by_id = {it["id"]: it for it in items}
    order = [by_id[i] for i in done if i in by_id]
    full = len(order) // shard
    last = full + (1 if final and len(order) % shard else 0)
    for s in range(last):
        f = os.path.join(dest, "shards", f"docs-{s:04d}.jsonl.gz")
        chunk = order[s * shard:(s + 1) * shard]
        if os.path.exists(f) and s < full:
            with gzip.open(f, "rt", encoding="utf-8") as g:
                lines = g.readlines()
            if len(lines) == len(chunk) and json.loads(lines[0]).get("text_version") == TEXT_VERSION:
                continue
        with gzip.open(f + ".tmp", "wt", encoding="utf-8", newline="\n", compresslevel=9) as g:
            for it in chunk:
                g.write(json.dumps(record(it, done[it["id"]], d), ensure_ascii=False) + "\n")
        os.replace(f + ".tmp", f)
    with gzip.open(os.path.join(dest, "list.jsonl.gz"), "wt", encoding="utf-8", newline="\n") as g:
        for it in items:
            g.write(json.dumps(it, ensure_ascii=False) + "\n")
    kinds = {}
    for it in items:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    prog = {"source": src, "listed": len(items), "listed_by_kind": kinds, "fetched": len(order),
            "needs_ocr": sum(1 for it in order if done[it["id"]].get("needs_ocr")),
            "shard_size": shard, "shards": last, "updated": now()}
    open(os.path.join(dest, "progress.json"), "w", encoding="utf-8", newline="\n").write(json.dumps(prog, ensure_ascii=False, indent=1))
    return len(order), len(items)


def push(repo, branch, msg):
    me = os.path.abspath(__file__)
    sd = os.path.join(repo, "raw", "committees", "_scripts"); os.makedirs(sd, exist_ok=True)
    open(os.path.join(sd, os.path.basename(me)), "wb").write(open(me, "rb").read())
    rel = "raw/committees"
    git(repo, "add", "--", rel)
    if not git(repo, "diff", "--cached", "--quiet", "--", rel, check=False).returncode:
        log("push: nothing new"); return
    r = git(repo, "commit", "-q", "-m", msg, "-m", "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>", "--", rel)
    if r.returncode:
        log("commit failed:", r.stderr.strip()[:300]); return
    for i in range(1, 6):
        r = git(repo, "push", "-q", "origin", f"HEAD:{branch}")
        if r.returncode == 0:
            log("pushed:", msg); return
        log("push failed, merging remote and retrying:", r.stderr.strip()[:200])
        git(repo, "fetch", "-q", "origin", branch); git(repo, "merge", "-q", "--no-edit", "FETCH_HEAD")
        time.sleep(15 * i)
    log("push still failing (no internet?). The commit is kept; the next push carries it.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"D:\qarina\data\saudi-laws\committees")
    ap.add_argument("--repo", default=r"D:\saudi-laws-data")
    ap.add_argument("--branch", default="data/boe-all")
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--delay", type=float, default=3.0, help="seconds between requests (jitter +30%%)")
    ap.add_argument("--shard", type=int, default=500)
    ap.add_argument("--limit", type=int, default=0, help="stop after this many new files in total (test run)")
    ap.add_argument("--refresh-lists", action="store_true")
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--push-only", action="store_true")
    a = ap.parse_args()
    srcs = [s.strip() for s in a.sources.split(",") if s.strip()]
    bad = [s for s in srcs if s not in LISTERS]
    if bad:
        sys.exit(f"unknown source(s): {bad}; choose from {SOURCES}")
    try:
        import pdfminer  # noqa: F401
    except ImportError:
        if not PDFTOTEXT:
            log("Neither pdftotext nor pdfminer.six found: PDFs are saved but no text is taken. Run: python -m pip install pdfminer.six")
    log("text reader:", PDFTOTEXT or "pdfminer (pdftotext not found; Git for Windows ships it)")
    p = Polite(a.delay)
    limit_left = [a.limit] if a.limit else None
    summary = []
    try:
        for src in srcs:
            d = os.path.join(a.out, src)
            os.makedirs(d, exist_ok=True)
            items = load_items(d)
            if not a.push_only and (not items or a.refresh_lists):
                try:
                    fresh = LISTERS[src](p, d, a.refresh_lists)
                except Refused as e:
                    log(f"{src}: refused while listing ({e}). Skipping this source; run again later."); continue
                old = {it["id"] for it in items}  # keep the old order so complete shards never change
                items = items + [it for it in fresh if it["id"] not in old]
                save_items(d, items)
                log(f"{src}: {len(items)} documents listed")
            done = load_index(d)
            if not a.list_only and retext_old(d, items, done) and not a.no_push and not a.push_only:
                f, t = package(src, d, a.repo, a.shard, items, done, final=False)
                push(a.repo, a.branch, f"Committee decisions ({src}): text redone (v{TEXT_VERSION}) for {f} of {t}")
            if a.push_only or a.list_only:
                if a.push_only and items:
                    summary.append((src,) + package(src, d, a.repo, a.shard, items, done, final=True))
                continue
            pushed_at = len(done) // a.shard

            def after_each(n, src=src, d=d, items=items, done=done):
                nonlocal pushed_at
                if not a.no_push and n // a.shard > pushed_at:
                    pushed_at = n // a.shard
                    f, t = package(src, d, a.repo, a.shard, items, done, final=False)
                    push(a.repo, a.branch, f"Committee decisions ({src}): {f} of {t} fetched")

            try:
                fetch_files(p, d, items, done, after_each, limit_left)
                if len(done) < len(items):
                    fetch_files(p, d, items, done, after_each, limit_left)
            except Refused as e:
                log(f"{src}: refused 5 times in a row ({e}). Moving on; run again later.")
            summary.append((src,) + package(src, d, a.repo, a.shard, items, done, final=True) if not a.no_push else (src, len(done), len(items)))
    except KeyboardInterrupt:
        log("stopped; run the same command again to continue")
        if not a.no_push:
            for src in srcs:
                d = os.path.join(a.out, src)
                items = load_items(d)
                if items:
                    summary.append((src,) + package(src, d, a.repo, a.shard, items, load_index(d), final=True))
    if summary and not a.no_push and not a.list_only:
        push(a.repo, a.branch, "Committee decisions: " + ", ".join(f"{s} {f}/{t}" for s, f, t in summary))
    for s, f, t in summary:
        log(f"{s}: {f} of {t} fetched")


if __name__ == "__main__":
    main()
