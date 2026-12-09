import json
from pathlib import Path

import pytest

from saudi_laws.redact import redact

CASES = json.loads((Path(__file__).parent / "fixtures" / "redact" / "cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_redact(case):
    out = redact(case["input"])
    for s in case["must_hide"]:
        assert s not in out, f"{s!r} survived: {out}"
    for s in case["must_keep"]:
        assert s in out, f"{s!r} lost: {out}"
