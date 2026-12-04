import json, re, sys, unicodedata, difflib
S = sys.argv[1]
q = json.load(open(f"{S}/qadha-lawyers.json", encoding="utf-8"))["articles"]
b = json.load(open(r"D:\qarina\data\saudi-laws\boe-all\boe-lawyers-law.json", encoding="utf-8"))["articles"]
def norm(s, digits=True):
    s = re.sub(r"[ً-ٰٟـ]", "", s)
    s = re.sub(r"[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    s = "".join(c for c in s if not unicodedata.category(c).startswith(("P", "Z", "S", "C")))
    return s if digits else re.sub(r"[0-9٠-٩]", "", s)
def replacement(note):
    m = re.search(r"(?:لتكون|ليكون)\s+بالنص\s+الآتي\s*:?(.*)$", note, re.S)
    return m.group(1) if m else None
rows = []
for k, (x, y) in enumerate(zip(q, b), 1):
    Q = norm(x["law_text"], False)
    latest = next((replacement(n) for n in reversed(y.get("amendments", [])) if replacement(n)), None)
    if Q == norm(y["text"], False): v = "same as BOE text"
    elif latest and Q == norm(latest, False): v = "same as BOE's latest amendment note (amended text)"
    else:
        r = difflib.SequenceMatcher(None, Q, norm(latest or y["text"], False), autojunk=False).ratio()
        v = f"DIFFERS (ratio {r:.2f}; BOE changed={y['changed']}, notes={len(y.get('amendments', []))})"
    rows.append({"index": k, "qadha": x["law_article_heading"], "boe": y["title"], "verdict": v})
    print(k, x["law_article_heading"], "|", v)
json.dump(rows, open(f"{S}/qadha-vs-boe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
