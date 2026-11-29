"""The Families page: keeping the ASHA's list, and what is due for each person."""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import engine, followup, main, people

NOW = datetime.fromisoformat("2026-11-30T09:30:00+05:30")
NOW_ISO = "2026-11-30T09:30:00+05:30"


def fresh():
    return engine.turn(None, {"kind": "start"}, NOW)["state"]


def say(state, text, now=NOW, **extra):
    r = engine.turn(state, {"kind": "typed", "text": text, **extra}, now)
    return r, r["state"]


def run(state, *texts):
    r = None
    for t in texts:
        r, state = say(state, t)
    return r, state


def test_add_a_pregnant_woman_and_then_record_her_visit_by_voice():
    state, p = engine.edit_people(fresh(), "add", {"name": "Lakshmi Bai", "group": "pregnant", "village": "sonpur",
                                                   "relation": "pati", "relative": "Gopal", "month": "6"}, NOW)
    assert p["id"] == "n01" and p["village"] == "Sonpur" and p["month"] == 6 and p["sex"] == "f"
    r, state = say(state, "Lakshmi Bai, BP 120 by 80")
    assert r["say_en"] == "Lakshmi Bai, Sonpur. BP 120/80. Is that right?"
    assert r["screen"]["note"].startswith("New person, added today · Sonpur · husband Gopal · pregnant, 6th month")


def test_add_a_child_sets_date_of_birth_from_age():
    state, p = engine.edit_people(fresh(), "add", {"name": "Munna", "group": "child", "village": "Rampur", "sex": "m",
                                                   "relation": "maa", "relative": "Radha", "age_years": 1,
                                                   "age_months": 2}, NOW)
    assert people.age_months(p, NOW.date()) == 14 and p["vaccines_due"] == []
    row = next(r for r in followup.families_view(state["db"], NOW)["people"] if r["id"] == p["id"])
    assert row["who"] == "Child, 14 months old, boy" and row["family"] == "mother Radha"
    assert (row["form"]["age_years"], row["form"]["age_months"]) == (1, 2)


@pytest.mark.parametrize("data,message", [
    ({"name": "  ", "group": "other"}, "Please enter the person's name."),
    ({"name": "Rani", "group": "queen"}, "Please choose who this person is."),
    ({"name": "Rani", "group": "pregnant", "month": "12"}, "The pregnancy month must be between 1 and 9."),
    ({"name": "Rani", "group": "child", "age_years": 7}, "A child in this list must be under 5 years old."),
    ({"name": "Sunita Devi", "group": "pregnant", "village": "Rampur", "relation": "pati", "relative": "Ramesh"},
     "Sunita Devi of Rampur is already in the list."),
])
def test_form_mistakes_get_a_plain_message(data, message):
    with pytest.raises(ValueError, match=message.replace(".", r"\.")):
        engine.edit_people(fresh(), "add", data, NOW)


def test_a_new_village_is_understood_when_spoken():
    state, _ = engine.edit_people(fresh(), "add", {"name": "Sunita Devi", "group": "other", "village": "Devgaon"}, NOW)
    assert "Devgaon" in followup.families_view(state["db"], NOW)["villages"]
    r, _ = say(state, "Sunita Devi, Devgaon, BP 120 by 80")
    assert r["say_en"].startswith("Sunita Devi, Devgaon.")


def test_a_name_typed_in_hindi_is_spoken_in_hindi_and_shown_in_latin():
    state, p = engine.edit_people(fresh(), "add", {"name": "रामकली", "group": "pregnant", "village": "रामपुर"}, NOW)
    assert (p["name"], p["name_hi"], p["village"]) == ("Ramakali", "रामकली", "Rampur")


def test_update_changes_details_and_clears_what_no_longer_applies():
    state = fresh()
    state, p = engine.edit_people(state, "update", {"id": "p02", "name": "Sunita Kumari", "group": "pregnant",
                                                    "village": "Sonpur", "relation": "pati", "relative": "Suresh",
                                                    "month": 5}, NOW)
    assert (p["village"], p["month"]) == ("Sonpur", 5)
    # Two Sunitas no longer live in the same village, so "Sunita, Rampur" is now clear.
    r, _ = say(state, "Sunita, Rampur, BP 130 by 80")
    assert r["say_en"].startswith("Sunita Devi, Rampur.")
    state, p = engine.edit_people(state, "update", {"id": "p02", "name": "Sunita Kumari", "group": "other",
                                                    "village": "Sonpur"}, NOW)
    assert "month" not in p and p["relation"] == ""


def test_updating_a_child_without_changing_age_keeps_the_birth_date():
    state = fresh()
    golu = next(p for p in state["db"]["people"] if p["id"] == "p10")
    form = next(r for r in followup.families_view(state["db"], NOW)["people"] if r["id"] == "p10")["form"]
    state, p = engine.edit_people(state, "update", {"id": "p10", **form, "village": "Rampur"}, NOW)
    assert p["dob"] == golu["dob"] and p["village"] == "Rampur" and p["vaccines_due"]


def test_remove_closes_bookings_and_rechecks_but_keeps_past_visits():
    r, state = run(fresh(), "Sunita Devi, BP 150 by 90", "haan", "haan", "pehla wala")
    assert state["db"]["appointments"][0]["status"] == "booked"
    state, _ = engine.edit_people(state, "remove", {"id": "p01"}, NOW)
    assert all(p["id"] != "p01" for p in state["db"]["people"])
    assert state["db"]["appointments"][0]["status"] == "cancelled"
    assert state["db"]["rechecks"][0]["status"] == "removed"
    assert len(state["db"]["visits"]) == 1
    r, state = say(state, "aaj ka saar")          # the summary still works with the visit in history
    assert r["screen"]["kind"] == "summary"


def test_removing_the_person_being_talked_about_ends_that_conversation():
    r, state = say(fresh(), "Sunita Devi, BP 150 by 90")
    assert state["step"] == "confirm"
    state, _ = engine.edit_people(state, "remove", {"id": "p01"}, NOW)
    assert state["step"] == "home" and state["ctx"] == {}


def test_ids_do_not_repeat_after_a_removal():
    state = fresh()
    state, a = engine.edit_people(state, "add", {"name": "Asha One", "group": "other"}, NOW)
    state, b = engine.edit_people(state, "add", {"name": "Asha Two", "group": "other"}, NOW)
    state, _ = engine.edit_people(state, "remove", {"id": a["id"]}, NOW)
    state, c = engine.edit_people(state, "add", {"name": "Asha Three", "group": "other"}, NOW)
    assert (a["id"], b["id"], c["id"]) == ("n01", "n02", "n03")


def test_view_shows_what_is_due_and_the_last_visit():
    r, state = run(fresh(), "Sunita Devi, saatvaan mahina, BP 150 by 90, soojan", "haan", "haan", "pehla wala")
    view = followup.families_view(state["db"], NOW)
    assert view["counts"] == {"total": 12, "pregnant": 5, "child": 6, "other": 1, "need_attention": 3}
    by_name = {row["name"]: row for row in view["people"]}
    sunita = by_name["Sunita Devi"]
    assert [d["text"] for d in sunita["due"]] == ["PHC appointment today at 10 am, token 11", "Recheck BP tomorrow"]
    assert sunita["last"] == {"text": "Last visit today: 7th month, BP 150/90, Swelling", "level": "red",
                              "result": "health centre today"}
    assert by_name["Pinki"]["due"][0] == {"kind": "vaccine", "urgent": True,
                                          "text": "Penta 3 vaccine overdue (was due on 22 Nov)"}
    assert by_name["Sunita Kumari"]["due"] == [] and by_name["Sunita Kumari"]["last"] is None


def test_opening_a_person_starts_a_visit_or_the_recheck_that_is_due():
    r = engine.turn(fresh(), {"kind": "person", "text": "p10"}, NOW)
    assert r["say_en"] == "What did you find for Golu? Tell me." and r["state"]["step"] == "capture"
    _, state = run(fresh(), "Sunita Devi, BP 150 by 90", "haan", "haan", "pehla wala")
    next_day = datetime.fromisoformat("2026-12-01T09:30:00+05:30")
    r = engine.turn(state, {"kind": "person", "text": "p01"}, next_day)
    assert r["say_en"] == "Did Sunita Devi go to the PHC yesterday?"
    r = engine.turn(fresh(), {"kind": "person", "text": "nobody"}, NOW)
    assert r["screen"]["kind"] == "home"


# --- the HTTP endpoints -------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SARVAM_API", "")
    return TestClient(main.app)


def test_families_page_is_served(client):
    r = client.get("/families")
    assert r.status_code == 200 and "families.js" in r.text and 'translate="no"' in r.text


def test_families_endpoint_seeds_the_sample_list(client):
    data = client.post("/api/families", json={"now": NOW_ISO}).json()
    assert data["families"]["counts"]["total"] == 12
    assert len(data["state"]["db"]["people"]) == 12


def test_people_endpoint_adds_updates_and_removes(client):
    data = client.post("/api/people", json={"action": "add", "now": NOW_ISO,
                                            "person": {"name": "Lakshmi", "group": "pregnant", "month": 3}}).json()
    assert data["person"]["id"] == "n01" and data["families"]["counts"]["total"] == 13
    data = client.post("/api/people", json={"action": "update", "now": NOW_ISO, "state": data["state"],
                                            "person": {"id": "n01", "name": "Lakshmi", "group": "pregnant",
                                                       "month": 4}}).json()
    assert data["person"]["month"] == 4
    data = client.post("/api/people", json={"action": "remove", "now": NOW_ISO, "state": data["state"],
                                            "person": {"id": "n01"}}).json()
    assert data["families"]["counts"]["total"] == 12


def test_people_endpoint_reports_form_mistakes(client):
    r = client.post("/api/people", json={"action": "add", "now": NOW_ISO, "person": {"name": "", "group": "other"}})
    assert r.status_code == 422 and r.json() == {"error": "Please enter the person's name."}
    r = client.post("/api/people", json={"action": "remove", "now": NOW_ISO, "person": {"id": "zz"}})
    assert r.status_code == 422


def test_oversized_requests_are_refused(client):
    r = client.post("/api/turn", content=b"x" * 600_000, headers={"content-type": "application/json"})
    assert r.status_code == 413
