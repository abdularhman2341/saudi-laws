"""The public site «الأنظمة السعودية» and the public MCP endpoint, in one process.

Run:  saudi-laws-web --port 8000
Env:  SAUDI_LAWS_DB      path to saudi-laws.db (read only; default build/saudi-laws.db)
      SAUDI_LAWS_INBOX   folder for reports and contributions (default ./inbox)
      SITE_URL           public base URL, for canonical links and the sitemap
      CF_BEACON_TOKEN    Cloudflare Web Analytics token (cookieless); empty = no analytics
      SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, REPORT_TO, REPORT_FROM   optional mail on each report

Pages are rendered on the server from the SQLite store, so every page is a plain link
that search engines read and that works without JavaScript.
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import hmac
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, unquote

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..amendrefs import decision_keys, law_issuing_keys, refs as amend_refs, refs_with_spans
from ..consolidate import CURRENT
from ..kinds import agreement_doc_role
from .. import quality
from ..normalize import fts_match_expr, normalize, normalize_with_map, search_key, strip_ar_prefix
from ..store import Store, article_num
from . import inbox
from . import judgment as jud
from .ratelimit import RateLimitMiddleware

HERE = Path(__file__).parent
KIND_LABEL = {"law": "نظام", "executive_regulation": "لائحة تنفيذية", "rules": "قواعد", "decision": "قرار",
              "agreement": "اتفاقية دولية"}
KIND_DEF = {"law": "النظام", "executive_regulation": "اللائحة", "rules": "القواعد", "decision": "القرار",
            "agreement": "الاتفاقية"}
KIND_PLURAL = {"law": "الأنظمة", "executive_regulation": "اللوائح", "rules": "اللوائح", "decision": "القرارات",
               "agreement": "الاتفاقيات الدولية"}

BASIC_LAW_ORDER = (
    "basic-law-of-governance",
    "council-of-ministers-law",
    "shura-council-law",
    "regions-law",
    "allegiance-council-law",
)
BASIC_LAW_META = {
    "basic-law-of-governance": "أمر ملكي أ/٩٠",
    "council-of-ministers-law": "أمر ملكي أ/١٣",
    "shura-council-law": "أمر ملكي أ/٩١",
    "regions-law": "أمر ملكي أ/٩٢",
    "allegiance-council-law": "أمر ملكي أ/١٣٥",
}
_ORG_TITLE_RE = re.compile(
    r"^(?:تنظيم|التنظيم|الترتيبات|ترتيبات|النظام\s+الأساس\s+ل|قواعد|القواعد|ضوابط|الضوابط|لائحة|اللائحة|آلية|الآلية)\b"
)
TIER_LABEL = {"basic": "نظام أساسي", "ordinary": "نظام عادي", "org": "تنظيم"}
TIER_PLURAL = {"basic": "الأنظمة الأساسية", "ordinary": "الأنظمة العادية", "org": "التنظيمات والترتيبات"}
REGION_PLURAL = {"arab": "الاتفاقيات العربية", "gcc": "اتفاقيات مجلس التعاون الخليجي", "intl": "الاتفاقيات الدولية الأخرى"}


def agreement_region(slug: str, title: str) -> str:
    """Classify international agreements (kind='agreement') into arab, gcc, or intl."""
    if slug.startswith("treaty-arab-"):
        return "arab"
    if slug.startswith("treaty-gcc-"):
        return "gcc"
    t = (title or "").replace("المملكة العربية السعودية", "")
    if "مجلس التعاون" in t or "الخليج العربية" in t or "الخليجية" in t:
        return "gcc"
    if any(k in t for k in ("العربية", "العربي", "الدول العربية", "جامعة الدول", "العالم العربي", "البلدان العربية")):
        return "arab"
    return "intl"


_EFF_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_EFF_DIAC = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_EFF_WORD_DAYS = {
    "ثلاثين": 30, "ستين": 60, "تسعين": 90,
    "مائة وعشرين": 120, "مئة وعشرين": 120,
    "مائة وخمسين": 150, "مئة وخمسين": 150,
    "مائة وثمانين": 180, "مئة وثمانين": 180, "مائة وثمانون": 180, "مئة وثمانون": 180,
    "ثلاثمائة وستين": 360, "ثلاثمئة وستين": 360,
    "سنة": 365, "عام": 365, "عامين": 730, "سنتين": 730,
    "ستة أشهر": 180, "ثلاثة أشهر": 90, "أربعة أشهر": 120, "تسعة أشهر": 270,
    "اثني عشر شهرا": 365, "اثنا عشر شهرا": 365,
}
_EFF_DELAY_RE = re.compile(
    r"(?:يعمل|ينفذ|يسري)\s+(?:به|بها|بالنظام|بالتنظيم|باللائحة|بهذا\s+(?:النظام|التنظيم)|بهذه\s+(?:اللائحة|القواعد)|بأحكامه(?:ا)?)\s+بعد\s+(?:مضي\s+|انقضاء\s+)?\(?\s*(?:(\d+)\s*\)?\s*(يوما|يوم|أيام|ايام|شهرا|شهر|أشهر|اشهر|سنة|سنوات)?|(مائة\s+وثمان[يو]ن|مئة\s+وثمان[يو]ن|مائة\s+وعشرين|مئة\s+وعشرين|مائة\s+وخمسين|مئة\s+وخمسين|ثلاثمائة\s+وستين|ثلاثمئة\s+وستين|تسعين|ستين|ثلاثين|تسعة\s+أشهر|ستة\s+أشهر|ثلاثة\s+أشهر|أربعة\s+أشهر|اثن[يا]\s+عشر\s+شهرا|سنة|سنتين|عامين|عام)\s*\)?)"
)


def parse_effective_delay(text: str | None) -> int | None:
    """Return entry-into-force delay in days if the article states «يعمل به بعد (N) يومًا/شهرًا/سنة»."""
    t = _EFF_DIAC.sub("", (text or "").translate(_EFF_DIG))
    m = _EFF_DELAY_RE.search(t)
    if not m:
        return None
    if m.group(1):
        n = int(m.group(1))
        u = m.group(2) or "يوم"
        if "شهر" in u or "أشهر" in u or "اشهر" in u:
            return n * 30
        if "سن" in u:
            return n * 365
        return n
    w = re.sub(r"\s+", " ", (m.group(3) or "").strip())
    return _EFF_WORD_DAYS.get(w)


def _extract_pub_date(instruments_raw: str | list | None) -> datetime.date | None:
    if isinstance(instruments_raw, str):
        try:
            items = json.loads(instruments_raw or "[]") or []
        except ValueError:
            items = []
    else:
        items = list(instruments_raw or [])
    for it in items:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(it).strip())
        if m:
            try:
                return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                pass
    return None


def law_tier(slug: str, kind: str, title: str) -> str:
    """Classify statutes (kind='law') along the Saudi legislative hierarchy:
    basic (الأنظمة الأساسية الخمسة بأمر ملكي), ordinary (الأنظمة العادية), org (التنظيمات والترتيبات)."""
    if kind != "law":
        return ""
    if slug in BASIC_LAW_META:
        return "basic"
    if _ORG_TITLE_RE.match((title or "").strip()):
        return "org"
    return "ordinary"

_AR = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def ar(value) -> str:
    """Arabic-Indic digits for interface numbers (not for statute text, which stays as the source wrote it)."""
    if isinstance(value, int):
        value = f"{value:,}".replace(",", "٬")
    return str(value).translate(_AR)


def hijri(value: str | None) -> str:
    if not value:
        return ""
    v = re.sub(r"\s*هـ\s*$", "", str(value)).replace("-", "/")
    return ar(v) + " هـ"


def issued(inst: str) -> str:
    raw = (inst or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return gdate(raw)
    s = re.sub(r"^(مرسوم ملكي|المرسوم الملكي)", "بالمرسوم الملكي", raw)
    s = re.sub(r"^(قرار مجلس الوزراء)", "بقرار مجلس الوزراء", s)
    s = re.sub(r"^(أمر ملكي|الأمر الملكي)", "بالأمر الملكي", s)
    s = re.sub(r"(\d+)\s*/\s*(\d+)\s*/\s*(\d{4})", r"\3/\2/\1", s)  # d/m/y → y/m/d as in the approved screens
    s = re.sub(r"(\d{4})/(\d)(?=/)", r"\1/0\2", s)
    s = re.sub(r"(\d{4}/\d\d)/(\d)\b", r"\1/0\2", s)
    return ar(s) + (" هـ" if re.search(r"\b1[34]\d\d\b", s) and "هـ" not in s else "")


_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def gdate(value: str | None) -> str:
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)", value or "")
    if not m:
        return ar(value or "")
    return ar(f"{int(m.group(3))} {_MONTHS[int(m.group(2)) - 1]} {m.group(1)}")


_MARK = re.compile(r"^\s*(?:[0-9\u0660-\u0669]+\s*[-\u2013/).]|\(?[\u0621-\u064A]{1,2}\s*[-\u2013)]|\([0-9\u0660-\u0669\u0621-\u064A]{1,3}\)|(?:أولا|ثانيا|ثالثا|رابعا|خامسا|سادسا|سابعا|ثامنا|تاسعا|عاشرا)[ًٌ]?\s*[:\-\u2013]?)")


def split_paras(text: str | None) -> list[str]:
    """Paragraphs of a text. Lines broken mid-sentence by a PDF (hard wraps) are joined back;
    a new paragraph starts after . : ؛ or at a clause marker («1-»، «أ-»، «(ب)»، «ثانيًا:»)."""
    out: list[str] = []
    for line in quality.clean_display_text(text).split("\n"):
        line = line.strip()
        if not line:
            continue
        if out and len(out[-1]) > 40 and not re.search(r"[.:؛!؟。]\s*$", out[-1]) and not _MARK.match(line):
            out[-1] += " " + line
        else:
            out.append(line)
    return out


def link_instruments_html(text: str, self_slug: str = "", prefer_dec_only: bool = False) -> str:
    """Escape text and link any held Council of Ministers decision, Royal Decree, or Royal Order mentioned inside it."""
    if not text or SITE is None:
        return str(escape(text or ""))
    if "مجلس" not in text and "مرسوم" not in text and "أمر" not in text and "امر" not in text:
        return str(escape(text))
    spans = refs_with_spans(text)
    if not spans:
        return str(escape(text))
    dec_map, all_map = SITE.instrument_index()
    lookup = dec_map if prefer_dec_only else all_map
    out: list[str] = []
    pos = 0
    for r in spans:
        tgt = lookup.get((r["kind"], r["number"], r["year"]))
        if not tgt or tgt["slug"] == self_slug:
            continue
        a, b = r["start"], r["end"]
        out.append(str(escape(text[pos:a])))
        out.append(
            f'<a class="instcite" href="/law/{quote(tgt["slug"])}" title="{escape(tgt["title"])}">'
            f'{escape(text[a:b])}</a>'
        )
        pos = b
    out.append(str(escape(text[pos:])))
    return "".join(out)


def _delegation_spans(text: str, inline_dels: list[dict] | None) -> list[tuple[int, int, dict]]:
    """Locate linked delegation phrases inside paragraph `text` using normalized matching,
    so inline clickable highlights work even after diacritic/hamza variations or amendments."""
    if not text or not inline_dels:
        return []
    norm_line, idx_map = normalize_with_map(text)
    if not norm_line or not idx_map:
        return []
    spans: list[tuple[int, int, dict]] = []

    def _add(ns: int, ne: int, d: dict) -> bool:
        if ns < 0 or ne <= ns or ne > len(idx_map):
            return False
        a, b = idx_map[ns], idx_map[ne - 1] + 1
        if a >= b:
            return False
        if any(sa < b and a < sb for sa, sb, _ in spans):
            return False
        spans.append((a, b, d))
        return True

    for d in inline_dels:
        phrase = normalize(d.get("phrase") or "").strip()
        if len(phrase) < 4:
            continue
        sent = normalize(d.get("sentence") or "").strip()
        pos = -1
        if sent and len(sent) >= len(phrase):
            s_idx = norm_line.find(sent[: min(len(sent), 80)])
            if s_idx >= 0:
                pos = norm_line.find(phrase, s_idx, min(len(norm_line), s_idx + len(sent) + 40))
        if pos < 0:
            pos = norm_line.find(phrase)
        if pos >= 0:
            _add(pos, pos + len(phrase), d)

    spans.sort(key=lambda x: x[0])
    return spans


def _render_inline_text(ptext: str, link_slug: str | None, inline_dels: list[dict] | None) -> str:
    d_spans = _delegation_spans(ptext, inline_dels)
    if not d_spans:
        return link_instruments_html(ptext, self_slug=link_slug) if link_slug is not None else str(escape(ptext))
    out: list[str] = []
    pos = 0
    for a, b, d in d_spans:
        seg = ptext[pos:a]
        out.append(link_instruments_html(seg, self_slug=link_slug) if link_slug is not None else str(escape(seg)))
        cls = "del-ref is-verified" if d.get("verified") else "del-ref"
        tip = d.get("target_title") or "عرض القرار أو اللائحة المرتبطة"
        out.append(
            f'<button type="button" class="{cls}" data-del-id="{escape(d["id"])}" '
            f'aria-haspopup="dialog" aria-expanded="false" title="{escape(tip)}">{escape(ptext[a:b])}</button>'
        )
        pos = b
    tail = ptext[pos:]
    out.append(link_instruments_html(tail, self_slug=link_slug) if link_slug is not None else str(escape(tail)))
    return "".join(out)


def paras(text: str | None, changed: set | None = None, note: str = "", link_slug: str | None = None,
          inline_dels: list[dict] | None = None) -> Markup:
    html = []
    ps = split_paras(text)
    if changed is not None and ps and all(_pkey(x) in changed for x in ps):
        changed = None  # whole article amended: the state line above says it once, no per-paragraph marks
    for ptext in ps:
        rendered = _render_inline_text(ptext, link_slug, inline_dels)
        if changed is not None and _pkey(ptext) in changed:
            html.append(f'<p class="amended">{rendered}{f' <span class="am">{note}</span>' if note else ''}</p>')
        else:
            html.append(f"<p>{rendered}</p>")
    return Markup("".join(html))


def _pkey(p: str) -> str:
    return search_key(p)


def changed_paras(current: str | None, original: str | None) -> set:
    """Paragraphs of the current wording that are not in the original wording."""
    orig = {_pkey(p) for p in split_paras(original)}
    return {_pkey(p) for p in split_paras(current) if _pkey(p) not in orig}


def diff_html(original: str | None, current: str | None) -> Markup:
    """Word-level visual diff between original and current article text (<ins>/<del>)."""
    old_t = "\n".join(split_paras(original))
    new_t = "\n".join(split_paras(current))
    if not old_t or not new_t:
        return Markup("")
    a = re.findall(r"\n|\S+|\s+", old_t)
    b = re.findall(r"\n|\S+|\s+", new_t)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    parts: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            parts.append(str(escape("".join(a[i1:i2]))))
        elif tag == "delete":
            seg = "".join(a[i1:i2])
            if seg.strip():
                parts.append(f'<del class="ddel">{escape(seg)}</del>')
        elif tag == "insert":
            seg = "".join(b[j1:j2])
            if seg.strip():
                parts.append(f'<ins class="dins">{escape(seg)}</ins>')
        elif tag == "replace":
            dseg = "".join(a[i1:i2])
            iseg = "".join(b[j1:j2])
            if dseg.strip():
                parts.append(f'<del class="ddel">{escape(dseg)}</del>')
            if iseg.strip():
                parts.append(f'<ins class="dins">{escape(iseg)}</ins>')
    joined = "".join(parts)
    paras_html = [f"<p>{p.strip()}</p>" for p in joined.split("\n") if p.strip()]
    return Markup("".join(paras_html))


env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape(["html", "xml"]),
                  trim_blocks=True, lstrip_blocks=True)
env.globals.update(changed_paras=changed_paras, CURRENT=CURRENT, KIND_PLURAL=KIND_PLURAL)
env.filters.update(chunks=lambda xs, n: [xs[i:i + n] for i in range(0, len(xs), n)], gdate=gdate, issued=issued, ar=ar, hijri=hijri, paras=paras, kind=lambda k: KIND_LABEL.get(k, k), the=lambda k: KIND_DEF.get(k, k), url=lambda s: quote(str(s)))


class Site:
    def __init__(self, db_path: Path):
        self.store = Store(db_path)
        self.db = self.store.db
        self.withheld = quality.withheld_for(str(db_path))
        self.ocr = quality.ocr_for(str(db_path))
        self.has_pfts = self._check_pfts()

    def _check_pfts(self) -> bool:
        try:
            row = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='precedents_fts_docsize'").fetchone()
            if not row:
                return False
            return bool(self.db.execute("SELECT 1 FROM precedents_fts_docsize LIMIT 1").fetchone())
        except Exception:
            return False

    def rows(self, sql, args=()):
        return [dict(r) for r in self.db.execute(sql, args)]

    @lru_cache(maxsize=1)
    def vocab(self) -> dict[str, int]:
        """Corpus vocabulary (normalized term → doc freq) for Arabic typo correction via fts5vocab."""
        try:
            self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp._avocab USING fts5vocab(main, articles_fts, row)")
            v = {r[0]: r[1] for r in self.db.execute("SELECT term, doc FROM temp._avocab WHERE length(term) >= 4 AND doc >= 3")}
            if len(v) < 300:
                v = {r[0]: r[1] for r in self.db.execute("SELECT term, doc FROM temp._avocab WHERE length(term) >= 4")}
            return v
        except Exception:
            return {}

    def correct_query(self, q: str) -> str | None:
        """Suggest a spelling-corrected Arabic legal query when exact/normalized search yields 0 results."""
        vocab = self.vocab()
        if not vocab:
            return None
        words = q.strip().split()
        if not words or len(words) > 10:
            return None
        vkeys = list(vocab.keys())
        changed = False
        fixed: list[str] = []
        for w in words:
            nw = search_key(w)
            bare = strip_ar_prefix(nw)
            if len(nw) < 4 or nw in vocab or (bare != nw and bare in vocab):
                fixed.append(w)
                continue
            cands = difflib.get_close_matches(nw, vkeys, n=8, cutoff=0.76)
            if not cands and bare != nw:
                cands = difflib.get_close_matches(bare, vkeys, n=8, cutoff=0.76)
            if not cands:
                fixed.append(w)
                continue
            # Prefer candidates matching the first letter and highest corpus frequency
            best = max(
                cands,
                key=lambda c: (
                    c[0] == nw[0],
                    difflib.SequenceMatcher(None, nw, c).ratio() >= 0.85,
                    vocab.get(c, 0),
                ),
            )
            # Restore readable final ة and leading ال to match the user's phrasing
            if w.endswith("ة") and best.endswith("ه"):
                best = best[:-1] + "ة"
            if w.startswith("ال") and not best.startswith("ال"):
                best = "ال" + best
            fixed.append(best)
            if search_key(best) != nw:
                changed = True
        if not changed:
            return None
        out = " ".join(fixed)
        return out if out != q.strip() else None

    @lru_cache(maxsize=1)
    def counts(self) -> dict:
        c = {r["kind"]: r["n"] for r in self.rows("SELECT kind, count(*) n FROM laws GROUP BY kind")}
        c["articles"] = self.rows("SELECT count(*) n FROM articles")[0]["n"]
        c["precedents"] = self.rows("SELECT count(*) n FROM precedents")[0]["n"]
        c["principles"] = self.rows(
            "SELECT count(*) n FROM precedents WHERE id LIKE 'sup-%' OR id LIKE 'bogsup-%' "
            "OR court LIKE '%المحكمة العليا%' OR court LIKE '%الإدارية العليا%'"
        )[0]["n"]
        return c

    @lru_cache(maxsize=1)
    def pending_effective_map(self) -> dict[str, dict]:
        """Map slug → {pub_date, delay_days, effective_date} for recently published instruments with a post-publication delay."""
        out: dict[str, dict] = {}
        for row in self.rows("SELECT slug, instruments FROM laws WHERE instruments LIKE '%202%'"):
            gd = _extract_pub_date(row["instruments"])
            if not gd or gd.year < 2025:
                continue
            arts = self.rows("SELECT text FROM articles WHERE law=? ORDER BY seq DESC LIMIT 4", (row["slug"],))
            for a in arts:
                days = parse_effective_delay(a["text"])
                if days:
                    eff = gd + datetime.timedelta(days=days)
                    out[row["slug"]] = {
                        "pub_date": gd,
                        "delay_days": days,
                        "effective_date": eff,
                        "pub": gdate(gd.isoformat()),
                        "effective": gdate(eff.isoformat()),
                    }
                    break
        return out

    def pending_effective(self, slug: str) -> dict | None:
        info = self.pending_effective_map().get(slug)
        if info and datetime.date.today() < info["effective_date"]:
            return info
        return None

    def titles(self) -> list[dict]:
        rows = self._titles_base()
        today = datetime.date.today()
        eff_map = self.pending_effective_map()
        out = []
        for r in rows:
            info = eff_map.get(r["slug"])
            if info and today < info["effective_date"] and (r["status"] or "ساري") == "ساري":
                out.append({**r, "status": "لم ينفذ بعد", "effective_info": info})
            else:
                out.append(r)
        return out

    @lru_cache(maxsize=1)
    def _titles_base(self) -> list[dict]:
        art_counts = {r["law"]: r["n"] for r in self.rows("SELECT law, count(*) n FROM articles GROUP BY law")}
        has_reg_set = {
            r["parent"] for r in self.rows(
                "SELECT DISTINCT parent FROM laws WHERE parent IS NOT NULL AND kind IN ('executive_regulation','rules')"
            )
        }
        agr_info = {
            r["slug"]: (r["chars"], r["head"])
            for r in self.rows(
                """SELECT l.slug, coalesce(sum(length(a.text)), 0) AS chars,
                          coalesce(min(substr(a.text, 1, 450)), '') AS head
                   FROM laws l LEFT JOIN articles a ON a.law=l.slug
                   WHERE l.kind='agreement' GROUP BY l.slug"""
            )
        }
        rows = self.rows("SELECT slug, title, kind, status, parent, issued_hijri FROM laws")
        for r in rows:
            r["n"] = art_counts.get(r["slug"], 0)
            r["has_reg"] = 1 if r["slug"] in has_reg_set else 0
            r["title"] = quality.display_title(r["title"])
            r["key"] = search_key(r["title"])
            m = re.search(r"(1[34]\d\d)", r.get("issued_hijri") or "")
            r["year_h"] = int(m.group(1)) if m else 0
            r["tier"] = law_tier(r["slug"], r["kind"], r["title"])
            if r["kind"] == "agreement":
                chars, head = agr_info.get(r["slug"], (0, ""))
                r["agr_role"] = agreement_doc_role(r["title"], r["n"], chars, head)
            else:
                r["agr_role"] = ""
            r["withheld"] = self.withheld.get(r["slug"])
            if r["withheld"] == "placeholder":
                r["title"] = "وثيقة عنوانها قيد المراجعة"
        return rows

    @lru_cache(maxsize=1)
    def instrument_index(self) -> tuple[dict[tuple[str, str, str], dict], dict[tuple[str, str, str], dict]]:
        """Authoritative lookup (kind, number, hijri_year) → {slug, title, kind} for held decisions & laws."""
        dec_best: dict[tuple[str, str, str], tuple[int, int, str, dict]] = {}
        law_best: dict[tuple[str, str, str], tuple[int, int, str, dict]] = {}
        first_texts = {
            r["law"]: r["text"] or ""
            for r in self.rows(
                "SELECT a.law, a.text FROM articles a JOIN (SELECT law, min(seq) s FROM articles GROUP BY law) m "
                "ON a.law=m.law AND a.seq=m.s"
            )
        }
        for row in self.rows("SELECT slug, kind, title, instruments, issued_hijri FROM laws"):
            slug = row["slug"]
            if self.withheld.get(slug):
                continue
            title = quality.display_title(row["title"])
            entry = {"slug": slug, "title": title, "kind": row["kind"]}
            if row["kind"] in ("decision", "agreement"):
                keys = decision_keys(slug, row["title"] or "", row["instruments"], row["issued_hijri"], first_texts.get(slug, ""))
                if not keys:
                    continue
                prio = 1 if (slug in self.ocr or slug.startswith("reg-ncar-")) else 0
                rank = (prio, len(slug), slug, entry)
                for k in keys:
                    if k not in dec_best or rank[:3] < dec_best[k][:3]:
                        dec_best[k] = rank
            else:
                keys = law_issuing_keys(row["instruments"])
                if not keys:
                    continue
                prio = 0 if row["kind"] == "law" else 1
                rank = (prio, len(slug), slug, entry)
                for k in keys:
                    if k not in law_best or rank[:3] < law_best[k][:3]:
                        law_best[k] = rank
        dec_map = {k: v[3] for k, v in dec_best.items()}
        all_map = {k: v[3] for k, v in law_best.items()}
        all_map.update(dec_map)
        return dec_map, all_map

    def law_meta(self, slug: str) -> dict | None:
        r = self.rows("SELECT * FROM laws WHERE slug=?", (slug,))
        if not r:
            return None
        law = r[0]
        if self.store._has_law_flags:
            fl = self.rows("SELECT strict_delegations FROM law_flags WHERE slug=?", (slug,))
            law["strict_delegations"] = int(fl[0]["strict_delegations"]) if fl else 0
        else:
            law["strict_delegations"] = int(law.get("strict_delegations") or 0)
        law["title"] = quality.display_title(law["title"])
        law["tier"] = law_tier(slug, law["kind"], law["title"])
        law["tier_label"] = TIER_LABEL.get(law["tier"], "")
        eff_info = self.pending_effective(slug)
        law["effective_info"] = eff_info
        if eff_info and (law.get("status") or "ساري") == "ساري":
            law["status"] = "لم ينفذ بعد"
        law["withheld"] = self.withheld.get(slug)
        law["ocr"] = slug in self.ocr
        if law["withheld"] == "placeholder":
            law["title"] = "وثيقة عنوانها قيد المراجعة"
        law["instruments"] = json.loads(law["instruments"] or "null") or []
        dec_map, _ = self.instrument_index()
        inst_linked = []
        for raw_i in law["instruments"]:
            s = str(raw_i).strip()
            tgt = None
            for ref in amend_refs(s):
                cand = dec_map.get((ref["kind"], ref["number"], ref["year"]))
                if cand and cand["slug"] != slug:
                    tgt = cand
                    break
            inst_linked.append({"raw": s, "formatted": issued(s), "target": tgt})
        law["instruments_linked"] = inst_linked
        law["n"] = self.rows("SELECT count(*) n FROM articles WHERE law=?", (slug,))[0]["n"]
        if law["parent"]:
            p = self.rows("SELECT slug, title FROM laws WHERE slug=?", (law["parent"],))
            law["parent_law"] = p[0] if p else None
        return law


def source_name(url: str | None) -> str:
    u = url or ""
    for host, name in (("boe.gov.sa", "هيئة الخبراء بمجلس الوزراء"), ("uqn.gov.sa", "جريدة أم القرى"),
                       ("ncar.gov.sa", "المركز الوطني للوثائق والمحفوظات"), ("hrsd.gov.sa", "وزارة الموارد البشرية"),
                       ("mc.gov.sa", "وزارة التجارة"), ("qadha.org.sa", "مركز قضاء"), ("moj.gov.sa", "وزارة العدل"),
                       ("bog.gov.sa", "ديوان المظالم"),
                       ("gstc.gov.sa", "الأمانة العامة للجان الزكوية والضريبية والجمركية"),
                       ("crsd.gov.sa", "الأمانة العامة للجان الفصل في منازعات الأوراق المالية"),
                       ("idc.gov.sa", "الأمانة العامة للجان الفصل في المنازعات والمخالفات التأمينية"),
                       ("bfc.gov.sa", "الأمانة العامة للجان المنازعات والمخالفات المصرفية والتمويلية"),
                       ("momah.gov.sa", "وزارة البلديات والإسكان"), ("moh.gov.sa", "وزارة الصحة"),
                       ("sama.gov.sa", "البنك المركزي السعودي"), ("saso.gov.sa", "هيئة المواصفات والمقاييس")):
        if host in u:
            return name
    m = re.match(r"https?://(?:www\.)?([^/]+)", u)
    return m.group(1) if m else "المصدر"


env.filters["source_name"] = source_name


_HEAD = re.compile(r"(الفصل|الباب|الفرع|القسم|تمهيد|أحكام عامة|التعريفات)")


def article_label(row) -> str:
    """One way to name an article everywhere: «المادة السابعة» or «المادة ٤٧»."""
    lab = (row.get("label") or "").strip()
    num = str(row.get("num") or row.get("article") or "")
    if lab and "ماد" in lab:
        lab = re.sub(r"\s*[:：]\s*[\d٠-٩]*\s*$", "", lab)   # «المادة العاشرة بعد المائة: ٥٠» (page number leak)
        return ar(lab)
    if lab and not _HEAD.search(lab) and lab.startswith("ال"):
        return "المادة " + lab          # «التاسعة عشرة» → «المادة التاسعة عشرة»
    if num.isdigit() and int(num) < len(_ORD):
        return "المادة " + _ORD[int(num)]
    return "المادة " + ar(num.replace("-", " "))


def count_noun(n: int, one: str, two: str, few: str, many: str) -> str:
    """Arabic number agreement: ١ مادة، مادتان، ٣ مواد، ١١ مادة."""
    if n == 1:
        return one
    if n == 2:
        return two
    if 3 <= n % 100 <= 10:
        return f"{ar(n)} {few}"
    return f"{ar(n)} {many}"


STATUS_LABEL = {"جاري العمل على النظام": "قيد التحديث في المصدر", "لاغي": "ملغى", "مشروع": "مشروع لم يصدر"}
env.filters["st"] = lambda v: STATUS_LABEL.get(v, v)
env.filters["lab"] = article_label
env.filters["mawad"] = lambda n: count_noun(int(n or 0), "مادة واحدة", "مادتان", "مواد", "مادة")
env.filters["ahkam"] = lambda n: count_noun(int(n or 0), "حكم واحد", "حكمان", "أحكام", "حكمًا")
env.filters["lawaeh"] = lambda n: count_noun(int(n or 0), "لائحة أو قرار واحد", "لائحتان أو قراران", "لوائح وقرارات", "لائحةً وقرارًا")


def render(request: Request, name: str, status: int = 200, cache: int = 600, **ctx) -> HTMLResponse:
    ctx.update(request=request, site_url=os.environ.get("SITE_URL", "").rstrip("/"),
               beacon=os.environ.get("CF_BEACON_TOKEN", ""), counts=SITE.counts())
    html = env.get_template(name).render(**ctx)
    headers = {"Cache-Control": f"public, max-age={cache}" if cache else "no-store"}
    return HTMLResponse(html, status_code=status, headers=headers)


def not_found(request: Request, what: str = "الصفحة") -> HTMLResponse:
    return render(request, "notfound.html", status=404, what=what, cache=60)


# ---------- pages ----------

_CORE_SLUGS = (
    "labor-law", "civil-transactions-law", "evidence-law", "sharia-procedure-law",
    "commercial-courts-law", "companies-law", "personal-status-law", "criminal-procedure-law",
)


async def home(request: Request):
    by_slug = {t["slug"]: t for t in SITE.titles() if not t.get("withheld")}
    basic_laws = [dict(by_slug[s], order_tag=BASIC_LAW_META[s]) for s in BASIC_LAW_ORDER if s in by_slug]
    quick_laws = [by_slug[s] for s in _CORE_SLUGS if s in by_slug]
    return render(request, "home.html", basic_laws=basic_laws, quick_laws=quick_laws, example=_home_example())


def _home_example(slug: str = "labor-law", num: str = "77") -> dict | None:
    """The real article shown on the home page under «مادة واحدة، وكل ما يتصل بها», read from the data."""
    if SITE.withheld.get(slug):
        return None
    a = SITE.store.get_article(slug, num)
    law = SITE.law_meta(slug)
    if not a or not law:
        return None
    gone = a.get("status") == "repealed" or a.get("consolidation") in ("repealed", "merged")
    has_cur = bool(a.get("current_text") and a.get("consolidation") in CURRENT and a.get("consolidation") != "added" and not gone)
    years = [y for note in a.get("amendments") or [] for y in re.findall(r"1[34]\d\d", note)]
    orig = re.search(r"1[34]\d\d", law.get("issued_hijri") or "")
    newest = (a.get("precedents") or [None])[0]
    implementing = len(a.get("implementing_articles") or []) + len(
        {d["target_law"] for d in a.get("delegations") or [] if d.get("target_law") and d.get("status") != "rejected"})
    return {
        "a": a, "law": law, "has_cur": has_cur,
        "text": a["current_text"] if has_cur else a["text"],
        "cur_year": ar(years[-1]) if has_cur and years else "",
        "orig_year": ar(orig.group(0)) if orig else "",
        "first_amend": _split_amend(a["amendments"][0])[0] if a.get("amendments") else "",
        "n_amend": len(a.get("amendments") or []),
        "newest": newest, "implementing": implementing,
    }


def _judgments_where(kind: str = "", law: str = "", q: str = "", level: str = "",
                     year: str = "", city: str = "", appeal: bool = False, source: str = "",
                     exclude_gstc: bool = False) -> tuple[str, str, list]:
    args: list = []
    lawf = ""
    where = " WHERE 1=1"
    if exclude_gstc:
        where += " AND p.id NOT LIKE 'gstc-%'"
    if law:
        lawf = " AND law=?"
        where += " AND p.id IN (SELECT precedent FROM precedent_cites WHERE law=?)"
        args.append(law)
    if kind:
        where += " AND p.case_type=?"
        args.append(kind)
    if level:
        where += " AND p.level=?"
        args.append(level)
    if source == "committees":
        where += " AND (p.id LIKE 'gstc-%' OR p.id LIKE 'crsd-%' OR p.id LIKE 'idc-%' OR p.id LIKE 'bfc-%')"
    elif source in ("moj", "bog", "gstc", "crsd", "idc", "bfc"):
        where += " AND p.id LIKE ?"
        args.append(f"{source}-%")
    if year and re.fullmatch(r"1[34]\d\d", year):
        where += " AND p.date_hijri LIKE ?"
        args.append(f"{year}%")
    if city:
        where += " AND p.court LIKE ?"
        args.append(f"% - {city}")
    if appeal:
        where += " AND EXISTS (SELECT 1 FROM precedent_texts pt WHERE pt.id=p.id AND length(pt.appeal) > 10)"
    if q:
        _, fts_m = fts_match_expr(q)
        if SITE.has_pfts and fts_m:
            where += " AND p.rowid IN (SELECT rowid FROM precedents_fts WHERE precedents_fts MATCH ?)"
            args.append(fts_m)
        else:
            where += " AND (p.principle LIKE ? OR p.summary LIKE ? OR p.id IN (SELECT precedent FROM precedent_cites WHERE quote LIKE ?))"
            args += [f"%{q}%", f"%{q}%", f"%{q}%"]
    return lawf, where, args


def recent_judgments(n: int, kind: str = "", law: str = "", q: str = "", offset: int = 0,
                     level: str = "", year: str = "", city: str = "", appeal: bool = False, source: str = "",
                     exclude_gstc: bool = False) -> list[dict]:
    """Newest judgments, each with the first article it cites (if any), level, appeal flag, and opening facts."""
    lawf, where, args = _judgments_where(kind, law, q, level, year, city, appeal, source, exclude_gstc=exclude_gstc)
    sql = f"""WITH page_p AS (
                  SELECT p.id, p.court, p.case_type, p.level, p.summary, p.date_hijri
                  FROM precedents p
                  {where}
                  ORDER BY p.date_hijri DESC LIMIT ? OFFSET ?
              )
              SELECT p.id, p.court, p.case_type, p.level, p.summary, p.date_hijri, c.law, c.num, c.quote,
                     l.title AS law_title, a.label,
                     EXISTS (SELECT 1 FROM precedent_texts pt WHERE pt.id=p.id AND length(pt.appeal) > 10) AS has_appeal
              FROM page_p p
              LEFT JOIN precedent_cites c ON c.rowid = (SELECT min(rowid) FROM precedent_cites WHERE precedent=p.id{lawf})
              LEFT JOIN laws l ON l.slug=c.law LEFT JOIN articles a ON a.law=c.law AND a.num=c.num
              ORDER BY p.date_hijri DESC"""
    qargs = [*args, n, offset]
    if law:
        qargs.append(law)
    rows = SITE.rows(sql, qargs)
    for r in rows:
        if r.get("law_title"):
            r["law_title"] = quality.display_title(r["law_title"])
        if r.get("summary"):
            r["summary"] = quality.clean_display_text(r["summary"])
        if r.get("quote"):
            r["quote"] = quality.clean_display_text(r["quote"])
        r["pdf_warning"] = quality.precedent_ocr_warning(r.get("summary") or "")
    return rows


def count_judgments(kind: str = "", law: str = "", q: str = "", level: str = "",
                    year: str = "", city: str = "", appeal: bool = False, source: str = "") -> int:
    if not any([kind, law, q, level, year, city, appeal, source]):
        return case_type_counts().get("", 0)
    if kind and not any([law, q, level, year, city, appeal, source]):
        return case_type_counts().get(kind, 0)
    _lawf, where, args = _judgments_where(kind, law, q, level, year, city, appeal, source)
    return SITE.rows(f"SELECT count(*) n FROM precedents p {where}", args)[0]["n"]


# Case types in the order the tabs show them. The type is read from the judgment's own text (classify.py),
# because the MoJ portal files some commercial judgments under labor, personal status or criminal courts.
CASE_TYPES = [
    "تجارية", "زكوية وضريبية", "جمركية", "أوراق مالية", "إدارية",
    "تأمينية", "مصرفية وتمويلية", "جزائية", "تحكيم", "عامة", "عمالية", "أحوال شخصية",
]
JUDGMENT_SOURCES = {
    "moj": "وزارة العدل",
    "bog": "ديوان المظالم",
    "committees": "جميع اللجان شبه القضائية",
    "gstc": "اللجان الزكوية والضريبية والجمركية",
    "crsd": "لجان الأوراق المالية",
    "idc": "لجان التأمين",
    "bfc": "اللجان المصرفية والتمويلية",
}
_OLD_COURT = {"التجارية": "تجارية", "العامة": "عامة", "العمالية": "عمالية", "الأحوال الشخصية": "أحوال شخصية",
              "الجزائية": "جزائية", "الإدارية": "إدارية"}
_type_counts: dict | None = None
_jfacets: dict | None = None
_jtoplaws: list[dict] | None = None
_pcounts: dict | None = None
_pfacets_cache: dict[str, dict] = {}
_ptoplaws_cache: dict[str, list[dict]] = {}

PRINCIPLE_BUCKETS = {
    "supreme": "المحكمة العليا",
    "admin_supreme": "المحكمة الإدارية العليا",
}
PRINCIPLE_SUBS = {
    "": "المبادئ القضائية والقرارات التوحيدية الصادرة عن قمة الهرم القضائي في المملكة: المحكمة العليا في القضاء العام، والمحكمة الإدارية العليا في القضاء الإداري.",
    "supreme": "المبادئ والقرارات الصادرة عن المحكمة العليا والهيئة الدائمة في القضاء العام بالمملكة العربية السعودية.",
    "admin_supreme": "المبادئ القضائية التي قررتها المحكمة الإدارية العليا على قمة القضاء الإداري بديوان المظالم.",
}


def _principle_bucket_sql(bucket: str) -> str:
    if bucket == "supreme":
        return "(p.id LIKE 'sup-%' OR (p.court LIKE '%المحكمة العليا%' AND p.court NOT LIKE '%الإدارية%'))"
    if bucket == "admin_supreme":
        return "(p.id LIKE 'bogsup-%' OR p.court LIKE '%الإدارية العليا%')"
    return "(p.id LIKE 'sup-%' OR p.id LIKE 'bogsup-%' OR p.court LIKE '%المحكمة العليا%' OR p.court LIKE '%الإدارية العليا%')"


def principle_bucket_counts() -> dict[str, int]:
    global _pcounts
    if _pcounts is None:
        _pcounts = {
            b: SITE.rows(f"SELECT count(*) n FROM precedents p WHERE {_principle_bucket_sql(b)}")[0]["n"]
            for b in ("", "supreme", "admin_supreme")
        }
        _pcounts["bog_other"] = SITE.rows(
            "SELECT count(*) n FROM precedents WHERE id LIKE 'bog-%' AND principle IS NOT NULL AND length(principle) > 20"
        )[0]["n"]
        _pcounts["bfc_other"] = SITE.rows("SELECT count(*) n FROM precedents WHERE id LIKE 'bfc-%'")[0]["n"]
        _pcounts["idc_other"] = SITE.rows(
            "SELECT count(*) n FROM precedents WHERE id LIKE 'idc-%' AND level='مبدأ قضائي'"
        )[0]["n"]
    return _pcounts


def _page_window(page: int, pages: int) -> list[int | None]:
    """Return compact page numbers with None as ellipsis: e.g. [1, None, 4, 5, 6, None, 20]."""
    if pages <= 7:
        return list(range(1, pages + 1))
    keep = {1, pages, max(1, page - 1), page, min(pages, page + 1)}
    if page <= 3:
        keep.update({2, 3, 4})
    if page >= pages - 2:
        keep.update({pages - 3, pages - 2, pages - 1})
    out: list[int | None] = []
    for n in sorted(keep):
        if out and n - out[-1] > 1:
            out.append(None)
        out.append(n)
    return out


async def principles_index(request: Request):
    raw_bucket = request.query_params.get("court", "").strip()
    if raw_bucket == "bog":
        return RedirectResponse("/judgments?source=bog", 302)
    if raw_bucket == "committees":
        return RedirectResponse("/judgments?level=" + quote("مبدأ قضائي"), 302)
    bucket = raw_bucket if raw_bucket in PRINCIPLE_BUCKETS else ""
    kind = request.query_params.get("type", "").strip()
    if kind not in CASE_TYPES:
        kind = ""
    law = request.query_params.get("law", "").strip()
    year = request.query_params.get("year", "").strip()[:4]
    q = request.query_params.get("q", "").strip()[:100]
    page = max(1, int(request.query_params.get("page", "1") or 1))

    def _build_pwhere(query_text: str) -> tuple[str, list]:
        a: list = []
        w = f" WHERE {_principle_bucket_sql(bucket)}"
        if law:
            w += " AND p.id IN (SELECT precedent FROM precedent_cites WHERE law=?)"
            a.append(law)
        if kind:
            w += " AND p.case_type=?"
            a.append(kind)
        if year and re.fullmatch(r"1[34]\d\d", year):
            w += " AND p.date_hijri LIKE ?"
            a.append(f"{year}%")
        if query_text:
            _, fts_m = fts_match_expr(query_text)
            if SITE.has_pfts and fts_m:
                w += " AND p.rowid IN (SELECT rowid FROM precedents_fts WHERE precedents_fts MATCH ?)"
                a.append(fts_m)
            else:
                w += " AND (p.principle LIKE ? OR p.summary LIKE ? OR p.id IN (SELECT precedent FROM precedent_cites WHERE quote LIKE ?))"
                a += [f"%{query_text}%", f"%{query_text}%", f"%{query_text}%"]
        return w, a

    lawf = " AND law=?" if law else ""
    active_q = q
    corrected = ""
    where, args = _build_pwhere(active_q)

    bcounts = principle_bucket_counts()
    if not any([kind, law, year, active_q]):
        filtered_total = bcounts.get(bucket, 0)
    else:
        filtered_total = SITE.rows(f"SELECT count(*) n FROM precedents p {where}", tuple(args))[0]["n"]
        if filtered_total == 0 and active_q:
            cand = SITE.correct_query(active_q)
            if cand:
                w2, a2 = _build_pwhere(cand)
                ft2 = SITE.rows(f"SELECT count(*) n FROM precedents p {w2}", tuple(a2))[0]["n"]
                if ft2 > 0:
                    where, args, filtered_total, active_q, corrected = w2, a2, ft2, cand, cand

    order_sql = (
        "ORDER BY CASE WHEN p.id LIKE 'sup-%' OR p.id LIKE 'bogsup-%' THEN 0 "
        "WHEN p.court LIKE '%العليا%' THEN 1 ELSE 2 END, p.date_hijri DESC, p.id"
    )
    qargs = [*args, (page - 1) * 25]
    if law:
        qargs.append(law)
    rows = SITE.rows(
        f"""WITH page_p AS (
                SELECT p.id, p.court, p.case_type, p.level, p.judgment_no, p.principle, p.summary, p.date_hijri
                FROM precedents p
                {where}
                {order_sql}
                LIMIT 25 OFFSET ?
            )
            SELECT p.id, p.court, p.case_type, p.level, p.judgment_no, p.principle, p.summary, p.date_hijri,
                   c.law, c.num, c.quote, l.title AS law_title, a.label
            FROM page_p p
            LEFT JOIN precedent_cites c ON c.rowid = (SELECT min(rowid) FROM precedent_cites WHERE precedent=p.id{lawf})
            LEFT JOIN laws l ON l.slug=c.law
            LEFT JOIN articles a ON a.law=c.law AND a.num=c.num
            {order_sql}""",
        tuple(qargs),
    )
    for r in rows:
        if r.get("law_title"):
            r["law_title"] = quality.display_title(r["law_title"])
        if r.get("summary"):
            r["summary"] = quality.clean_display_text(r["summary"])
        if r.get("quote"):
            r["quote"] = quality.clean_display_text(r["quote"])
        if r.get("principle"):
            r["principle"] = quality.clean_display_text(r["principle"])

    tabs = [("", "كل المبادئ العليا", bcounts.get("", 0))] + [
        (b, PRINCIPLE_BUCKETS[b], bcounts[b]) for b in ("supreme", "admin_supreme") if bcounts.get(b)
    ]
    base_sql = _principle_bucket_sql(bucket)
    if bucket not in _pfacets_cache:
        _pfacets_cache[bucket] = {
            "types": [r["case_type"] for r in SITE.rows(
                f"SELECT case_type, count(*) n FROM precedents p WHERE {base_sql} AND case_type IS NOT NULL GROUP BY case_type ORDER BY n DESC"
            )],
            "years": [r["y"] for r in SITE.rows(
                f"SELECT substr(date_hijri,1,4) y, count(*) n FROM precedents p WHERE {base_sql} AND date_hijri GLOB '1[34][0-9][0-9]*' GROUP BY y ORDER BY y DESC LIMIT 20"
            )],
        }
    pfacets = _pfacets_cache[bucket]
    if bucket not in _ptoplaws_cache:
        tl_rows = SITE.rows(
            f"""SELECT c.law, l.title, count(DISTINCT c.precedent) n
                FROM precedents p JOIN precedent_cites c ON c.precedent=p.id JOIN laws l ON l.slug=c.law
                WHERE {base_sql}
                GROUP BY c.law ORDER BY n DESC LIMIT 8"""
        )
        for tl in tl_rows:
            tl["title"] = quality.display_title(tl["title"])
        _ptoplaws_cache[bucket] = tl_rows
    top_laws = _ptoplaws_cache[bucket]
    law_title = next((t["title"] for t in SITE.titles() if t["slug"] == law), "") if law else ""
    page_title = PRINCIPLE_BUCKETS[bucket] if bucket else "المبادئ القضائية العليا"
    pages = ((filtered_total - 1) // 25 + 1) if filtered_total else 1
    return render(
        request, "principles.html", rows=rows, filtered_total=filtered_total, bucket=bucket,
        bucket_labels=PRINCIPLE_BUCKETS, bcounts=bcounts, tabs=tabs, pfacets=pfacets,
        kind=kind, law=law, law_title=law_title, year=year, q=q, corrected=corrected, page=page,
        page_nums=_page_window(page, pages), top_laws=top_laws,
        page_title=page_title, page_sub=PRINCIPLE_SUBS[bucket], nav="principles",
    )


def case_type_counts() -> dict[str, int]:
    global _type_counts
    if _type_counts is None:
        _type_counts = {r["case_type"]: r["n"] for r in SITE.rows(
            "SELECT case_type, count(*) n FROM precedents WHERE case_type IS NOT NULL GROUP BY case_type")}
        _type_counts[""] = SITE.rows("SELECT count(*) n FROM precedents")[0]["n"]
    return _type_counts


def judgment_facets() -> dict:
    global _jfacets
    if _jfacets is None:
        levels = [r["level"] for r in SITE.rows(
            "SELECT level, count(*) n FROM precedents WHERE level IS NOT NULL AND trim(level)!='' GROUP BY level ORDER BY n DESC")]
        years = [r["y"] for r in SITE.rows(
            "SELECT substr(date_hijri, 1, 4) y, count(*) n FROM precedents WHERE date_hijri GLOB '1[34][0-9][0-9]*' GROUP BY y ORDER BY y DESC LIMIT 20")]
        cities_raw = SITE.rows("SELECT court, count(*) n FROM precedents WHERE court LIKE '% - %' GROUP BY court")
        city_counts: dict[str, int] = {}
        _non_city = ("المحكمة", "الدائرة", "اللجنة", "الهيئة", "لجنة", "دائرة", "محكمة", "هيئة")
        for r in cities_raw:
            c = r["court"].rsplit(" - ", 1)[1].strip()
            if c and len(c) <= 24 and not c.startswith(_non_city):
                city_counts[c] = city_counts.get(c, 0) + r["n"]
        cities = [c for c, _ in sorted(city_counts.items(), key=lambda x: -x[1])[:15]]
        present = {r["pfx"] for r in SITE.rows("SELECT substr(id, 1, instr(id, '-') - 1) pfx FROM precedents GROUP BY pfx")}
        has_bog = "bog" in present
        has_committees = bool(present & {"gstc", "crsd", "idc", "bfc"})
        sources: list[tuple[str, str]] = []
        if "moj" in present:
            sources.append(("moj", JUDGMENT_SOURCES["moj"]))
        if has_bog:
            sources.append(("bog", JUDGMENT_SOURCES["bog"]))
        if has_committees:
            sources.append(("committees", JUDGMENT_SOURCES["committees"]))
            for code in ("gstc", "crsd", "idc", "bfc"):
                if code in present:
                    sources.append((code, JUDGMENT_SOURCES[code]))
        _jfacets = {"levels": levels, "years": years, "cities": cities,
                    "has_bog": has_bog, "has_committees": has_committees, "sources": sources}
    return _jfacets


async def judgments_index(request: Request):
    kind = request.query_params.get("type", "")
    old = request.query_params.get("court", "")
    if old and not kind:
        kind = _OLD_COURT.get(old, old if old in CASE_TYPES else "")
    if kind not in CASE_TYPES:
        kind = ""
    law = request.query_params.get("law", "")
    level = request.query_params.get("level", "").strip()[:30]
    year = request.query_params.get("year", "").strip()[:4]
    city = request.query_params.get("city", "").strip()[:30]
    source = request.query_params.get("source", "").strip()
    if source not in JUDGMENT_SOURCES:
        source = ""
    appeal = request.query_params.get("appeal", "") in ("1", "true", "yes")
    q = request.query_params.get("q", "").strip()[:100]
    page = max(1, int(request.query_params.get("page", "1") or 1))
    active_q = q
    corrected = ""
    filtered_total = count_judgments(kind, law, active_q, level=level, year=year, city=city, appeal=appeal, source=source)
    if filtered_total == 0 and active_q:
        cand = SITE.correct_query(active_q)
        if cand:
            ft2 = count_judgments(kind, law, cand, level=level, year=year, city=city, appeal=appeal, source=source)
            if ft2 > 0:
                active_q, filtered_total, corrected = cand, ft2, cand
    rows = recent_judgments(30, kind, law, active_q, (page - 1) * 30, level=level, year=year, city=city, appeal=appeal, source=source)
    global _jtoplaws
    if _jtoplaws is None:
        tl_rows = SITE.rows("""SELECT c.law, l.title, count(DISTINCT c.precedent) n FROM precedent_cites c JOIN laws l ON l.slug=c.law
                               GROUP BY c.law ORDER BY n DESC LIMIT 8""")
        for tl in tl_rows:
            tl["title"] = quality.display_title(tl["title"])
        _jtoplaws = tl_rows
    top_laws = _jtoplaws
    law_title = next((t["title"] for t in SITE.titles() if t["slug"] == law), "") if law else ""
    counts = case_type_counts()
    tabs = [("", "كل الأحكام", counts.get("", 0))] + [(t, t, counts[t]) for t in CASE_TYPES if counts.get(t)]
    facets = judgment_facets()
    pages = ((filtered_total - 1) // 30 + 1) if filtered_total else 1
    return render(request, "judgments_index.html", rows=rows, total=counts[""], filtered_total=filtered_total,
                  kind=kind, law=law, law_title=law_title, level=level, year=year, city=city, source=source, appeal=appeal,
                  q=q, corrected=corrected, page=page, page_nums=_page_window(page, pages), top_laws=top_laws, tabs=tabs, facets=facets,
                  source_labels=JUDGMENT_SOURCES, nav="judgments")


def _sort_letter(key: str) -> str:
    k = key
    for pref in ("نظام ", "لائحه ", "اللائحه التنفيذيه لنظام ", "قرار ", "قواعد ", "تنظيم ", "اتفاقيه "):
        if k.startswith(pref):
            k = k[len(pref):]
            break
    if k.startswith("ال") and len(k) > 2:
        k = k[2:]
    ch = k[:1] or "؟"
    return "أ" if ch in ("ا", "أ", "إ", "آ") else ch


async def laws_index(request: Request):
    kind = request.query_params.get("kind", "law")
    if kind not in KIND_LABEL:
        kind = "law"
    tier = request.query_params.get("tier", "") if kind == "law" else ""
    if tier not in ("", "basic", "ordinary", "org"):
        tier = ""
    region = request.query_params.get("region", "") if kind == "agreement" else ""
    if region not in ("", "arab", "gcc", "intl"):
        region = ""
    dtype = request.query_params.get("dtype", "") if kind == "agreement" else ""
    if dtype not in ("", "full_text", "ratification", "summary_pdf"):
        dtype = ""
    sort = request.query_params.get("sort", "")
    if sort not in ("", "newest", "articles", "alpha"):
        sort = ""
    show_withheld = request.query_params.get("show") == "withheld"
    all_rows = [t for t in SITE.titles() if t["kind"] == kind or (kind == "executive_regulation" and t["kind"] == "rules")]
    withheld_rows = [t for t in all_rows if t.get("withheld")]
    clean_rows = [t for t in all_rows if not t.get("withheld")]
    tier_counts = {"all": len(clean_rows), "basic": 0, "ordinary": 0, "org": 0}
    region_counts = {"all": len(clean_rows), "arab": 0, "gcc": 0, "intl": 0}
    dtype_counts = {"all": 0, "full_text": 0, "ratification": 0, "summary_pdf": 0}
    basic_laws: list[dict] = []
    if kind == "law":
        by_slug = {t["slug"]: t for t in clean_rows}
        for t in clean_rows:
            tk = t.get("tier") or "ordinary"
            if tk in tier_counts:
                tier_counts[tk] += 1
        basic_laws = [dict(by_slug[s], order_tag=BASIC_LAW_META[s]) for s in BASIC_LAW_ORDER if s in by_slug]
    elif kind == "agreement":
        for t in clean_rows:
            rg = agreement_region(t["slug"], t["title"])
            t["region"] = rg
            region_counts[rg] += 1
    if show_withheld:
        rows = list(withheld_rows)
    elif kind == "law" and tier:
        rows = [t for t in clean_rows if t.get("tier") == tier]
    elif kind == "agreement" and region:
        rows = [t for t in clean_rows if t.get("region") == region]
    else:
        rows = list(clean_rows)
    if kind == "agreement" and not show_withheld:
        dtype_counts["all"] = len(rows)
        for t in rows:
            arole = t.get("agr_role") or "ratification"
            if arole in dtype_counts:
                dtype_counts[arole] += 1
        if dtype:
            rows = [t for t in rows if t.get("agr_role") == dtype]
    _AGR_ORDER = {"full_text": 0, "summary_pdf": 1, "ratification": 2}
    if sort == "newest":
        rows.sort(key=lambda t: (-t.get("year_h", 0), t["status"] != "ساري", t["key"]))
    elif sort == "articles":
        rows.sort(key=lambda t: (-(t.get("n") or 0), t["key"]))
    elif sort == "alpha":
        rows.sort(key=lambda t: _sort_letter(t["key"]) + " " + t["key"])
    elif kind == "law" and tier == "basic":
        order_idx = {s: idx for idx, s in enumerate(BASIC_LAW_ORDER)}
        rows.sort(key=lambda t: order_idx.get(t["slug"], 99))
    elif kind == "agreement":
        rows.sort(key=lambda t: (_AGR_ORDER.get(t.get("agr_role", ""), 2), -(t.get("n") or 0), t["key"]))
    else:
        rows.sort(key=lambda t: (t["status"] != "ساري", t["key"]))
    alpha_letters: list[str] = []
    if sort in ("", "alpha") and not show_withheld and tier != "basic":
        seen_l: set[str] = set()
        for t in rows:
            ch = _sort_letter(t["key"])
            t["letter"] = ch
            if ch not in seen_l and "ء" <= ch <= "ي":
                seen_l.add(ch)
                alpha_letters.append(ch)
        alpha_letters.sort()
    return render(request, "laws.html", kind=kind, tier=tier, tier_counts=tier_counts, tier_labels=TIER_PLURAL,
                  region=region, region_counts=region_counts, region_labels=REGION_PLURAL,
                  dtype=dtype, dtype_counts=dtype_counts,
                  basic_laws=basic_laws, sort=sort, rows=rows, withheld_n=len(withheld_rows),
                  show_withheld=show_withheld, alpha_letters=alpha_letters, nav="laws")


async def law_page(request: Request):
    slug = request.path_params["slug"]
    law = SITE.law_meta(slug)
    if not law:
        return not_found(request, "النظام")
    if law["withheld"]:
        return render(request, "withheld.html", law=law, reason=quality.REASONS[law["withheld"]])
    arts = fix_labels(SITE.rows("""SELECT num, label, changed, status, consolidation, amendments != '[]' AS has_am,
                        CASE WHEN consolidation IN ('auto_ops', 'auto_whole', 'decree_ops', 'qadha_edition', 'added') AND current_text IS NOT NULL
                             THEN current_text ELSE text END AS body,
                        substr(coalesce(current_text, text), 1, 140) AS head
                        FROM articles WHERE law=? ORDER BY seq""", (slug,)))
    under = SITE.rows("""SELECT slug, title, kind, (SELECT count(*) FROM articles a WHERE a.law=l.slug) AS n
                         FROM laws l WHERE parent=?
                         ORDER BY CASE kind WHEN 'executive_regulation' THEN 0 WHEN 'rules' THEN 1 ELSE 2 END, title""", (slug,))
    amends = SITE.rows("""SELECT r.law, l.title, group_concat(DISTINCT r.num) AS nums FROM amendment_refs r
                          JOIN laws l ON l.slug=r.law WHERE r.target=? GROUP BY r.law""", (slug,))
    for a in amends:
        nums = a["nums"].split(",")
        a["articles"] = SITE.rows(
            f"SELECT num, label FROM articles WHERE law=? AND num IN ({','.join('?' * len(nums))}) ORDER BY seq",
            (a["law"], *nums))
    linked = SITE.rows("""SELECT count(*) n FROM delegations WHERE target_law=?""", (slug,))[0]["n"]
    # a law whose articles delegate to a regulation or decision we have not found: say so, and say when it is new
    refers = SITE.rows("SELECT count(DISTINCT num) n FROM delegations WHERE law=? AND status != 'rejected'", (slug,))[0]["n"] \
        if law["kind"] == "law" and not under else 0
    m = re.search(r"(1[34]\d\d)", law.get("issued_hijri") or "")
    recent = bool(m) and int(m.group(1)) >= RECENT_HIJRI
    q = request.query_params.get("q", "").strip()
    hits = search_rows(q, law=slug, limit=50) if q else None
    # a short instrument (a decree, a decision) reads better as one text
    as_text = law["kind"] != "law" and len(arts) <= 3
    full = SITE.rows("SELECT num, label, text FROM articles WHERE law=? ORDER BY seq", (slug,)) if as_text else []
    jn = SITE.rows("SELECT count(DISTINCT precedent) n FROM precedent_cites WHERE law=?", (slug,))[0]["n"]
    agr_role = ""
    if law["kind"] == "agreement":
        total_chars = sum(len(a.get("body") or "") for a in arts)
        head_txt = (arts[0].get("body") or "")[:450] if arts else ""
        agr_role = agreement_doc_role(law["title"], len(arts), total_chars, head_txt)
    return render(request, "law.html", law=law, arts=arts, seqs=arts, under=under, under_n=len(under), amends=amends, refers=refers, recent=recent, linked=linked, jn=jn,
                  q=q, hits=hits, as_text=as_text, full=full, agr_role=agr_role,
                  amended=sum(1 for a in arts if a["changed"]), repealed=sum(1 for a in arts if a["status"] == "repealed"))


RECENT_HIJRI = 1446  # a law issued this year or later may not have its regulations yet


def fix_labels(rows: list[dict]) -> list[dict]:
    """A chapter heading stored as an article label («الفصل الأول : التعريفات») reads as «المادة ١»."""
    for r in rows:
        lab = r.get("label") or ""
        if not lab or ("ماد" not in lab and re.fullmatch(r"\d+(-مكرر)?", r["num"] or "")):
            n = r["num"]
            r["label"] = "المادة " + (_ORD[int(n)] if n.isdigit() and int(n) < len(_ORD) else ar(n.replace("-", " ")))
    return rows


_ORD = ["", "الأولى", "الثانية", "الثالثة", "الرابعة", "الخامسة", "السادسة", "السابعة", "الثامنة", "التاسعة", "العاشرة"]


def _split_amend(note: str) -> tuple[str, str]:
    """Amendment note → (what happened, quoted new wording if any)."""
    m = re.search(r"[\"“«](.+)[\"”»]", note, re.S)
    if m and len(m.group(1)) > 20:
        return _clean_what(note[:m.start()]), m.group(1).strip()
    return _clean_what(note), ""


def _clean_what(s: str) -> str:
    s = re.sub(r"[؛;,،]?\s*(?:لت?كون|ليكون|لتصبح|ليصبح)\s+(?:بالنص|كالآتي|كالتالي|على النحو).*$", "", s.strip(), flags=re.S)
    s = re.sub(r"^[\s\-–—•*]+", "", s.strip())
    return s.strip(" :؛;\n").rstrip(".") + "."


def _k(s: str) -> str:
    return re.sub(r"[^\w]", "", normalize(s or ""))


def issued_under(a: dict, linked: list[dict], pending: list[dict]) -> tuple[list[dict], list[dict]]:
    """What was issued under this article, to show right under its text: one card per linked regulation or
    decision (several delegation clauses can point at the same one), with its opening words; and the
    delegation clauses of the wording in force that we have not linked yet."""
    shown = a.get("current_text") if a.get("consolidation") in CURRENT else a.get("text")
    shown_k = _k(shown or "")
    cards: dict[str, dict] = {}
    for d in linked:
        c = cards.get(d["target_law"])
        if not c:
            meta = SITE.rows("""SELECT l.slug, l.title, l.kind, l.issued_hijri,
                                       (SELECT count(*) FROM articles x WHERE x.law=l.slug) AS n
                                FROM laws l WHERE l.slug=?""", (d["target_law"],))
            if not meta or SITE.withheld.get(d["target_law"]):
                continue
            c = cards[d["target_law"]] = dict(meta[0], article=None, excerpt="", sentence=d["sentence"],
                                              verified=(d.get("status") == "verified"))
            row = SITE.rows("SELECT num, label, text FROM articles WHERE law=? AND (? IS NULL OR num=?) ORDER BY seq LIMIT 1",
                            (d["target_law"], d["target_article"], d["target_article"]))
            if row:
                c["excerpt"] = row[0]["text"]
                if d["target_article"]:
                    c["article"] = row[0]
        elif d.get("status") == "verified":
            c["verified"] = True
        if shown_k and _k(d["sentence"]) in shown_k and _k(c["sentence"]) not in shown_k:
            c["sentence"] = d["sentence"]  # quote the clause of the wording in force
    seen, todo = set(), []
    if a.get("status") == "repealed" or a.get("consolidation") in ("repealed", "merged"):
        pending = []  # an article no longer in force delegates nothing now
    for d in pending:
        k = _k(d["sentence"])
        if k in seen or (shown_k and k not in shown_k):
            continue  # a clause of a superseded wording, or a repeat
        seen.add(k)
        todo.append(d)
    return list(cards.values()), todo


async def article_page(request: Request):
    slug, num = request.path_params["slug"], request.path_params["num"]
    if SITE.withheld.get(slug):
        return RedirectResponse(f"/law/{quote(slug)}", 302)
    a = SITE.store.get_article(slug, num)
    if not a:
        return not_found(request, "المادة")
    if a["num"] != num:
        return RedirectResponse(f"/law/{quote(slug)}/{quote(a['num'])}", 301)
    law = SITE.law_meta(slug)
    seqs = fix_labels(SITE.rows("SELECT num, label, changed, status FROM articles WHERE law=? ORDER BY seq", (slug,)))
    a["label"] = next((x["label"] for x in seqs if x["num"] == a["num"]), a["label"])
    i = next((k for k, s in enumerate(seqs) if s["num"] == a["num"]), 0)
    prev_a = seqs[i - 1] if i > 0 else None
    next_a = seqs[i + 1] if i + 1 < len(seqs) else None
    refs_by_note: dict[int, list[dict]] = {}
    for r in a.get("amendment_refs", []):
        refs_by_note.setdefault(r["note"], []).append(r)

    _REF_KIND_LABEL = {"rd": "مرسوم ملكي", "cm": "قرار مجلس الوزراء", "ro": "أمر ملكي"}
    _REF_PREFIX = {"rd": "بالمرسوم الملكي م/", "cm": "بقرار مجلس الوزراء رقم ", "ro": "بالأمر الملكي أ/"}

    def _resolve_target(r: dict) -> dict | None:
        tslug = r.get("target")
        if not tslug or SITE.withheld.get(tslug):
            return None
        rows = SITE.rows("SELECT slug, kind, title, source_url, issued_hijri FROM laws WHERE slug=?", (tslug,))
        if not rows:
            return None
        t = dict(rows[0])
        t["target_kind"] = t["kind"]
        t["title"] = quality.display_title(t["title"])
        t["source_name"] = source_name(t.get("source_url"))
        t["kind"] = r["kind"]
        t["kind_label"] = "نظام صادر بالأداة" if t["target_kind"] == "law" else _REF_KIND_LABEL.get(r["kind"], "قرار")
        t["number"] = r["number"]
        t["date"] = r.get("date") or ""
        t["ocr"] = tslug in SITE.ocr
        if t["target_kind"] in ("decision", "agreement"):
            art_rows = SITE.rows("SELECT text FROM articles WHERE law=? ORDER BY seq LIMIT 3", (tslug,))
            full_txt = "\n\n".join((x["text"] or "").strip() for x in art_rows if (x["text"] or "").strip())
            if len(full_txt) > 3200:
                full_txt = full_txt[:3200].rsplit(" ", 1)[0] + "…"
            t["excerpt"] = full_txt
        else:
            t["excerpt"] = ""
        return t

    history = []
    for k, note in enumerate(a["amendments"]):
        what, wording = _split_amend(note)
        nrefs = refs_by_note.get(k, [])
        targets = []
        seen_t: set[str] = set()
        pref_ref = None
        for r in nrefs:
            tgt = _resolve_target(r)
            if tgt and tgt["slug"] not in seen_t:
                seen_t.add(tgt["slug"])
                targets.append(tgt)
                if pref_ref is None:
                    pref_ref = r
        if pref_ref is None and nrefs:
            pref_ref = nrefs[-1]
        history.append({
            "what": what,
            "wording": wording,
            "ref": pref_ref,
            "refs": nrefs,
            "target": targets[0] if targets else None,
            "targets": targets,
        })
    last = next((h for h in reversed(history) if h["ref"]), None)
    amend_note, repeal_note, cur_year = Markup(""), Markup(""), ""
    if last:
        r = last["ref"]
        what_lbl = _REF_PREFIX.get(r["kind"], "بقرار مجلس الوزراء رقم ") + ar(r["number"])
        when = f" في {hijri(r['date'])}" if r.get("date") else ""
        link = f'<a href="/law/{quote(last["target"]["slug"])}">{what_lbl}</a>' if last["target"] else what_lbl
        amend_note = Markup(f"عُدّلت {link}{escape(when)}")
        if a.get("status") == "repealed" or a.get("consolidation") == "repealed":
            repeal_note = Markup(f"أُلغيت هذه المادة {link}{escape(when)}")
        y = re.search(r"1[34]\d\d", r.get("date") or "")
        cur_year = ar(y.group(0)) if y else ""
    orig_year = ""
    if law and law.get("issued_hijri"):
        y = re.search(r"1[34]\d\d", law["issued_hijri"])
        orig_year = ar(y.group(0)) if y else ""
    under_n = SITE.rows("SELECT count(*) n FROM laws WHERE parent=?", (slug,))[0]["n"]
    strict_mode = bool(law.get("strict_delegations"))
    linked = [
        d for d in a["delegations"]
        if d["target_law"] and d["status"] != "rejected" and (not strict_mode or d["status"] == "verified")
    ]
    pending = [d for d in a["delegations"] if not d["target_law"] and d["status"] != "rejected"]
    issued, pending_now = issued_under(a, linked, pending)
    inline_dels: list[dict] = []
    cards_by_slug = {c["slug"]: c for c in issued}
    for d in linked:
        c = cards_by_slug.get(d["target_law"])
        if not c or not (d.get("phrase") or "").strip():
            continue
        art_num = d.get("target_article") or (c["article"]["num"] if c.get("article") else None)
        art_label = ""
        excerpt = c.get("excerpt") or ""
        if art_num:
            arow = SITE.rows("SELECT num, label, coalesce(current_text, text) AS body FROM articles WHERE law=? AND num=?", (d["target_law"], art_num))
            if arow:
                art_label = article_label(arow[0])
                excerpt = arow[0]["body"] or excerpt
        excerpt_clean = quality.clean_display_text(excerpt)
        if len(excerpt_clean) > 420:
            excerpt_clean = excerpt_clean[:420].rsplit(" ", 1)[0] + "…"
        t_url = f"/law/{quote(d['target_law'])}" + (f"/{quote(art_num)}" if art_num else "")
        inline_dels.append({
            "id": d["id"],
            "phrase": d["phrase"],
            "sentence": d["sentence"],
            "verified": d["status"] == "verified",
            "status_label": "مُراجع" if d["status"] == "verified" else "ربط آلي",
            "target_law": d["target_law"],
            "target_title": quality.display_title(c["title"]),
            "target_kind_label": KIND_LABEL.get(c["kind"], "وثيقة"),
            "target_issued": hijri(c.get("issued_hijri")) if c.get("issued_hijri") else "",
            "target_article_label": art_label,
            "target_url": t_url,
            "excerpt": excerpt_clean,
            "evidence": (d.get("evidence") or "")[:200],
            "report_url": f"/report?type=link&law={quote(slug)}&num={quote(a['num'])}",
        })
    jn = SITE.rows("SELECT count(DISTINCT precedent) n FROM precedent_cites WHERE law=?", (slug,))[0]["n"]
    has_cur_diff = bool(a.get("current_text") and a.get("consolidation") in CURRENT and a.get("consolidation") != "added"
                        and a.get("status") != "repealed" and a.get("consolidation") not in ("repealed", "merged"))
    adiff = diff_html(a.get("text"), a.get("current_text")) if has_cur_diff else Markup("")
    return render(request, "article.html", a=a, law=law, seqs=seqs, prev_a=prev_a, next_a=next_a, jn=jn,
                  history=history, linked=linked, pending=pending, under_n=under_n, issued=issued, pending_now=pending_now,
                  inline_dels=inline_dels,
                  amend_note=amend_note, repeal_note=repeal_note, cur_year=cur_year, orig_year=orig_year, adiff=adiff)




_CITE_AT_NORM = re.compile(r"(?:ال|لل|بال|وال|وبال|فال)?(?:ماده|مواد)\s+")
_SAME_LAW_NORM = re.compile(r"من\s+(?:ذات\s+النظام|النظام\s+ذاته|نفس\s+النظام|النظام\s+نفسه)")


def _cite_end_norm(norm_line: str, start: int, law_title: str) -> int:
    """Find the end offset (in normalized text) of a statutory citation starting at `start`."""
    end = None
    nt = normalize(law_title or "").strip()
    if nt:
        pos = norm_line.find(nt, start)
        if 0 <= pos < start + 180:
            end = pos + len(nt)
        else:
            short = nt[5:] if nt.startswith("نظام ") and len(nt) > 10 else ""
            if short:
                pos = norm_line.find(short, start)
                if 0 <= pos < start + 180:
                    end = pos + len(short)
    if end is None:
        m_same = _SAME_LAW_NORM.search(norm_line, start, min(len(norm_line), start + 140))
        if m_same:
            end = m_same.end()
    if end is None:
        m_num = re.search(r"(?:\([^)]{1,30}\)|[0-9]+(?:\s*/\s*[0-9]+)?)", norm_line[start:start + 60])
        end = start + m_num.end() if m_num else min(len(norm_line), start + 40)
    # If another article mention starts before `end` (e.g., «المادة (93) والمادة (105) من ذات النظام»), stop before it
    m_next = _CITE_AT_NORM.search(norm_line, start + 6, end)
    if m_next:
        end = m_next.start()
        while end > start and norm_line[end - 1] in " ،,و":
            end -= 1
    return end


def _cite_spans(line: str, cites: list[dict]) -> list[tuple[int, int, dict]]:
    """Where in this paragraph each cited article is mentioned.
    Uses normalized matching so Arabic-Indic digits (٤١) and hamza variants (الاثبات/الإثبات)
    match reliably against stored ASCII-normalized quotes and law titles."""
    if not line or not cites:
        return []
    norm_line, idx_map = normalize_with_map(line)
    if not norm_line or not idx_map:
        return []

    spans: list[tuple[int, int, dict]] = []

    def add_norm_span(ns: int, ne: int, c: dict) -> bool:
        if ns < 0 or ne <= ns or ne > len(idx_map):
            return False
        a = idx_map[ns]
        b = idx_map[ne - 1] + 1
        if a >= b:
            return False
        if any(sa < b and a < sb for sa, sb, _ in spans):
            return False
        spans.append((a, b, c))
        return True

    for c in cites:
        matched = False
        nq = normalize(c.get("quote") or "").strip()
        # Pass 1: locate via normalized quote probe
        if len(nq) >= 24:
            probes = ([nq[95:155], nq[65:125], nq[30:90]] if len(nq) >= 155
                      else [nq[:min(len(nq), 60)]])
            for probe in probes:
                if len(probe) < 16:
                    continue
                ni = norm_line.find(probe)
                if ni < 0:
                    continue
                lo = max(0, ni - 20)
                hi = min(len(norm_line), ni + len(probe) + 40)
                num_s = str(c.get("num") or "").strip()
                cand = None
                for m in _CITE_AT_NORM.finditer(norm_line, lo, hi):
                    if cand is None:
                        cand = m
                    if num_s and re.search(r"(?:^|[\s(/])" + re.escape(num_s) + r"(?:\b|\s|\)|/)", norm_line[m.end():m.end() + 24]):
                        cand = m
                        break
                if cand:
                    ne = _cite_end_norm(norm_line, cand.start(), c.get("law_title") or "")
                    if add_norm_span(cand.start(), ne, c):
                        matched = True
                        break
        if matched:
            continue

        # Pass 2: direct normalized match by article number/ordinal + law title
        num = str(c.get("num") or "").strip()
        nt = normalize(c.get("law_title") or "").strip()
        if not num:
            continue
        pat_parts = [re.escape(num)]
        lab = normalize(c.get("label") or "").strip()
        if lab.startswith("الماده "):
            ord_word = lab[7:].strip()
            if ord_word and ord_word != num:
                pat_parts.append(re.escape(ord_word))
        num_re = re.compile(
            r"(?:ال|لل|بال|وال|وبال|فال)?(?:ماده|مواد)\s*(?:رقم\s*)?(?:\(\s*)?(?:" + "|".join(pat_parts) + r")(?:\b|\s|\)|/)"
        )
        for m in num_re.finditer(norm_line):
            window = norm_line[m.start():min(len(norm_line), m.start() + 180)]
            if (nt and nt in window) or _SAME_LAW_NORM.search(window):
                ne = _cite_end_norm(norm_line, m.start(), c.get("law_title") or "")
                if add_norm_span(m.start(), ne, c):
                    break

    return sorted(spans, key=lambda x: x[0])


def _linked(line: str, cites: list[dict]) -> str:
    html, pos = [], 0
    for a, b, c in _cite_spans(line, cites):
        href = f"/law/{quote(c['law'])}" + (f"/{quote(str(c['num']))}" if c.get("num") else "")
        html.append(link_instruments_html(line[pos:a]) + f'<a class="cite" href="{href}">{escape(line[a:b])}</a>')
        pos = b
    html.append(link_instruments_html(line[pos:]))
    return "".join(html)


def jblocks(text: str | None, cites: list[dict] | None = None, prefix: str = "sec") -> Markup:
    """Judgment text → semantic sections and paragraphs (see judgment.blocks): «الوقائع»، «الأسباب»، «نص الحكم»
    become anchored sections with headings even when published as a single paragraph.
    Mentions of the articles the judgment cites become links to those articles."""
    out: list[str] = []
    in_sec = False
    seen: dict[str, int] = {}
    for kind, label, body in jud.blocks(text):
        if kind == "head" or (kind == "label" and not body and not jud.PARTY.match(label)):
            sk = jud.section_kind(label) if kind == "head" else ""
            if sk:
                if in_sec:
                    out.append("</div>")
                n = seen.get(sk, 0) + 1
                seen[sk] = n
                sid = f"{prefix}-{sk}" if n == 1 else f"{prefix}-{sk}-{n}"
                out.append(f'<div class="jsec jsec-{sk}" id="{sid}"><h3>{escape(label)}</h3>')
                in_sec = True
            else:
                out.append(f"<h3>{escape(label)}</h3>")
        elif kind == "label":
            out.append(f'<p><b class="jlab">{escape(label)}:</b>{" " + _linked(body, cites or []) if body else ""}</p>')
        else:
            out.append("<p>" + _linked(body, cites or []) + "</p>")
    if in_sec:
        out.append("</div>")
    return Markup("".join(out))


env.filters["jblocks"] = jblocks
PORTAL = "https://laws.moj.gov.sa/ar/JudicialDecisionsList/"


_STUB_STRIP = re.compile(r"[\s.…()\-–—:،؛\[\]]+")


def _has_real_text(s: str | None) -> bool:
    return len(_STUB_STRIP.sub("", s or "")) >= 10


def _precedent(pid: str) -> dict | None:
    p = SITE.store.get_precedent(pid)
    if not p:
        return None
    for k in ("judgment_text", "appeal_text", "principle", "summary"):
        if p.get(k):
            p[k] = quality.clean_display_text(p[k])
    if not _has_real_text(p.get("judgment_text")):
        p["judgment_text"] = ""
    if not _has_real_text(p.get("appeal_text")):
        p["appeal_text"] = ""
    if not p.get("judgment_text") and p.get("appeal_text"):
        p["judgment_text"] = p["appeal_text"]
        p["appeal_text"] = ""
        p["appeal_only"] = True
    p["portal_url"] = f"{PORTAL}{p['court_type']}/{p['portal_id']}" if p.get("court_type") and p.get("portal_id") else None
    return p


def _judgment_doc_kind(p: dict) -> dict:
    """Distinguish judicial principles («مبدأ») and committee decisions («قرار») from court judgments («حكم»)."""
    pid = p.get("id") or ""
    court = p.get("court") or ""
    if (p.get("level") or "") == "مبدأ قضائي":
        return {"noun": "مبدأ", "def": "المبدأ", "body_head": "نص المبدأ", "date_label": "سنة المبدأ", "no_label": "رقم المبدأ"}
    if pid.startswith(("gstc-", "crsd-", "idc-", "bfc-", "bogsup-", "sup-")) or "المحكمة العليا" in court:
        return {"noun": "قرار", "def": "القرار", "body_head": "نص القرار", "date_label": "تاريخ القرار", "no_label": "رقم القرار"}
    if p.get("appeal_only"):
        return {"noun": "حكم", "def": "الحكم", "body_head": "حكم الاستئناف", "date_label": "تاريخ الحكم", "no_label": "رقم الحكم"}
    return {"noun": "حكم", "def": "الحكم", "body_head": "صك الحكم", "date_label": "تاريخ الحكم", "no_label": "رقم الحكم"}


def judgment_header(p: dict) -> list[str]:
    dk = _judgment_doc_kind(p)
    lines = [f"{dk['noun']} {p['court']}"]
    if p.get("case_type"):
        lines.append(f"نوع القضية: {p['case_type']}")
    if p.get("date_hijri"):
        lines.append(f"{dk['date_label']}: {hijri(p['date_hijri'])}")
    if p.get("judgment_no"):
        lines.append(f"{dk['no_label']}: {p['judgment_no']}")
    if p.get("case_no") and p["case_no"] != p.get("judgment_no"):
        lines.append(f"رقم القضية: {p['case_no']}")
    lines.append(f"المصدر: {p.get('publication') or 'منصة الأحكام القضائية، وزارة العدل'}")
    if p.get("portal_url") or p.get("source_url"):
        lines.append(p.get("portal_url") or p["source_url"])
    return lines


def _judgment_source(p: dict) -> dict:
    pid = p.get("id") or ""
    url = p.get("source_url") or ""
    if pid.startswith("bogsup-"):
        return {
            "org": "المحكمة الإدارية العليا — ديوان المظالم",
            "btn": "المدونة في بوابة ديوان المظالم",
            "desc": "مجموعة مبادئ المحكمة الإدارية العليا بديوان المظالم",
        }
    if pid.startswith("sup-"):
        return {
            "org": "المحكمة العليا",
            "btn": "المصدر الرسمي في وزارة العدل",
            "desc": "مجموعة المبادئ والقرارات الصادرة عن المحكمة العليا",
        }
    if pid.startswith("bog-") or "bog.gov.sa" in url:
        return {
            "org": "ديوان المظالم",
            "btn": "الحكم في بوابة ديوان المظالم",
            "desc": "مدونة الأحكام والمبادئ بديوان المظالم",
        }
    if pid.startswith("gstc-") or "gstc.gov.sa" in url:
        return {
            "org": "اللجان الزكوية والضريبية والجمركية",
            "btn": "القرار في بوابة اللجان الزكوية والضريبية والجمركية",
            "desc": "الأمانة العامة للجان الزكوية والضريبية والجمركية",
        }
    if pid.startswith("crsd-") or "crsd.gov.sa" in url:
        return {
            "org": "لجان منازعات الأوراق المالية",
            "btn": "القرار في بوابة لجان الأوراق المالية",
            "desc": "الأمانة العامة للجان الفصل في منازعات الأوراق المالية",
        }
    if pid.startswith("idc-") or "idc.gov.sa" in url:
        return {
            "org": "لجان المنازعات التأمينية",
            "btn": "المدونة في بوابة لجان التأمين",
            "desc": "الأمانة العامة للجان الفصل في المنازعات والمخالفات التأمينية",
        }
    if pid.startswith("bfc-") or "bfc.gov.sa" in url:
        return {
            "org": "اللجان المصرفية والتمويلية",
            "btn": "المدونة في بوابة اللجان المصرفية",
            "desc": "الأمانة العامة للجان المنازعات والمخالفات المصرفية والتمويلية",
        }
    return {
        "org": "وزارة العدل",
        "btn": "الحكم في منصة وزارة العدل",
        "desc": "منصة الأحكام القضائية بوزارة العدل",
    }


async def judgment_download(request: Request):
    p = _precedent(request.path_params["pid"])
    if not p or not p.get("judgment_text"):
        return not_found(request, "الحكم")
    appeal_clean, _ = jud.dedupe_appeal(p.get("judgment_text"), p.get("appeal_text"))
    body = "\n".join(judgment_header(p)) + "\n\n" + jud.clean_text(p["judgment_text"])
    if appeal_clean:
        body += "\n\nحكم الاستئناف\n\n" + jud.clean_text(appeal_clean)
    src = _judgment_source(p)
    dk = _judgment_doc_kind(p)
    pub_extra = f" ({p['publication']})" if p.get("publication") and p["publication"] not in src["desc"] else ""
    body += f"\n\n(نُشر هذا ال{dk['noun']} في {src['desc']}{pub_extra}. نُقل عن منصة «نسخة» للاطلاع، والمرجع هو المصدر الرسمي.)\n"
    safe_no = re.sub(r"[\\/]+", "-", str(p.get("judgment_no") or p["id"]))
    name = f"judgment-{safe_no}.txt"
    return Response(body.encode("utf-8"), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{quote(name, safe=".-_")}"', "Cache-Control": "public, max-age=600"})


async def judgment_word(request: Request):
    p = _precedent(request.path_params["pid"])
    if not p or not p.get("judgment_text"):
        return not_found(request, "الحكم")
    appeal_clean, _ = jud.dedupe_appeal(p.get("judgment_text"), p.get("appeal_text"))
    p["appeal_text"] = appeal_clean
    for c in p["cites"]:
        t = SITE.rows("SELECT title FROM laws WHERE slug=?", (c["law"],))
        c["law_title"] = quality.display_title(t[0]["title"]) if t else c["law"]
        if c.get("num"):
            lab = SITE.rows("SELECT label FROM articles WHERE law=? AND num=?", (c["law"], c["num"]))
            c["label"] = article_label({"label": lab[0]["label"] if lab else "", "num": c["num"]})
    page = str(request.url).rsplit("/word", 1)[0]
    if request.url.hostname not in ("localhost", "127.0.0.1", "testserver"):
        page = page.replace("http://", "https://", 1)
    safe_id = re.sub(r"[\\/]+", "-", str(p["id"]))
    safe_no = re.sub(r"[\\/]+", "-", str(p.get("judgment_no") or p["id"]))
    src = _judgment_source(p)
    dk = _judgment_doc_kind(p)
    name = f"{dk['noun']} {safe_no}.docx"
    return Response(jud.word(p, hijri, page, ar, source_desc=src["desc"]),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename=\"judgment-{quote(safe_id, safe='.-_')}.docx\"; filename*=UTF-8''{quote(name, safe='.-_')}",
                             "Cache-Control": "public, max-age=600"})


def _related_judgments(pid: str, cites: list[dict], limit: int = 3) -> list[dict]:
    """Other published judgments sharing cited articles with this one."""
    pairs = [(c["law"], c["num"]) for c in cites if c.get("law") and c.get("num")][:6]
    if not pairs:
        return []
    conds = " OR ".join("(c.law=? AND c.num=?)" for _ in pairs)
    args: list = [pid]
    for law, num in pairs:
        args.extend([law, num])
    args.append(limit)
    return SITE.rows(
        f"""SELECT p.id, p.court, p.case_type, p.date_hijri, p.summary, count(*) AS shared
            FROM precedent_cites c JOIN precedents p ON p.id=c.precedent
            WHERE c.precedent != ? AND ({conds})
            GROUP BY p.id ORDER BY shared DESC, p.date_hijri DESC LIMIT ?""",
        args,
    )


async def judgment_page(request: Request):
    p = _precedent(request.path_params["pid"])
    if not p:
        return not_found(request, "الحكم")
    if p["id"] != request.path_params["pid"]:     # a duplicate dropped on reload: send to the copy kept
        return RedirectResponse(f"/judgment/{quote(p['id'])}", status_code=301)
    appeal_clean, app_dup = jud.dedupe_appeal(p.get("judgment_text"), p.get("appeal_text"))
    p["appeal_text"] = appeal_clean
    _, j_dup = jud.blocks_with_info(p.get("judgment_text"))
    _, a_dup = jud.blocks_with_info(p.get("appeal_text"))
    deduped = bool(j_dup or a_dup or app_dup)
    cite_groups_map: dict[str, dict] = {}
    for c in p["cites"]:
        t = SITE.rows("SELECT title FROM laws WHERE slug=?", (c["law"],))
        c["law_title"] = quality.display_title(t[0]["title"]) if t else c["law"]
        if c["num"]:
            lab = SITE.rows("SELECT label FROM articles WHERE law=? AND num=?", (c["law"], c["num"]))
            c["label"] = lab[0]["label"] if lab else f"المادة {c['num']}"
        g = cite_groups_map.setdefault(c["law"], {"law": c["law"], "law_title": c["law_title"], "cites": []})
        g["cites"].append(c)
    secs = jud.sections(p.get("judgment_text"), "sec")
    if p.get("appeal_text"):
        secs.append({"id": "sec-appeal", "kind": "appeal", "label": "حكم الاستئناف"})
    related = _related_judgments(p["id"], p["cites"])
    copy_body = jud.clean_text(p["judgment_text"]) if p.get("judgment_text") else ""
    copy_appeal = jud.clean_text(p["appeal_text"]) if p.get("appeal_text") else ""
    pdf_warning = quality.precedent_ocr_warning(p.get("judgment_text") or p.get("summary") or "")
    ruling_summary = jud.extract_ruling(p.get("appeal_text")) or jud.extract_ruling(p.get("judgment_text"))
    ruling_is_appeal = bool(p.get("appeal_text") and jud.extract_ruling(p.get("appeal_text")))
    read_mins = jud.reading_minutes(p.get("judgment_text"), p.get("appeal_text"))
    return render(request, "judgment.html", p=p, dk=_judgment_doc_kind(p), copy_head="\n".join(judgment_header(p)),
                  copy_body=copy_body, copy_appeal=copy_appeal, deduped=deduped, pdf_warning=pdf_warning,
                  ruling_summary=ruling_summary, ruling_is_appeal=ruling_is_appeal, read_mins=read_mins,
                  src=_judgment_source(p), sections=secs, cite_groups=list(cite_groups_map.values()),
                  related=related, nav="judgments")


async def api_article_preview(request: Request):
    """Lightweight JSON for inline statutory article quick-preview drawer."""
    slug, num = request.path_params["slug"], request.path_params["num"]
    if SITE.withheld.get(slug):
        return JSONResponse({"error": "withheld"}, status_code=404)
    a = SITE.store.get_article(slug, num)
    if not a:
        return JSONResponse({"error": "not_found"}, status_code=404)
    law = SITE.law_meta(slug)
    if not law:
        return JSONResponse({"error": "not_found"}, status_code=404)
    has_cur = bool(a.get("current_text") and a.get("consolidation") in CURRENT and a.get("consolidation") != "added")
    gone = a.get("status") == "repealed" or a.get("consolidation") in ("repealed", "merged")
    body = a["text"] if gone else (a["current_text"] if (has_cur or a.get("consolidation") == "added") else a["text"])
    status_key = "repealed" if gone else ("amended" if (a.get("amendments") or a.get("consolidation") == "added") else "in_force")
    status_label = "ملغاة" if gone else ("مضافة بتعديل" if a.get("consolidation") == "added" else ("معدّلة" if a.get("amendments") else "سارية"))
    return JSONResponse({
        "law": slug,
        "law_title": law["title"],
        "num": a["num"],
        "label": article_label(a),
        "status": status_key,
        "status_label": status_label,
        "auto_merged": has_cur,
        "needs_review": bool(a.get("amendments") and not has_cur and not gone),
        "paragraphs": split_paras(body),
        "source_name": source_name(law.get("source_url")),
        "precedents_total": a.get("precedents_total") or 0,
        "url": f"/law/{quote(slug)}/{quote(str(a['num']))}",
    }, headers={"Cache-Control": "public, max-age=600"})


async def api_suggest(request: Request):
    """Fast autocomplete suggestions for homepage and header search inputs."""
    q = request.query_params.get("q", "").strip()[:100]
    if len(q) < 2:
        return JSONResponse({"direct": None, "laws": [], "q": q}, headers={"Cache-Control": "public, max-age=120"})
    direct = None
    target = direct_target(q)
    if target:
        parts = target.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "law":
            slug, num = unquote(parts[1]), unquote(parts[2])
            law = SITE.law_meta(slug)
            art = SITE.rows("SELECT num, label FROM articles WHERE law=? AND num=?", (slug, num))
            if law and art:
                direct = {"url": target, "title": f"{article_label(art[0])} — {law['title']}", "meta": "انتقال مباشر للمادة"}
    cands = [t for t in law_candidates(q) if not t.get("withheld")][:5]
    laws = [{
        "url": f"/law/{quote(t['slug'])}",
        "title": t["title"],
        "kind": KIND_LABEL.get(t["kind"], t["kind"]),
        "meta": count_noun(int(t["n"] or 0), "مادة واحدة", "مادتان", "مواد", "مادة"),
    } for t in cands]
    return JSONResponse({"direct": direct, "laws": laws, "q": q}, headers={"Cache-Control": "public, max-age=120"})


async def article_judgments(request: Request):
    slug, num = request.path_params["slug"], request.path_params["num"]
    a = SITE.rows("SELECT num, label FROM articles WHERE law=? AND num=?", (slug, num))
    law = SITE.law_meta(slug)
    if not a or not law:
        return not_found(request, "المادة")
    page = max(1, int(request.query_params.get("page", "1") or 1))
    rows = SITE.store.find_precedents(slug, num, limit=30, offset=(page - 1) * 30)
    total = SITE.rows("SELECT count(*) n FROM precedent_cites WHERE law=? AND num=?", (slug, num))[0]["n"]
    return render(request, "judgments.html", a=a[0], law=law, rows=rows, total=total, page=page)


# ---------- search ----------

_NUM = re.compile(r"(\d+)\s*(مكرر[اه]?)?")
_STOP = {"الماده", "ماده", "م", "من", "في", "رقم"}


def law_candidates(words: str) -> list[dict]:
    key = search_key(words)
    if not key:
        return []
    k2 = " ".join(w for w in key.split() if w not in _STOP)
    out = []
    for t in SITE.titles():
        if k2 and (k2 in t["key"] or t["key"] in k2):
            out.append(t)
    out.sort(key=lambda t: (t["kind"] != "law", t["status"] != "ساري", len(t["key"])))
    return out


def direct_target(q: str) -> str | None:
    """«المحاماة ٢»، «نظام العمل 77»، «المادة 77 من نظام العمل» → the article itself."""
    n = normalize(q)
    m = _NUM.search(n)
    if not m:
        return None
    rest = (n[:m.start()] + " " + n[m.end():]).strip()
    if not rest:
        return None
    cands = law_candidates(rest)
    if not cands:
        return None
    num = article_num(m.group(0))
    for c in cands[:3]:
        if SITE.rows("SELECT 1 FROM articles WHERE law=? AND num=?", (c["slug"], num)):
            return f"/law/{quote(c['slug'])}/{quote(num)}"
    return None


def snippet(text: str, terms: list[str], width: int = 90) -> Markup:
    """Cut around the first hit and mark every query word in the cut (the whole phrase when it occurs)."""
    norm, idx = normalize_with_map(text)
    spans = []
    phrase = " ".join(terms)
    for t in ([phrase] if phrase in norm else []) + terms:
        for m in re.finditer(re.escape(t), norm):
            a, b = m.start(), m.end()
            while a > 0 and norm[a - 1].isalpha():  # mark whole words, never half a word
                a -= 1
            while b < len(norm) and norm[b].isalpha():
                b += 1
            spans.append((a, b))
    if not spans:
        cut = text[: width * 2]
        return Markup(escape(cut) + ("…" if len(text) > len(cut) else ""))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    first = merged[0]
    s0 = idx[first[0]]
    a, b = max(0, s0 - width), min(len(text), s0 + width * 2)
    out, pos = [], a
    for ns, ne in merged:
        s1, e1 = idx[ns], idx[ne - 1] + 1
        if s1 < a or e1 > b:
            continue
        out.append(str(escape(text[pos:s1])) + "<mark>" + str(escape(text[s1:e1])) + "</mark>")
        pos = e1
    out.append(str(escape(text[pos:b])))
    return Markup(("…" if a else "") + "".join(out) + ("…" if b < len(text) else ""))


def search_rows(q: str, law: str | None = None, limit: int = 400) -> list[dict]:
    terms, match = fts_match_expr(q)
    if not match:
        return []
    sql = """SELECT f.law, f.num, l.title AS law_title, l.kind, l.status AS law_status, a.label, a.status,
                    coalesce(a.current_text, a.text) AS text, a.seq
             FROM articles_fts f JOIN articles a ON a.law=f.law AND a.num=f.num JOIN laws l ON l.slug=f.law
             WHERE articles_fts MATCH ?"""
    args: list = [match]
    if law:
        sql += " AND f.law=?"
        args.append(law)
    sql += " ORDER BY rank LIMIT ?"
    args.append(limit)
    try:
        rows = SITE.rows(sql, args)
    except Exception:
        return []
    rows = [r for r in rows if r["law"] not in SITE.withheld]
    for r in rows:
        r["law_title"] = quality.display_title(r["law_title"])
        r["snip"] = snippet(r["text"], terms)
    return rows


def search_principles_quick(q: str, limit: int = 4) -> list[dict]:
    if not q or len(q) < 2:
        return []
    base = _principle_bucket_sql("")
    _, fts_m = fts_match_expr(q)
    if SITE.has_pfts and fts_m:
        where = f"{base} AND p.rowid IN (SELECT rowid FROM precedents_fts WHERE precedents_fts MATCH ?)"
        args: tuple = (fts_m, limit)
    else:
        where = f"{base} AND (p.principle LIKE ? OR p.summary LIKE ?)"
        args = (f"%{q}%", f"%{q}%", limit)
    rows = SITE.rows(
        f"""SELECT p.id, p.court, p.case_type, p.date_hijri, p.principle, p.summary
            FROM precedents p WHERE {where}
            ORDER BY CASE WHEN p.id LIKE 'sup-%' OR p.id LIKE 'bogsup-%' THEN 0 ELSE 1 END, p.date_hijri DESC
            LIMIT ?""",
        args,
    )
    for r in rows:
        if r.get("principle"):
            r["principle"] = quality.clean_display_text(r["principle"])
        if r.get("summary"):
            r["summary"] = quality.clean_display_text(r["summary"])
    return rows


async def search(request: Request):
    q = request.query_params.get("q", "").strip()[:200]
    kind = request.query_params.get("kind", "")
    if not q:
        return RedirectResponse("/", 302)
    target = direct_target(q)
    if target and not kind:
        return RedirectResponse(target, 302)

    active_q = q
    corrected = ""
    rows = search_rows(active_q)
    named = law_candidates(active_q)[:6] if len(search_key(active_q)) >= 3 else []
    judgment_hits = recent_judgments(4, q=active_q) if (not kind and len(active_q) >= 2) else []
    principle_hits = search_principles_quick(active_q, 4) if (not kind and len(active_q) >= 2) else []

    if not rows and not named and not judgment_hits and not principle_hits:
        cand = SITE.correct_query(active_q)
        if cand:
            r2 = search_rows(cand)
            n2 = law_candidates(cand)[:6] if len(search_key(cand)) >= 3 else []
            j2 = recent_judgments(4, q=cand) if (not kind and len(cand) >= 2) else []
            p2 = search_principles_quick(cand, 4) if (not kind and len(cand) >= 2) else []
            if r2 or n2 or j2 or p2:
                active_q, corrected = cand, cand
                rows, named, judgment_hits, principle_hits = r2, n2, j2, p2

    groups_kind = lambda k: "executive_regulation" if k == "rules" else k
    counts = {"": len(rows)}
    for r in rows:
        counts[groups_kind(r["kind"])] = counts.get(groups_kind(r["kind"]), 0) + 1
    if kind:
        rows = [r for r in rows if groups_kind(r["kind"]) == kind]
    groups: dict[str, dict] = {}
    for r in rows:
        g = groups.setdefault(r["law"], {"law": r["law"], "title": r["law_title"], "kind": r["kind"],
                                         "status": r["law_status"], "hits": [], "n": 0, "first": len(groups)})
        g["n"] += 1
        if len(g["hits"]) < 4:
            g["hits"].append(r)
    groups_list = list(groups.values())
    # laws before regulations and decisions; in force first; then the best-matching text, not the most hits
    groups_list.sort(key=lambda g: (g["kind"] != "law", g["status"] != "ساري", g["first"]))
    if not rows and not named and not judgment_hits and not principle_hits:
        inbox.log_miss(q)
    return render(request, "results.html", q=q, active_q=active_q, corrected=corrected, kind=kind,
                  groups=groups_list[:25], kcounts=counts, total=len(rows),
                  capped=len(rows) >= 400 and not kind, named=named,
                  judgment_hits=judgment_hits, principle_hits=principle_hits, cache=300)


# ---------- static pages ----------

async def connect_page(request: Request):
    return render(request, "connect.html", cache=3600, nav="connect")


async def about_page(request: Request):
    return render(request, "about.html", cache=3600)


# ---------- reports and contributions ----------

async def report(request: Request):
    law, num = request.query_params.get("law", ""), request.query_params.get("num", "")
    a = SITE.rows("SELECT label FROM articles WHERE law=? AND num=?", (law, num)) if law and num else []
    t = SITE.rows("SELECT title FROM laws WHERE slug=?", (law,)) if law else []
    ctx = dict(law=law, num=num, label=a[0]["label"] if a else "", law_title=t[0]["title"] if t else "",
               page=request.query_params.get("page", ""))
    if request.method == "POST":
        form = await request.form()
        if form.get("website"):  # honeypot
            return render(request, "thanks.html", kind="report", cache=0)
        details = str(form.get("details", "")).strip()
        if len(details) < 3:
            return render(request, "report.html", error="اكتب لنا ما الخطأ باختصار.", form=form, cache=0, **ctx)
        inbox.save("report", {
            "law": str(form.get("law", ""))[:120], "num": str(form.get("num", ""))[:40], "page": str(form.get("page", ""))[:300],
            "type": str(form.get("type", ""))[:40], "details": details[:5000], "email": str(form.get("email", ""))[:200],
        })
        return render(request, "thanks.html", kind="report", cache=0)
    return render(request, "report.html", form={}, cache=0, **ctx)


async def contribute(request: Request):
    if request.method == "POST":
        form = await request.form()
        if form.get("website"):
            return render(request, "thanks.html", kind="contribute", cache=0)
        text = str(form.get("text", "")).strip()
        upload = form.get("file")
        has_file = bool(upload and getattr(upload, "filename", ""))
        if len(text) < 3 and not has_file:
            return render(request, "contribute.html", error="أرفق ملفًا أو اكتب نصًا أو رابطًا.", form=form, cache=0)
        file_info = None
        if has_file:
            data = await upload.read(inbox.MAX_FILE + 1)
            if len(data) > inbox.MAX_FILE:
                return render(request, "contribute.html", error="الملف أكبر من ١٠ ميغابايت.", form=form, cache=0)
            file_info = inbox.save_file(upload.filename, data)
        inbox.save("contribute", {
            "type": str(form.get("type", ""))[:40], "text": text[:20000], "source": str(form.get("source", ""))[:500],
            "name": str(form.get("name", ""))[:120], "credit": form.get("credit") == "yes",
            "email": str(form.get("email", ""))[:200], "file": file_info,
        })
        return render(request, "thanks.html", kind="contribute", cache=0)
    return render(request, "contribute.html", form={}, cache=0)


# ---------- admin inbox (token-protected) ----------

_ADMIN_COOKIE = "sl_admin"


def _admin_expected() -> str:
    return os.environ.get("ADMIN_TOKEN", "").strip()


def _admin_sig(token: str) -> str:
    return hmac.new(token.encode("utf-8"), b"saudi-laws-admin-v1", hashlib.sha256).hexdigest()


def _admin_authed(request: Request, token: str) -> bool:
    cookie = request.cookies.get(_ADMIN_COOKIE, "")
    if cookie and hmac.compare_digest(cookie, _admin_sig(token)):
        return True
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer ") and hmac.compare_digest(auth[7:].strip(), token):
        return True
    return False


def _noindex(resp: Response) -> Response:
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


async def admin_inbox(request: Request):
    token = _admin_expected()
    if not token:
        return not_found(request, "الصفحة")
    if request.method == "POST":
        form = await request.form()
        cand = str(form.get("token", "")).strip()
        if cand and hmac.compare_digest(cand, token):
            resp = RedirectResponse("/admin/inbox", status_code=303)
            secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
            resp.set_cookie(_ADMIN_COOKIE, _admin_sig(token), httponly=True, samesite="lax", secure=secure, max_age=86400 * 14)
            return _noindex(resp)
        return _noindex(render(request, "admin_inbox.html", authed=False, error="رمز الإدارة غير صحيح.", cache=0))
    if not _admin_authed(request, token):
        return _noindex(render(request, "admin_inbox.html", authed=False, error="", cache=0))
    tab = request.query_params.get("tab", "new").strip()
    if tab not in ("new", "done", "all", "misses"):
        tab = "new"
    icounts = inbox.counts()
    items = [] if tab == "misses" else inbox.list_items(status=tab)
    misses = inbox.list_misses() if tab == "misses" else []
    return _noindex(render(request, "admin_inbox.html", authed=True, tab=tab, icounts=icounts, items=items, misses=misses, cache=0))


async def admin_inbox_status(request: Request):
    token = _admin_expected()
    if not token:
        return not_found(request, "الصفحة")
    if not _admin_authed(request, token):
        return _noindex(RedirectResponse("/admin/inbox", status_code=303))
    form = await request.form()
    try:
        item_id = int(str(form.get("id", "0")))
    except ValueError:
        item_id = 0
    status = str(form.get("status", "")).strip()
    tab = str(form.get("tab", "new")).strip()
    if tab not in ("new", "done", "all", "misses"):
        tab = "new"
    if item_id > 0 and status in ("new", "done"):
        inbox.set_status(item_id, status)
    return _noindex(RedirectResponse(f"/admin/inbox?tab={tab}", status_code=303))


async def admin_inbox_file(request: Request):
    token = _admin_expected()
    if not token:
        return not_found(request, "الصفحة")
    if not _admin_authed(request, token):
        return _noindex(PlainTextResponse("unauthorized", status_code=403))
    p = inbox.safe_file_path(request.path_params["name"])
    if not p:
        return not_found(request, "الملف")
    return _noindex(Response(
        p.read_bytes(), media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{quote(p.name, safe=".-_")}"'},
    ))


_REVIEW_COOKIE = "sl_reviewer"


def _reviewer_tokens() -> dict[str, str]:
    """Parse REVIEWER_TOKENS env var ('name1:tok1,name2:tok2') plus ADMIN_TOKEN as 'admin'."""
    out: dict[str, str] = {}
    adm = _admin_expected()
    if adm:
        out["admin"] = adm
    raw = os.environ.get("REVIEWER_TOKENS", "").strip()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            name, tok = part.split(":", 1)
            name, tok = name.strip(), tok.strip()
            if name and tok:
                out[name] = tok
        else:
            out["reviewer"] = part
    return out


def _review_sig(name: str, tok: str) -> str:
    return hmac.new(tok.encode("utf-8"), f"saudi-laws-review-v1:{name}".encode("utf-8"), hashlib.sha256).hexdigest()


def _review_identity(request: Request) -> str | None:
    tokens = _reviewer_tokens()
    if not tokens:
        return None
    adm = tokens.get("admin")
    if adm and _admin_authed(request, adm):
        return "admin"
    cookie = request.cookies.get(_REVIEW_COOKIE, "")
    if "|" in cookie:
        name, sig = cookie.split("|", 1)
        tok = tokens.get(name)
        if tok and hmac.compare_digest(sig, _review_sig(name, tok)):
            return name
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        cand = auth[7:].strip()
        for name, tok in tokens.items():
            if hmac.compare_digest(cand, tok):
                return name
    return None


async def admin_review(request: Request):
    tokens = _reviewer_tokens()
    if not tokens:
        return not_found(request, "الصفحة")
    if request.method == "POST":
        form = await request.form()
        cand = str(form.get("token", "")).strip()
        matched_name = None
        for name, tok in tokens.items():
            if cand and hmac.compare_digest(cand, tok):
                matched_name = name
                break
        if matched_name:
            resp = RedirectResponse("/admin/review", status_code=303)
            secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
            resp.set_cookie(
                _REVIEW_COOKIE,
                f"{matched_name}|{_review_sig(matched_name, tokens[matched_name])}",
                httponly=True, samesite="lax", secure=secure, max_age=86400 * 14,
            )
            return _noindex(resp)
        return _noindex(render(request, "admin_review.html", authed=False, error="رمز المراجعة غير صحيح.", cache=0))

    reviewer = _review_identity(request)
    if not reviewer:
        return _noindex(render(request, "admin_review.html", authed=False, error="", cache=0))

    law_filter = request.query_params.get("law", "").strip()
    status_filter = request.query_params.get("status", "linked").strip()
    if status_filter not in ("linked", "verified", "rejected"):
        status_filter = "linked"
    method_filter = request.query_params.get("method", "").strip()

    # Overlay latest D1/local unsynced reviews so reviewers immediately see their own decisions
    saved_reviews = {r["delegation_id"]: r for r in inbox.list_reviews(limit=2000)}

    has_meta = SITE.store._has_deleg_meta
    has_inline_meta = SITE.store._has_inline_deleg_meta
    if has_meta:
        sql = """SELECT d.id, d.law, d.num, d.phrase, d.sentence, d.delegate, d.status,
                        d.target_law, d.target_article, d.note, m.method, m.confidence, m.evidence,
                        l1.title AS law_title, l2.title AS target_title
                 FROM delegations d
                 JOIN laws l1 ON l1.slug=d.law
                 LEFT JOIN laws l2 ON l2.slug=d.target_law
                 LEFT JOIN delegation_meta m ON m.id=d.id
                 WHERE d.target_law IS NOT NULL"""
    elif has_inline_meta:
        sql = """SELECT d.id, d.law, d.num, d.phrase, d.sentence, d.delegate, d.status,
                        d.target_law, d.target_article, d.note, d.method, d.confidence, d.evidence,
                        l1.title AS law_title, l2.title AS target_title
                 FROM delegations d
                 JOIN laws l1 ON l1.slug=d.law
                 LEFT JOIN laws l2 ON l2.slug=d.target_law
                 WHERE d.target_law IS NOT NULL"""
    else:
        sql = """SELECT d.id, d.law, d.num, d.phrase, d.sentence, d.delegate, d.status,
                        d.target_law, d.target_article, d.note, NULL AS method, NULL AS confidence, NULL AS evidence,
                        l1.title AS law_title, l2.title AS target_title
                 FROM delegations d
                 JOIN laws l1 ON l1.slug=d.law
                 LEFT JOIN laws l2 ON l2.slug=d.target_law
                 WHERE d.target_law IS NOT NULL"""
    args: list = []
    if law_filter:
        sql += " AND d.law=?"
        args.append(law_filter)
    if method_filter and (has_meta or has_inline_meta):
        sql += " AND m.method=?" if has_meta else " AND d.method=?"
        args.append(method_filter)
    sql += " ORDER BY d.law, d.id LIMIT 250"
    raw_rows = SITE.rows(sql, tuple(args))

    queue: list[dict] = []
    counts = {"linked": 0, "verified": 0, "rejected": 0, "unsynced": sum(1 for r in saved_reviews.values() if not r.get("synced"))}
    for r in raw_rows:
        ov = saved_reviews.get(r["id"])
        eff_status = ov["decision"] if ov and ov["decision"] in ("verified", "rejected") else r["status"]
        if ov and ov["decision"] == "retarget":
            eff_status = "verified"
            r["target_law"] = ov.get("target_law") or r["target_law"]
            r["target_article"] = ov.get("target_article")
        if eff_status in counts:
            counts[eff_status] += 1
        if eff_status != status_filter:
            continue
        excerpt = ""
        if r["target_law"]:
            arow = SITE.rows(
                "SELECT num, label, coalesce(current_text, text) AS body FROM articles WHERE law=? AND (? IS NULL OR num=?) ORDER BY seq LIMIT 1",
                (r["target_law"], r["target_article"], r["target_article"]),
            )
            if arow:
                excerpt = quality.clean_display_text(arow[0]["body"] or "")[:500]
                r["target_article_label"] = article_label(arow[0]) if r["target_article"] else ""
        r["effective_status"] = eff_status
        r["excerpt"] = excerpt
        r["law_title"] = quality.display_title(r["law_title"])
        r["target_title"] = quality.display_title(r["target_title"] or r["target_law"] or "")
        r["reviewed_by"] = ov.get("reviewer") if ov else ""
        queue.append(r)

    top_laws = SITE.rows(
        """SELECT d.law AS slug, l.title, count(*) AS n
           FROM delegations d JOIN laws l ON l.slug=d.law
           WHERE d.target_law IS NOT NULL
           GROUP BY d.law ORDER BY n DESC LIMIT 40"""
    )
    for tl in top_laws:
        tl["title"] = quality.display_title(tl["title"])

    return _noindex(render(
        request, "admin_review.html", authed=True, reviewer=reviewer, is_admin=(reviewer == "admin"),
        queue=queue[:60], counts=counts, status_filter=status_filter, law_filter=law_filter,
        method_filter=method_filter, top_laws=top_laws, cache=0,
    ))


async def admin_review_decide(request: Request):
    reviewer = _review_identity(request)
    if not reviewer:
        return _noindex(RedirectResponse("/admin/review", status_code=303))
    form = await request.form()
    did = str(form.get("delegation_id", "")).strip()
    law = str(form.get("law", "")).strip()
    num = str(form.get("num", "")).strip()
    decision = str(form.get("decision", "")).strip()
    target_law = str(form.get("target_law", "")).strip() or None
    target_article = str(form.get("target_article", "")).strip() or None
    note = str(form.get("note", "")).strip() or None
    if did and law and decision in ("verified", "rejected", "retarget"):
        inbox.save_review(
            did, law, num, decision,
            target_law=target_law, target_article=target_article,
            reviewer=reviewer, note=note,
        )
    back_law = str(form.get("back_law", "")).strip()
    back_status = str(form.get("back_status", "linked")).strip()
    qs = f"?status={quote(back_status)}" + (f"&law={quote(back_law)}" if back_law else "")
    return _noindex(RedirectResponse(f"/admin/review{qs}", status_code=303))


async def admin_review_logout(request: Request):
    resp = RedirectResponse("/admin/review", status_code=303)
    resp.delete_cookie(_REVIEW_COOKIE)
    resp.delete_cookie(_ADMIN_COOKIE)
    return _noindex(resp)


async def admin_inbox_logout(request: Request):
    token = _admin_expected()
    if not token:
        return not_found(request, "الصفحة")
    resp = RedirectResponse("/admin/inbox", status_code=303)
    resp.delete_cookie(_ADMIN_COOKIE)
    return _noindex(resp)


# ---------- machine files ----------

async def robots(request: Request):
    base = os.environ.get("SITE_URL", "").rstrip("/")
    body = "User-agent: *\nAllow: /\nDisallow: /report\nDisallow: /search\nDisallow: /admin/\n"
    if base:
        body += f"Sitemap: {base}/sitemap.xml\n"
    return PlainTextResponse(body, headers={"Cache-Control": "public, max-age=86400"})


async def sitemap(request: Request):
    base = os.environ.get("SITE_URL", "").rstrip("/") or str(request.base_url).rstrip("/")
    urls = [f"{base}/", f"{base}/laws", f"{base}/principles", f"{base}/judgments", f"{base}/connect", f"{base}/about"]
    urls += [f"{base}/law/{quote(t['slug'])}" for t in SITE.titles()]
    body = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    body += "".join(f"<url><loc>{escape(u)}</loc></url>\n" for u in urls) + "</urlset>\n"
    return Response(body, media_type="application/xml", headers={"Cache-Control": "public, max-age=86400"})


async def health(request: Request):
    return PlainTextResponse("ok", headers={"Cache-Control": "no-store"})


SITE: Site = None  # type: ignore[assignment]


def web_routes() -> list:
    return [
        Route("/", home), Route("/laws", laws_index), Route("/search", search),
        Route("/law/{slug}", law_page), Route("/law/{slug}/{num}", article_page),
        Route("/law/{slug}/{num}/judgments", article_judgments),
        Route("/api/article/{slug}/{num}", api_article_preview),
        Route("/api/suggest", api_suggest),
        Route("/judgment/{pid:path}/download", judgment_download), Route("/judgment/{pid:path}/word", judgment_word), Route("/judgment/{pid:path}", judgment_page), Route("/judgments", judgments_index),
        Route("/principles", principles_index),
        Route("/connect", connect_page), Route("/about", about_page),
        Route("/report", report, methods=["GET", "POST"]), Route("/contribute", contribute, methods=["GET", "POST"]),
        Route("/admin/inbox", admin_inbox, methods=["GET", "POST"]),
        Route("/admin/inbox/status", admin_inbox_status, methods=["POST"]),
        Route("/admin/inbox/file/{name}", admin_inbox_file),
        Route("/admin/inbox/logout", admin_inbox_logout, methods=["POST"]),
        Route("/admin/review", admin_review, methods=["GET", "POST"]),
        Route("/admin/review/decide", admin_review_decide, methods=["POST"]),
        Route("/admin/review/logout", admin_review_logout, methods=["POST"]),
        Route("/robots.txt", robots), Route("/sitemap.xml", sitemap), Route("/healthz", health),
        Mount("/static", StaticFiles(directory=HERE / "static"), name="static"),
    ]


def create_app():
    """The site and the MCP endpoint (/mcp) in one Starlette app."""
    global SITE, _type_counts, _jfacets, _jtoplaws, _pcounts, _pfacets_cache, _ptoplaws_cache
    _type_counts = None
    _jfacets = None
    _jtoplaws = None
    _pcounts = None
    _pfacets_cache = {}
    _ptoplaws_cache = {}
    from mcp.server.transport_security import TransportSecuritySettings

    from .. import mcp_server

    db = Path(os.environ.get("SAUDI_LAWS_DB", "build/saudi-laws.db"))
    SITE = Site(db)
    mcp_server._store = SITE.store
    app = mcp_server.mcp.streamable_http_app(
        stateless_http=True, json_response=True, host="0.0.0.0",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    app.router.routes.extend(web_routes())

    async def _404(request, exc):
        if request.url.path.startswith("/mcp"):
            return PlainTextResponse("not found", status_code=404)
        return not_found(request)
    app.add_exception_handler(404, _404)
    app.add_middleware(SecurityHeaders)
    app.add_middleware(RateLimitMiddleware)
    return app


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def _send(msg):
            if msg["type"] == "http.response.start":
                h = msg.setdefault("headers", [])
                h += [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"strict-origin-when-cross-origin"),
                      (b"x-frame-options", b"SAMEORIGIN")]
            await send(msg)
        await self.app(scope, receive, _send)


def main() -> None:
    import uvicorn
    ap = argparse.ArgumentParser(prog="saudi-laws-web")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = ap.parse_args()
    uvicorn.run(create_app(), host=args.host, port=args.port, proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
