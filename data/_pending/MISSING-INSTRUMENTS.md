# Missing regulations and decisions (2026-12-10)

`missing-instruments.json` lists 40 in-force laws whose articles delegate to an executive regulation or a
decision, and that have nothing attached in saudi-laws. For each law it gives the BOE source and every
delegating article with its sentence.

Task for the laptop (the cloud cannot reach the government sites):

1. For each law, look for its executive regulation and the decisions its articles name, in this order:
   the BOE page's «اللوائح والأدلة» tab, the issuing ministry or authority, Umm Al-Qura (uqn.gov.sa), NCAR.
2. Save what you find the same way as FETCH-TASK.md (raw/regulations/<slug>/ on branch data/boe-all), with
   the source URL and sha256 of the page or PDF. Never type statute text by hand.
3. Write `raw/regulations/_missing-instruments-result.json`: per law, found (path) or not found (where you looked).

Not in the list, on purpose:
- 18 laws issued in 1446H or later: their regulations may not be issued yet. The law page says so.
- 90 statutes of authorities and organisations: their delegations are mostly unpublished board decisions.
- 9 instruments that are themselves regulations, and 3 GCC laws.
