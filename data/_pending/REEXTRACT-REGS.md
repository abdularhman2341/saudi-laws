# Re-extract 48 regulations whose PDF text came out reversed (2026-12-10)

`reextract-regs.json` lists 48 regulations the site withholds (quality.py "garbled": lam-alef and letters
reversed by the PDF text layer). Each entry has its slug and the official PDF URL; the saved data file is
data/laws/<slug>/law.json (source.sha256 is the PDF we read before).

Task for the laptop:

1. For each entry, download the PDF from source_url (or reuse the copy under raw/regulations on branch
   data/boe-all when its sha256 matches). Check it is the same document as the title.
2. Extract the text again with a method that keeps Arabic order: first `pdftotext -layout` (poppler);
   if lam-alef still comes out reversed («ال» as «لا», words mirrored), OCR the pages instead
   (tesseract -l ara, 300 dpi). Never type or fix wording by hand.
3. Split into articles the same way as before (raw/regulations/<slug>/ with text.txt + articles.json), keep
   source_url, sha256, fetched_at, and the method used (pdftotext / ocr).
4. Run `python -m saudi_laws.quality` style check: `saudi_laws.quality.garbled([texts])` must be False.
5. Push to branch data/boe-all under raw/regulations-reextract/, with `_result.json`: per slug, ok
   (method, article count) or failed (why).

The build thread then re-imports them and the site shows them again with an OCR note where OCR was used.
