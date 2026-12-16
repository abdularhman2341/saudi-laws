"""Reports («بلّغ عن خطأ»), contributions («ساهم معنا») and searches that found nothing.

Stored in a small SQLite file in SAUDI_LAWS_INBOX (default ./inbox), never in the read-only statutes DB.
Free text is passed through redact() before it is written.
Notifications:
- If SMTP_HOST + REPORT_TO are set, mails each new item in readable Arabic (supports STARTTLS/587 and SSL/465).
- If REPORT_WEBHOOK_URL is set, posts a JSON summary to that webhook (Discord/Slack/Make/n8n/custom).
- If ADMIN_TOKEN is set, the protected admin inbox at /admin/inbox lists items and lets you mark them done.
Nothing here is ever shown publicly on the site: a person reviews every item first.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import smtplib
import sqlite3
import sys
import threading
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from ..redact import redact

MAX_FILE = 10 * 1024 * 1024
_lock = threading.Lock()

TYPE_LABELS = {
    "text": "النص يختلف عن المصدر الرسمي",
    "current": "النص ليس الساري بعد التعديل",
    "link": "رابط لائحة أو قرار خاطئ",
    "judgment": "حكم قضائي / ربط حكم",
    "regulation": "لائحة أو قرار ناقص",
    "correction": "تصحيح",
    "idea": "فكرة أو ملاحظة",
    "other": "غير ذلك",
}


def folder() -> Path:
    p = Path(os.environ.get("SAUDI_LAWS_INBOX", "inbox"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def _d1_config() -> tuple[str, str] | None:
    url = os.environ.get("QARINA_D1_API_URL", "").strip().rstrip("/")
    tok = (os.environ.get("QARINA_INTERNAL_TOKEN") or os.environ.get("QARINA_D1_API_TOKEN") or "").strip()
    if url and tok:
        return url, tok
    return None


def _d1_request(method: str, path: str, payload: dict | None = None) -> dict:
    cfg = _d1_config()
    if not cfg:
        raise RuntimeError("D1 API not configured")
    base, tok = cfg
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Authorization": f"Bearer {tok}", "User-Agent": "saudi-laws-inbox/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(folder() / "inbox.db")
    db.execute("""CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, at TEXT NOT NULL,
                  data TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new')""")
    db.execute("CREATE TABLE IF NOT EXISTS misses (q TEXT PRIMARY KEY, n INTEGER NOT NULL, last TEXT NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS delegation_reviews (
                  delegation_id TEXT PRIMARY KEY, law TEXT NOT NULL, num TEXT NOT NULL,
                  decision TEXT NOT NULL, target_law TEXT, target_article TEXT,
                  reviewer TEXT NOT NULL DEFAULT 'admin', note TEXT,
                  updated_at TEXT NOT NULL, synced INTEGER NOT NULL DEFAULT 0)""")
    return db


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_FREE_TEXT = ("details", "text", "name_note")


def save(kind: str, data: dict) -> int:
    data = dict(data)
    for k in _FREE_TEXT:
        if data.get(k):
            data[k] = redact(data[k])
    now = _now()
    if _d1_config():
        res = _d1_request("POST", "/internal/inbox/items", {"kind": kind, "at": now, "data": data})
        item_id = int(res.get("id", 0))
    else:
        with _lock:
            db = _db()
            cur = db.execute("INSERT INTO items (kind, at, data) VALUES (?,?,?)", (kind, now, json.dumps(data, ensure_ascii=False)))
            db.commit()
            item_id = cur.lastrowid
            db.close()
    threading.Thread(target=_notify, args=(kind, item_id, data), daemon=True).start()
    return item_id


def save_file(name: str, data: bytes) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    safe = re.sub(r"[^\w.\-]+", "_", name)[-80:] or "file"
    d = folder() / "files"
    d.mkdir(exist_ok=True)
    (d / f"{digest[:16]}-{safe}").write_bytes(data)
    return {"name": safe, "sha256": digest, "bytes": len(data), "stored": f"files/{digest[:16]}-{safe}"}


def safe_file_path(stored_name: str) -> Path | None:
    """Resolve an uploaded inbox attachment safely without allowing path traversal."""
    base = Path(stored_name).name
    if not base or base != stored_name or ".." in base or "/" in base or "\\" in base:
        return None
    files_dir = (folder() / "files").resolve()
    cand = (files_dir / base).resolve()
    if cand.parent != files_dir or not cand.is_file():
        return None
    return cand


def log_miss(q: str) -> None:
    q = redact(q.strip())[:200]
    if not q:
        return
    now = _now()
    if _d1_config():
        try:
            _d1_request("POST", "/internal/inbox/misses", {"q": q, "at": now})
        except Exception as exc:
            print(f"[inbox] D1 log_miss failed: {exc}", file=sys.stderr)
        return
    with _lock:
        db = _db()
        db.execute("INSERT INTO misses VALUES (?,1,?) ON CONFLICT(q) DO UPDATE SET n=n+1, last=excluded.last", (q, now))
        db.commit()
        db.close()


def _format_text(kind: str, item_id: int, data: dict) -> str:
    what = "بلاغ خطأ" if kind == "report" else "مساهمة"
    site_url = os.environ.get("SITE_URL", "").rstrip("/")
    lines = [f"{what} رقم #{item_id} — منصة الأنظمة السعودية", ""]
    if data.get("type"):
        lines.append(f"النوع: {TYPE_LABELS.get(data['type'], data['type'])}")
    if data.get("law"):
        loc = f"/law/{data['law']}" + (f"/{data['num']}" if data.get("num") else "")
        lines.append(f"الموضع: {site_url}{loc}" if site_url else f"الموضع: {loc}")
    elif data.get("page"):
        pg = data["page"]
        lines.append(f"الصفحة: {site_url}{pg}" if (site_url and pg.startswith("/")) else f"الصفحة: {pg}")
    body = (data.get("details") or data.get("text") or "").strip()
    if body:
        lines += ["", "التفاصيل:", body]
    if data.get("source"):
        lines.append(f"\nرابط المصدر: {data['source']}")
    if data.get("file") and isinstance(data["file"], dict):
        lines.append(f"مرفق: {data['file'].get('name', '')} ({data['file'].get('bytes', 0)} بايت)")
    if data.get("name"):
        credit = " (يوافق على ذكر اسمه)" if data.get("credit") else ""
        lines.append(f"الاسم: {data['name']}{credit}")
    if data.get("email"):
        lines.append(f"البريد: {data['email']}")
    return "\n".join(lines)


def _notify(kind: str, item_id: int, data: dict) -> None:
    _mail(kind, item_id, data)
    _webhook(kind, item_id, data)


def _mail(kind: str, item_id: int, data: dict) -> None:
    host, to = os.environ.get("SMTP_HOST"), os.environ.get("REPORT_TO")
    if not host or not to:
        return
    msg = EmailMessage()
    msg["Subject"] = f"[الأنظمة السعودية] {'بلاغ خطأ' if kind == 'report' else 'مساهمة'} #{item_id}"
    msg["From"] = os.environ.get("REPORT_FROM", os.environ.get("SMTP_USER", to))
    msg["To"] = to
    if data.get("email"):
        msg["Reply-To"] = data["email"]
    msg.set_content(_format_text(kind, item_id, data))
    port = int(os.environ.get("SMTP_PORT", "587"))
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20) as s:
                if os.environ.get("SMTP_USER"):
                    s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as s:
                s.starttls()
                if os.environ.get("SMTP_USER"):
                    s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
                s.send_message(msg)
    except Exception as exc:
        print(f"[inbox] SMTP delivery failed for #{item_id}: {exc}", file=sys.stderr)


def _webhook(kind: str, item_id: int, data: dict) -> None:
    url = os.environ.get("REPORT_WEBHOOK_URL", "").strip()
    if not url:
        return
    text = _format_text(kind, item_id, data)
    payload = json.dumps(
        {"content": text[:1900], "text": text[:3500], "id": item_id, "kind": kind, "data": data},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": "saudi-laws-inbox/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception as exc:
        print(f"[inbox] Webhook delivery failed for #{item_id}: {exc}", file=sys.stderr)


def counts() -> dict[str, int]:
    if _d1_config():
        r = _d1_request("GET", "/internal/inbox/counts")
        return {"new": int(r.get("new", 0)), "done": int(r.get("done", 0)),
                "all": int(r.get("all", 0)), "misses": int(r.get("misses", 0))}
    with _lock:
        db = _db()
        try:
            by_st = dict(db.execute("SELECT status, count(*) FROM items GROUP BY status").fetchall())
            misses = db.execute("SELECT count(*) FROM misses").fetchone()[0]
        finally:
            db.close()
    new_n = by_st.get("new", 0)
    done_n = by_st.get("done", 0)
    return {"new": new_n, "done": done_n, "all": sum(by_st.values()), "misses": misses}


def list_items(status: str = "new", limit: int = 200) -> list[dict]:
    if _d1_config():
        qs = f"?status={status}&limit={int(limit)}"
        rows = [
            (r["id"], r["kind"], r["at"], r["data"], r["status"])
            for r in _d1_request("GET", f"/internal/inbox/items{qs}").get("items", [])
        ]
    else:
        with _lock:
            db = _db()
            try:
                if status in ("new", "done"):
                    rows = db.execute(
                        "SELECT id, kind, at, data, status FROM items WHERE status=? ORDER BY id DESC LIMIT ?",
                        (status, limit),
                    ).fetchall()
                else:
                    rows = db.execute(
                        "SELECT id, kind, at, data, status FROM items ORDER BY id DESC LIMIT ?",
                        (limit,),
                    ).fetchall()
            finally:
                db.close()
    out: list[dict] = []
    for item_id, kind, at, raw, st in rows:
        try:
            d = json.loads(raw)
        except ValueError:
            d = {"details": raw}
        file_info = d.get("file") if isinstance(d.get("file"), dict) else None
        stored = file_info.get("stored", "") if file_info else ""
        file_basename = Path(stored).name if stored else ""
        out.append({
            "id": item_id,
            "kind": kind,
            "kind_label": "بلاغ خطأ" if kind == "report" else "مساهمة",
            "at": at,
            "status": st,
            "type_label": TYPE_LABELS.get(d.get("type", ""), d.get("type", "")),
            "law": d.get("law", ""),
            "num": d.get("num", ""),
            "page": d.get("page", ""),
            "body": (d.get("details") or d.get("text") or "").strip(),
            "source": d.get("source", ""),
            "name": d.get("name", ""),
            "credit": bool(d.get("credit")),
            "email": d.get("email", ""),
            "file_name": file_info.get("name", "") if file_info else "",
            "file_bytes": file_info.get("bytes", 0) if file_info else 0,
            "file_stored": file_basename,
        })
    return out


def set_status(item_id: int, status: str) -> bool:
    if status not in ("new", "done"):
        return False
    if _d1_config():
        return bool(_d1_request("POST", "/internal/inbox/status", {"id": item_id, "status": status}).get("ok"))
    with _lock:
        db = _db()
        try:
            cur = db.execute("UPDATE items SET status=? WHERE id=?", (status, item_id))
            db.commit()
            return cur.rowcount > 0
        finally:
            db.close()


def list_misses(limit: int = 50) -> list[dict]:
    if _d1_config():
        return list(_d1_request("GET", f"/internal/inbox/misses?limit={int(limit)}").get("misses", []))
    with _lock:
        db = _db()
        try:
            rows = db.execute("SELECT q, n, last FROM misses ORDER BY n DESC, last DESC LIMIT ?", (limit,)).fetchall()
        finally:
            db.close()
    return [{"q": q, "n": n, "last": last} for q, n, last in rows]


def save_review(
    delegation_id: str,
    law: str,
    num: str,
    decision: str,
    *,
    target_law: str | None = None,
    target_article: str | None = None,
    reviewer: str = "admin",
    note: str | None = None,
) -> bool:
    if decision not in ("verified", "rejected", "retarget"):
        return False
    payload = {
        "delegation_id": delegation_id,
        "law": law,
        "num": str(num),
        "decision": decision,
        "target_law": target_law or None,
        "target_article": target_article or None,
        "reviewer": reviewer or "admin",
        "note": redact(note) if note else None,
        "updated_at": _now(),
    }
    if _d1_config():
        return bool(_d1_request("POST", "/internal/reviews", payload).get("ok"))
    with _lock:
        db = _db()
        try:
            db.execute(
                """INSERT INTO delegation_reviews
                   (delegation_id, law, num, decision, target_law, target_article, reviewer, note, updated_at, synced)
                   VALUES (?,?,?,?,?,?,?,?,?,0)
                   ON CONFLICT(delegation_id) DO UPDATE SET
                     decision=excluded.decision,
                     target_law=excluded.target_law,
                     target_article=excluded.target_article,
                     reviewer=excluded.reviewer,
                     note=excluded.note,
                     updated_at=excluded.updated_at,
                     synced=0""",
                (
                    payload["delegation_id"], payload["law"], payload["num"], payload["decision"],
                    payload["target_law"], payload["target_article"], payload["reviewer"],
                    payload["note"], payload["updated_at"],
                ),
            )
            db.commit()
            return True
        finally:
            db.close()


def list_reviews(*, unsynced_only: bool = False, law: str | None = None, limit: int = 1000) -> list[dict]:
    if _d1_config():
        qs = f"?limit={int(limit)}"
        if unsynced_only:
            qs += "&unsynced=1"
        if law:
            from urllib.parse import quote
            qs += f"&law={quote(law)}"
        return list(_d1_request("GET", f"/internal/reviews{qs}").get("reviews", []))
    with _lock:
        db = _db()
        db.row_factory = sqlite3.Row
        try:
            sql = "SELECT * FROM delegation_reviews WHERE 1=1"
            args: list = []
            if unsynced_only:
                sql += " AND synced=0"
            if law:
                sql += " AND law=?"
                args.append(law)
            sql += " ORDER BY updated_at DESC LIMIT ?"
            args.append(limit)
            return [dict(r) for r in db.execute(sql, args).fetchall()]
        finally:
            db.close()


def mark_reviews_synced(ids: list[str]) -> int:
    ids = [str(x) for x in ids if x]
    if not ids:
        return 0
    if _d1_config():
        return int(_d1_request("POST", "/internal/reviews/mark-synced", {"ids": ids}).get("updated", 0))
    with _lock:
        db = _db()
        try:
            db.executemany("UPDATE delegation_reviews SET synced=1 WHERE delegation_id=?", [(i,) for i in ids])
            db.commit()
            return len(ids)
        finally:
            db.close()


def weekly_list(since_days: int = 7) -> str:
    """Markdown list of new items and top missed searches, for the weekly review."""
    db = _db()
    rows = db.execute("SELECT id, kind, at, data FROM items WHERE status='new' ORDER BY id").fetchall()
    misses = db.execute("SELECT q, n FROM misses ORDER BY n DESC LIMIT 30").fetchall()
    db.close()
    out = ["# البلاغات والمساهمات الجديدة", ""]
    for i, kind, at, data in rows:
        d = json.loads(data)
        what = "بلاغ" if kind == "report" else "مساهمة"
        where = f" · {d.get('law')} م{d.get('num')}" if d.get("law") else ""
        body = (d.get("details") or d.get("text") or "").replace("\n", " ")[:300]
        out.append(f"- #{i} {what}{where} ({at[:10]}) {d.get('type', '')}: {body}")
    out += ["", "# أكثر عبارات البحث التي لم تجد نتيجة", ""] + [f"- {q} ({n})" for q, n in misses]
    return "\n".join(out)
