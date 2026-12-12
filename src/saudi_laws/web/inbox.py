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


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(folder() / "inbox.db")
    db.execute("""CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, at TEXT NOT NULL,
                  data TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new')""")
    db.execute("CREATE TABLE IF NOT EXISTS misses (q TEXT PRIMARY KEY, n INTEGER NOT NULL, last TEXT NOT NULL)")
    return db


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_FREE_TEXT = ("details", "text", "name_note")


def save(kind: str, data: dict) -> int:
    data = dict(data)
    for k in _FREE_TEXT:
        if data.get(k):
            data[k] = redact(data[k])
    with _lock:
        db = _db()
        cur = db.execute("INSERT INTO items (kind, at, data) VALUES (?,?,?)", (kind, _now(), json.dumps(data, ensure_ascii=False)))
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
    with _lock:
        db = _db()
        db.execute("INSERT INTO misses VALUES (?,1,?) ON CONFLICT(q) DO UPDATE SET n=n+1, last=excluded.last", (q, _now()))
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
    with _lock:
        db = _db()
        try:
            cur = db.execute("UPDATE items SET status=? WHERE id=?", (status, item_id))
            db.commit()
            return cur.rowcount > 0
        finally:
            db.close()


def list_misses(limit: int = 50) -> list[dict]:
    with _lock:
        db = _db()
        try:
            rows = db.execute("SELECT q, n, last FROM misses ORDER BY n DESC, last DESC LIMIT ?", (limit,)).fetchall()
        finally:
            db.close()
    return [{"q": q, "n": n, "last": last} for q, n, last in rows]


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
