"""Reports («بلّغ عن خطأ»), contributions («ساهم معنا») and searches that found nothing.

Stored in a small SQLite file in SAUDI_LAWS_INBOX (default ./inbox), never in the read-only statutes DB.
Free text is passed through redact() before it is written. If SMTP_* is set, each new item is also mailed
to REPORT_TO. Nothing here is ever shown on the site: a person reviews every item first.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import smtplib
import sqlite3
import threading
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from ..redact import redact

MAX_FILE = 10 * 1024 * 1024
_lock = threading.Lock()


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
    threading.Thread(target=_mail, args=(kind, item_id, data), daemon=True).start()
    return item_id


def save_file(name: str, data: bytes) -> dict:
    digest = hashlib.sha256(data).hexdigest()
    safe = re.sub(r"[^\w.\-]+", "_", name)[-80:] or "file"
    d = folder() / "files"
    d.mkdir(exist_ok=True)
    (d / f"{digest[:16]}-{safe}").write_bytes(data)
    return {"name": safe, "sha256": digest, "bytes": len(data), "stored": f"files/{digest[:16]}-{safe}"}


def log_miss(q: str) -> None:
    q = redact(q.strip())[:200]
    if not q:
        return
    with _lock:
        db = _db()
        db.execute("INSERT INTO misses VALUES (?,1,?) ON CONFLICT(q) DO UPDATE SET n=n+1, last=excluded.last", (q, _now()))
        db.commit()
        db.close()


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
    msg.set_content(json.dumps(data, ensure_ascii=False, indent=2))
    try:
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=20) as s:
            s.starttls()
            if os.environ.get("SMTP_USER"):
                s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
            s.send_message(msg)
    except Exception:
        pass  # the item is already saved; mail is a convenience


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
