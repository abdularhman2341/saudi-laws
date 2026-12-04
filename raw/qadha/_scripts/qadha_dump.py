"""Dump every line (page, size, per-size texts) of a Qadha PDF to a JSON cache, so roles can be studied once."""
import sys, json
from pathlib import Path
from scripts.statutes.actualtext_reader import pdf_glyphs, group_lines
pdf = Path(sys.argv[1]); out = []
for page, glyphs in pdf_glyphs(pdf):
    for line in group_lines(page, glyphs):
        t = line.text().strip()
        if t:
            out.append({"p": page, "s": round(line.size, 1), "t": t,
                        "tok": [[tk.text, round(tk.size, 1)] for tk in line.tokens]})
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
print(pdf.name, len(out))
