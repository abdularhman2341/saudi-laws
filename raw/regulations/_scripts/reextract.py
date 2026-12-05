"""Re-run text extraction on every saved PDF (after a change to save_doc's extractor). Keeps all metadata."""
import glob, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from save_doc import pdf_text, split_articles, cited_articles
for jp in glob.glob(os.path.join(ROOT, "*", "*.json")):
    if sys.argv[1:] and os.path.basename(os.path.dirname(jp)) not in sys.argv[1:]: continue
    j = json.load(open(jp, encoding="utf-8"))
    f = (j.get("raw") or {}).get("file", "")
    if not f.endswith(".pdf") or j.get("ocr"): continue
    p = j["raw"].get("local_copy") or os.path.join(os.path.dirname(jp), f)
    if not os.path.exists(p): print("MISSING", jp); continue
    txt, pages = pdf_text(p)
    arabic = len(re.findall(r"[؀-ۿ]", txt))
    j["text_kind"] = "pdf text layer" if arabic > 50 * max(1, pages) else "ocr_pending"
    arts = split_articles(txt); j.pop("articles", None); j.pop("text", None)
    if arts: j["articles"] = arts
    else: j["text"] = txt
    j["cited_articles"] = cited_articles(txt)
    json.dump(j, open(jp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("OK", os.path.relpath(jp, ROOT), j["text_kind"], len(arts), len(txt))
