"""Launch-gate checker: reports what is missing before public launch.

Usage: python -m saudi_laws.launch_check [db]
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = Path("build/saudi-laws.db")
INFORCE = "l.kind='law' AND l.status='ساري'"


def check(db_path) -> dict:
    db = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    q = lambda sql, *a: db.execute(sql, a).fetchall()
    one = lambda sql, *a: db.execute(sql, a).fetchone()[0]
    try:
        totals = {
            "laws": one(f"SELECT COUNT(*) FROM laws l WHERE {INFORCE}"),
            "articles": one(f"SELECT COUNT(*) FROM articles a JOIN laws l ON l.slug=a.law WHERE {INFORCE}"),
            "executive_regulations": one("SELECT COUNT(*) FROM laws WHERE kind='executive_regulation'"),
            "decisions": one("SELECT COUNT(*) FROM laws WHERE kind='decision'"),
            "precedents": one("SELECT COUNT(*) FROM precedents"),
        }
        needs = q(f"""SELECT l.slug, l.title, COUNT(*) c FROM articles a JOIN laws l ON l.slug=a.law
                      WHERE {INFORCE} AND a.consolidation='needs_review'
                      GROUP BY l.slug ORDER BY c DESC, l.slug""")
        empty = q(f"""SELECT l.slug, l.title FROM laws l WHERE {INFORCE}
                      AND NOT EXISTS (SELECT 1 FROM articles a WHERE a.law=l.slug) ORDER BY l.slug""")
        unlinked = q(f"""SELECT l.slug, l.title,
                           (SELECT COUNT(*) FROM delegations d WHERE d.law=l.slug AND d.delegate='executive_regulation')
                         FROM laws l WHERE {INFORCE}
                         AND EXISTS (SELECT 1 FROM delegations d WHERE d.law=l.slug AND d.delegate='executive_regulation')
                         AND NOT EXISTS (SELECT 1 FROM laws c WHERE c.parent=l.slug
                                         AND c.kind IN ('executive_regulation','rules'))
                         ORDER BY 3 DESC, l.slug""")
        by_status = dict(q("SELECT status, COUNT(*) FROM delegations WHERE delegate='executive_regulation' GROUP BY status"))
        cited = one("SELECT COUNT(*) FROM (SELECT DISTINCT law, num FROM precedent_cites WHERE num IS NOT NULL)")
        top = q("SELECT law, COUNT(*) c FROM precedent_cites GROUP BY law ORDER BY c DESC, law LIMIT 10")
    finally:
        db.close()
    n1, n2 = sum(r[2] for r in needs), len(unlinked)
    g1_bad = n1 + len(empty)
    return {
        "totals": totals,
        "gate1": {"needs_review": [{"slug": s, "title": t, "count": c} for s, t, c in needs],
                  "needs_review_total": n1, "laws_with_needs_review": len(needs),
                  "empty_laws": [{"slug": s, "title": t} for s, t in empty],
                  "verdict": "جاهز" if not g1_bad else f"ناقص: {n1} مادة بحاجة مراجعة في {len(needs)} نظامًا، و{len(empty)} نظامًا بلا مواد"},
        "gate2": {"unlinked_laws": [{"slug": s, "title": t, "delegations": c} for s, t, c in unlinked],
                  "delegations_by_status": by_status,
                  "verdict": "جاهز" if not n2 else f"ناقص: {n2} نظامًا له تفويض للائحة تنفيذية بلا لائحة مرتبطة"},
        "gate3": {"precedents": totals["precedents"], "cited_articles": cited,
                  "top_laws": [{"law": l, "count": c} for l, c in top], "partial": True,
                  "verdict": "جاهز" if totals["precedents"] else "ناقص: لا أحكام محمّلة"},
    }


def report_markdown(r: dict) -> str:
    t, g1, g2, g3 = r["totals"], r["gate1"], r["gate2"], r["gate3"]
    L = ["# تقرير بوابة الإطلاق", "", "## الإجماليات",
         f"- الأنظمة السارية: {t['laws']}", f"- المواد: {t['articles']}",
         f"- اللوائح التنفيذية: {t['executive_regulations']}", f"- القرارات: {t['decisions']}",
         f"- الأحكام/السوابق: {t['precedents']}", "",
         "## البوابة 1: النص بعد آخر تعديل", f"**{g1['verdict']}**",
         f"- مواد needs_review: {g1['needs_review_total']} في {g1['laws_with_needs_review']} نظامًا"]
    L += [f"  - {x['title']} ({x['slug']}): {x['count']}" for x in g1["needs_review"]]
    L.append(f"- أنظمة سارية بلا مواد: {len(g1['empty_laws'])}")
    L += [f"  - {x['title']} ({x['slug']})" for x in g1["empty_laws"]]
    s = g2["delegations_by_status"]
    L += ["", "## البوابة 2: اللوائح التنفيذية", f"**{g2['verdict']}**",
          f"- تفويضات للائحة: غير مرتبطة (detected) {s.get('detected', 0)}، مرتبطة آليًا (linked) {s.get('linked', 0)}"]
    L += [f"  - {x['title']} ({x['slug']}): {x['delegations']} تفويض" for x in g2["unlinked_laws"]]
    L += ["", "## البوابة 3: الأحكام (يُستكمل)", f"**{g3['verdict']}**",
          f"- الأحكام المحمّلة: {g3['precedents']} (جزئية، تُعرض بوسم «يُستكمل»)",
          f"- مواد مستشهد بها (مميزة): {g3['cited_articles']}", "- أكثر الأنظمة استشهادًا:"]
    L += [f"  - {x['law']}: {x['count']}" for x in g3["top_laws"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    sys.stdout.reconfigure(encoding="utf-8")
    print(report_markdown(check(argv[0] if argv else DEFAULT_DB)), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
