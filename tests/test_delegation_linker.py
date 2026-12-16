"""Tests for delegation_linker anti-hallucination gate + cross-model agreement + reglinks preamble matcher."""

from __future__ import annotations

from unittest.mock import patch

from saudi_laws import delegation_linker as dl
from saudi_laws.normalize import normalize
from saudi_laws.reglinks import _preamble_matches


def test_preamble_exact_matches_ministerial_decision():
    norm_titles = {normalize("نظام العمل"): "labor-law"}
    preamble = "إن وزير الموارد البشرية، بناءً على المادة (الحادية والعشرين) من نظام العمل، يقرر ما يلي: أولاً..."
    hits = _preamble_matches(preamble, norm_titles)
    assert len(hits) == 1
    assert hits[0][0] == "labor-law"
    assert hits[0][1] == "21"


def test_evidence_in_text_rejects_hallucinated_quotes():
    target = "يصدر الوزير قواعد تنظيم ساعات العمل الإضافي بما لا يتجاوز سبعمائة وعشرين ساعة سنويًا."
    assert dl._evidence_in_text("تنظيم ساعات العمل الإضافي بما لا يتجاوز", target) is True
    assert dl._evidence_in_text("اقتباس مختلق غير موجود في النص إطلاقًا", target) is False


def test_verify_pair_requires_both_models_and_verbatim_evidence():
    cands = [{
        "slug": "dec-hours",
        "title": "قرار تنظيم ساعات العمل الإضافي",
        "kind": "decision",
        "article": "1",
        "label": "البند أولاً",
        "text": "تحدد ساعات العمل الإضافي بحد أقصى سبعمائة وعشرين ساعة في السنة.",
    }]
    deleg = {"phrase": "يحدد الوزير", "sentence": "يحدد الوزير الحد الأقصى لساعات العمل الإضافي."}

    # Case 1: Both agree + verbatim evidence -> accepted
    with patch.object(dl, "_call_gemini_json", return_value={
        "match_index": 0, "confidence": 0.94, "evidence_quote": "تحدد ساعات العمل الإضافي بحد أقصى", "reason": "مطابق"
    }), patch.object(dl, "_call_openai_json", return_value={
        "verdict": "APPROVE", "confidence": 0.92, "reason": "تطابق تام"
    }):
        res = dl.verify_pair("نظام العمل", "106", deleg, cands, gemini_key="gk", openai_key="ok")
        assert res is not None
        assert res["target"] == {"law": "dec-hours", "article": "1"}
        assert res["method"] == "cross_llm_gemini_openai"
        assert res["confidence"] == 0.92

    # Case 2: Hallucinated evidence -> rejected before Stage 2
    with patch.object(dl, "_call_gemini_json", return_value={
        "match_index": 0, "confidence": 0.95, "evidence_quote": "نص غير موجود بتاتًا في القرار", "reason": "تخمين"
    }), patch.object(dl, "_call_openai_json") as mock_oai:
        res = dl.verify_pair("نظام العمل", "106", deleg, cands, gemini_key="gk", openai_key="ok")
        assert res is None
        mock_oai.assert_not_called()

    # Case 3: Stage 2 rejects -> rejected
    with patch.object(dl, "_call_gemini_json", return_value={
        "match_index": 0, "confidence": 0.90, "evidence_quote": "تحدد ساعات العمل الإضافي بحد أقصى", "reason": "مقترح"
    }), patch.object(dl, "_call_openai_json", return_value={
        "verdict": "REJECT", "confidence": 0.40, "reason": "مختلف"
    }):
        res = dl.verify_pair("نظام العمل", "106", deleg, cands, gemini_key="gk", openai_key="ok")
        assert res is None
