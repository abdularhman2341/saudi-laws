"""Fetch every published judgment from the Ministry of Justice legal portal (laws.moj.gov.sa).

The portal is a Nuxt app over a public JSON gateway:
  POST {API}/Judgements/judgements-list   {"courtTypes": 1|2|3, "pageNumber": n, "pageSize": 100, "identityNumber": ""}
  GET  {API}/Judgements/get-details?id=<id>&lang=ar&IdentityNumber=
courtTypes: 1 = first instance, 2 = appeal, 3 = Supreme Court.

Run it on a normal machine (government sites refuse cloud IPs). It is resumable: stop it any time
(Ctrl+C, power, lost internet) and run the same command again; it skips what is already saved.
If the internet drops it waits and retries instead of dying.

Phases (all in one run):
  1. list    : every list page is saved to <out>/lists/ct<c>-p<n>.json (skipped if present).
  2. details : one GET per judgment, ~--delay seconds apart; raw body saved to <out>/details/<sha1(id)>.json,
               one line per attempt appended to <out>/index.jsonl.
  3. push    : every completed shard of --shard judgments is written gzipped to
               <repo>/raw/judgments/moj/shards/judgments-NNNN.jsonl.gz together with index and lists,
               committed (only those paths) and pushed to --branch. The last partial shard is written at the end.

Usage (PowerShell):
  python moj_judgments_fetch.py                 # everything, defaults below
  python moj_judgments_fetch.py --no-push       # fetch only
  python moj_judgments_fetch.py --push-only     # package + push what is already fetched
"""
import argparse, gzip, hashlib, json, os, random, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

API = "https://laws-gateway.moj.gov.sa/apis/legislations/v1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
COURTS = {1: "first_instance", 2: "appeal", 3: "supreme"}


def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def http(method, url, body=None, timeout=90):
    """Return (status, bytes). status 0 = network error (no internet, DNS, timeout)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "User-Agent": UA, "Accept": "application/json", "languageCode": "ar",
        "Origin": "https://laws.moj.gov.sa", "Referer": "https://laws.moj.gov.sa/",
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() if hasattr(e, "read") else b""
    except Exception as e:  # URLError, timeout, connection reset
        log("network error:", type(e).__name__, str(e)[:120])
        return 0, b""


class Polite:
    """Waits --delay (+ jitter) between requests; backs off on network errors, 429 and 5xx; stops on repeated 403."""

    def __init__(self, delay):
        self.delay, self.last, self.refused = delay, 0.0, 0

    def call(self, method, url, body=None):
        wait = 30
        while True:
            gap = self.delay + random.uniform(0, self.delay * 0.3) - (time.time() - self.last)
            if gap > 0:
                time.sleep(gap)
            self.last = time.time()
            code, raw = http(method, url, body)
            if code == 200:
                self.refused = 0
                return code, raw
            if code == 404:
                return code, raw
            if code == 403:
                self.refused += 1
                if self.refused >= 5:
                    log("REFUSED 403 five times in a row. Stopping; run again later."); sys.exit(2)
            log(f"status {code}, waiting {wait}s then retrying")
            time.sleep(wait)
            wait = min(wait * 2, 600)  # up to 10 minutes; a lost internet connection just waits here


def sha1(s):
    return hashlib.sha1(s.encode()).hexdigest()


def phase_list(out, p, size, max_pages=0):
    os.makedirs(os.path.join(out, "lists"), exist_ok=True)
    for ct in COURTS:
        n, pages = 1, None
        while (pages is None or n <= pages) and not (max_pages and n > max_pages):
            f = os.path.join(out, "lists", f"ct{ct}-p{n:04d}.json")
            if os.path.exists(f):
                m = json.load(open(f, encoding="utf-8"))["model"]
            else:
                code, raw = p.call("POST", f"{API}/Judgements/judgements-list",
                                   {"courtTypes": ct, "pageNumber": n, "pageSize": size, "identityNumber": ""})
                j = json.loads(raw.decode("utf-8"))
                m = j.get("model") or {}
                if not m.get("judgementsCollection") and n > 1:
                    log(f"ct{ct} page {n} empty, list done"); break
                tmp = f + ".tmp"
                open(tmp, "w", encoding="utf-8", newline="\n").write(json.dumps(j, ensure_ascii=False))
                os.replace(tmp, f)
                log(f"list {COURTS[ct]} page {n}/{m.get('totalPages')} total={m.get('totalCount')}")
            pages = m.get("totalPages") or 0
            n += 1


def all_items(out):
    """Every listed judgment, in a stable order (court type, page, position), deduplicated by id."""
    seen, items = set(), []
    d = os.path.join(out, "lists")
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not name.endswith(".json"):
            continue
        for it in json.load(open(os.path.join(d, name), encoding="utf-8"))["model"].get("judgementsCollection") or []:
            if it["id"] not in seen:
                seen.add(it["id"]); items.append(it)
    return items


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


def load_index(out):
    """Saved judgments, in the order they were fetched (that order fixes the shards)."""
    done = {}
    for r in read_jsonl(os.path.join(out, "index.jsonl")):
        if r.get("status") == 200 and r["id"] not in done:
            done[r["id"]] = r
    return done


def has_model(raw):
    try:
        return bool(json.loads(raw.decode("utf-8")).get("model"))
    except (ValueError, AttributeError):
        return False


def phase_details(out, p, items, done, after_each):
    os.makedirs(os.path.join(out, "details"), exist_ok=True)
    todo = [it for it in items if it["id"] not in done]
    log(f"details: {len(done)} saved, {len(todo)} to go of {len(items)}")
    for k, it in enumerate(todo, 1):
        jid = it["id"]
        url = f"{API}/Judgements/get-details?id={urllib.parse.quote(jid, safe='')}&lang=ar&IdentityNumber="
        for attempt in range(4):  # the gateway sometimes answers 200 with no model; it works on a later try
            code, raw = p.call("GET", url)
            if code != 200 or has_model(raw):
                break
            log(f"empty answer for {it.get('judgementNumber')}, retry {attempt + 1} in {20 * 2 ** attempt}s: {raw[:150]!r}")
            time.sleep(20 * 2 ** attempt)
        rec = {"id": jid, "file": sha1(jid) + ".json", "status": code, "court_type": it.get("courtType"),
               "number": it.get("judgementNumber"), "date_h": it.get("judgementDate"),
               "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if code == 200:
            ok = has_model(raw)
            rec["sha256"] = hashlib.sha256(raw).hexdigest()
            rec["status"] = 200 if ok else "empty"
            if ok:
                f = os.path.join(out, "details", rec["file"])
                open(f + ".tmp", "wb").write(raw); os.replace(f + ".tmp", f)
        with open(os.path.join(out, "index.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if rec["status"] == 200:
            done[jid] = rec
        if k % 50 == 0:
            log(f"details {len(done)}/{len(items)}")
        after_each(len(done))


def git(repo, *args, check=True):
    for attempt in range(6):
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 or not check:
            return r
        if "index.lock" in r.stderr:  # another job is committing in the same folder
            time.sleep(10 * (attempt + 1)); continue
        return r
    return r


def package_and_push(out, repo, branch, shard, items, done, final):
    """Write completed shards (and the tail if final) into the data repo, commit only our paths, push."""
    dest = os.path.join(repo, "raw", "judgments", "moj")
    os.makedirs(os.path.join(dest, "shards"), exist_ok=True)
    # Fetch order, not list order: a judgment fetched late (an empty answer retried in the second pass)
    # goes to the end instead of shifting every later shard. Complete shards never change.
    by_id = {it["id"]: it for it in items}
    order = [by_id[i] for i in done if i in by_id]
    full = len(order) // shard
    last = full + (1 if final and len(order) % shard else 0)
    wrote = 0
    for s in range(last):
        f = os.path.join(dest, "shards", f"judgments-{s:04d}.jsonl.gz")
        chunk = order[s * shard:(s + 1) * shard]
        if os.path.exists(f) and s < full:
            with gzip.open(f, "rt", encoding="utf-8") as g:
                if sum(1 for _ in g) == len(chunk):
                    continue
        with gzip.open(f + ".tmp", "wt", encoding="utf-8", newline="\n", compresslevel=9) as g:
            for it in chunk:
                raw = open(os.path.join(out, "details", done[it["id"]]["file"]), "rb").read()
                g.write(json.dumps({"id": it["id"], "list": it, "detail": json.loads(raw.decode("utf-8")).get("model"),
                                    "sha256": done[it["id"]].get("sha256"), "fetched_at": done[it["id"]].get("fetched_at")},
                                   ensure_ascii=False) + "\n")
        os.replace(f + ".tmp", f); wrote += 1
    # lists (one compact file) and the progress summary
    with gzip.open(os.path.join(dest, "list.jsonl.gz"), "wt", encoding="utf-8", newline="\n") as g:
        for it in items:
            g.write(json.dumps(it, ensure_ascii=False) + "\n")
    counts = {COURTS[c]: sum(1 for it in items if it.get("courtType") == c) for c in COURTS}
    prog = {"source": "https://laws.moj.gov.sa (gateway " + API + ")", "listed": len(items), "listed_by_court": counts,
            "fetched": len(order), "shard_size": shard, "shards": last,
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    open(os.path.join(dest, "progress.json"), "w", encoding="utf-8", newline="\n").write(json.dumps(prog, ensure_ascii=False, indent=1))
    me = os.path.abspath(__file__)
    sd = os.path.join(dest, "_scripts"); os.makedirs(sd, exist_ok=True)
    open(os.path.join(sd, os.path.basename(me)), "wb").write(open(me, "rb").read())
    rel = "raw/judgments/moj"
    git(repo, "add", "--", rel)
    if not git(repo, "diff", "--cached", "--quiet", "--", rel, check=False).returncode:
        log("push: nothing new"); return
    msg = f"MoJ judgments: {len(order)} of {len(items)} fetched ({last} shards)"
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
    log("push still failing (no internet?). The commit is kept; the next push will carry it.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=r"D:\qarina\data\saudi-laws\judgments\moj")
    ap.add_argument("--repo", default=r"D:\saudi-laws-data")
    ap.add_argument("--branch", default="data/boe-all")
    ap.add_argument("--delay", type=float, default=5.0, help="seconds between requests (jitter +30%%)")
    ap.add_argument("--page-size", type=int, default=100)
    ap.add_argument("--shard", type=int, default=1000, help="judgments per pushed shard; a push follows each full shard")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many new details (for a test run)")
    ap.add_argument("--max-pages", type=int, default=0, help="list only this many pages per court (test run)")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--push-only", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    p = Polite(a.delay)
    if not a.push_only:
        phase_list(a.out, p, a.page_size, a.max_pages)
    items = all_items(a.out)
    done = load_index(a.out)
    if a.push_only:
        package_and_push(a.out, a.repo, a.branch, a.shard, items, done, final=True); return
    start, pushed_at = len(done), len(done) // a.shard

    def after_each(n):
        nonlocal pushed_at
        if a.limit and n - start >= a.limit:
            raise KeyboardInterrupt
        if not a.no_push and n // a.shard > pushed_at:
            pushed_at = n // a.shard
            package_and_push(a.out, a.repo, a.branch, a.shard, items, done, final=False)

    try:
        phase_details(a.out, p, items, done, after_each)
        if len(done) < len(items):  # one more pass over the ones that came back empty
            phase_details(a.out, p, items, done, after_each)
        log("END: all listed judgments fetched")
        if not a.no_push:
            package_and_push(a.out, a.repo, a.branch, a.shard, items, done, final=True)
    except KeyboardInterrupt:
        log(f"stopped at {len(done)}/{len(items)}; run the same command again to continue")


if __name__ == "__main__":
    main()
