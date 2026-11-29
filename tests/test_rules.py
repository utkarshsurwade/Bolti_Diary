from datetime import date, datetime, timedelta, timezone

from app import booking, followup, people, triage

IST = timezone(timedelta(hours=5, minutes=30))


def test_pregnant_high_bp_is_red_without_questions():
    level, reasons, q = triage.assess("pregnant", {"bp": {"sys": 150, "dia": 90}, "symptoms": ["swelling"]}, {})
    assert (level, q) == ("red", None)
    assert reasons[0] == "bp_high"


def test_pregnant_normal_asks_one_question_then_green():
    assert triage.assess("pregnant", {"bp": {"sys": 120, "dia": 80}}, {})[2] == "danger_general"
    assert triage.assess("pregnant", {"bp": {"sys": 120, "dia": 80}}, {"danger_general": "no"})[0] == "green"


def test_unclear_answer_is_cautious():
    assert triage.assess("pregnant", {}, {"danger_general": "unclear"})[0] == "red"
    f = {"symptoms": ["fever"], "days": 1}
    assert triage.assess("child", f, {"feeding": "unclear"})[0] == "red"


def test_child_fever_three_days_is_yellow_after_three_questions():
    f = {"symptoms": ["fever", "cough"], "days": 3}
    asked = []
    answers = {}
    for reply in ("yes", "no", "no"):
        level, reasons, q = triage.assess("child", f, answers)
        asked.append(q)
        answers[q] = reply
    assert asked == ["feeding", "breathing", "fits_sleepy"]
    assert triage.assess("child", f, answers)[:2] == ("yellow", ["long:fever"])


def test_child_fever_one_day_is_green():
    answers = {"feeding": "yes", "breathing": "no", "fits_sleepy": "no"}
    assert triage.assess("child", {"symptoms": ["fever"], "days": 1}, answers)[0] == "green"


def test_child_without_illness_gets_no_check():
    assert not triage.applies("child", {"vaccines": ["penta2"]})


def test_red_slots_are_today_after_lead_time():
    now = datetime(2026, 11, 30, 14, 10, tzinfo=IST)
    slots = booking.offer_slots("red", now, [], "Rampur")
    assert [s.strftime("%H:%M") for s in slots] == ["15:00", "15:30"]


def test_red_after_hours_has_no_slots():
    now = datetime(2026, 11, 30, 18, 0, tzinfo=IST)
    assert booking.offer_slots("red", now, [], "Rampur") == []


def test_yellow_slots_are_next_morning_and_skip_taken():
    now = datetime(2026, 11, 30, 14, 0, tzinfo=IST)
    taken = [{"phc": "Sonpur", "status": "booked", "time": "2026-12-01T10:00:00+05:30"}]
    slots = booking.offer_slots("yellow", now, taken, "Sonpur")
    assert [s.strftime("%d %H:%M") for s in slots] == ["01 09:00", "01 11:00"]


def test_tokens_count_up_per_phc_and_day():
    now = datetime(2026, 11, 30, 9, 0, tzinfo=IST)
    appts = []
    p = {"id": "p01", "village": "Rampur"}
    a = booking.book(appts, p, now.replace(hour=11), "red", [], None, now)
    b = booking.book(appts, p, now.replace(hour=12), "red", [], None, now)
    assert b["token"] == a["token"] + 1


def test_pick_slot_by_spoken_time():
    base = datetime(2026, 11, 30, 15, 0, tzinfo=IST)
    slots = [base, base.replace(hour=16, minute=30)]
    assert booking.pick(slots, (3, 0), None) == slots[0]
    assert booking.pick(slots, (4, 30), None) == slots[1]
    assert booking.pick(slots, None, 1) == slots[1]


def test_same_name_needs_a_choice():
    ppl = people.seed(date(2026, 11, 30))
    assert len(people.match("Sunita, Rampur, BP 130 by 80", ppl)) == 2
    assert [x["id"] for x in people.match("Sunita Devi", ppl)] == ["p01"]
    assert [x["id"] for x in people.match("सुनीता कुमारी", ppl)] == ["p02"]
    assert [x["id"] for x in people.match("Mohan ka beta", ppl)] == ["p10"]
    assert people.match("Ramkali", ppl) == []


def test_recheck_still_high_and_not_went_is_red():
    person = {"sex": "f"}
    level, reasons = followup.evaluate_recheck(person, {"level": "red"}, {"went": "no", "tablets": "yes"},
                                               {"bp": {"sys": 145, "dia": 92}})
    assert level == "red" and reasons == ["bp_still_high", "not_went"]


def test_recheck_back_to_normal_is_green():
    level, _ = followup.evaluate_recheck({"sex": "f"}, {"level": "red"}, {"went": "yes", "tablets": "yes"},
                                         {"bp": {"sys": 124, "dia": 80}})
    assert level == "green"
