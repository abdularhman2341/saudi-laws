"""Qadha edition dump -> JSON: law articles with the regulation items printed under each.
Roles (sizes) are detected per edition and printed, so each run can be reviewed."""
import json, re, sys
from collections import Counter
from pathlib import Path
from scripts.statutes.actualtext_reader import clean_line
from scripts.statutes.boe_to_yaml import parse_title
from qhead import law_head

TAG = re.compile(r"\s*[نلقت]\s?\(\s*[\d/]+\s*(?:\s*مكرر)?\s*\)")
HEAD = re.compile(r"^\s*(المادة|القاعدة|البند)\s+([ء-ي ()]{2,60}?)\s*(?::|$)")
LAWHEAD = re.compile(r"^\s*المادة\s+([ء-ي ()]{2,60}?)\s*:?\s*$")
NUMHEAD = re.compile(r"^\s*(?:المادة\s*)?\(\s*(\d+/\d+|\d+)\s*\)\s*(?::|-|$)|^\s*المادة\s*(\d+)\s*(?::|$)")
CHAPTER = re.compile(r"^\s*(الباب|الفصل|الفرع|القسم)\s")

def near(a, b, tol=0.6): return abs(a - b) <= tol
def txt(l, size): return "".join(t for t, s in l["tok"] if near(s, size))
def kind_of(label):
    if "السلوك" in label: return "conduct_rule"
    if re.search(r"تعميم|التعاميم|الأوامر|الأمر|القرار|قرارات", label): return "circular"
    if "اللائحة" in label or "اللوائح" in label or "لائحة" in label: return "regulation"
    return "other_rules"
def num(ordinal):
    try: return str(parse_title(f"المادة {ordinal.strip()}").number)
    except Exception: return ordinal.strip()

def detect(lines, first_page):
    L = [l for l in lines if l["p"] >= first_page]
    sizes = sorted({s for l in L for _, s in l["tok"]})
    heads = Counter()
    for l in L:
        for s in {round(s) for _, s in l["tok"]}:
            if law_head(txt(l, s).strip()): heads[s] += 1
    cand = [s for s, c in heads.items() if c >= 3 and s < 26]
    H = max(cand)
    after = Counter(); 
    for i, l in enumerate(L[:-1]):
        if law_head(txt(l, H).strip()):
            for nxt in L[i + 1:i + 4]:
                if nxt["p"] == l["p"] and nxt["s"] >= 15: after[nxt["s"]] += 1; break
    B = after.most_common(1)[0][0]
    VOC = re.compile(r"اللائحة|اللوائح|القواعد|قواعد|التعاميم|الضوابط|التنظيم|القرار|الأمر|الإجراءات|الدليل")
    cands = [l for l in L if len(l["t"]) < 70 and VOC.search(l["t"]) and not HEAD.match(l["t"]) and 14.5 < l["s"] < 26
             and not near(l["s"], B) and not near(l["s"], H) and not CHAPTER.match(l["t"]) and not re.search(r"\d\s*$|ديباجة|سجل|فهرس|\(ملغاة\)|^\(ن\)|^المادة", l["t"]) and len({round(s) for _, s in l["tok"] if _.strip()}) == 1]
    rep = Counter(l["t"] for l in cands)
    labsize = Counter(l["s"] for l in cands if rep[l["t"]] >= 2).most_common(1)
    labsize = labsize[0][0] if labsize else None
    labels = {l["t"] for l in cands if labsize and near(l["s"], labsize, 0.2) and rep[l["t"]] >= 1}
    subs = Counter()
    for i, l in enumerate(L[:-2]):
        if l["t"] in labels:
            for nxt in L[i + 1:i + 4]:
                if nxt["t"] not in labels: subs[nxt["s"]] += 1
    U = subs.most_common(1)[0][0] if subs else None
    return H, B, labels, U

def extract(dump, first_page, meta, H=None, B=None, labels=None, U=None):
    lines = json.loads(Path(dump).read_text(encoding="utf-8"))
    dH, dB, dlabels, dU = detect(lines, first_page)
    H, B, labels, U = H or dH, B or dB, labels if labels is not None else dlabels, U or dU
    law, cur, item, mode, kind, law_title = [], None, None, None, None, None
    start = next((i for i, l in enumerate(lines) if l["p"] >= first_page and (law_head(txt(l, H).strip()) or ("",))[0] == "المادة الأولى"), 0)
    for l in lines[start:]:
        if l["p"] < first_page or l["s"] <= 14.5 and not near(l["s"], U or 0): continue
        full = l["t"]
        if re.match(r"^\d+\s*الفهرس$|^الفهرس\s*\d+$", full): continue
        if full in labels:
            if cur is not None: mode, kind, item = "sub", kind_of(full), None
            continue
        if l["s"] >= 26:
            if cur is not None: mode = None
            if re.match(r"^\s*(نظام|النظام|تنظيم)\s", full): law_title = full
            continue
        lh = law_head(txt(l, H).strip())
        if lh:
            cur = {"law_title": law_title, "law_article_heading": lh[0], "caption": lh[1], "page": l["p"], "_lines": [], "regulation_items": []}
            law.append(cur); mode, item = "law", None; continue
        if mode == "law":
            body = clean_line(TAG.sub("", txt(l, B)))
            if body: cur["_lines"].append(body)
        elif mode == "sub":
            t = clean_line(TAG.sub("", txt(l, U)))
            if not t: continue
            sh = law_head(t, ("المادة", "القاعدة", "البند"))
            m = None if sh else NUMHEAD.match(t)
            if sh:
                rest = sh[2].lstrip(" :").strip()
                item = {"kind": kind, "number": num(sh[0].split(" ", 1)[1]), "heading": sh[0], "page": l["p"], "_lines": [rest] if rest else []}
                cur["regulation_items"].append(item)
            elif m:
                rest = t[m.end():].strip(); n = m.group(1) or m.group(2)
                item = {"kind": kind, "number": n, "heading": f"({n})", "page": l["p"], "_lines": [rest] if rest else []}
                cur["regulation_items"].append(item)
            elif CHAPTER.match(t) and len(t) < 120: item = None
            elif item is None:
                item = {"kind": kind, "number": None, "heading": t, "page": l["p"], "_lines": []}
                cur["regulation_items"].append(item)
            else: item["_lines"].append(t)
    for a in law:
        a["law_text"] = "\n".join(a.pop("_lines"))
        for it in a["regulation_items"]: it["text"] = "\n".join(it.pop("_lines"))
    items = [i for a in law for i in a["regulation_items"]]
    meta = dict(meta, roles={"law_heading": H, "law_body": B, "label": sorted(labels), "sub_text": U},
                counts={"law_articles": len(law), "items_by_kind": dict(Counter(i["kind"] for i in items)),
                        "distinct_numbered_by_kind": {k: len({i["number"] for i in items if i["kind"] == k and i["number"]}) for k in {i["kind"] for i in items}}})
    return {"meta": meta, "articles": law}

if __name__ == "__main__":
    dump, out, first = sys.argv[1], sys.argv[2], int(sys.argv[3])
    meta = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
    d = extract(dump, first, meta)
    Path(out).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(d["meta"]["roles"], ensure_ascii=False), json.dumps(d["meta"]["counts"], ensure_ascii=False))
