"""Find delegation clauses in an article: places where the law hands a matter
to another instrument («تحدد اللائحة»، «يصدر الوزير القرار اللازم»،
«بقرار من مجلس الوزراء»).

Detection is a first pass. Every hit is stored with status "detected" and
must be linked to the actual instrument and checked by a person before it
becomes "verified". The detector favours recall: a false hit costs a reviewer
one click, a missed delegation is invisible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .normalize import normalize, normalize_with_map

# Delegate nouns, on normalised text (ة→ه، أ/إ/آ→ا، ى→ي). Longest first.
DELEGATES: list[tuple[str, str]] = [
    ("اللائحه التنفيذيه", "executive_regulation"),
    ("اللوائح التنفيذيه", "executive_regulation"),
    ("اللوائح", "executive_regulation"),
    ("اللائحه", "executive_regulation"),
    ("مجلس الوزراء", "council_of_ministers"),
    ("مجلس الاداره", "board"),
    ("مجلس الهيئه", "board"),
    ("المجلس", "board"),
    ("الوزير", "minister"),
    ("وزير", "minister"),          # «وزير العدل»
    ("الوزاره", "ministry"),
    ("الهيئه", "authority"),
    ("رئيس الهيئه", "authority"),
    ("المحافظ", "governor"),
]

DELEGATES = [(normalize(d), k) for d, k in DELEGATES]

_VERB = r"(?:[وف])?(?:[يت](?:صدر|حدد|بين|نظم|ضع|قرر|عتمد|وضح|ضمن|قضي|شكل)(?:ها|ه|هما|هم)?)"
_BY_DECISION = r"(?:[وف])?(?:بقرار|بموجب قرار|قرار)(?: يصدر(?:ه)?)?(?: من)?"
_DELEGATE = "|".join(re.escape(d) for d, _ in sorted(DELEGATES, key=lambda x: -len(x[0])))

PATTERN = re.compile(
    rf"(?<!\w)(?P<verb>{_VERB}|{_BY_DECISION})\s+(?:\S+\s+){{0,2}}?(?P<delegate>{_DELEGATE})(?!\w)"
)
# «قرار مجلس الوزراء رقم (116)» cites an existing instrument; it does not delegate.
_CITATION = re.compile(r"^\s*(?:\S+\s+){0,2}?(?:ذي الرقم|رقم|ذو الرقم)")
_KIND_OF = dict(DELEGATES)
_SENTENCE_END = re.compile(r"[.؛;\n]")


@dataclass
class Delegation:
    phrase: str          # the matched words, from the original text
    sentence: str        # the full sentence around it, from the original text
    delegate: str        # who receives the delegation (minister, executive_regulation, ...)
    instrument: str      # expected instrument: executive_regulation | decision
    start: int           # offset in the original article text
    end: int

    def to_dict(self) -> dict:
        return asdict(self)


def _sentence(text: str, start: int, end: int) -> str:
    s = 0
    for m in _SENTENCE_END.finditer(text, 0, start):
        s = m.end()
    m = _SENTENCE_END.search(text, end)
    e = m.end() if m else len(text)
    return text[s:e].strip()


def detect(text: str) -> list[Delegation]:
    norm, idx = normalize_with_map(text)
    found: list[Delegation] = []
    seen: set[tuple[int, int]] = set()
    for m in PATTERN.finditer(norm):
        start, end = idx[m.start()], idx[m.end() - 1] + 1
        if (start, end) in seen:
            continue
        seen.add((start, end))
        if m.group("verb").lstrip("وف").startswith("قرار") and _CITATION.match(norm[m.end():]):
            continue
        delegate = _KIND_OF.get(m.group("delegate"), "other")
        sentence = _sentence(text, start, end)
        if delegate == "executive_regulation" or "لايح" in normalize(sentence):
            instrument = "executive_regulation"
        else:
            instrument = "decision"
        found.append(Delegation(text[start:end], sentence, delegate, instrument, start, end))
    return found
