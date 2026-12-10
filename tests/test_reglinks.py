from saudi_laws.reglinks import implemented


def test_reads_which_law_article_a_regulation_article_implements():
    assert implemented("في تنفيذ أحكام ) المادة السادسة ( من النظام : 1.إذا اســـتمر الطرفـان") == ["6"]
    assert implemented("في تنفيـذ أحكـام الفقرة (1) من )المـادة الثـانيـة عشـــرة( من النظـام يُعتمـد") == ["12"]
    assert implemented("في تنفيذ أحكام المواد ) الثانية والعشـــرون، والثالثة والعشـــرون ( من النظام") == ["22", "23"]
    assert implemented("في تنفيذ أحكام المادتين ) الحادية والخمسون ( و ) الثانية والخمسون ( من النظام:") == ["51", "52"]
    assert implemented("في تطبيق أحكام المادة (الثامنة) من النظام يراعى الآتي") == ["8"]
    assert implemented("في تنفيذ أحكام ) المادة السابعة والستون بعد المائة ( من النظام") == ["167"]


def test_ignores_articles_that_do_not_say_so():
    assert implemented("يقصد بالألفاظ والعبارات الآتية المعاني الموضحة أمام كل منها") == []
    assert implemented("مع عدم الإخلال بما تضمنته المادة (الثامنة والثلاثون) من النظام لا يجوز") == []
