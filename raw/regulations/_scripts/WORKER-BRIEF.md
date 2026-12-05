# Worker brief: fetch implementing regulations for one group of Saudi laws

Repo: D:\saudi-laws-data (git branch data/boe-all). Do NOT run git commit/checkout/push; the lead commits.
Python with bs4 + PyMuPDF: /c/Users/abdul/AppData/Local/Programs/Python/Python312/python.exe (call it PY).

Input: raw/regulations/_lists/groups/<GROUP>.json — laws (slug, title, boe_url, delegates, sample sentences
that delegate to "اللائحة"). For EACH law find its implementing regulation (اللائحة التنفيذية / اللائحة / القواعد
التنفيذية) as published by an official source, and save it.

Before searching, check what we already hold (no refetch):
- raw/boe-all/_index.json (BOE catalogue, 510 instruments; names like "اللائحة التنفيذية لنظام ...").
- raw/decisions/*/json/*.json (field law_slug, title).
If already held, append one line to raw/regulations/_lists/existing.<GROUP>.jsonl:
{"parent": slug, "kind": "executive_regulation", "path": "<path of the held file>", "title": "..."}

Discovery: use web search (load it with ToolSearch "select:WebSearch", or the firecrawl_search tool) to find the
URL on an official site (*.gov.sa, *.org.sa of the issuing body, laws.boe.gov.sa, uqn.gov.sa, laws.moj.gov.sa,
rulebook.sama.gov.sa, cma.org.sa, sfda.gov.sa, moh.gov.sa, hrsd.gov.sa, mc.gov.sa, zatca.gov.sa, etc.). Search only
finds URLs. Never take document text from search snippets, cloud scrapers, or memory.

Fetching: only from this laptop, through the save tool (it spaces requests >= 2 s per host, stores raw bytes,
sha256, extracts text, splits articles):
  cd /d/saudi-laws-data/raw/regulations/_scripts
  PY save_doc.py --issuer <issuer-code> --id <slug>-er --parent <slug> --kind executive_regulation \
     --title "<title as the source gives it>" --url <document URL> [--number N --date 1440/01/01] \
     [--source-page <page that linked the PDF>] [--selector "<css of the content block>"]
issuer-code: short lowercase site code (moj, sama, cma, sfda, moh, mewa, momah, citc ...). Prefer the PDF or the
page that carries the full text. If a page is a JS app with no text, look for its JSON API with curl (respect
robots.txt: check https://<host>/robots.txt once per host) or for a PDF link. To read a listing page for links use
curl -sS -L -A "Mozilla/5.0" <url> and keep >= 2 s between requests to one host (sleep 2).
After saving, open the JSON and check it really is that law's regulation and the text is there (if PDF text is
empty it is marked ocr_pending; that is fine). If an id collides (two documents for one law), use -er2, -rules etc.
If a law has a newer and an older regulation, save the one in force (newest), note the other in --note.
Also save, with --kind rules or decision, any other instrument the law's sample sentences name that you find on the
same page (only if cheap); the main target is the implementing regulation.

Not found or not applicable: many "تنظيم هيئة ..." / "الترتيبات التنظيمية" / "النظام الأساس" instruments have no
implementing regulation. After a real search (at least: BOE site, the issuing body's site, one web search) record:
  PY not_found.py --group <GROUP> --parent <slug> --title "<law title>" --kind executive_regulation \
     --searched "<where 1>" --searched "<where 2>" --reason "<e.g. organizational instrument; none published | not online | site refuses>"

Stops: on HTTP 403/429 from a host (save tool exits 2), stop using that host, record its laws as not found with
reason "site refused", and carry on with other hosts. Do not bypass CAPTCHAs or log in anywhere. Do not install software.
Write only inside raw/regulations/<issuer-code>/ and raw/regulations/_lists/*.<GROUP>.*. Do not edit other files.

Finish with a short report: per law one line: slug | found (issuer/id, articles count, text_kind) | existing | not found (reason).
And the totals.
