"""Tests for /admin/review (admin + volunteer reviewer tokens) and saudi-laws sync-reviews."""

from __future__ import annotations

import json
import os
from pathlib import Path

from starlette.testclient import TestClient

from saudi_laws.cli import cmd_sync_reviews
from saudi_laws.store import build
from saudi_laws.web import app as web_app


def _setup_review_env(tmp_path: Path) -> tuple[Path, TestClient]:
    data = tmp_path / "data"
    law_dir = data / "laws" / "rev-law"
    reg_dir = data / "laws" / "rev-reg"
    law_dir.mkdir(parents=True)
    reg_dir.mkdir(parents=True)

    (law_dir / "law.json").write_text(json.dumps({
        "slug": "rev-law",
        "title": "نظام المراجعة التجريبي",
        "kind": "law",
        "status": "ساري",
        "articles": [{"num": "1", "label": "المادة الأولى", "text": "تحدد اللائحة القواعد.", "changed": False, "status": "in_force", "amendments": []}],
    }, ensure_ascii=False), encoding="utf-8")

    (law_dir / "delegations.json").write_text(json.dumps([{
        "id": "rev-law/1/1",
        "num": "1",
        "phrase": "تحدد اللائحة",
        "sentence": "تحدد اللائحة القواعد.",
        "delegate": "executive_regulation",
        "instrument": "executive_regulation",
        "status": "linked",
        "target": {"law": "rev-reg", "article": "1"},
        "method": "cross_llm_gemini_openai",
        "confidence": 0.92,
        "evidence": "القواعد التنفيذية",
        "note": "auto",
    }], ensure_ascii=False), encoding="utf-8")

    (reg_dir / "law.json").write_text(json.dumps({
        "slug": "rev-reg",
        "title": "اللائحة التجريبية",
        "kind": "executive_regulation",
        "parent": "rev-law",
        "status": "ساري",
        "articles": [{"num": "1", "label": "المادة الأولى", "text": "القواعد التنفيذية للنظام.", "changed": False, "status": "in_force", "amendments": []}],
    }, ensure_ascii=False), encoding="utf-8")

    db = tmp_path / "rev.db"
    build(data, db)
    os.environ["SAUDI_LAWS_DB"] = str(db)
    os.environ["SAUDI_LAWS_INBOX"] = str(tmp_path / "inbox")
    os.environ.pop("QARINA_D1_API_URL", None)
    os.environ.pop("QARINA_INTERNAL_TOKEN", None)
    os.environ["ADMIN_TOKEN"] = "adm-secret-123"
    os.environ["REVIEWER_TOKENS"] = "lawyer_ali:ali-token-456"
    return data, TestClient(web_app.create_app())


def test_review_auth_decide_and_sync_auto_strict(tmp_path):
    data, client = _setup_review_env(tmp_path)

    # Unauthenticated shows login form
    r = client.get("/admin/review")
    assert r.status_code == 200
    assert "دخول المراجعين القانونيين" in r.text

    # Wrong token rejected
    r = client.post("/admin/review", data={"token": "wrong"})
    assert "غير صحيح" in r.text

    # Volunteer lawyer login succeeds
    r = client.post("/admin/review", data={"token": "ali-token-456"}, follow_redirects=True)
    assert r.status_code == 200
    assert "lawyer_ali" in r.text
    assert "rev-law/1/1" in r.text

    # Lawyer approves the delegation
    r = client.post("/admin/review/decide", data={
        "delegation_id": "rev-law/1/1",
        "law": "rev-law",
        "num": "1",
        "decision": "verified",
        "back_status": "linked",
    }, follow_redirects=True)
    assert r.status_code == 200

    # Sync back into data/laws/rev-law/delegations.json with auto_strict
    res = cmd_sync_reviews(data_dir=data, auto_strict=True)
    assert res["applied"] == 1
    assert res["laws_updated"] == 1
    assert res["strict_enabled"] == 1

    dels = json.loads((data / "laws" / "rev-law" / "delegations.json").read_text(encoding="utf-8"))
    assert dels[0]["status"] == "verified"
    assert "lawyer_ali" in dels[0]["note"]
    law_obj = json.loads((data / "laws" / "rev-law" / "law.json").read_text(encoding="utf-8"))
    assert law_obj["strict_delegations"] is True

    # Cleanup env
    os.environ.pop("ADMIN_TOKEN", None)
    os.environ.pop("REVIEWER_TOKENS", None)
