

def test_tidy_drops_toc_and_suffixes_repeats():
    from saudi_laws.reextract import tidy
    arts = [{"num": "1", "text": "التعريفات 3......................"},
            {"num": "1", "text": "نص المادة"}, {"num": "2", "text": "أ"}, {"num": "2", "text": "ب"}]
    assert [a["num"] for a in tidy(arts)] == ["1", "2", "2~2"]


def test_fuzzy_key_and_rough():
    from saudi_laws.reextract import fuzzy_key, rough
    assert fuzzy_key("المادة الخايسة والخمسون:") == "55"
    assert rough([{"num": str(n), "text": "ن"} for n in range(1, 11)]) is None
    assert rough([{"num": n, "text": "ن"} for n in ["1", "1~2", "2", "2~2", "3", "3~2"]])
