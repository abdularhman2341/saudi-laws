import re
from scripts.statutes.boe_to_yaml import parse_title
_H = re.compile(r"^\s*(المادة|القاعدة|البند)\s+([ء-ي ]+?)(\s*\(?\s*مكرر\s*\)?)?\s*(?=[:\[]|\((?!\s*مكرر)|$|[فمنلضت]\s?(?:\[|\((?!\s*مكرر)|\d))")
TAGS = re.compile(r"(?:\s*[،,]?\s*(?:[فم]?\d+)*[فمنلضت]?\s?[\[(]?\d+(?:/\d+)?\s*(?:مكرر)?[\])]?\s*[نلضت]?)+\s*$")
def law_head(h, words=("المادة",)):
    """(heading, caption) when h starts with a law article heading whose ordinal parses."""
    m = _H.match(h)
    if not m or m.group(1) not in words: return None
    ordinal = m.group(2).strip()
    try: parse_title(f"المادة {ordinal}" + (" (مكرر)" if m.group(3) else ""))
    except Exception: return None
    rest = h[m.end():].lstrip(" :")
    rest = re.sub(r"(?:\s*[فمنلضت]?\s?[\[(]\s*\d+(?:/\d+)?\s*(?:مكرر)?\s*[\])]|\s*ف?\d*م\d+ل|\s*[،,])+\s*$", "", rest).strip()
    head = f"{m.group(1)} {ordinal}" + (" (مكرر)" if m.group(3) else "")
    return head, rest.strip(" :[]()") or None, h[m.end():]
