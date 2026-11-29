import pytest

from app import parser as p

CASE_A = [
    "Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam.",
    "सुनीता देवी, सातवां महीना, बीपी 140 बाय 90, पैरों में सूजन, आयरन की गोली खत्म",
    "सुनीता देवी सातवां महीना बीपी 140/90 पैरों में सूजन आयरन की गोली ख़त्म",
]


@pytest.mark.parametrize("text", CASE_A)
def test_case_a_sentence_in_both_scripts(text):
    f = p.parse_visit(text)
    assert f["bp"] == {"sys": 140, "dia": 90}
    assert f["month"] == 7
    assert f["symptoms"] == ["swelling"]
    assert f["medicines"] == {"iron": "needed"}


@pytest.mark.parametrize("text", ["Chhotu ko teen din se bukhar hai, khansi bhi hai.",
                                  "छोटू को तीन दिन से बुखार है, खांसी भी है"])
def test_child_fever_with_duration(text):
    f = p.parse_visit(text)
    assert f["symptoms"] == ["fever", "cough"]
    assert f["days"] == 3


@pytest.mark.parametrize("text", ["Mohan ka beta, Penta do ka teeka laga.", "मोहन का बेटा, पेंटा 2 का टीका लगा"])
def test_vaccine_given(text):
    assert p.parse_visit(text)["vaccines"] == ["penta2"]


@pytest.mark.parametrize("text,bp", [
    ("Nahi, BP 150 by 90.", (150, 90)),
    ("145 by 92", (145, 92)),
    ("upar 140 neeche 90", (140, 90)),
    ("ek sau chaalis by nabbe", (140, 90)),
    ("बीपी एक सौ तीस बाय अस्सी", (130, 80)),
])
def test_bp_forms(text, bp):
    assert p.parse_visit(text)["bp"] == {"sys": bp[0], "dia": bp[1]}


def test_impossible_bp_is_doubtful_not_recorded():
    f = p.parse_visit("BP 410 by 90")
    assert "bp" not in f
    assert f["doubtful"] == [{"field": "bp", "heard": "410 by 90"}]


def test_impossible_month_is_doubtful():
    f = p.parse_visit("12 mahina")
    assert "month" not in f and f["doubtful"][0]["field"] == "month"


@pytest.mark.parametrize("text", ["bukhar nahi hai, khansi hai", "बुखार नहीं है, खांसी है"])
def test_negation_drops_symptom(text):
    f = p.parse_visit(text)
    assert f["symptoms"] == ["cough"]
    assert f["negated"] == ["fever"]


def test_blood_with_stool_is_blood_in_stool():
    assert p.parse_visit("dast mein khoon")["symptoms"] == ["loose_motions", "blood_in_stool"]


@pytest.mark.parametrize("text,expected", [
    ("Haan.", "yes"), ("हां", "yes"), ("हाँ जी", "yes"), ("sahi hai", "yes"), ("theek hai", "yes"),
    ("Nahi.", "no"), ("नहीं", "no"), ("galat", "no"), ("kuch bhi", None),
    ("pata nahi", None), ("पता नहीं", None),
])
def test_yes_no(text, expected):
    assert p.yes_no(text) == expected


@pytest.mark.parametrize("text", ["Rehne do.", "रहने दो", "chhodo"])
def test_discard(text):
    assert p.is_discard(text)


@pytest.mark.parametrize("text,hm", [
    ("Teen baje.", (3, 0)), ("तीन बजे", (3, 0)), ("das baje", (10, 0)), ("साढ़े चार", (4, 30)),
    ("Do baje.", (2, 0)), ("दोपहर साढ़े 3 बजे", (3, 30)), ("11 baje", (11, 0)), ("dedh baje", (1, 30)),
])
def test_times(text, hm):
    assert p.parse_time(text) == hm


def test_do_as_verb_is_not_a_number():
    assert p.parse_time("appointment cancel kar do") is None


@pytest.mark.parametrize("text,it", [
    ("Chhotu ka appointment 11 baje kar do.", "move"),
    ("छोटू का अपॉइंटमेंट 11 बजे कर दो", "move"),
    ("Chhotu ka appointment cancel karo.", "cancel"),
    ("aaj ki list", "due_list"), ("आज की लिस्ट", "due_list"),
    ("aaj ka saar", "summary"), ("आज का सार", "summary"),
    ("Sunita Devi, BP 140 by 90", None),
])
def test_intents(text, it):
    assert p.intent(text) == it


def test_skeleton_matches_across_scripts():
    pairs = [("सुनीता", "Sunita"), ("रामपुर", "Rampur"), ("सोनपुर", "Sonpur"), ("छोटू", "Chhotu"),
             ("सूजन", "soojan"), ("बुखार", "bukhaar"), ("सातवां", "saatvaan")]
    for deva, latin in pairs:
        assert p.skeleton(deva) == p.skeleton(latin), (deva, latin)


def test_leading_name_for_new_person():
    assert p.leading_name("Ramkali, 5 mahina, BP 120 by 80") == "Ramkali"
    assert p.leading_name("BP 120 by 80") == ""
