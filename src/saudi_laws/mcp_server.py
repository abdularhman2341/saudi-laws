"""MCP server over the built store.

Run:  saudi-laws-mcp                      (stdio, for Claude Desktop / Claude Code / any MCP client)
      saudi-laws-mcp --http --port 8000   (streamable HTTP, for a hosted public endpoint)
Env:  SAUDI_LAWS_DB  path to saudi-laws.db (default: ./build/saudi-laws.db)
"""

from __future__ import annotations

import argparse
import os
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
    kind: law | executive_regulation | decision."""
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
    court: part of the court name, e.g. «التجارية». Each row has the citing passage (quote). Citations are matched
    automatically from the judgment text and not reviewed by a person."""
    return store().find_precedents(law, article, court, limit, offset)


@mcp.tool()
def get_precedent(precedent_id: str) -> dict:
    """A published judgment: court, date, publication, principle, and the articles it applies."""
    return store().get_precedent(precedent_id) or {"error": f"no precedent '{precedent_id}'"}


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
