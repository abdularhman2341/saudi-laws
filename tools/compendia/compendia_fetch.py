r"""Fetch Saudi judgment compendia that are not on the MoJ judgments portal, without downloading
anything that is already on this computer.

Sources (checked 2026-12-08 from the user's laptop; government sites refuse cloud IPs):
  bog      : Board of Grievances (ديوان المظالم) judicial blogs, one PDF per judgment with its case number,
             first-instance and audit judgment numbers and session date. Listed through the site's own
             BOGBlogHandler.ashx (LoadSubLevel for folders, LoadItems for files). Criminal sections first.
             The "المجموعة كاملة (PDF)" folders repeat the same judgments as whole books and are skipped,
             unless a year has nothing else (1446). Census 2026-12-08: 9,259 judgments, 936 of them criminal.
  labor    : مدونة المبادئ والقرارات العمالية 1431 and 1432 (Ministry of Labour, الهيئة العليا لتسوية الخلافات
             العمالية): principles volume + 4 decision volumes each. Official site labordisputes.gov.sa is gone;
             these are public Google Drive re-uploads.
  moj      : مدونة الأحكام القضائية, editions 1-3 (MoJ, before the 1434/1435 collections). Old fonts: text needs OCR.
  supreme  : المبادئ والقرارات (Supreme Court, 2,323 principles 1391-1437H) and companion books, public Google Drive.
The MoJ 1434 and 1435 collections are only LOCATED on disk (the user has them), never downloaded.

Step 1, inventory: walks C:\ and D:\ (or --roots) for PDF files, skipping system and program folders,
and writes <out>/_inventory.json: every PDF that looks like a judgments/principles book, and where the
1434/1435 MoJ volumes are. A target is "already on disk" when a local PDF has the same byte size (MoJ links, whose sizes are known)
or the same file name (BOG judgments, whose names are their full titles); it is then recorded with its local path and not
downloaded. After any download, a local PDF of the same size and sha256 also counts: the new copy is
deleted and the local path recorded, so nothing is kept twice.

Step 2, download: every target that is not on disk goes to <out>/<source>/..., one line per file in
<out>/manifest.jsonl (url, path, bytes, sha256, metadata, status). Resumable: run it again and it skips
what is done. Stops if the output drive has less than --min-free-gb free.

Usage (PowerShell):
  $env:PYTHONIOENCODING="utf-8"
  python D:\qarina\tools\compendia\compendia_fetch.py --inventory-only     # only search C: and D:, no download
  python D:\qarina\tools\compendia\compendia_fetch.py                      # inventory, then download all
  python D:\qarina\tools\compendia\compendia_fetch.py --sources labor,moj,supreme
  python D:\qarina\tools\compendia\compendia_fetch.py --sources bog --bog-only-criminal
"""
import argparse, hashlib, html, json, os, random, re, shutil, sys, time, unicodedata
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BOG = "https://www.bog.gov.sa"
BOG_HANDLER = BOG + "/_LAYOUTS/15/BOG/handlers/BOGBlogHandler.ashx"
BOG_LIB, BOG_CT, BOG_VIEW = "المستندات", "مجلد ديوان المظالم", "كافة المستندات"
BOG_SKIP_FOLDERS = ("المجموعة كاملة",)
# Blog sites under /knowledge-center/JudicialBlogs/ (checked 2026-12-08). Criminal ones first.
BOG_SITES = ["1402-1427", "Blog1427", "Blog1428", "1429", "1430", "1431", "1432", "1433", "1434", "1435",
             "AA1402-1426", "A1402-1436", "1402", "1408-1423", "1424-1427", "1440", "1441", "1442", "1443",
             "1444", "1445", "1446", "intellectual-property", "admin-court-principles-penalties"]

MOJ_DOCS = "https://www.moj.gov.sa/ar-sa/ministry/versions/Documents/"
MOJ = [("moj", "mudawana-1.pdf", MOJ_DOCS + "46.pdf", "مدونة الأحكام القضائية - الإصدار الأول", 1439345),
       ("moj", "mudawana-2.pdf", MOJ_DOCS + "48.pdf", "مدونة الأحكام القضائية - الإصدار الثاني", 1317342),
       ("moj", "mudawana-3.pdf", MOJ_DOCS + "50.pdf", "مدونة الأحكام القضائية - الإصدار الثالث", 1026447)]

DRIVE = [  # (source, file name, drive id, name on Drive, title)
    ("labor", "1431-principles.pdf", "1lFKYoHmNvZzGX2k7ZsSyId3MMYzZR4gB", "مجلد المبادئ - 31.pdf", "مدونة المبادئ والقرارات العمالية 1431 - مجلد المبادئ"),
    ("labor", "1431-vol1.pdf", "1np1_8D7OC-eosU9sxNmtU_pNHRhH8IGp", "المجلد-الأول-31 (1).pdf", "مدونة المبادئ والقرارات العمالية 1431 - المجلد الأول"),
    ("labor", "1431-vol2.pdf", "1TTbjEHV7RAhxmO8e8VuFEk6S6eh9jAo6", "المجلد-الثاني-31.pdf", "مدونة المبادئ والقرارات العمالية 1431 - المجلد الثاني"),
    ("labor", "1431-vol3.pdf", "1mqnlgbuP31W5_AsDzEwc2HpolsPCz-l6", "المجلد-الثالث-31.pdf", "مدونة المبادئ والقرارات العمالية 1431 - المجلد الثالث"),
    ("labor", "1431-vol4.pdf", "1h3be8JRTcDYInMWJ4itChyxOaHoEvCDt", "المجلد-الرابع-31.pdf", "مدونة المبادئ والقرارات العمالية 1431 - المجلد الرابع"),
    ("labor", "1432-principles.pdf", "1G6XXzXzL0h3w4rKFJTkEnDhCBWsg-MTU", "مبادئ - 32.pdf", "مدونة المبادئ والقرارات العمالية 1432 - مجلد المبادئ"),
    ("labor", "1432-vol1.pdf", "1kR46lKttgpYTd_hS58nVMTtR0XX8EBGe", "المجلد الأول-32.pdf", "مدونة المبادئ والقرارات العمالية 1432 - المجلد الأول"),
    ("labor", "1432-vol2.pdf", "1xF4UwnDrULcSFdGvA1uxoZFvPNLHi6uQ", "المجلد الثاني32.pdf", "مدونة المبادئ والقرارات العمالية 1432 - المجلد الثاني"),
    ("labor", "1432-vol3.pdf", "1j0daceqBa-0etXgST1lHGuoTuzTeOPTp", "المجلد-الثالث32.pdf", "مدونة المبادئ والقرارات العمالية 1432 - المجلد الثالث"),
    ("labor", "1432-vol4.pdf", "1jgHE2l198NmWdlluGjXUkvftkiwGbEpw", "المجلد-الرابع-32.pdf", "مدونة المبادئ والقرارات العمالية 1432 - المجلد الرابع"),
    ("labor", "1432-principles-b.pdf", "1ApyTdcibliF315xctc_AkrkdiOAJHZ1k", "مدونة المبادئ العمالية 1432.pdf", "مدونة المبادئ العمالية 1432 (نسخة ثانية)"),
    ("labor", "labor-clearance-principles.pdf", "1-LJb1ci1yt5h2LxqFGeKnfnGljrFTC_j", "المبادئ والقرارات الخاصة بالمخالصة العمالية.pdf", "المبادئ والقرارات الخاصة بالمخالصة العمالية"),
    ("supreme", "supreme-principles.pdf", "1FFo2Mtsk2PnloUY_lJjFPAC-3m2GTGJF", "المبادئ والقرارات المحكمة العليا.pdf", "المبادئ والقرارات - المحكمة العليا"),
    ("supreme", "commercial-principles-ibn-uthaymeen.pdf", "16c9V4qsQo2kcljtATMxgt3BumZUn8-Q1", "المبادئ التجارية المستخلصة من أحكام المحكمة العليا - ابن عثيمين.pdf", "المبادئ التجارية المستخلصة من أحكام المحكمة العليا - ابن عثيمين"),
    ("supreme", "admin-supreme-principles-vol1.pdf", "1FzyLLXjvc-QwkaEgIx7X_nQ_FnNPFvYk", "مبادئ المحكمة الادارية العليا - المجلد الأول.pdf", "مبادئ المحكمة الإدارية العليا - المجلد الأول"),
    ("supreme", "admin-supreme-principles-vol2.pdf", "1uwadoyke5K9KkOfP889-dQNIQC8XM9m-", "مبادئ المحكمة الادارية العليا - المجلد الثاني.pdf", "مبادئ المحكمة الإدارية العليا - المجلد الثاني"),
]

# Byte sizes of the MoJ 1434 (30 vols) and 1435 (14 vols) collections, to find the user's copies.
MOJ_1434 = [5322782, 2884693, 5898258, 4858612, 3988656, 4364841, 2681939, 3518655, 3696508, 3781511, 4662269,
            4104368, 2894539, 4476366, 4853226, 4673339, 3563724, 3123094, 2478577, 2478112, 2449134, 3538771,
            4057284, 8366296, 4701062, 2868672, 4269148, 4354201, 29140843, 1622433]
MOJ_1435 = [12957138, 8704396, 8054861, 8543591, 7446483, 7324563, 7479291, 8503998, 9115611, 9576314, 10639850,
            10451495, 11072928, 5387663]

SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "system volume information",
             "appdata", "node_modules", ".git", "__pycache__", "msocache", "recovery", "perflogs", "$windows.~bt",
             "$windows.~ws", "windowsapps", ".venv", "venv", "site-packages"}
BOOK_WORDS = ["حكام", "مبادئ", "مبادىء", "مدونة", "قرارات", "قضائي", "سوابق", "ahkam", "judg", "mudaw", "principle"]


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(s):
    s = unicodedata.normalize("NFC", s or "").lower()
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def quote_url(u):
    p = urllib.parse.urlsplit(u)
    path = urllib.parse.quote(urllib.parse.unquote(p.path), safe="/()-_.~!*'")
    return urllib.parse.urlunsplit((p.scheme, p.netloc, path, p.query, ""))


class Net:
    def __init__(self, delay, tries=8):
        self.delay, self.last, self.tries = delay, 0.0, tries

    def get(self, url, stream_to=None, referer=None):
        """GET with polite spacing and retries. Returns (status, bytes or None, headers)."""
        wait = 20
        for attempt in range(self.tries):
            gap = self.delay + random.uniform(0, self.delay * 0.3) - (time.time() - self.last)
            if gap > 0:
                time.sleep(gap)
            self.last = time.time()
            h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ar,en;q=0.8"}
            if referer:
                h["Referer"] = referer
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=180) as r:
                    if stream_to:
                        tmp = stream_to + ".part"
                        with open(tmp, "wb") as f:
                            shutil.copyfileobj(r, f, 1 << 20)
                        return r.status, None, dict(r.headers)
                    return r.status, r.read(), dict(r.headers)
            except urllib.error.HTTPError as e:
                if e.code in (400, 401, 403, 404, 410):
                    return e.code, b"", {}
                log(f"HTTP {e.code}, retry in {wait}s")
            except Exception as e:
                log("network error:", type(e).__name__, str(e)[:120], f"retry in {wait}s")
            time.sleep(wait)
            wait = min(wait * 2, 600)
        return 0, b"", {}


# ---------------- inventory ----------------

def scan(roots, out):
    """Every PDF under roots (skipping system/program folders) as {size: [paths]}; plus a list of book-like ones."""
    by_size, by_name, books, n = {}, {}, [], 0
    out_abs = os.path.abspath(out).lower()
    for root in roots:
        if not os.path.exists(root):
            log("skip missing root", root)
            continue
        log("scanning", root)
        stack = [root]
        while stack:
            d = stack.pop()
            try:
                it = os.scandir(d)
            except OSError:
                continue
            with it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name.lower() not in SKIP_DIRS and not e.name.startswith("$"):
                                stack.append(e.path)
                        elif e.name.lower().endswith(".pdf"):
                            if os.path.abspath(e.path).lower().startswith(out_abs):
                                continue  # our own downloads are tracked by the manifest
                            st = e.stat(follow_symlinks=False)
                            by_size.setdefault(st.st_size, []).append(e.path)
                            by_name.setdefault(norm(e.name), []).append(e.path)
                            n += 1
                            low = norm(e.path)
                            if any(w in low for w in BOOK_WORDS):
                                books.append({"path": e.path, "bytes": st.st_size})
                    except OSError:
                        continue
    log(f"found {n} PDF files, {len(books)} look like judgments/principles books")
    return by_size, by_name, books


def inventory(args):
    by_size, by_name, books = scan(args.roots, args.out)
    moj = {"1434": {}, "1435": {}}
    for year, sizes in (("1434", MOJ_1434), ("1435", MOJ_1435)):
        for i, s in enumerate(sizes, 1):
            if s in by_size:
                moj[year][str(i)] = by_size[s]
    inv = {"scanned_at": now(), "roots": args.roots, "pdf_count": sum(len(v) for v in by_size.values()),
           "moj_1434_found": f"{len(moj['1434'])}/30", "moj_1435_found": f"{len(moj['1435'])}/14",
           "moj_collections": moj, "book_like_pdfs": sorted(books, key=lambda b: b["path"])}
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "_inventory.json"), "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False, indent=1)
    log(f"MoJ 1434 on disk: {inv['moj_1434_found']}, 1435: {inv['moj_1435_found']}; "
        f"report: {os.path.join(args.out, '_inventory.json')}")
    return by_size, by_name


def on_disk(disk, size, name=None):
    """Local copy of a target: same byte size when the size is known, else the same file name."""
    by_size, by_name = disk
    if size:
        for p in by_size.get(size, []):
            if name is None or norm(os.path.basename(p)) == norm(name):
                return p
        return None
    if name:
        hits = by_name.get(norm(name), [])
        return hits[0] if hits else None
    return None


def same_local(disk, nbytes, digest):
    """A PDF already on disk with exactly these bytes."""
    for p in disk[0].get(nbytes, []):
        try:
            if sha256_file(p) == digest:
                return p
        except OSError:
            continue
    return None


# ---------------- manifest ----------------

def load_manifest(out):
    done = {}
    path = os.path.join(out, "manifest.jsonl")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("status") in ("downloaded", "on_disk"):
                done[r["url"]] = r
    return done


def record(out, rec):
    with open(os.path.join(out, "manifest.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def free_gb(path):
    return shutil.disk_usage(os.path.splitdrive(os.path.abspath(path))[0] + os.sep).free / 1e9


def fetch_one(net, args, done, disk, seen_sha, src, url, dest, meta, size=None, name_match=None, referer=None):
    if url in done:
        return
    local = on_disk(disk, size, name_match)
    if local:
        record(args.out, {"source": src, "url": url, "status": "on_disk", "path": local, "bytes": size, "meta": meta, "at": now()})
        log("already on disk:", local)
        return
    if free_gb(args.out) < args.min_free_gb:
        log(f"less than {args.min_free_gb} GB free on the output drive; stopping")
        sys.exit(2)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    code, _, headers = net.get(url, stream_to=dest, referer=referer)
    tmp = dest + ".part"
    ok = code == 200 and os.path.exists(tmp)
    if ok:
        with open(tmp, "rb") as f:
            ok = f.read(5) == b"%PDF-"
    if not ok:
        if os.path.exists(tmp):
            os.remove(tmp)
        record(args.out, {"source": src, "url": url, "status": f"failed {code}", "meta": meta, "at": now()})
        log("FAILED", code, url)
        return
    digest = sha256_file(tmp)
    nbytes = os.path.getsize(tmp)
    if digest in seen_sha:  # same file under another link (e.g. two uploads of one volume)
        os.remove(tmp)
        record(args.out, {"source": src, "url": url, "status": "on_disk", "path": seen_sha[digest], "bytes": nbytes,
                          "sha256": digest, "meta": meta, "at": now(), "note": "duplicate of another download"})
        log("duplicate of", seen_sha[digest])
        return
    local = same_local(disk, nbytes, digest)
    if local:  # it was on disk under another name
        os.remove(tmp)
        record(args.out, {"source": src, "url": url, "status": "on_disk", "path": local, "bytes": nbytes,
                          "sha256": digest, "meta": meta, "at": now(), "note": "same bytes found on disk after download"})
        log("same file already on disk:", local)
        return
    os.replace(tmp, dest)
    seen_sha[digest] = dest
    record(args.out, {"source": src, "url": url, "status": "downloaded", "path": dest, "bytes": nbytes,
                      "sha256": digest, "meta": meta, "at": now()})
    log(f"saved {nbytes // 1024} KB", dest)


# ---------------- BOG listing ----------------

def bog_xml(net, op, site, parent):
    q = {"op": op, "siteUrl": site, "parent": parent, "libname": BOG_LIB}
    if op == "LoadSubLevel":
        q["contentType"] = BOG_CT
    else:
        q.update({"rowLimit": "5000", "viewName": BOG_VIEW, "folderContentType": BOG_CT})
    url = BOG_HANDLER + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)
    code, raw, _ = net.get(url, referer=BOG + site + "/Pages/default.aspx")
    if code != 200 or not raw:
        return []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    return [dict(e.attrib) for e in root.iter("Item")]


def bog_list(net, args):
    """All judgment files of every blog site, cached in <out>/bog/_list.jsonl."""
    cache = os.path.join(args.out, "bog", "_list.jsonl")
    if os.path.exists(cache) and not args.refresh_lists:
        return [json.loads(l) for l in open(cache, encoding="utf-8")]
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    rows = []

    def walk(site, folder, depth, skip=True):
        for it in bog_xml(net, "LoadItems", site, folder):
            leaf = it.get("FileLeafRef", "")
            if leaf.lower().endswith(".pdf"):
                rows.append({"site": site, "folder": folder, "file": leaf, "url": quote_url(BOG + folder + "/" + leaf),
                             "meta": {k: v.strip() for k, v in it.items() if k in (
                                 "Title", "ID", "BOG_BlogCaseNo", "Bog_BlogElementaryJudgmentNo",
                                 "Bog_BlogAuditJudgmentNo", "BOG_BlogSessionDate", "Modified")}})
        if depth > 8:
            return
        for sub in bog_xml(net, "LoadSubLevel", site, folder):
            name = sub.get("FileLeafRef", "")
            if name and not (skip and name.startswith(BOG_SKIP_FOLDERS)):
                walk(site, folder + "/" + name, depth + 1, skip)

    for s in BOG_SITES:
        site = "/knowledge-center/JudicialBlogs/" + s
        before = len(rows)
        walk(site, site + "/Documents", 0)
        if len(rows) == before:  # some years (e.g. 1446) publish only the whole book
            walk(site, site + "/Documents", 0, skip=False)
        log(f"bog {s}: {len(rows) - before} judgments")
    with open(cache, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def is_criminal(r):
    return "الجزائية" in r["folder"] or "جزائي" in r["folder"]


def safe(s):
    return re.sub(r'[<>:"/\\|?*\u0000-\u001f]', "_", s).strip(" .")[:150]


# ---------------- main ----------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=r"D:\qarina\data\saudi-laws\compendia")
    ap.add_argument("--roots", default="C:\\,D:\\", help="comma-separated drives/folders to search first")
    ap.add_argument("--sources", default="labor,moj,supreme,bog")
    ap.add_argument("--inventory-only", action="store_true")
    ap.add_argument("--bog-only-criminal", action="store_true")
    ap.add_argument("--refresh-lists", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="at most this many downloads per source (test run)")
    ap.add_argument("--delay", type=float, default=2.0)
    ap.add_argument("--tries", type=int, default=8, help="attempts per request before giving up on it")
    ap.add_argument("--min-free-gb", type=float, default=10.0)
    args = ap.parse_args()
    args.roots = [r.strip() for r in args.roots.split(",") if r.strip()]
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]

    disk = inventory(args)
    if args.inventory_only:
        return
    net = Net(args.delay, args.tries)
    done = load_manifest(args.out)
    seen_sha = {r["sha256"]: r["path"] for r in done.values() if r.get("sha256") and r["status"] == "downloaded"}

    for src in [s for s in ("labor", "moj", "supreme") if s in sources]:
        items = [m for m in MOJ if m[0] == src] + [d for d in DRIVE if d[0] == src]
        for n, it in enumerate(items):
            if args.limit and n >= args.limit:
                break
            if it in MOJ:  # direct link with known size
                _, name, url, title, size = it
                orig = None
            else:
                _, name, did, orig, title = it
                url, size = f"https://drive.usercontent.google.com/download?id={did}&export=download&confirm=t", None
            meta = {"title": title, "name_on_drive": orig} if orig else {"title": title}
            # Drive names are generic (المجلد الأول-32.pdf), so Drive files are matched by bytes after download.
            fetch_one(net, args, done, disk, seen_sha, src, url, os.path.join(args.out, src, name), meta, size)

    if "bog" in sources:
        rows = bog_list(net, args)
        if args.bog_only_criminal:
            rows = [r for r in rows if is_criminal(r)]
        rows.sort(key=lambda r: (not is_criminal(r), r["site"], r["folder"], r["file"]))
        log(f"bog: {len(rows)} judgment files to check")
        for n, r in enumerate(rows):
            if args.limit and n >= args.limit:
                break
            rel = [safe(p) for p in r["folder"].split("/Documents/", 1)[-1].split("/")] if "/Documents/" in r["folder"] else []
            dest = os.path.join(args.out, "bog", safe(r["site"].rsplit("/", 1)[-1]), *rel, safe(r["file"]))
            meta = dict(r["meta"], site=r["site"], folder=r["folder"], criminal=is_criminal(r))
            fetch_one(net, args, done, disk, seen_sha, "bog", r["url"], dest, meta, None, r["file"], BOG + r["site"] + "/Pages/default.aspx")
    log("done; manifest:", os.path.join(args.out, "manifest.jsonl"))


if __name__ == "__main__":
    main()
