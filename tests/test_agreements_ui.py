"""Tests for agreement document-role classification (full_text vs ratification vs summary_pdf) and UI filtering."""

from __future__ import annotations

import json
import os
from pathlib import Path

from starlette.testclient import TestClient

from saudi_laws.kinds import agreement_doc_role
from saudi_laws.store import build
from saudi_laws.web import app as web_app


def test_agreement_doc_role_classification():
    assert agreement_doc_role("اتفاقية التعاون القضائي العربية", 12, 18000, "المادة الأولى...") == "full_text"
    assert agreement_doc_role("الموافقة على اتفاقية التعاون مع قبرص", 1, 900, "إن مجلس الوزراء بعد الاطلاع...") == "ratification"
    assert agreement_doc_role("اتفاقية مرفق البيئة العربي", 1, 520, "النص الكامل محفوظ بصيغة نسخة رسمية مصوّرة (PDF)") == "summary_pdf"


def test_agreements_index_ranks_full_text_first_and_filters_dtype(tmp_path: Path):
    data = tmp_path / "data"
    for slug, obj in [
        ("agr-full", {
            "slug": "agr-full", "title": "اتفاقية عربية للتعاون القضائي", "kind": "agreement", "status": "ساري",
            "articles": [
                {"num": "1", "label": "المادة الأولى", "text": "أحكام عامة للتعاون القضائي.", "changed": False, "status": "in_force", "amendments": []},
                {"num": "2", "label": "المادة الثانية", "text": "تبادل الإنابات القضائية.", "changed": False, "status": "in_force", "amendments": []},
                {"num": "3", "label": "المادة الثالثة", "text": "تنفيذ الأحكام النهائية.", "changed": False, "status": "in_force", "amendments": []},
            ],
        }),
        ("agr-rat", {
            "slug": "agr-rat", "title": "الموافقة على اتفاقية عربية للتعاون القضائي", "kind": "agreement", "status": "ساري",
            "parent": "agr-full",
            "articles": [
                {"num": "1", "label": "نص القرار", "text": "إن مجلس الوزراء بعد الاطلاع يقرر الموافقة على الاتفاقية.", "changed": False, "status": "in_force", "amendments": []},
            ],
        }),
    ]:
        d = data / "laws" / slug
        d.mkdir(parents=True)
        (d / "law.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    db = tmp_path / "agr.db"
    build(data, db)
    os.environ["SAUDI_LAWS_DB"] = str(db)
    client = TestClient(web_app.create_app())

    r = client.get("/laws?kind=agreement")
    assert r.status_code == 200
    assert "نصوص الاتفاقيات الكاملة" in r.text
    assert r.text.index("/law/agr-full") < r.text.index("/law/agr-rat")

    r_full = client.get("/laws?kind=agreement&dtype=full_text")
    assert "/law/agr-full" in r_full.text
    assert "/law/agr-rat" not in r_full.text

    r_rat_page = client.get("/law/agr-rat")
    assert r_rat_page.status_code == 200
    assert "اقرأ النص الكامل للاتفاقية هنا" in r_rat_page.text
    assert "/law/agr-full" in r_rat_page.text
