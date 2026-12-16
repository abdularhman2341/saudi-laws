"""High-precision cross-model delegation linker (Gemini + OpenAI) with zero-hallucination evidence check.

Matches unlinked statutory delegations («يحدد الوزير...», «تحدد اللائحة...», «بقرار من المجلس...»)
against held Saudi regulations and ministerial/Cabinet decisions in build/saudi-laws.db.

Safety protocol:
1. Local candidate retrieval (child instruments + FTS5 on articles/laws).
2. Proposer LLM (Gemini) picks at most 1 candidate and extracts a verbatim `evidence_quote`.
3. Independent Verifier LLM (OpenAI when OPENAI_API_KEY is set, otherwise an independent adversarial
   Gemini verifier pass) must independently APPROVE the match.
4. Programmatic anti-hallucination gate: normalized `evidence_quote` MUST appear inside the target
   document text, and confidence >= 0.85. Otherwise discarded.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .normalize import fts_match_expr, normalize

_PROPOSER_PROMPT = """أنت مستشار قانوني سعودي دقيق جدًا. لديك عبارة تفويض وردت في مادة من نظام سعودي، وقائمة مرشّحين من اللوائح والقرارات الموجودة في قاعدتنا.
مهمتك: هل يوجد بين المرشّحين فقط قرار أو مادة لائحية **تنفّذ فعليًا وبشكل مباشر** هذا التفويض تحديدًا؟

القواعد الصارمة:
1. لا تخمّن أبدًا. إذا لم تجد تطابقًا مباشرًا ومؤكدًا في القائمة، أرجع {"match_index": null, "confidence": 0.0, "evidence_quote": "", "reason": "..."}.
2. لا تربط قرارًا يخص نظامًا مختلفًا أو موضوعًا عامًا غير الموضوع المحدد في جملة التفويض.
3. إذا وجدت تطابقًا مؤكدًا (ثقة >= 0.85)، يجب أن تنسخ اقتباسًا حرفيًا قصيرًا (20 إلى 180 حرفًا) من نص المرشح كما هو تمامًا في حقل `evidence_quote`.
4. أرجع JSON صالحًا فقط بهذا الشكل:
{"match_index": <int or null>, "confidence": <float 0..1>, "evidence_quote": "<exact quote from candidate>", "reason": "<brief Arabic reason>"}"""

_VERIFIER_PROMPT = """أنت مراجع قانوني صارم (مدقق جودة). سيُعرض عليك تفويض من نظام سعودي، والقرار/المادة اللائحية المقترحة لتنفيذه، مع الاقتباس الدليلي.
مهمتك رفض أي ربط ضعيف أو فضفاض أو متعلق بنظام آخر، والموافقة فقط عندما يكون النص المقترح ينفّذ فعليًا نفس الحكم أو الإجراء أو المدة أو الضوابط المفوَّض بها.
أرجع JSON صالحًا فقط:
{"verdict": "APPROVE" | "REJECT", "confidence": <float 0..1>, "reason": "<brief Arabic reason>"}"""


def _norm_compact(s: str) -> str:
    return re.sub(r"[^\w]", "", normalize(s or ""))


def _evidence_in_text(evidence: str, target_text: str) -> bool:
    """Zero-hallucination check: verify at least a 16-char normalized slice of evidence exists in target."""
    ev = _norm_compact(evidence)
    if len(ev) < 12:
        return False
    tgt = _norm_compact(target_text)
    if ev in tgt:
        return True
    # Allow slight punctuation/boundary trimming at ends by checking middle 70% window
    if len(ev) >= 24:
        mid = ev[len(ev) // 6 : len(ev) - len(ev) // 6]
        if len(mid) >= 14 and mid in tgt:
            return True
    return False


def _extract_json(raw: str) -> dict | None:
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def _call_gemini_json(prompt: str, user_text: str, api_key: str, model: str = "gemini-flash-latest") -> dict | None:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text": prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "maxOutputTokens": 1024,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            cands = body.get("candidates") or []
            if not cands:
                return None
            txt = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
            return _extract_json(txt)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            return None
        except Exception:
            return None
    return None


def _call_openai_json(prompt: str, user_text: str, api_key: str, model: str = "gpt-4o-mini") -> dict | None:
    url = "https://api.openai.com/v1/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user_text},
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            txt = body["choices"][0]["message"]["content"]
            return _extract_json(txt)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            return None
        except Exception:
            return None
    return None


def top_priority_laws(db: sqlite3.Connection, top_n: int = 40) -> list[dict]:
    """Select the top N core in-force Saudi laws by precedent citations + unlinked delegation volume."""
    rows = db.execute(
        """SELECT l.slug, l.title,
                  (SELECT count(*) FROM delegations d WHERE d.law=l.slug AND d.status='detected') AS unlinked,
                  (SELECT count(DISTINCT c.precedent) FROM precedent_cites c WHERE c.law=l.slug) AS cites
           FROM laws l
           WHERE l.kind='law' AND l.status='ساري'
             AND EXISTS (SELECT 1 FROM delegations d WHERE d.law=l.slug AND d.status='detected')
           ORDER BY (cites * 2 + unlinked * 3) DESC, l.slug
           LIMIT ?""",
        (top_n,),
    ).fetchall()
    return [{"slug": r[0], "title": r[1], "unlinked": r[2], "cites": r[3]} for r in rows]


_DELEG_STOPWORDS = {
    "في", "من", "على", "الى", "عن", "مع", "او", "ان", "ما", "لا", "لم", "لن", "قد", "كان", "تكون", "يكون",
    "هذا", "هذه", "ذلك", "تلك", "التي", "الذي", "التى", "الذى", "بما", "وفقا", "وفق", "حسب", "بعد", "قبل",
    "تحدد", "يحدد", "تصدر", "يصدر", "تضع", "يضع", "تنظم", "ينظم", "تبين", "يبين", "اللائحه", "التنفيذيه",
    "الوزير", "الوزاره", "المجلس", "الهيئه", "مجلس", "الوزراء", "قرار", "بقرار", "النظام", "الماده", "احكام",
    "المختص", "المختصه", "اللازمه", "اللازم", "العمل", "بموجب", "الشروط", "والضوابط", "والاجراءات",
}


def _topic_fts_or(text: str, max_terms: int = 6) -> str:
    """Build a relaxed FTS5 OR expression from the most informative legal keywords in `text`."""
    toks = [t for t in normalize(text or "").split() if len(t) >= 3 and t not in _DELEG_STOPWORDS and not t.isdigit()]
    seen: set[str] = set()
    uniq: list[str] = []
    for t in toks:
        base = t[2:] if t.startswith("ال") and len(t) >= 5 else t
        if base in _DELEG_STOPWORDS or base in seen:
            continue
        seen.add(base)
        uniq.append(base)
        if len(uniq) >= max_terms:
            break
    if not uniq:
        return ""
    return " OR ".join(f'"{u}"' for u in uniq)


def retrieve_candidates(
    db: sqlite3.Connection,
    law_slug: str,
    law_title: str,
    deleg: dict,
    withheld: set[str],
    limit: int = 8,
) -> list[dict]:
    """Retrieve candidate implementing articles/decisions via child regulations, article-number
    mentions, and relaxed keyword FTS5 search."""
    cands: list[dict] = []
    seen: set[tuple[str, str | None]] = set()
    norm_law_title = normalize(law_title or "").strip()

    def _add(slug: str, title: str, kind: str, art_num: str | None, label: str | None, text: str) -> None:
        if not slug or slug == law_slug or slug in withheld:
            return
        # Skip duplicate copies of the same statute stored under decisions
        nt = normalize(title or "").strip()
        if nt == norm_law_title or (nt.startswith(norm_law_title) and "لايح" not in nt and "قرار" not in nt):
            return
        key = (slug, art_num)
        if key in seen:
            return
        seen.add(key)
        cands.append({
            "slug": slug,
            "title": title,
            "kind": kind,
            "article": art_num,
            "label": label or "",
            "text": (text or "")[:1400],
        })

    sent = deleg.get("sentence") or deleg.get("phrase") or ""
    art_num = str(deleg.get("num") or "").strip()
    topic_or = _topic_fts_or(sent, max_terms=6)

    # 1) Child regulations/rules/decisions of this law mentioning the exact article number or topic keywords
    if art_num and art_num.isdigit():
        try:
            rows = db.execute(
                """SELECT a.law, l.title, l.kind, a.num, a.label, coalesce(a.current_text, a.text) AS body
                   FROM articles a JOIN laws l ON l.slug=a.law
                   WHERE l.parent=? AND l.kind != 'law'
                     AND (a.text LIKE ? OR a.text LIKE ?)
                   ORDER BY a.seq LIMIT 4""",
                (law_slug, f"%({art_num})%", f"%المادة {art_num}%"),
            ).fetchall()
            for r in rows:
                _add(r[0], r[1], r[2], r[3], r[4], r[5])
        except sqlite3.OperationalError:
            pass

    if topic_or:
        try:
            rows = db.execute(
                """SELECT f.law, l.title, l.kind, f.num, a.label, coalesce(a.current_text, a.text)
                   FROM articles_fts f
                   JOIN laws l ON l.slug=f.law
                   JOIN articles a ON a.law=f.law AND a.num=f.num
                   WHERE articles_fts MATCH ? AND l.parent=? AND l.kind != 'law'
                   ORDER BY rank LIMIT 5""",
                (topic_or, law_slug),
            ).fetchall()
            for r in rows:
                _add(r[0], r[1], r[2], r[3], r[4], r[5])
        except sqlite3.OperationalError:
            pass

    # 2) Global FTS5 search combining distinctive law-title words + relaxed topic keywords across regulations & decisions
    short_title = re.sub(r"^(?:نظام|تنظيم)\s+", "", law_title).strip()
    title_or = _topic_fts_or(short_title, max_terms=3)
    if title_or and topic_or:
        global_expr = f"({title_or}) AND ({topic_or})"
    else:
        global_expr = topic_or or title_or
    if global_expr:
        try:
            rows = db.execute(
                """SELECT f.law, l.title, l.kind, f.num, a.label, coalesce(a.current_text, a.text)
                   FROM articles_fts f
                   JOIN laws l ON l.slug=f.law
                   JOIN articles a ON a.law=f.law AND a.num=f.num
                   WHERE articles_fts MATCH ? AND l.kind IN ('executive_regulation', 'rules', 'decision')
                   ORDER BY rank LIMIT ?""",
                (global_expr, limit * 2),
            ).fetchall()
            for r in rows:
                if len(cands) >= limit:
                    break
                _add(r[0], r[1], r[2], r[3], r[4], r[5])
        except sqlite3.OperationalError:
            pass

    return cands[:limit]


def verify_pair(
    law_title: str,
    article_num: str,
    deleg: dict,
    candidates: list[dict],
    *,
    gemini_key: str,
    openai_key: str = "",
    min_confidence: float = 0.85,
    gemini_model: str = "gemini-flash-latest",
    openai_model: str = "gpt-4o-mini",
) -> dict | None:
    """Run two-stage cross-verification + programmatic anti-hallucination evidence check."""
    if not candidates or not gemini_key:
        return None

    cand_block = []
    for idx, c in enumerate(candidates):
        art_info = f" — {c['label'] or ('المادة ' + str(c['article']))}" if c.get("article") else ""
        cand_block.append(f"[{idx}] {c['title']}{art_info} (slug={c['slug']}, kind={c['kind']})\n{c['text']}\n")

    prop_input = (
        f"النظام: {law_title} — المادة ({article_num})\n"
        f"عبارة التفويض: «{deleg.get('phrase', '')}»\n"
        f"الجملة الكاملة: «{deleg.get('sentence', '')}»\n\n"
        f"المرشّحون المتاحون:\n" + "\n".join(cand_block)
    )
    prop = _call_gemini_json(_PROPOSER_PROMPT, prop_input, gemini_key, model=gemini_model)
    if not prop:
        return None
    m_idx = prop.get("match_index")
    conf = float(prop.get("confidence") or 0.0)
    evidence = str(prop.get("evidence_quote") or "").strip()
    if m_idx is None or not isinstance(m_idx, int) or not (0 <= m_idx < len(candidates)):
        return None
    if conf < min_confidence:
        return None

    chosen = candidates[m_idx]
    # Hard anti-hallucination gate BEFORE even calling the second model
    if not _evidence_in_text(evidence, chosen["title"] + "\n" + chosen["text"]):
        return None

    # Independent Stage 2 verification
    ver_input = (
        f"النظام المفوِّض: {law_title} — المادة ({article_num})\n"
        f"جملة التفويض: «{deleg.get('sentence', '')}»\n\n"
        f"الوثيقة المقترحة: {chosen['title']}"
        + (f" ({chosen['label']})" if chosen.get("label") else "")
        + f"\nنص المرشّح:\n{chosen['text']}\n\n"
        f"الاقتباس الدليلي المقترح: «{evidence}»\n"
        f"مبرر المقترح: {prop.get('reason', '')}"
    )
    if openai_key:
        ver = _call_openai_json(_VERIFIER_PROMPT, ver_input, openai_key, model=openai_model)
        method = "cross_llm_gemini_openai"
    else:
        ver = _call_gemini_json(_VERIFIER_PROMPT, ver_input, gemini_key, model=gemini_model)
        method = "cross_llm_gemini_dual"

    if not ver or str(ver.get("verdict", "")).upper() != "APPROVE":
        return None
    ver_conf = float(ver.get("confidence") or 0.0)
    final_conf = round(min(conf, ver_conf), 3)
    if final_conf < min_confidence:
        return None

    return {
        "target": {"law": chosen["slug"], "article": chosen.get("article")},
        "method": method,
        "confidence": final_conf,
        "evidence": evidence[:240],
        "note": f"auto ({method}, conf={final_conf}): {str(ver.get('reason') or prop.get('reason') or '')[:180]}",
    }


def run_linker(
    data_dir: Path,
    db_path: Path,
    *,
    top_laws: int = 35,
    max_delegations: int = 120,
    min_confidence: float = 0.85,
    checkpoint_path: Path | None = None,
    dry_run: bool = False,
) -> dict:
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not gemini_key:
        raise RuntimeError("GEMINI_API_KEY is required for delegation_linker")

    q_path = Path(f"{db_path}.quality.json")
    withheld = set(json.loads(q_path.read_text(encoding="utf-8")).get("withheld", {}).keys()) if q_path.exists() else set()

    done_ids: set[str] = set()
    if checkpoint_path and checkpoint_path.exists():
        for ln in checkpoint_path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                done_ids.add(json.loads(ln)["id"])

    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    laws = top_priority_laws(db, top_n=top_laws)
    stats = {"laws_scanned": 0, "delegations_checked": 0, "linked": 0, "rejected": 0}

    for lw in laws:
        if stats["delegations_checked"] >= max_delegations:
            break
        slug = lw["slug"]
        deleg_file = data_dir / "laws" / slug / "delegations.json"
        if not deleg_file.exists():
            continue
        dels = json.loads(deleg_file.read_text(encoding="utf-8"))
        changed = False
        stats["laws_scanned"] += 1

        pending_jobs: list[tuple[dict, list[dict]]] = []
        for d in dels:
            if stats["delegations_checked"] + len(pending_jobs) >= max_delegations:
                break
            if d.get("status") != "detected" or d["id"] in done_ids:
                continue
            cands = retrieve_candidates(db, slug, lw["title"], d, withheld)
            if not cands:
                continue
            pending_jobs.append((d, cands))

        if not pending_jobs:
            continue

        def _eval_one(job: tuple[dict, list[dict]]) -> tuple[dict, dict | None]:
            d_item, c_list = job
            res_item = verify_pair(
                lw["title"],
                d_item["num"],
                d_item,
                c_list,
                gemini_key=gemini_key,
                openai_key=openai_key,
                min_confidence=min_confidence,
            )
            return d_item, res_item

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(_eval_one, pending_jobs))

        for d, res in results:
            stats["delegations_checked"] += 1
            if res:
                d["status"] = "linked"
                d["target"] = res["target"]
                d["method"] = res["method"]
                d["confidence"] = res["confidence"]
                d["evidence"] = res["evidence"]
                d["note"] = res["note"]
                changed = True
                stats["linked"] += 1
                print(f"[LINKED] {d['id']} -> {res['target']['law']}#{res['target']['article']} (conf={res['confidence']})", flush=True)
            else:
                stats["rejected"] += 1
            if checkpoint_path:
                checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                with open(checkpoint_path, "a", encoding="utf-8") as cf:
                    cf.write(json.dumps({"id": d["id"], "linked": bool(res)}, ensure_ascii=False) + "\n")

        if changed and not dry_run:
            deleg_file.write_text(json.dumps(dels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    db.close()
    return stats
