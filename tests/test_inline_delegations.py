"""Tests for inline clickable delegations, Popover JSON payload, and strict_delegations mode."""

from __future__ import annotations

import json
import os
from pathlib import Path

from starlette.testclient import TestClient

from saudi_laws.store import build
from saudi_laws.web import app as web_app


def _make_sample_site(tmp_path: Path, *, strict: bool = False) -> TestClient:
    data = tmp_path / "data"
    law_dir = data / "laws" / "sample-labor"
    reg_dir = data / "laws" / "sample-labor-er"
    law_dir.mkdir(parents=True)
    reg_dir.mkdir(parents=True)

    (law_dir / "law.json").write_text(json.dumps({
        "slug": "sample-labor",
        "title": "نظام العمل التجريبي",
        "kind": "law",
        "status": "ساري",
        "strict_delegations": strict,
        "articles": [{
            "num": "1",
            "label": "المادة الأولى",
            "text": "تحدد اللائحة التنفيذية ضوابط الإجازات، ويصدر الوزير قرارًا بتنظيم ساعات العمل.",
            "changed": False,
            "status": "in_force",
            "amendments": [],
        }],
    }, ensure_ascii=False), encoding="utf-8")

    (law_dir / "delegations.json").write_text(json.dumps([
        {
            "id": "sample-labor/1/1",
            "num": "1",
            "phrase": "تحدد اللائحة التنفيذية",
            "sentence": "تحدد اللائحة التنفيذية ضوابط الإجازات، ويصدر الوزير قرارًا بتنظيم ساعات العمل.",
            "delegate": "executive_regulation",
            "instrument": "executive_regulation",
            "status": "verified",
            "target": {"law": "sample-labor-er", "article": "5"},
            "method": "implements",
            "confidence": 0.99,
            "evidence": "في تنفيذ أحكام المادة الأولى من النظام",
            "note": "verified by admin",
        },
        {
            "id": "sample-labor/1/2",
            "num": "1",
            "phrase": "يصدر الوزير",
            "sentence": "تحدد اللائحة التنفيذية ضوابط الإجازات، ويصدر الوزير قرارًا بتنظيم ساعات العمل.",
            "delegate": "minister",
            "instrument": "decision",
            "status": "linked",
            "target": {"law": "sample-labor-er", "article": "6"},
            "method": "cross_llm_gemini_openai",
            "confidence": 0.91,
            "evidence": "تنظيم ساعات العمل اليومية",
            "note": "auto",
        },
    ], ensure_ascii=False), encoding="utf-8")

    (reg_dir / "law.json").write_text(json.dumps({
        "slug": "sample-labor-er",
        "title": "اللائحة التنفيذية لنظام العمل التجريبي",
        "kind": "executive_regulation",
        "parent": "sample-labor",
        "status": "ساري",
        "issued_hijri": "1445/01/01",
        "articles": [
            {"num": "5", "label": "المادة الخامسة", "text": "في تنفيذ أحكام المادة الأولى من النظام تكون الإجازة ثلاثين يومًا.", "changed": False, "status": "in_force", "amendments": []},
            {"num": "6", "label": "المادة السادسة", "text": "تنظيم ساعات العمل اليومية بثماني ساعات.", "changed": False, "status": "in_force", "amendments": []},
        ],
    }, ensure_ascii=False), encoding="utf-8")

    db = tmp_path / "test.db"
    build(data, db)
    os.environ["SAUDI_LAWS_DB"] = str(db)
    os.environ["SAUDI_LAWS_INBOX"] = str(tmp_path / "inbox")
    return TestClient(web_app.create_app())


def test_inline_delegations_rendered_with_popover_json(tmp_path):
    client = _make_sample_site(tmp_path, strict=False)
    r = client.get("/law/sample-labor/1")
    assert r.status_code == 200
    html = r.text
    assert 'class="del-ref is-verified"' in html
    assert 'data-del-id="sample-labor/1/1"' in html
    assert 'data-del-id="sample-labor/1/2"' in html
    assert 'id="del-data"' in html
    assert 'id="del-popover"' in html
    assert "تكون الإجازة ثلاثين يومًا" in html
    import re as _re
    m = _re.search(r'<script type="application/json" id="del-data">(.*?)</script>', html, _re.S)
    assert m is not None
    payload = json.loads(m.group(1))
    assert len(payload) == 2
    assert any("تنظيم ساعات العمل اليومية" in item["excerpt"] for item in payload)


def test_strict_delegations_hides_unverified_links(tmp_path):
    client = _make_sample_site(tmp_path, strict=True)
    r = client.get("/law/sample-labor/1")
    assert r.status_code == 200
    html = r.text
    # Verified link remains interactive; unverified auto-link is hidden in strict mode
    assert 'data-del-id="sample-labor/1/1"' in html
    assert 'data-del-id="sample-labor/1/2"' not in html
