"""Build and query the SQLite store.

Source of truth is the JSON under data/ (reviewable in git). The SQLite file
is a build artefact: `saudi-laws build` recreates it from scratch.

data/laws/<slug>/law.json          a law, regulation or decision, with its articles
data/laws/<slug>/delegations.json  delegation clauses found in that law, and what they link to
data/precedents/<id>.json          a published judgment and the articles it applies
"""

from __future__ import annotations

import gzip
import json
import os
import re
import sqlite3
import zlib
from pathlib import Path

from .amend_ops import added_articles
from .consolidate import consolidate
from .kinds import kind_of

from .normalize import fast_index_terms, fts_match_expr, index_key, normalize, search_key
from .ordinals import article_key

SCHEMA = """
CREATE TABLE laws (
  slug TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
  issuer TEXT, status TEXT, issued_hijri TEXT, published_hijri TEXT,
  instruments TEXT, parent TEXT, source_url TEXT, source_sha256 TEXT, fetched_at TEXT, note TEXT
);
CREATE TABLE law_flags (
  slug TEXT PRIMARY KEY REFERENCES laws(slug),
  strict_delegations INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE articles (
  law TEXT NOT NULL REFERENCES laws(slug),
  num TEXT NOT NULL,                   -- article number as cited: "21", "21-مكرر"
  seq INTEGER NOT NULL,                -- order on the page
  label TEXT,
  text TEXT NOT NULL,                  -- wording as the source shows it (for an amended article: often the original)
  changed INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'in_force',   -- in_force | repealed
  amendments TEXT NOT NULL DEFAULT '[]',     -- the source's amendment notes, which carry the amended wording
  current_text TEXT,                   -- wording after the latest amendment, when it could be built (see consolidate.py)
  consolidation TEXT,                  -- original | added | auto_ops | auto_whole | decree_ops | repealed | qadha_edition | needs_review
  PRIMARY KEY (law, num)
);
CREATE VIRTUAL TABLE articles_fts USING fts5(law UNINDEXED, num UNINDEXED, key);
CREATE TABLE delegations (
  id TEXT PRIMARY KEY, law TEXT NOT NULL, num TEXT NOT NULL,
  phrase TEXT, sentence TEXT, delegate TEXT, instrument TEXT,
  status TEXT NOT NULL,                -- detected | linked | verified | not_issued | rejected
  target_law TEXT, target_article TEXT, note TEXT
);
CREATE TABLE delegation_meta (
  id TEXT PRIMARY KEY REFERENCES delegations(id),
  method TEXT, confidence REAL, evidence TEXT
);
CREATE TABLE precedents (
  id TEXT PRIMARY KEY, court TEXT, case_no TEXT, judgment_no TEXT, date_hijri TEXT,
  publication TEXT, principle TEXT, summary TEXT, source_url TEXT,
  case_type TEXT,                      -- تجارية | عمالية | أحوال شخصية | جزائية | عامة | إدارية | تحكيم (classify.py)
  listed_as TEXT,                      -- court the MoJ portal lists it under, when the judgment's own text contradicts it
  level TEXT                           -- ابتدائي | استئناف | المحكمة العليا
);
CREATE TABLE precedent_aliases (old TEXT PRIMARY KEY, id TEXT NOT NULL);   -- addresses of duplicates dropped on reload
CREATE TABLE precedent_texts (
  id TEXT PRIMARY KEY, court_type TEXT, portal_id TEXT,
  judgment BLOB, appeal BLOB           -- zlib-compressed UTF-8, paragraphs separated by newlines
);
CREATE VIRTUAL TABLE precedents_fts USING fts5(pid UNINDEXED, key, content='', detail='column');
CREATE TABLE precedent_cites (
  precedent TEXT NOT NULL REFERENCES precedents(id), law TEXT NOT NULL, num TEXT,
  relation TEXT, quote TEXT
);
CREATE TABLE amendment_refs (
  law TEXT NOT NULL, num TEXT NOT NULL, note INTEGER NOT NULL,   -- index into the article's amendments list
  kind TEXT NOT NULL, number TEXT NOT NULL, date TEXT,           -- rd = royal decree (م/N), cm = Council of Ministers decision
  target TEXT                                                     -- slug of the amending instrument when held
);
CREATE INDEX amendrefs ON amendment_refs(law, num);
CREATE TABLE links (
  from_law TEXT NOT NULL, from_num TEXT NOT NULL, to_law TEXT NOT NULL, to_num TEXT,
  relation TEXT NOT NULL,              -- implements | related
  source TEXT, status TEXT NOT NULL    -- linked | verified
);
CREATE INDEX links_from ON links(from_law, from_num);
CREATE INDEX links_to ON links(to_law, to_num);
CREATE INDEX deleg_law ON delegations(law, num);
CREATE INDEX deleg_target ON delegations(target_law);
CREATE INDEX cites_law ON precedent_cites(law, num);
CREATE INDEX cites_precedent ON precedent_cites(precedent);
CREATE INDEX precedents_date ON precedents(date_hijri);
CREATE INDEX precedents_type ON precedents(case_type, date_hijri);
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
            (law["slug"], law["title"], kind_of(law), law.get("issuer"), law.get("status"),
             law.get("issued_hijri"), law.get("published_hijri"), json.dumps(law.get("instruments"), ensure_ascii=False),
             law.get("parent"), src.get("url"), src.get("sha256"), src.get("fetched_at"), law.get("note")),
        )
        if law.get("strict_delegations"):
            db.execute("INSERT OR REPLACE INTO law_flags VALUES (?, 1)", (law["slug"],))
        counts["laws"] += 1
        for seq, a in enumerate(added_articles(law["articles"])):
            cur, how = consolidate(a)
            if a.get("added_by_note"):
                cur, how = a["text"], "added"
            db.execute("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (law["slug"], a["num"], seq, a.get("label"), a["text"], int(a.get("changed", False)),
                        a.get("status", "in_force"), json.dumps(a.get("amendments", []), ensure_ascii=False), cur, how))
            db.execute("INSERT INTO articles_fts VALUES (?,?,?)",
                       (law["slug"], a["num"], index_key(' '.join([law['title'], a.get('label') or '', a['text'], *a.get('amendments', [])]))))
            counts["articles"] += 1
        deleg_file = law_file.parent / "delegations.json"
        if deleg_file.exists():
            for d in json.loads(deleg_file.read_text(encoding="utf-8")):
                t = d.get("target") or {}
                db.execute("INSERT INTO delegations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (d["id"], law["slug"], d["num"], d["phrase"], d["sentence"], d["delegate"],
                            d["instrument"], d["status"], t.get("law"), t.get("article"), d.get("note")))
                if d.get("method") or d.get("confidence") is not None or d.get("evidence"):
                    db.execute("INSERT OR REPLACE INTO delegation_meta VALUES (?,?,?,?)",
                               (d["id"], d.get("method"), d.get("confidence"), d.get("evidence")))
                counts["delegations"] += 1
        links_file = law_file.parent / "links.json"
        if links_file.exists():
            for k in json.loads(links_file.read_text(encoding="utf-8")):
                db.execute("INSERT INTO links VALUES (?,?,?,?,?,?,?)",
                           (k["from"]["law"], k["from"]["article"], k["to"]["law"], k["to"].get("article"),
                            k["relation"], k.get("source"), k["status"]))
                counts["links"] = counts.get("links", 0) + 1
    def _precedents():
        for p_file in sorted((data_dir / "precedents").glob("*.json")):
            if p_file.name.startswith("_"):
                continue
            yield json.loads(p_file.read_text(encoding="utf-8"))
        for p_file in sorted((data_dir / "precedents").glob("*.jsonl")):
            for line in p_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    yield json.loads(line)

    seen_ids: set[str] = set()
    rowid_by_id: dict[str, int] = {}
    meta_text_by_id: dict[str, str] = {}
    for p in _precedents():
        if p["id"] in seen_ids:
            continue
        seen_ids.add(p["id"])
        cur = db.execute("INSERT INTO precedents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (p["id"], p.get("court"), p.get("case_no"), p.get("judgment_no"), p.get("date_hijri"),
                          p.get("publication"), p.get("principle"), p.get("summary"), p.get("source_url"),
                          p.get("case_type"), p.get("listed_as"), p.get("level")))
        rowid_by_id[p["id"]] = cur.lastrowid
        meta_parts = " ".join(x for x in (p.get("principle"), p.get("summary")) if x)
        if meta_parts:
            meta_text_by_id[p["id"]] = meta_parts
        for c in p.get("cites", []):
            db.execute("INSERT INTO precedent_cites VALUES (?,?,?,?,?)",
                       (p["id"], c["law"], None if c.get("article") is None else str(c["article"]),
                        c.get("relation"), c.get("quote")))
        counts["precedents"] += 1
    fts_batch: list[tuple[int, str, str]] = []
    for t_file in sorted((data_dir / "precedent-texts").glob("*.jsonl.gz")):
        with gzip.open(t_file, "rt", encoding="utf-8") as f:
            for line in f:
                t = json.loads(line)
                pid = t["id"]
                if pid in seen_ids:
                    jtxt = t.get("judgment", "") or ""
                    atxt = t.get("appeal", "") or ""
                    db.execute("INSERT OR REPLACE INTO precedent_texts VALUES (?,?,?,?,?)",
                               (pid, t.get("court_type"), t.get("portal_id"),
                                zlib.compress(jtxt.encode("utf-8"), 9),
                                zlib.compress(atxt.encode("utf-8"), 9)))
                    terms = fast_index_terms(" ".join(x for x in (meta_text_by_id.pop(pid, ""), jtxt, atxt) if x))
                    if terms:
                        fts_batch.append((rowid_by_id[pid], pid, terms))
                        if len(fts_batch) >= 2000:
                            db.executemany("INSERT INTO precedents_fts(rowid, pid, key) VALUES (?,?,?)", fts_batch)
                            fts_batch.clear()
                    counts["texts"] = counts.get("texts", 0) + 1
    for pid, meta_parts in meta_text_by_id.items():
        terms = fast_index_terms(meta_parts)
        if terms:
            fts_batch.append((rowid_by_id[pid], pid, terms))
    if fts_batch:
        db.executemany("INSERT INTO precedents_fts(rowid, pid, key) VALUES (?,?,?)", fts_batch)
        fts_batch.clear()
    aliases = data_dir / "precedents" / "_aliases.json"
    if aliases.exists():
        for old, new in json.loads(aliases.read_text(encoding="utf-8")).items():
            if new in seen_ids and old not in seen_ids:
                db.execute("INSERT OR REPLACE INTO precedent_aliases VALUES (?,?)", (old, new))
    _amendment_refs(db)
    from .decree_ops import improve
    n = improve(db)
    if n:
        counts["decree_ops"] = n
    db.commit()
    db.close()
    return counts


def rebuild_precedents_fts(db_path: Path) -> int:
    """Create or rebuild the contentless precedents_fts index in-place on an existing SQLite DB."""
    db = sqlite3.connect(db_path)
    try:
        db.execute("DROP TABLE IF EXISTS precedents_fts")
        db.execute("CREATE VIRTUAL TABLE precedents_fts USING fts5(pid UNINDEXED, key, content='', detail='column')")
        batch: list[tuple[int, str, str]] = []
        n = 0
        for rowid, pid, prin, summ, jblob, ablob in db.execute("""
            SELECT p.rowid, p.id, p.principle, p.summary, pt.judgment, pt.appeal
            FROM precedents p LEFT JOIN precedent_texts pt ON pt.id = p.id
        """):
            jtxt = zlib.decompress(jblob).decode("utf-8", "ignore") if jblob else ""
            atxt = zlib.decompress(ablob).decode("utf-8", "ignore") if ablob else ""
            terms = fast_index_terms(" ".join(x for x in (prin, summ, jtxt, atxt) if x))
            if terms:
                batch.append((rowid, pid, terms))
                if len(batch) >= 2000:
                    db.executemany("INSERT INTO precedents_fts(rowid, pid, key) VALUES (?,?,?)", batch)
                    batch.clear()
                n += 1
        if batch:
            db.executemany("INSERT INTO precedents_fts(rowid, pid, key) VALUES (?,?,?)", batch)
        db.commit()
        return n
    finally:
        db.close()


AMENDED_NOTE = ("text is the wording the source shows; for an amended article this is usually the original. "
                "The amendments carry the amended wording, latest last. current_text is the wording after the latest "
                "amendment when it was built automatically from the notes (consolidation auto_ops or auto_whole; decree_ops = from "
                "the amending decree's own text when the note only names it; added = an "
                "article added by a later note; not reviewed by a person); merged / repealed = the article no longer "
                "stands; when consolidation is needs_review, read the notes to apply a partial amendment.")


def article_num(num) -> str:
    """Accept 21, "21", "21 مكرر", "21-مكرر", "المادة الحادية والعشرون"."""
    s = normalize(str(num)).strip()
    if re.fullmatch(r"\d+", s):
        return s
    m = re.fullmatch(r"(\d+)\s*-?\s*مكرر[اه]?", s)
    if m:
        return f"{m.group(1)}-مكرر"
    return article_key(str(num)) or s


class Store:
    def __init__(self, db_path: Path):
        self.db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        cache_mb = os.environ.get("SAUDI_LAWS_CACHE_MB", "").strip()
        if cache_mb.isdigit() and int(cache_mb) > 0:
            self.db.execute(f"PRAGMA cache_size = -{int(cache_mb) * 1024}")
        self.db.execute("PRAGMA temp_store = MEMORY")
        tbls = {r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        dcols = {r[1] for r in self.db.execute("PRAGMA table_info(delegations)").fetchall()}
        self._has_deleg_meta = "delegation_meta" in tbls
        self._has_inline_deleg_meta = {"method", "confidence", "evidence"}.issubset(dcols)
        self._has_law_flags = "law_flags" in tbls

    def _rows(self, sql: str, args=()) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql, args)]

    def list_laws(self, query: str | None = None, kind: str | None = None) -> list[dict]:
        sql = "SELECT slug, title, kind, status, issued_hijri, parent, (SELECT count(*) FROM articles a WHERE a.law=slug AND a.status='in_force') AS articles FROM laws WHERE 1=1"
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
        law["articles"] = self._rows("SELECT num, label, changed, status FROM articles WHERE law=? ORDER BY seq", (slug,))
        law["regulations_and_decisions"] = self._rows(
            "SELECT slug, title, kind FROM laws WHERE parent=? ORDER BY title", (slug,))
        amends = self._rows(
            """SELECT r.law, l.title, group_concat(DISTINCT r.num) AS articles FROM amendment_refs r
               JOIN laws l ON l.slug=r.law WHERE r.target=? GROUP BY r.law""", (slug,))
        if amends:
            law["amends"] = amends
        return law

    def get_article(self, slug: str, num) -> dict | None:
        n = article_num(num)
        rows = self._rows("SELECT * FROM articles WHERE law=? AND num=?", (slug, n))
        if not rows:
            return None
        a = rows[0]
        a["amendments"] = json.loads(a["amendments"])
        if a["amendments"]:
            a["reading_note"] = AMENDED_NOTE
            a["amendment_refs"] = self._rows(
                "SELECT note, kind, number, date, target FROM amendment_refs WHERE law=? AND num=? ORDER BY note", (slug, n))
        a["changed"] = bool(a["changed"])
        a["law_title"] = self._rows("SELECT title FROM laws WHERE slug=?", (slug,))[0]["title"]
        if self._has_deleg_meta:
            a["delegations"] = self._rows(
                """SELECT d.id, d.phrase, d.sentence, d.delegate, d.instrument, d.status, d.target_law, d.target_article,
                          l.title AS target_title, d.note, m.method, m.confidence, m.evidence
                   FROM delegations d LEFT JOIN laws l ON l.slug=d.target_law
                   LEFT JOIN delegation_meta m ON m.id=d.id
                   WHERE d.law=? AND d.num=? ORDER BY d.id""", (slug, n))
        elif self._has_inline_deleg_meta:
            a["delegations"] = self._rows(
                """SELECT d.id, d.phrase, d.sentence, d.delegate, d.instrument, d.status, d.target_law, d.target_article,
                          l.title AS target_title, d.note, d.method, d.confidence, d.evidence
                   FROM delegations d LEFT JOIN laws l ON l.slug=d.target_law
                   WHERE d.law=? AND d.num=? ORDER BY d.id""", (slug, n))
        else:
            a["delegations"] = self._rows(
                """SELECT d.id, d.phrase, d.sentence, d.delegate, d.instrument, d.status, d.target_law, d.target_article,
                          l.title AS target_title, d.note, NULL AS method, NULL AS confidence, NULL AS evidence
                   FROM delegations d LEFT JOIN laws l ON l.slug=d.target_law
                   WHERE d.law=? AND d.num=? ORDER BY d.id""", (slug, n))
        a["delegated_from"] = self._rows(
            """SELECT d.law, d.num, d.sentence, d.status FROM delegations d
               WHERE d.target_law=? AND (d.target_article IS NULL OR d.target_article=?)""", (slug, n))
        a["implementing_articles"] = self._rows(
            """SELECT k.to_law AS law, l.title AS law_title, k.to_num AS article, a.label, a.text, k.relation, k.status
               FROM links k JOIN laws l ON l.slug=k.to_law
               LEFT JOIN articles a ON a.law=k.to_law AND a.num=k.to_num
               WHERE k.from_law=? AND k.from_num=? ORDER BY k.relation, k.to_law, a.seq""", (slug, n))
        a["implements"] = self._rows(
            """SELECT k.from_law AS law, l.title AS law_title, k.from_num AS article, k.relation, k.status
               FROM links k JOIN laws l ON l.slug=k.from_law
               WHERE k.to_law=? AND k.to_num=?""", (slug, n))
        a["precedents"] = self._rows(
            """SELECT p.id, p.court, p.date_hijri, p.publication, p.principle, c.relation, c.quote, p.source_url
               FROM precedent_cites c JOIN precedents p ON p.id=c.precedent
               WHERE c.law=? AND (c.num=? OR c.num IS NULL)
               ORDER BY p.date_hijri DESC LIMIT 10""", (slug, n))
        a["precedents_total"] = self._rows(
            "SELECT count(*) AS n FROM precedent_cites WHERE law=? AND (num=? OR num IS NULL)", (slug, n))[0]["n"]
        return a

    def search(self, query: str, law: str | None = None, limit: int = 10) -> list[dict]:
        terms, match = fts_match_expr(query)
        if not match:
            return []
        sql = """SELECT f.law, f.num, l.title AS law_title, a.label, a.status, a.text, a.amendments
                 FROM articles_fts f JOIN articles a ON a.law=f.law AND a.num=f.num JOIN laws l ON l.slug=f.law
                 WHERE articles_fts MATCH ?"""
        args: list = [match]
        if law:
            sql += " AND f.law=?"
            args.append(law)
        sql += " ORDER BY rank LIMIT ?"
        args.append(max(1, min(limit, 50)))
        rows = self._rows(sql, args)
        for r in rows:
            r["amendments"] = json.loads(r["amendments"])
        return rows

    def delegations(self, law: str | None = None, status: str | None = None, delegate: str | None = None) -> list[dict]:
        sql = "SELECT d.*, l.title AS law_title FROM delegations d JOIN laws l ON l.slug=d.law WHERE 1=1"
        args: list = []
        for col, val in (("d.law", law), ("d.status", status), ("d.delegate", delegate)):
            if val:
                sql += f" AND {col}=?"
                args.append(val)
        return self._rows(sql + " ORDER BY d.law, d.id", args)

    def find_precedents(self, law: str, article: str | None = None, court: str | None = None,
                        limit: int = 20, offset: int = 0) -> list[dict]:
        sql = """SELECT p.id, p.court, p.case_type, p.date_hijri, p.publication, c.num AS article, c.quote, p.source_url
                 FROM precedent_cites c JOIN precedents p ON p.id=c.precedent WHERE c.law=?"""
        args: list = [law]
        if article:
            sql += " AND c.num=?"
            args.append(article_num(article))
        if court:
            sql += " AND (p.court LIKE ? OR p.case_type=?)"
            args += [f"%{court}%", court]
        sql += " ORDER BY p.date_hijri DESC LIMIT ? OFFSET ?"
        return self._rows(sql, tuple(args) + (min(limit, 100), offset))

    def get_precedent(self, pid: str) -> dict | None:
        rows = self._rows("SELECT * FROM precedents WHERE id=?", (pid,))
        if not rows:
            alias = self._rows("SELECT id FROM precedent_aliases WHERE old=?", (pid,))
            rows = self._rows("SELECT * FROM precedents WHERE id=?", (alias[0]["id"],)) if alias else []
        if not rows:
            return None
        p = rows[0]
        p["cites"] = self._rows("SELECT law, num, relation, quote FROM precedent_cites WHERE precedent=?", (pid,))
        t = self.db.execute("SELECT court_type, portal_id, judgment, appeal FROM precedent_texts WHERE id=?", (pid,)).fetchone()
        p["court_type"], p["portal_id"] = (t[0], t[1]) if t else (None, None)
        p["judgment_text"] = zlib.decompress(t[2]).decode("utf-8") if t and t[2] else ""
        p["appeal_text"] = zlib.decompress(t[3]).decode("utf-8") if t and t[3] else ""
        return p


def _amendment_refs(db) -> None:
    from .amendrefs import decision_keys, law_issuing_keys, refs
    from .quality import garbled, placeholder

    # Collect held instruments, excluding withheld records and preferring clean digital decisions over OCR and promulgating laws
    held_dec: dict[tuple[str, str, str], tuple[int, int, str]] = {}
    held_law: dict[tuple[str, str, str], tuple[int, int, str]] = {}
    all_rows = db.execute(
        "SELECT slug, kind, title, instruments, issued_hijri, note FROM laws"
    ).fetchall()
    for slug, kind, title, inst, hijri, note in all_rows:
        if placeholder(title or ""):
            continue
        if kind in ("decision", "agreement"):
            art_rows = db.execute("SELECT coalesce(text, '') FROM articles WHERE law=? ORDER BY seq", (slug,)).fetchall()
            texts = [r[0] for r in art_rows]
            if texts and garbled(texts):
                continue
            first_text = texts[0] if texts else ""
            keys = decision_keys(slug, title or "", inst, hijri, first_text)
            if not keys:
                continue
            total_len = sum(len(t) for t in texts)
            bidi = sum(t.count("\u200e") + t.count("\u200f") for t in texts)
            is_ocr = ("(OCR)" in (note or "")) or (total_len > 0 and bidi * 1000 > total_len) or slug.startswith("reg-ncar-")
            rank = (1 if is_ocr else 0, len(slug), slug)
            for k in keys:
                if k not in held_dec or rank < held_dec[k]:
                    held_dec[k] = rank
        else:
            keys = law_issuing_keys(inst)
            if not keys:
                continue
            art_rows = db.execute("SELECT coalesce(text, '') FROM articles WHERE law=? ORDER BY seq", (slug,)).fetchall()
            texts = [r[0] for r in art_rows]
            if texts and garbled(texts):
                continue
            rank = (0 if kind == "law" else 1, len(slug), slug)
            for k in keys:
                if k not in held_law or rank < held_law[k]:
                    held_law[k] = rank

    rows = db.execute("SELECT law, num, amendments FROM articles WHERE amendments != '[]'").fetchall()
    for law, num, notes in rows:
        for i, note in enumerate(json.loads(notes)):
            for r in refs(note):
                k = (r["kind"], r["number"], r["year"])
                target = None
                hit = held_dec.get(k)
                if hit and hit[2] != law:
                    target = hit[2]
                else:
                    lhit = held_law.get(k)
                    if lhit and lhit[2] != law:
                        target = lhit[2]
                db.execute("INSERT INTO amendment_refs VALUES (?,?,?,?,?,?,?)",
                           (law, num, i, r["kind"], r["number"], r["date"], target))
