# Amending decrees and decisions to fetch (2026-12-10)

`amending-instruments.json` lists 219 royal decrees and Council of Ministers decisions that BOE's notes name
as amending 316 articles of in-force laws. Those articles stay `needs_review` (launch gate 1): the note often
names the decree without the new wording, or words the change in a way the build can't apply exactly, and
saudi-laws doesn't hold the decree itself. The list is sorted by how many articles each instrument touches
(for example م/115 of 1439 for the Traffic Law, 33 articles; م/16 of 1441 for the Capital Market Law, 22).

Task for the laptop (the cloud cannot reach the government sites):

1. For each instrument, find its full text. Look in this order: the amending decree's own page on BOE
   (laws.boe.gov.sa, linked from the law's «التعديلات» list), then Umm Al-Qura (uqn.gov.sa) for the issue
   that published it, then the issuing body's site.
2. Save the raw HTML or PDF and a JSON beside it on branch `data/boe-all` under `raw/amending/`, in the same
   format as `raw/decisions`: title (starting with the instrument, e.g. «المرسوم الملكي رقم (م/115) وتاريخ
   1439/12/5هـ»), kind `decision`, issuer, number, date, the amended law's slug, text, source_url, sha256 of the
   raw file, fetched_at. Never type statute text by hand.
3. Write `raw/amending/_result.json`: per instrument, found (path) or not found (where you looked).

After that, loading them into `data/laws/` lets the build's decree_ops step apply each decree's items to the
articles it names. An item that doesn't land exactly leaves the article as `needs_review`; nothing is guessed.

Not in the list: 32 needs_review articles whose notes name no decree or decision, and 63 whose decree is
already held but whose wording decree_ops couldn't apply.

Status 2026-12-11: all 219 fetched (`raw/amending` on `data/boe-all`). 48 loaded with Umm Al-Qura text
(`import-amending`). The other 171 (167 with only an OCR copy of a scan, and 4 whose gazette page was another
instrument) are loaded by `import-amending-links` as entries with no text that link to the official scan, so the
articles they amend point to them; decree_ops does not apply anything from them.
