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
    # The everyday Hindi ways of saying a reading; Sarvam's recognition writes them just like this.
    ("BP 140 bata 90", (140, 90)),
    ("गीता देवी, बीपी 120 बटा 80।", (120, 80)),
    ("बीपी एक सौ चालीस बटे नब्बे", (140, 90)),
    ("गीता देवी, बीपी ऊपर का 140, नीचे का 90।", (140, 90)),
    ("upar wala 150 neeche wala 95", (150, 95)),
])
def test_bp_forms(text, bp):
    assert p.parse_visit(text)["bp"] == {"sys": bp[0], "dia": bp[1]}


@pytest.mark.parametrize("text", ["Kamla ke do bete hain, teen din se bukhar", "do baat, teen din se khansi",
                                  "upar wale ghar mein 3 bachche, neeche 2"])
def test_two_numbers_near_everyday_words_are_not_a_bp(text):
    f = p.parse_visit(text)
    assert "bp" not in f
    assert not [d for d in f.get("doubtful", []) if d["field"] == "bp"]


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


# What Sarvam Saaras really returned for the test sentences (29 Nov), as parser cases.
SAARAS = [
    ("सुनीता देवी, 7वाँ महीना, बीपी 140/90, पैरों में सूजन, आयरन की गोली खत्म।",
     {"bp": {"sys": 140, "dia": 90}, "month": 7, "symptoms": ["swelling"], "medicines": {"iron": "needed"}}),
    ("नहीं, बीपी 150/90।", {"bp": {"sys": 150, "dia": 90}}),
    ("छोटू को 3 दिन से बुखार है, खांसी भी है।", {"symptoms": ["fever", "cough"], "days": 3}),
    ("मोहन का बेटा पेंटा दो का टीका लगा।", {"vaccines": ["penta2"]}),
    ("सुनीता रामपुर बीपी 130/80।", {"bp": {"sys": 130, "dia": 80}}),
    ("145/92।", {"bp": {"sys": 145, "dia": 92}}),
]


@pytest.mark.parametrize("heard,fields", SAARAS)
def test_sarvam_saaras_transcripts(heard, fields):
    assert p.parse_visit(heard) == fields


def test_sarvam_short_replies():
    assert p.yes_no("हाँ।") == "yes" and p.yes_no("नहीं।") == "no"
    assert p.parse_time("3 बजे।") == (3, 0) and p.is_discard("रहने दो।")
    assert p.intent("छोटू का अपॉइंटमेंट 11 बजे कर दो।") == "move"


@pytest.mark.parametrize("text", ["छोटू का अपॉइंटमेंट कैंसिल करो।", "छोटू का अपॉइंटमेंट कैंसल करो।",
                                  "Chhotu ka appointment cancel karo"])
def test_cancel_spellings(text):
    assert p.intent(text) == "cancel"


@pytest.mark.parametrize("text,name", [
    ("Tina Devi, BP 120 by 80", "Tina Devi"),
    ("Haan Sumitra Tai aayi thi", "Sumitra Tai"),
    ("arey nahi, BP 150 by 90", ""),
    ("iron ki goli di", ""),
    ("weight 52 kilo", ""),
    ("teeka laga", ""),
    ("Nahi, BP 150 by 90", ""),
])
def test_name_finder_ignores_words_with_a_meaning(text, name):
    assert p.leading_name(text) == name


# People answer the app's questions by repeating them more often than by saying yes or no.
@pytest.mark.parametrize("question,text,want", [
    ("feeding", "ले रहा है", "yes"), ("feeding", "हाँ, दूध पी रहा है", "yes"), ("feeding", "नहीं ले रहा", "no"),
    ("breathing", "तेज़ चल रही है", "yes"), ("breathing", "हाँ", "yes"), ("breathing", "तेज़ नहीं है", "no"),
    ("breathing", "सांस ठीक है", "no"), ("breathing", "ठीक है", None),
    ("fits_sleepy", "बहुत सुस्त है", "yes"), ("fits_sleepy", "सब ठीक है", "no"), ("fits_sleepy", "नहीं आए", "no"),
    ("danger_general", "कुछ नहीं", "no"), ("danger_general", "ठीक है", None), ("danger_general", "pata nahi", None),
    ("sick", "अभी भी बुखार है", "yes"), ("sick", "अब ठीक है", "no"),
    ("went", "गई थी", "yes"), ("went", "नहीं गई", "no"),
    ("tablets", "रोज़ ले रही है", "yes"), ("tablets", "नहीं ले रही", "no"),
    ("vehicle", "चाहिए", "yes"), ("vehicle", "नहीं चाहिए", "no"), ("vehicle", "haan", "yes"),
])
def test_answers_that_repeat_the_question(question, text, want):
    assert p.answer(question, text) == want


@pytest.mark.parametrize("text", ["सुनीता देवी सात महीने पेट से है बीपी 140/90 पैर सूजे हुए हैं", "pair sooj gaye hain"])
def test_swelling_said_as_a_verb(text):
    assert "swelling" in p.parse_visit(text)["symptoms"]


@pytest.mark.parametrize("text,want", [("आज किसके पास जाना है", "due_list"), ("aaj kahan jana hai", "due_list"),
                                       ("आज का सारांश", "summary")])
def test_list_and_summary_asked_in_other_words(text, want):
    assert p.intent(text) == want


@pytest.mark.parametrize("text", ["रहने दीजिए", "rehne dijiye", "जाने दो"])
def test_discard_said_politely(text):
    assert p.is_discard(text)
