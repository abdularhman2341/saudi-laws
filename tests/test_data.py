"""Checks every law under data/ (the real dataset, not fixtures)."""
import json
from pathlib import Path

import pytest

LAWS = sorted((Path(__file__).parent.parent / "data" / "laws").glob("*/law.json"))


@pytest.mark.parametrize("path", LAWS, ids=lambda p: p.parent.name)
def test_law_record(path):
    law = json.loads(path.read_text(encoding="utf-8"))
    assert law["slug"] == path.parent.name
    assert law["title"] and law["source"]["url"] and law["source"]["sha256"]
    nums = [a["num"] for a in law["articles"]]
    assert len(nums) == len(set(nums))
    assert [a["seq"] for a in law["articles"]] == list(range(1, len(nums) + 1))
    for a in law["articles"]:
        if not a["text"].strip():
            assert a["status"] == "repealed" or any(f"article {a['num']}:" in w for w in law.get("warnings", [])), a["num"]
        assert a["status"] in ("in_force", "repealed")
    deleg = path.parent / "delegations.json"
    if deleg.exists():
        for d in json.loads(deleg.read_text(encoding="utf-8")):
            assert d["num"] in nums
            assert d["status"] in ("detected", "linked", "verified", "not_issued", "rejected")
