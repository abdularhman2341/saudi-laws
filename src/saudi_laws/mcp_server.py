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

from . import quality
from .store import Store

INSTRUCTIONS = """Saudi statutes (الأنظمة السعودية), the regulations and decisions they delegate to,
and published judgments that apply them. Every article returned carries its source.
Cite the law title and article label from the result; do not cite text the tools did not return.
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
    return store().get_precedent(precedent_id) or {"error": f"no precedent '{precedent_id}'"}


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
