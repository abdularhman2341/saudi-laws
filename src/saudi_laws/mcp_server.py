"""MCP server over the built store.

Run:  saudi-laws-mcp                      (stdio, for Claude Desktop / Claude Code / any MCP client)
      saudi-laws-mcp --http --port 8000   (streamable HTTP, for a hosted public endpoint)
Env:  SAUDI_LAWS_DB  path to saudi-laws.db (default: ./build/saudi-laws.db)
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import threading
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import quality, verify as legal_verify
from .normalize import fts_match_expr
from .store import Store

INSTRUCTIONS = """Saudi statutes (الأنظمة السعودية), the regulations and decisions they delegate to,
Supreme Judicial Principles (المبادئ القضائية العليا), and 83,500+ published judgments and committee decisions.
Every article returned carries its source. Cite the law title and article label from the result; do not cite text
the tools did not return. Use search_precedents / search_principles to find judicial rulings and apex court principles,
and call verify_citations on legal memos or answers before finalizing to prevent hallucinated or repealed citations.
Delegation links have a status: only 'verified' links were checked by a person."""

mcp = MCPServer("saudi-laws", instructions=INSTRUCTIONS)
_store: Store | None = None


def _withheld() -> dict[str, str]:
    return quality.withheld_for(os.environ.get("SAUDI_LAWS_DB", "build/saudi-laws.db"))


def _withheld_reply(slug: str) -> dict | None:
    why = _withheld().get(slug)
    if not why:
        return None
    src = store().db.execute("SELECT source_url FROM laws WHERE slug=?", (slug,)).fetchone()
    return {"withheld": True, "law": slug, "reason": quality.REASONS[why], "source_url": src[0] if src else None}


def store() -> Store:
    global _store
    if _store is None:
        _store = Store(Path(os.environ.get("SAUDI_LAWS_DB", "build/saudi-laws.db")))
    return _store


@mcp.tool()
def list_laws(query: str | None = None, kind: str | None = None) -> list[dict]:
    """List laws and instruments. query filters by title (Arabic, normalised).
    kind: law | executive_regulation | decision | agreement (international agreement the Kingdom is party to)."""
    return store().list_laws(query, kind)


@mcp.tool()
def get_law(slug: str) -> dict:
    """A law's metadata, source, article list, and the regulations/decisions issued under it."""
    return _withheld_reply(slug) or store().get_law(slug) or {"error": f"no law '{slug}'"}


@mcp.tool()
def get_article(law: str, article: str) -> dict:
    """One article. article: "26", "21 مكرر" or the heading «المادة السادسة والعشرون». Returns its text, amendment notes, the delegations it makes
    (and which decision/regulation fills each one), what delegates to it, and the 10 latest judgments citing it
    (precedents_total gives the count; use find_precedents for more)."""
    return _withheld_reply(law) or store().get_article(law, article) or {"error": f"no article {article} in '{law}'"}


@mcp.tool()
def search_articles(query: str, law: str | None = None, limit: int = 10) -> list[dict]:
    """Full-text search over article texts (Arabic; diacritics and hamza forms ignored)."""
    w = _withheld()
    return [r for r in store().search(query, law, limit + 10) if r["law"] not in w][:limit]


@mcp.tool()
def find_delegations(law: str | None = None, status: str | None = None, delegate: str | None = None) -> list[dict]:
    """Delegation clauses («يصدر الوزير»، «تحدد اللائحة»...). status: detected | linked | verified | not_issued.
    delegate: minister | executive_regulation | council_of_ministers | board | authority | ministry."""
    return store().delegations(law, status, delegate)


@mcp.tool()
def find_precedents(law: str, article: str | None = None, court: str | None = None, limit: int = 20, offset: int = 0) -> list[dict]:
    """Published judgments (MoJ judgments portal) citing a law, or one article of it, newest first.
    court: part of the court name, e.g. «التجارية», or a case type (case_type: تجارية، عمالية، أحوال شخصية، جزائية،
    عامة، إدارية، تحكيم), read from the judgment's own text because the portal's court name is sometimes wrong. Each row has the citing passage (quote). Citations are matched
    automatically from the judgment text and not reviewed by a person."""
    return store().find_precedents(law, article, court, limit, offset)


@mcp.tool()
def get_precedent(precedent_id: str) -> dict:
    """A published judgment: court, date, the articles it cites, its full text (judgment_text, and appeal_text
    when the appeal ruling was published) and source_url / portal_id for the judgment on its official source."""
    p = store().get_precedent(precedent_id)
    if not p:
        return {"error": f"no precedent '{precedent_id}'"}
    for k in ("judgment_text", "appeal_text", "principle", "summary"):
        if p.get(k):
            p[k] = quality.clean_display_text(p[k])
    if not (p.get("judgment_text") or "").strip() and (p.get("appeal_text") or "").strip():
        p["judgment_text"] = p["appeal_text"]
        p["appeal_text"] = ""
        p["appeal_only"] = True
    return p


def _has_pfts() -> bool:
    try:
        db = store().db
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='precedents_fts_docsize'").fetchone():
            return False
        return bool(db.execute("SELECT 1 FROM precedents_fts_docsize LIMIT 1").fetchone())
    except Exception:
        return False


@mcp.tool()
def search_precedents(
    query: str,
    case_type: str | None = None,
    level: str | None = None,
    source: str | None = None,
    year: str | None = None,
    limit: int = 15,
) -> list[dict]:
    """Search across all published judgments, Diwan Al-Mazalim (BOG) decisions, semi-judicial committee
    decisions (GSTC/CRSD/BFC/IDC), and Supreme principles by Arabic keywords (full-text indexed).
    case_type: تجارية | عمالية | إدارية | زكوية وضريبية | جمركية | أوراق مالية | مصرفية وتمويلية | تأمينية | تحكيم | جزائية | عامة.
    level: المحكمة العليا | المحكمة الإدارية العليا | استئناف | ابتدائي | مبدأ قضائي.
    source: moj | bog | bogsup | gstc | crsd | bfc | idc.
    year: 4-digit Hijri year (e.g. '1446')."""
    q = (query or "").strip()
    if not q:
        return []
    limit = max(1, min(int(limit), 50))
    where = []
    args: list = []
    _, fts_m = fts_match_expr(q)
    if _has_pfts() and fts_m:
        where.append("p.rowid IN (SELECT rowid FROM precedents_fts WHERE precedents_fts MATCH ?)")
        args.append(fts_m)
    else:
        terms = [t for t in q.split() if len(t) >= 2][:6] or [q]
        for t in terms:
            like = f"%{t}%"
            where.append("(coalesce(p.principle,'') LIKE ? OR coalesce(p.summary,'') LIKE ? OR EXISTS (SELECT 1 FROM precedent_cites c WHERE c.precedent=p.id AND c.quote LIKE ?))")
            args.extend([like, like, like])
    if case_type:
        where.append("p.case_type = ?")
        args.append(case_type.strip())
    if level:
        where.append("p.level = ?")
        args.append(level.strip())
    if source:
        src = source.strip().lower()
        if src == "committees":
            where.append("(p.id LIKE 'gstc-%' OR p.id LIKE 'crsd-%' OR p.id LIKE 'bfc-%' OR p.id LIKE 'idc-%')")
        else:
            where.append("p.id LIKE ?")
            args.append(f"{src}-%")
    if year and len(year.strip()) == 4 and year.strip().isdigit():
        where.append("p.date_hijri LIKE ?")
        args.append(f"{year.strip()}%")
    sql = (
        "SELECT p.id, p.court, p.case_type, p.level, p.date_hijri, p.judgment_no, p.principle, p.summary, p.source_url "
        f"FROM precedents p WHERE {' AND '.join(where)} "
        "ORDER BY CASE WHEN p.level IN ('المحكمة العليا','المحكمة الإدارية العليا','مبدأ قضائي') THEN 0 ELSE 1 END, "
        "p.date_hijri DESC, p.id LIMIT ?"
    )
    rows = store().db.execute(sql, (*args, limit)).fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r[0],
            "court": r[1],
            "case_type": r[2],
            "level": r[3],
            "date_hijri": r[4],
            "judgment_no": r[5],
            "principle": quality.clean_display_text(r[6])[:500] if r[6] else None,
            "summary": quality.clean_display_text(r[7])[:400] if r[7] else None,
            "source_url": r[8],
        })
    return out


@mcp.tool()
def search_principles(
    query: str | None = None,
    court: str | None = None,
    case_type: str | None = None,
    limit: int = 15,
) -> list[dict]:
    """Search Supreme Judicial Principles (المحكمة العليا + المحكمة الإدارية العليا بديوان المظالم).
    court: 'supreme' (المحكمة العليا) | 'admin_supreme' (المحكمة الإدارية العليا) | None (both).
    query: optional Arabic topic keywords (e.g. 'الاختصاص الولائي', 'التقادم', 'طلب النقض')."""
    limit = max(1, min(int(limit), 50))
    if court == "supreme":
        cond = "(p.id LIKE 'sup-%' OR (p.court LIKE '%المحكمة العليا%' AND p.court NOT LIKE '%الإدارية%'))"
    elif court == "admin_supreme":
        cond = "(p.id LIKE 'bogsup-%' OR p.court LIKE '%الإدارية العليا%')"
    else:
        cond = "(p.id LIKE 'sup-%' OR p.id LIKE 'bogsup-%' OR p.court LIKE '%المحكمة العليا%' OR p.court LIKE '%الإدارية العليا%')"
    where = [cond]
    args: list = []
    if query and query.strip():
        _, fts_m = fts_match_expr(query.strip())
        if _has_pfts() and fts_m:
            where.append("p.rowid IN (SELECT rowid FROM precedents_fts WHERE precedents_fts MATCH ?)")
            args.append(fts_m)
        else:
            for t in [w for w in query.strip().split() if len(w) >= 2][:6]:
                like = f"%{t}%"
                where.append("(coalesce(p.principle,'') LIKE ? OR coalesce(p.summary,'') LIKE ?)")
                args.extend([like, like])
    if case_type:
        where.append("p.case_type = ?")
        args.append(case_type.strip())
    sql = (
        "SELECT p.id, p.court, p.case_type, p.level, p.date_hijri, p.judgment_no, p.principle, p.summary, p.source_url "
        f"FROM precedents p WHERE {' AND '.join(where)} "
        "ORDER BY CASE WHEN p.id LIKE 'sup-%' OR p.id LIKE 'bogsup-%' THEN 0 ELSE 1 END, p.date_hijri DESC, p.id LIMIT ?"
    )
    rows = store().db.execute(sql, (*args, limit)).fetchall()
    return [
        {
            "id": r[0],
            "court": r[1],
            "case_type": r[2],
            "level": r[3],
            "date_hijri": r[4],
            "judgment_no": r[5],
            "principle": quality.clean_display_text(r[6])[:800] if r[6] else None,
            "summary": quality.clean_display_text(r[7])[:400] if r[7] else None,
            "source_url": r[8],
        }
        for r in rows
    ]


@mcp.tool()
def verify_citations(text: str, min_quote_overlap: float = 0.55) -> dict:
    """Verify every Saudi statutory article citation (e.g. «المادة (77) من نظام العمل», «المادتين (88) و(90) من نظام المحاكم التجارية»)
    and precedent ID (e.g. «moj-35/4/5», «bogsup-v1-ga-1») inside an Arabic draft or legal memo.
    Returns passed (bool), verified/warning/failed counts, exact effective_text for each valid article,
    and flags hallucinated article numbers, unknown laws, repealed articles, not-yet-in-force laws, and quote mismatches."""
    return legal_verify.verify_citations(
        store().db,
        text,
        withheld=_withheld(),
        min_quote_overlap=max(0.1, min(float(min_quote_overlap), 1.0)),
    )


SCHEMA = """laws(slug, title, kind law|executive_regulation|rules|decision|agreement, issuer, status, issued_hijri, parent, source_url)
articles(law→laws.slug, num, seq, label, text, current_text, status, amendments JSON)
delegations(id, law, num, phrase, sentence, delegate, instrument, status detected|linked|verified|not_issued, target_law, target_article)
links(from_law, from_num, to_law, to_num, relation implements|related, status linked|verified)
precedents(id, court, case_no, judgment_no, date_hijri, publication, principle, summary, source_url, case_type, listed_as, level)
precedent_cites(precedent→precedents.id, law, num, relation, quote)
amendment_refs(law, num, note, kind rd|cm, number, date, target)
articles_fts(law, num, key)  -- FTS5 over normalised text: WHERE articles_fts MATCH '"كلمة"*'"""

_READ_ONLY = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
_qdb: sqlite3.Connection | None = None
_qlock = threading.Lock()   # one query at a time: the step budget belongs to one connection


def _query_db() -> sqlite3.Connection:
    global _qdb
    if _qdb is None:
        path = os.environ.get("SAUDI_LAWS_DB", "build/saudi-laws.db")
        _qdb = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        _qdb.execute("PRAGMA query_only=1")
        _qdb.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in _READ_ONLY else sqlite3.SQLITE_DENY)
    return _qdb


@mcp.tool()
def query(sql: str, limit: int = 100) -> dict:
    """Read-only SQL (SQLite) over the whole dataset, for questions the other tools do not cover:
    counts, joins, «which laws delegate to the minister without a linked decision», and so on.
    One SELECT statement; at most 200 rows; long cells are cut at 1,500 characters; heavy queries are stopped.
    Tables:
    """ + SCHEMA
    sql = sql.strip().rstrip(";")
    if not sql.lower().startswith(("select", "with")) or ";" in sql:
        return {"error": "one SELECT (or WITH … SELECT) statement only"}
    limit = max(1, min(int(limit), 200))
    with _qlock:
        return _run(_query_db(), sql, limit)


def _run(db: sqlite3.Connection, sql: str, limit: int) -> dict:
    steps = [0]

    def budget() -> int:
        steps[0] += 1
        return 1 if steps[0] > 4000 else 0     # × 1,000 VM steps ≈ a few seconds

    db.set_progress_handler(budget, 1000)
    try:
        cur = db.execute(sql)
        cols = [c[0] for c in cur.description or []]
        rows = cur.fetchmany(limit + 1)
    except sqlite3.Error as e:
        return {"error": str(e)}
    finally:
        db.set_progress_handler(None, 0)
    withheld = _withheld()
    keyed = [i for i, c in enumerate(cols) if c in ("law", "slug", "target_law", "from_law", "to_law")]
    out = []
    for r in rows[:limit]:
        if any(r[i] in withheld for i in keyed):
            continue                            # garbled source text stays hidden here too
        out.append({c: (v[:1500] + "…" if isinstance(v, str) and len(v) > 1500 else v) for c, v in zip(cols, r)})
    return {"columns": cols, "rows": out, "truncated": len(rows) > limit,
            "note": "Links and citations are matched automatically unless status is 'verified'."}


def main() -> None:
    ap = argparse.ArgumentParser(prog="saudi-laws-mcp")
    ap.add_argument("--http", action="store_true")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    if args.http:
        mcp.settings.port = args.port
        mcp.run("streamable-http")
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
