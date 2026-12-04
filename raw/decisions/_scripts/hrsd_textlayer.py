"""Record, per HRSD attachment, whether the PDF has a text layer (chars on the first 3 pages)."""
import glob, json, os
from pdfminer.high_level import extract_text
B = r"D:\qarina\data\saudi-laws\decisions\hrsd"; out = {}
for f in sorted(glob.glob(os.path.join(B, "*", "file*.pdf"))):
    try: n = len(extract_text(f, maxpages=3).replace("Scanned by CamScanner", "").strip())
    except Exception as e: n = -1
    out[os.path.relpath(f, B).replace("\\", "/")] = n
json.dump(out, open(os.path.join(B, "_pages", "textlayer.json"), "w"), indent=1)
print(len(out), sum(1 for v in out.values() if v > 200))
