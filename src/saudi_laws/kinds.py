"""Which instruments are international agreements to which the Kingdom is a party.

Umm Al-Qura publishes them, and the decrees approving them, like any other decision, so the import stores them
with kind "decision". build() moves them to kind "agreement" by title: an agreement word (اتفاقية، اتفاق، مذكرة
تفاهم، بروتوكول، معاهدة، ميثاق، برنامج تنفيذي) together with a sign of a foreign party (another government, state
or international body, accession, «بين … و…»). A domestic charter («الميثاق الاسترشادي للشركات العائلية») stays a
decision."""

from __future__ import annotations

import re

_AGREEMENT = re.compile(r"اتفاقي|اتفاق\b|اتفاقين|مذكرة\s+تفاهم|مذكرتي\s+تفاهم|بروتوكول|معاهد|ميثاق|برنامج\s+تنفيذي|البرنامج\s+التنفيذي|خطاب\s+نوايا|إعلان\s+نوايا|تبادل\s+مذكرات")
_FOREIGN = re.compile(
    r"\bبين\b|حكومة|حكومتي|حكومات|جمهورية|مملكة\s+(?!العربية\s+السعودية)|المملكة\s+المتحدة|إمارة|سلطنة|دولة\s+(?!الكويت\s+)?|دول|"
    r"الأمم\s+المتحدة|منظمة|الدولية|الدولي|الإقليمي|العربية\s+(?!السعودية)|الخليج|الإسلامي|الأوروبي|الاتحاد|"
    r"انضمام|الانضمام|المصادقة|التصديق|ثنائي|متعدد")


_DOMESTIC = re.compile(r"^(?:الموافقة\s+على\s+)?(?:تعديل\s+)?(?:اللائحة|لائحة|نظام|النظام|نموذج|نماذج|النموذج|آلية|استثناء|اعتماد\s+(?:ال)?(?:لائحة|تحديث)|إنشاء|تنظيم|إحلال|الجدول)"
                       r"|مشارطة\s+التحكيم|القواعد\s+والإجراءات|عقوبات\s+مخالفات|الاتفاقيات?\s+الإطارية|اتفاقيات\s+إطارية|معرض|^\d")
_HEAD = re.compile(r"^(?:الموافقة\s+على\s+|المصادقة\s+على\s+|التصديق\s+على\s+)?(?:مشروع\s+)?"
                   r"(?:ال)?(?:اتفاقية|اتفاقيتين|اتفاق|اتفاقين|مذكرة\s+تفاهم|مذكرتي\s+تفاهم|بروتوكول|معاهدة|البرنامج\s+التنفيذي|برنامج\s+تنفيذي)")
_ACCESSION = re.compile(r"(?:انضمام|الانضمام)\s+(?:المملكة\s+)?(?:[^،]{0,60}?\s)?إلى")


def is_international_agreement(title: str) -> bool:
    t = re.sub(r"\s+", " ", title or "").strip()
    if _DOMESTIC.search(t):
        return False
    return bool(_HEAD.search(t) or _ACCESSION.search(t) or (_AGREEMENT.search(t) and _FOREIGN.search(t)))


_PDF_CARD_RE = re.compile(r"النسخة\s+المصوّرة|نسخة\s+رسمية\s+مصوّرة")
_RATIF_HEAD_RE = re.compile(r"^(?:الموافقة|المصادقة|التصديق|انضمام|الانضمام)\s+")
_RATIF_BODY_RE = re.compile(r"إن\s+مجلس\s+الوزراء|بعون\s+الله\s+تعالى|رسمنا\s+بما\s+هو\s+آت|يقرر\s+ما\s+يلي|قرار\s+مجلس\s+الوزراء|مرسوم\s+ملكي")


def agreement_doc_role(title: str, n_articles: int, total_chars: int, head_text: str = "") -> str:
    """Classify an agreement record into:
    - 'full_text'    : actual treaty/MoU/protocol text (with articles or full clauses)
    - 'summary_pdf'  : official metadata/summary card pointing to an official PDF
    - 'ratification' : Cabinet approval decision / Royal Decree / short ratification notice only
    """
    head = head_text or ""
    if _PDF_CARD_RE.search(head) and total_chars < 2600:
        return "summary_pdf"
    if n_articles >= 3:
        return "full_text"
    if total_chars >= 2600 and not (_RATIF_HEAD_RE.match(title or "") and _RATIF_BODY_RE.search(head[:400]) and total_chars < 3500):
        return "full_text"
    return "ratification"


def kind_of(law: dict) -> str:
    kind = law.get("kind") or "decision"
    if kind == "decision" and is_international_agreement(law.get("title") or ""):
        return "agreement"
    return kind
