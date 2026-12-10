# raw/amending: amending royal decrees and Council of Ministers decisions

Task: `data/_pending/AMENDING-INSTRUMENTS.md` (219 instruments that BOE's notes name as amending 316 articles).
Fetched 2026-12-11 on the laptop with `_scripts/amend_fetch.py`, OCR by `_scripts/amend_ocr.py`, checked by
`_scripts/amend_check.py`. Result per instrument: `_result.json`.

| folder | source | what is saved | text |
|---|---|---|---|
| `boe/` | laws.boe.gov.sa: the scan BOE attaches to the amended article (the article's amendment popup whose note names this instrument links `/BoeLaws/Laws/Viewer/<id>`) | `raw/<id>.pdf` = the viewer's page JPEGs, one per page, unchanged (sha256 of each image in the json), and `raw/<id>.viewer.html` | OCR, tesseract 5.4 ara, pages at 2.5x |
| `uqn/` | Umm Al-Qura gazette page found with the site's own search | `raw/<id>.html` | the page's article body |
| `ncar/` | NCAR original attachment, only when neither of the above was found | `raw/<id>.pdf`, `meta/<id>.json` | OCR, 300 dpi |

Ids: `rd-m<number>-<y>-<m>-<d>` for royal decrees, `cm-<number>-<y>-<m>-<d>` for Council of Ministers decisions.
Each json: title (starts with the instrument), kind `decision`, instrument_kind, issuer, number, date, parent (first
amended law's slug), amends (every law, its articles and BOE url), source_url, source_page, raw, sha256, fetched_at,
text_kind, text, check.

Totals: 219 of 219 found; boe 216, uqn 52 (both for 52), ncar 3.

Warnings:
- BOE and NCAR texts are OCR of scans. Digits in particular are often misread; take numbers and dates from the json
  fields (from the task list), not from the OCR text. Where a uqn copy exists, prefer its text.
- `check.verdict`: `matches` (law named and number read), `likely (law named; number not read)` (the usual BOE case),
  `doubtful` (the law's title words were not read in the OCR; 23 boe, 2 uqn). Doubtful ones still come from the
  popup whose note names the instrument; look at the scan before relying on them.
- 16 boe matches come from a popup whose note also names another instrument (`found_via.only_this_instrument_in_note`
  is false).
- `rd-m21-1421-05-20` (ncar) PDF is over 10 MB: kept at D:/saudi-laws-raw-large/raw/amending/ncar/raw/.
- `cm-1424-1388-09-07`: the list dates it 7-8/9/1388; the id uses the first day.
