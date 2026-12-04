# The sentences below are written for the test (patterns seen in Saudi
# statutes); they are not quoted from any specific law.
from saudi_laws.delegations import detect


def kinds(text):
    return [(d.delegate, d.instrument) for d in detect(text)]


def test_minister_issues_decision():
    assert kinds("ويُصدر الوزير القرار اللازم لتنظيم ذلك.") == [("minister", "decision")]


def test_regulation_defines():
    assert kinds("وفقًا للضوابط التي تحددها اللائحة التنفيذية.") == [
        ("executive_regulation", "executive_regulation")
    ]


def test_by_decision_of_council():
    assert kinds("ويكون ذلك بقرار من مجلس الوزراء.") == [("council_of_ministers", "decision")]


def test_minister_issues_regulation():
    assert kinds("يُصدر الوزير اللائحة التنفيذية لهذا النظام خلال تسعين يومًا.") == [
        ("minister", "executive_regulation")
    ]


def test_plain_mention_is_not_a_delegation():
    assert detect("يُعاقب كل من خالف أحكام هذا النظام.") == []


def test_sentence_is_cut_from_original_text():
    text = "يلتزم صاحب العمل بذلك. وتُبيّن اللائحة الحالات المستثناة؛ ويعمل بها."
    d = detect(text)[0]
    assert d.sentence == "وتُبيّن اللائحة الحالات المستثناة؛"
    assert text[d.start:d.end] == d.phrase


def test_named_minister():
    assert kinds("ويضع وزير العدل أنموذج إقرار يوقعه طالب القيد.") == [("minister", "decision")]
    assert kinds("يشكل وزير العدل بقرار منه لجنة أو أكثر.") == [("minister", "decision")]


def test_citation_of_existing_decision_is_not_a_delegation():
    assert detect("قبل صدور قرار مجلس الوزراء ذي الرقم (116) والتاريخ 12 / 7 / 1400 هـ") == []
