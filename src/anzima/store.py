"""Build and query the SQLite store.

Source of truth is the JSON under data/ (reviewable in git). The SQLite file
is a build artefact: `anzima build` recreates it from scratch.

data/laws/<slug>/law.json          a law, regulation or decision, with its articles
data/laws/<slug>/delegations.json  delegation clauses found in that law, and what they link to
data/precedents/<id>.json          a published judgment and the articles it applies
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .normalize import index_key, search_key

SCHEMA = """
CREATE TABLE laws (
  slug TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
  issuer TEXT, status TEXT, issued_hijri TEXT, published_hijri TEXT,
  instruments TEXT, parent TEXT, source_url TEXT, source_sha256 TEXT, fetched_at TEXT, note TEXT
);
CREATE TABLE articles (
  law TEXT NOT NULL REFERENCES laws(slug), n INTEGER NOT NULL, label TEXT, text TEXT NOT NULL,
  changed INTEGER NOT NULL DEFAULT 0, amendments TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY (law, n)
);
CREATE VIRTUAL TABLE articles_fts USING fts5(law UNINDEXED, n UNINDEXED, key);
CREATE TABLE delegations (
  id TEXT PRIMARY KEY, law TEXT NOT NULL, n INTEGER NOT NULL,
  phrase TEXT, sentence TEXT, delegate TEXT, instrument TEXT,
  status TEXT NOT NULL,                -- detected | linked | verified | not_issued | rejected
  target_law TEXT, target_article INTEGER, note TEXT
);
CREATE TABLE precedents (
  id TEXT PRIMARY KEY, court TEXT, case_no TEXT, judgment_no TEXT, date_hijri TEXT,
  publication TEXT, principle TEXT, summary TEXT, source_url TEXT
);
CREATE TABLE precedent_cites (
  precedent TEXT NOT NULL REFERENCES precedents(id), law TEXT NOT NULL, n INTEGER,
  relation TEXT, quote TEXT
);
CREATE INDEX deleg_law ON delegations(law, n);
CREATE INDEX deleg_target ON delegations(target_law);
CREATE INDEX cites_law ON precedent_cites(law, n);
"""


def build(data_dir: Path, db_path: Path) -> dict:
    if db_path.exists():
        db_path.unlink()
    db = sqlite3.connect(db_path)
    db.executescript(SCHEMA)
    counts = {"laws": 0, "articles": 0, "delegations": 0, "precedents": 0}
    for law_file in sorted((data_dir / "laws").glob("*/law.json")):
        law = json.loads(law_file.read_text(encoding="utf-8"))
        src = law.get("source") or {}
        db.execute(
            "INSERT INTO laws VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (law["slug"], law["title"], law["kind"], law.get("issuer"), law.get("status"),
             law.get("issued_hijri"), law.get("published_hijri"), json.dumps(law.get("instruments"), ensure_ascii=False),
             law.get("parent"), src.get("url"), src.get("sha256"), src.get("fetched_at"), law.get("note")),
        )
        counts["laws"] += 1
        for a in law["articles"]:
            db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?)",
                       (law["slug"], a["n"], a.get("label"), a["text"], int(a.get("changed", False)),
                        json.dumps(a.get("amendments", []), ensure_ascii=False)))
            db.execute("INSERT INTO articles_fts VALUES (?,?,?)",
                       (law["slug"], a["n"], index_key(f"{law['title']} {a.get('label','')} {a['text']}")))
            counts["articles"] += 1
        deleg_file = law_file.parent / "delegations.json"
        if deleg_file.exists():
            for d in json.loads(deleg_file.read_text(encoding="utf-8")):
                t = d.get("target") or {}
                db.execute("INSERT INTO delegations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (d["id"], law["slug"], d["n"], d["phrase"], d["sentence"], d["delegate"],
                            d["instrument"], d["status"], t.get("law"), t.get("article"), d.get("note")))
                counts["delegations"] += 1
    for p_file in sorted((data_dir / "precedents").glob("*.json")):
        p = json.loads(p_file.read_text(encoding="utf-8"))
        db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?)",
                   (p["id"], p.get("court"), p.get("case_no"), p.get("judgment_no"), p.get("date_hijri"),
                    p.get("publication"), p.get("principle"), p.get("summary"), p.get("source_url")))
        for c in p.get("cites", []):
            db.execute("INSERT INTO precedent_cites VALUES (?,?,?,?,?)",
                       (p["id"], c["law"], c.get("article"), c.get("relation"), c.get("quote")))
        counts["precedents"] += 1
    db.commit()
    db.close()
    return counts


class Store:
    def __init__(self, db_path: Path):
        self.db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
        self.db.row_factory = sqlite3.Row

    def _rows(self, sql: str, args=()) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql, args)]

    def list_laws(self, query: str | None = None, kind: str | None = None) -> list[dict]:
        sql = "SELECT slug, title, kind, status, issued_hijri, parent, (SELECT count(*) FROM articles a WHERE a.law=slug) AS articles FROM laws WHERE 1=1"
        args: list = []
        if kind:
            sql += " AND kind=?"
            args.append(kind)
        rows = self._rows(sql + " ORDER BY title", args)
        if query:
            q = search_key(query)
            rows = [r for r in rows if q in search_key(r["title"])]
        return rows

    def get_law(self, slug: str) -> dict | None:
        rows = self._rows("SELECT * FROM laws WHERE slug=?", (slug,))
        if not rows:
            return None
        law = rows[0]
        law["instruments"] = json.loads(law["instruments"] or "null")
        law["articles"] = self._rows("SELECT n, label, changed FROM articles WHERE law=? ORDER BY n", (slug,))
        law["regulations_and_decisions"] = self._rows(
            "SELECT slug, title, kind FROM laws WHERE parent=? ORDER BY title", (slug,))
        return law

    def get_article(self, slug: str, n: int) -> dict | None:
        rows = self._rows("SELECT * FROM articles WHERE law=? AND n=?", (slug, n))
        if not rows:
            return None
        a = rows[0]
        a["amendments"] = json.loads(a["amendments"])
        a["changed"] = bool(a["changed"])
        a["law_title"] = self._rows("SELECT title FROM laws WHERE slug=?", (slug,))[0]["title"]
        a["delegations"] = self._rows(
            """SELECT d.id, d.sentence, d.delegate, d.instrument, d.status, d.target_law, d.target_article,
                      l.title AS target_title, d.note
               FROM delegations d LEFT JOIN laws l ON l.slug=d.target_law
               WHERE d.law=? AND d.n=? ORDER BY d.id""", (slug, n))
        a["delegated_from"] = self._rows(
            """SELECT d.law, d.n, d.sentence, d.status FROM delegations d
               WHERE d.target_law=? AND (d.target_article IS NULL OR d.target_article=?)""", (slug, n))
        a["precedents"] = self._rows(
            """SELECT p.id, p.court, p.date_hijri, p.publication, p.principle, c.relation, c.quote, p.source_url
               FROM precedent_cites c JOIN precedents p ON p.id=c.precedent
               WHERE c.law=? AND (c.n=? OR c.n IS NULL)""", (slug, n))
        return a

    def search(self, query: str, law: str | None = None, limit: int = 10) -> list[dict]:
        terms = [t for t in search_key(query).split() if t]
        if not terms:
            return []
        match = " AND ".join(f'"{t}"*' for t in terms)
        sql = """SELECT f.law, f.n, l.title AS law_title, a.label, a.text
                 FROM articles_fts f JOIN articles a ON a.law=f.law AND a.n=f.n JOIN laws l ON l.slug=f.law
                 WHERE articles_fts MATCH ?"""
        args: list = [match]
        if law:
            sql += " AND f.law=?"
            args.append(law)
        sql += " ORDER BY rank LIMIT ?"
        args.append(max(1, min(limit, 50)))
        return self._rows(sql, args)

    def delegations(self, law: str | None = None, status: str | None = None, delegate: str | None = None) -> list[dict]:
        sql = "SELECT d.*, l.title AS law_title FROM delegations d JOIN laws l ON l.slug=d.law WHERE 1=1"
        args: list = []
        for col, val in (("d.law", law), ("d.status", status), ("d.delegate", delegate)):
            if val:
                sql += f" AND {col}=?"
                args.append(val)
        return self._rows(sql + " ORDER BY d.law, d.n", args)

    def get_precedent(self, pid: str) -> dict | None:
        rows = self._rows("SELECT * FROM precedents WHERE id=?", (pid,))
        if not rows:
            return None
        p = rows[0]
        p["cites"] = self._rows("SELECT law, n, relation, quote FROM precedent_cites WHERE precedent=?", (pid,))
        return p
