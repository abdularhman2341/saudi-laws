"""Tests for precedent display polish: ruling quick-read card, wording cleanup, and accurate source attribution."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

from docx import Document
from starlette.testclient import TestClient

from saudi_laws.store import build
from saudi_laws.web import app as web_app
from saudi_laws.web import judgment as jud


def test_polish_line_and_extract_ruling():
    raw = "الوقائع : تقدم المدعي بدعوى يطالب فيها بالتعويض .الأسباب: ثبت خطأ المدعى عليه. نص الحكم: حكمت الدائرة بإلزام المدعى عليه بدفع مبلغ مائة ألف ريال."
    cleaned = jud.clean_text(raw)
    assert "الوقائع:" in cleaned
    assert " ." not in cleaned
    ruling = jud.extract_ruling(raw)
    assert "بإلزام المدعى عليه بدفع مبلغ مائة ألف ريال" in ruling


def test_committee_citation_and_word_source_not_hardcoded_to_moj():
    p = {
        "id": "gstc-12345",
        "court": "لجنة الفصل في المخالفات والمنازعات الضريبية",
        "judgment_no": "12345",
        "date_hijri": "1445/03/10",
        "judgment_text": "الوقائع: طعن المكلف في الربط.\nالأسباب: ثبت صحة الإجراء.\nمنطوق القرار: قررت اللجنة رفض الاعتراض.",
        "source_url": "https://gstc.gov.sa/decision/12345",
        "cites": [],
    }
    cit = jud.citation(p, lambda d: d)
    assert cit.startswith("قرار ")
    docx_bytes = jud.word(p, lambda d: d, "https://laws.qarina.sa/judgment/gstc-12345", source_desc="الأمانة العامة للجان الزكوية والضريبية والجمركية")
    doc = Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(para.text for para in doc.paragraphs)
    assert "الأمانة العامة للجان الزكوية والضريبية والجمركية" in full_text
    assert "منصة الأحكام القضائية، وزارة العدل" not in full_text


def test_judgment_page_renders_ruling_card_and_source_box(tmp_path: Path):
    data = tmp_path / "data"
    (data / "laws").mkdir(parents=True)
    (data / "precedents").mkdir(parents=True)
    (data / "precedent-texts").mkdir(parents=True)
    (data / "precedents" / "bog-999.json").write_text(json.dumps({
        "id": "bog-999",
        "court": "المحكمة الإدارية بالرياض",
        "judgment_no": "999",
        "date_hijri": "1445/05/01",
        "level": "ابتدائي",
        "publication": "مدونة الأحكام الإدارية 1445هـ",
        "source_url": "https://www.bog.gov.sa/doc/999",
        "cites": [],
    }, ensure_ascii=False), encoding="utf-8")
    import gzip as _gzip
    with _gzip.open(data / "precedent-texts" / "bog-001.jsonl.gz", "wt", encoding="utf-8") as f:
        f.write(json.dumps({
            "id": "bog-999",
            "judgment": "الوقائع: أقام المدعي دعواه ضد الجهة الإدارية.\nالأسباب: تبين أن القرار الإداري خالف النظام.\nنص الحكم: حكمت الدائرة بإلغاء القرار الإداري المطعون فيه.",
            "appeal": "",
        }, ensure_ascii=False) + "\n")

    db = tmp_path / "j.db"
    build(data, db)
    os.environ["SAUDI_LAWS_DB"] = str(db)
    client = TestClient(web_app.create_app())

    r = client.get("/judgment/bog-999")
    assert r.status_code == 200
    assert "خلاصة المنطوق" in r.text
    assert "بإلغاء القرار الإداري المطعون فيه" in r.text
    assert "التوثيق والمصدر الرسمي" in r.text
    assert "مدونة الأحكام الإدارية 1445هـ" in r.text
    assert "ديوان المظالم" in r.text
