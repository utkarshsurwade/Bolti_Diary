"""Cases A, B and C from the plan, replayed turn by turn through engine.turn."""
from datetime import datetime, timedelta

import pytest

from app import engine

DAY1 = datetime.fromisoformat("2026-11-30T14:10:00+05:30")
DAY2 = datetime.fromisoformat("2026-12-01T09:10:00+05:30")


class Visit:
    def __init__(self):
        self.state = engine.turn(None, {"kind": "start"}, DAY1)["state"]
        self.reply = None

    def say(self, text, now=DAY1):
        self.reply = engine.turn(self.state, {"kind": "speech", "text": text}, now)
        self.state = self.reply["state"]
        return self.reply["say"]

    @property
    def step(self):
        return self.state["step"]

    @property
    def db(self):
        return self.state["db"]


@pytest.fixture
def v():
    return Visit()


def case_a(v):
    assert v.say("Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam.") == \
        "सुनीता देवी, रामपुर। सातवां महीना। बीपी 140 बाय 90। सूजन। आयरन की गोली चाहिए। सही है?"
    assert v.say("Nahi, BP 150 by 90.") == "बीपी 150 बाय 90। सही है?"
    said = v.say("Haan.")
    assert said == "ध्यान दें। बीपी ज़्यादा है और सूजन है। आज ही पीएचसी ले जाना ज़रूरी है। गाड़ी चाहिए?"
    assert v.reply["screen"]["level"] == "red" and v.reply["screen"]["call"]
    said = v.say("Haan.")
    assert said.startswith("102 का बटन दबाइए। पर्ची पर गाड़ी लिख दी। पीएचसी रामपुर में आज दोपहर 3 बजे या साढ़े 3 बजे।")
    said = v.say("Teen baje.")
    assert said.endswith("सुनीता देवी, आज दोपहर 3 बजे, पीएचसी रामपुर। पर्ची तैयार है।")
    assert v.step == "home"


def case_b(v):
    assert v.say("छोटू को तीन दिन से बुखार है, खांसी भी है") == "छोटू, रामवती का बेटा, सोनपुर। तीन दिन से बुखार। खांसी। सही है?"
    assert v.say("हां") == "बच्चा दूध या खाना ले रहा है?"
    assert v.say("हां") == "सांस तेज़ चल रही है?"
    assert v.say("नहीं") == "झटके आए, या बच्चा बहुत सुस्त है?"
    assert v.say("नहीं") == ("तीन दिन से बुखार है। कल पीएचसी में दिखाएं। "
                            "पीएचसी सोनपुर में कल सुबह 10 बजे या 11 बजे। कौन सा बुक करूं?")
    assert v.say("दस बजे").endswith("छोटू, कल सुबह 10 बजे, पीएचसी सोनपुर। गाड़ी चाहिए?")
    assert v.say("हां") == "पर्ची पर 102 गाड़ी लिख दी।"


def test_screen_says_where_the_village_comes_from(v):
    v.say("Sunita Devi, BP 150 by 90")
    assert v.reply["screen"]["note"] == "Found in the ASHA's list · Rampur · husband Ramesh · pregnant, 7th month"
    v2 = Visit()
    v2.say("Chhotu ko bukhar hai")
    assert v2.reply["screen"]["note"].startswith("Found in the ASHA's list · Sonpur · mother Ramvati · child, 2 years old")


def test_case_a(v):
    case_a(v)
    visit = v.db["visits"][0]
    assert visit["fields"]["bp"] == {"sys": 150, "dia": 90}
    assert visit["result_level"] == "red"
    appt = v.db["appointments"][0]
    assert appt["time"].startswith("2026-11-30T15:00") and appt["transport"] == "102"
    assert v.reply["screen"]["kind"] == "slip"


def test_visit_is_saved_at_haan_even_if_she_stops(v):
    v.say("Sunita Devi, BP 150 by 90")
    v.say("haan")
    assert len(v.db["visits"]) == 1
    v.say("rehne do")
    assert len(v.db["visits"]) == 1 and v.db["appointments"] == []


def test_case_b(v):
    case_b(v)
    appt = v.db["appointments"][0]
    assert appt["time"].startswith("2026-12-01T10:00") and appt["transport"] == "102"


def test_case_c_next_morning(v):
    case_a(v)
    case_b(v)
    said = v.say("aaj ki list", DAY2)
    assert said.startswith("आज चार काम हैं। पहले सुनीता देवी, रामपुर: कल पीएचसी का अपॉइंटमेंट था, बीपी दोबारा देखना है।")
    assert v.say("haan", DAY2) == "सुनीता देवी कल पीएचसी गई थी?"
    assert v.say("Nahi.", DAY2) == "बीपी कितना है?"
    assert v.say("145 by 92.", DAY2) == "बीपी 145 बाय 92। सही है?"
    assert v.say("Haan.", DAY2) == "गोली रोज़ ले रही है?"
    assert v.say("Haan.", DAY2) == ("बीपी अभी भी ज़्यादा है और पीएचसी नहीं गई। एएनएम को बताने की लिस्ट में जोड़ दिया। "
                                   "आज का टाइम देखूं?")
    v.say("Haan", DAY2)
    assert v.say("Do baje.", DAY2).endswith("सुनीता देवी, आज दोपहर 2 बजे, पीएचसी रामपुर। गाड़ी चाहिए?")
    assert v.say("Haan.", DAY2) == "पर्ची पर 102 गाड़ी लिख दी।"
    assert v.db["appointments"][0]["status"] == "missed"
    assert [f["person_id"] for f in v.db["anm"]] == ["p01"]
    # Move, then cancel Chhotu's booking by voice; the slot is freed.
    assert v.say("Chhotu ka appointment 11 baje kar do.", DAY2).startswith("छोटू का अपॉइंटमेंट अब आज सुबह 11 बजे।")
    assert v.say("Chhotu ka appointment cancel karo.", DAY2) == "छोटू का आज सुबह 11 बजे का अपॉइंटमेंट कैंसल करूं?"
    assert v.say("haan", DAY2) == "छोटू का अपॉइंटमेंट कैंसल कर दिया।"
    assert not [a for a in v.db["appointments"] if a["person_id"] == "p09" and a["status"] == "booked"]
    said = v.say("aaj ka saar", DAY2)
    assert said == "आज एक विज़िट हुआ। एक को पीएचसी भेजा। एएनएम को बताएं: सुनीता देवी।"
    assert "सुनीता देवी" in v.reply["screen"]["summary"]["register"]


def test_two_sunitas(v):
    assert v.say("Sunita, Rampur, BP 130 by 80.") == \
        "रामपुर में दो सुनीता हैं। सुनीता देवी, पति रमेश, या सुनीता कुमारी, पति सुरेश?"
    assert v.say("Suresh wali") == "सुनीता कुमारी, रामपुर। बीपी 130 बाय 80। सही है?"


def test_impossible_bp_is_asked_again(v):
    assert v.say("Sunita Devi, BP 410 by 90") == "बीपी 410 बाय 90 सुना। बीपी फिर से बोलिए।"
    assert v.say("140 by 90") == "सुनीता देवी, रामपुर। बीपी 140 बाय 90। सही है?"


def test_bp_before_name_asks_name_then_bp(v):
    assert v.say("BP 410 by 90") == "किसका विज़िट है? नाम बोलिए।"
    assert v.say("Geeta Devi") == "बीपी 410 बाय 90 सुना। बीपी फिर से बोलिए।"


def test_unknown_name_adds_person(v):
    assert v.say("Ramkali, 5 mahina, BP 120 by 80") == "Ramkali आपकी सूची में नहीं हैं। नया नाम जोड़ूं?"
    assert v.say("haan") == "Ramkali, रामपुर। पांचवां महीना। बीपी 120 बाय 80। सही है?"
    assert any(p["name"] == "Ramkali" and p["group"] == "pregnant" for p in v.db["people"])


def test_vaccine_visit_saves_without_check(v):
    assert v.say("Mohan ka beta, Penta do ka teeka laga.") == "गोलू, मोहन का बेटा, सोनपुर। पेंटा 2 का टीका लगा। सही है?"
    assert v.say("haan") == "विज़िट लिख लिया।"
    golu = next(p for p in v.db["people"] if p["id"] == "p10")
    assert golu["vaccines_due"] == []


def test_unclear_check_answer_is_asked_once_then_cautious(v):
    v.say("Chhotu ko ek din se bukhar hai")
    v.say("haan")
    assert v.say("pata nahi kya").startswith("माफ़ कीजिए, समझ नहीं आया।")
    # "nahi" inside the reply: a clear answer
    v2 = Visit()
    v2.say("Chhotu ko ek din se bukhar hai")
    v2.say("haan")
    v2.say("hmm")
    said = v2.say("hmm")
    assert "ध्यान दें" in said  # unclear twice on "feeding" counts as a danger sign


def test_silence_stops_reopening_the_mic(v):
    r1 = engine.turn(v.state, {"kind": "speech", "text": ""}, DAY1)
    r2 = engine.turn(r1["state"], {"kind": "speech", "text": ""}, DAY1)
    assert r1["listen"] is True and r2["listen"] is False
    assert "सुनीता देवी, सातवां महीना" in r2["say"]


def test_after_hours_red_gets_emergency_token(v):
    late = DAY1.replace(hour=18)
    v.say("Sunita Devi, BP 160 by 100", late)
    v.say("haan", late)
    said = v.say("nahi", late)
    assert "इमरजेंसी टोकन" in said and "108 का बटन" in said and v.step == "home"


def test_after_hours_red_with_ride_does_not_ask_for_108(v):
    late = DAY1.replace(hour=18)
    v.say("Sunita Devi, BP 160 by 100", late)
    v.say("haan", late)
    said = v.say("haan", late)
    assert said.startswith("102 का बटन") and "108" not in said
    assert v.db["appointments"][0]["transport"] == "102"


def test_state_from_an_old_version_starts_fresh():
    r = engine.turn({"v": 0}, {"kind": "speech", "text": "aaj ki list"}, DAY1)
    assert r["state"]["v"] == engine.VERSION


def test_asking_again_keeps_the_slot_buttons(v):
    v.say("Chhotu ko teen din se bukhar hai")
    for reply in ("haan", "haan", "nahi", "nahi"):
        v.say(reply)
    assert v.step == "book"
    labels = [b["label"] for b in v.reply["screen"]["buttons"]]
    v.say("pata nahi")
    assert v.step == "book"
    assert [b["label"] for b in v.reply["screen"]["buttons"]] == labels


def test_due_list_works_from_any_step(v):
    v.say("BP 410 by 90")
    assert v.step == "ask_name"
    assert v.say("aaj ki list").startswith("आज")
    assert v.reply["screen"]["kind"] == "due"


def test_every_line_has_english(v):
    for text in ("Sunita Devi, saatvaan mahina, BP 150 by 90, soojan", "haan", "haan", "teen baje",
                 "Sunita, Rampur", "rehne do", "aaj ka saar"):
        v.say(text)
        assert v.reply["say_en"], text


# --- found in the first laptop voice test (29 Nov) ------------------------------

def test_new_visit_for_someone_else_does_not_mix_with_the_unsaved_one(v):
    v.say("Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam")
    v.say("Nahi, BP 150 by 90")
    said = v.say("Chhotu ko teen din se bukhar hai, khansi bhi hai")
    assert said == "छोटू, रामवती का बेटा, सोनपुर। तीन दिन से बुखार। खांसी। सही है?"
    assert v.state["ctx"]["fields"] == {"symptoms": ["fever", "cough"], "days": 3}
    said = v.say("Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam")
    assert said == "सुनीता देवी, रामपुर। सातवां महीना। बीपी 140 बाय 90। सूजन। आयरन की गोली चाहिए। सही है?"


def test_heard_but_not_understood_says_so(v):
    v.say("Sunita Devi, BP 150 by 90")
    assert v.say("आप कैसे हो") == "माफ़ कीजिए, समझ नहीं आया। हां या नहीं बोलिए।"


def test_silence_says_not_heard(v):
    v.say("Sunita Devi, BP 150 by 90")
    r = engine.turn(v.state, {"kind": "speech", "text": ""}, DAY1)
    assert r["say"].startswith("आवाज़ साफ़ नहीं आई")


def test_natural_sentence_with_new_name():
    v = Visit()
    said = v.say("आज सुमित्रा ताई आई थी उनको 150 / 100 बीपी था एकदम हाई था")
    assert said == "सुमित्रा ताई आपकी सूची में नहीं हैं। नया नाम जोड़ूं?"


def test_bp_readings_too_close_together_are_asked_again(v):
    assert v.say("Sunita Devi, BP 150 by 140") == "बीपी 150 बाय 140 सुना। बीपी फिर से बोलिए।"


# --- found by clicking every Case A button out of order (29 Nov) -----------------

CASE_A_1 = "Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam"


def test_restating_the_whole_visit_replaces_the_draft(v):
    v.say(CASE_A_1)
    v.say("Nahi, BP 150 by 90")
    assert v.say(CASE_A_1) == "सुनीता देवी, रामपुर। सातवां महीना। बीपी 140 बाय 90। सूजन। आयरन की गोली चाहिए। सही है?"


def test_a_time_on_the_home_screen_is_not_a_new_name(v):
    said = v.say("Das baje")
    assert "नया नाम" not in said and v.step != "add_person"


def test_buttons_say_what_the_answer_means(v):
    v.say(CASE_A_1)
    assert [b["label"] for b in v.reply["screen"]["buttons"]] == [
        "Yes, it's correct", "No, change something", "Discard this visit"]
    v.say("haan")
    assert [b["label"] for b in v.reply["screen"]["buttons"]] == ["Yes, need a vehicle", "No vehicle needed"]


def test_no_at_confirm_explains_what_to_do(v):
    v.say(CASE_A_1)
    v.say("nahi")
    assert "BP 150 by 90" in v.reply["say_en"]


def test_child_read_back_names_the_parent(v):
    v.say("Mohan ka beta, Penta do ka teeka laga")
    assert v.reply["say_en"] == "Golu, son of Mohan, Sonpur. Penta 2 vaccine given. Is that right?"
    assert v.reply["screen"]["title"] == "Golu, son of Mohan, Sonpur"


def test_new_devanagari_name_is_spelled_in_latin_for_english(v):
    v.say("रामकली, पांचवां महीना, बीपी 120 बाय 80")
    assert v.reply["say_en"] == "Ramakali is not in your list. Add as a new person?"
    v.say("haan")
    assert v.reply["say"].startswith("रामकली, रामपुर।")
    assert v.reply["say_en"].startswith("Ramakali, Rampur.")


# --- found by tapping demo steps in every order, and from Sarvam's transcripts (29 Nov, late) ---

def test_first_demo_step_always_starts_from_home(v):
    v.say("Sunita Devi, BP 150 by 90")
    assert v.step == "confirm"
    r = engine.turn(v.state, {"kind": "typed", "text": "Sunita, Rampur, BP 130 by 80", "fresh": True}, DAY1)
    assert r["say_en"].startswith("There are 2 Sunitas in Rampur.")


def test_two_possible_people_neither_the_current_one_start_a_new_visit(v):
    v.say("Chhotu ko teen din se bukhar hai")
    said = v.say("Sunita, Rampur, BP 130 by 80")
    assert said.startswith("रामपुर में दो सुनीता हैं।")
    assert "symptoms" not in v.state["ctx"].get("fields", {})


def test_another_person_with_an_impossible_reading_starts_a_new_visit(v):
    v.say("Sunita Kumari, BP 130 by 80")
    assert v.say("Sunita Devi, BP 410 by 90") == "बीपी 410 बाय 90 सुना। बीपी फिर से बोलिए।"
    assert v.state["ctx"]["person_id"] == "p01"
    assert v.say("140 by 90") == "सुनीता देवी, रामपुर। बीपी 140 बाय 90। सही है?"


def test_unknown_person_with_a_full_description_does_not_merge_into_the_draft(v):
    v.say("Mohan ka beta, Penta do ka teeka laga")
    said = v.say("रामकली, पांचवां महीना, बीपी 120 बाय 80")
    assert said == "रामकली आपकी सूची में नहीं हैं। नया नाम जोड़ूं?"
    assert v.state["ctx"]["fields"] == {"bp": {"sys": 120, "dia": 80}, "month": 5}


@pytest.mark.parametrize("correction", ["arey nahi, BP 150 by 90", "sorry, BP 150 by 90 hai", "accha BP 150 by 90"])
def test_a_correction_that_opens_with_a_filler_word_is_still_a_correction(v, correction):
    v.say("Sunita Devi, saatvaan mahina, BP 140 by 90")
    assert v.say(correction) == "बीपी 150 बाय 90। सही है?"
    assert v.state["ctx"]["person_id"] == "p01"


def test_first_offered_slot_can_be_picked_by_position(v):
    v.say("Sunita Devi, BP 150 by 90")
    v.say("haan")
    v.say("nahi")
    assert v.say("pehla wala").endswith("सुनीता देवी, आज दोपहर 3 बजे, पीएचसी रामपुर। पर्ची तैयार है।")


def test_last_screen_of_a_visit_still_says_whose_it_was(v):
    case_a(v)
    assert v.reply["screen"]["kind"] == "slip"
    assert v.reply["screen"]["person_id"] == "p01"
    assert v.reply["screen"]["note"].startswith("Found in the ASHA's list · Rampur")
    v.say("aaj ka saar")
    assert "person_id" not in v.reply["screen"]


def test_breathing_is_fine_is_not_recorded_as_fast_breathing(v):
    """ "Saans theek hai" answers "is the breathing fast?" with a no; a bare "theek hai" is asked again, not guessed."""
    v.say("छोटू को तीन दिन से बुखार है, खांसी भी है")
    v.say("हां")
    assert v.say("ले रहा है") == "सांस तेज़ चल रही है?"
    assert v.say("सांस ठीक है") == "झटके आए, या बच्चा बहुत सुस्त है?"
    assert v.say("ठीक है") == "माफ़ कीजिए, समझ नहीं आया। झटके आए, या बच्चा बहुत सुस्त है?"
    assert v.say("नहीं").startswith("तीन दिन से बुखार है। कल पीएचसी में दिखाएं।")
    visit = v.db["visits"][-1]
    assert visit["result_level"] == "yellow"
    assert visit["answers"] == {"feeding": "yes", "breathing": "no", "fits_sleepy": "no"}


def test_chahiye_alone_is_a_yes_to_the_vehicle(v):
    v.say("Sunita Devi, saatvaan mahina, BP 150 by 90, pairon mein soojan")
    assert v.say("Haan").endswith("गाड़ी चाहिए?")
    assert v.say("चाहिए").startswith("102 का बटन दबाइए।")


def test_asking_who_to_visit_today_reads_the_list_not_a_new_name(v):
    said = v.say("आज किसके पास जाना है")
    assert "सूची में नहीं" not in said and v.step != "add_person"
    assert v.reply["screen"]["kind"] == "due"
