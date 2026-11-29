"""Replays the demo cases the browser shows (app/static/demo.json) and checks every reply.

If the app and the demo script drift apart, this fails before a tester sees it.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import engine

DEMO = json.loads((Path(__file__).parent.parent / "app" / "static" / "demo.json").read_text(encoding="utf-8"))
CASES = {c["id"]: c for c in DEMO["cases"]}
MESSY = [c for c in DEMO["cases"] if c["group"] == "messy"]
MORNING = datetime.fromisoformat("2026-11-30T09:30:00+05:30")     # the demo clock: Day 1, 9:30 am


def clean_slate():
    return engine.turn(None, {"kind": "reset"}, MORNING)["state"]


def play(state, case, now=MORNING, check=True):
    """Tap the steps of a case in order, the way the demo panel does (the first step starts from home)."""
    if case.get("forget"):
        person = next((p for p in state["db"]["people"] if p["name"] == case["forget"]), None)
        if person:
            state, _ = engine.edit_people(state, "remove", {"id": person["id"]}, now)
    replies = []
    for i, step in enumerate(case["steps"]):
        r = engine.turn(state, {"kind": "typed", "text": step["say"], "fresh": i == 0}, now)
        state = r["state"]
        replies.append(r["say_en"])
        if check:
            assert step["expect"] in r["say_en"], f'{case["id"]} step {i + 1}: "{step["say"]}" -> "{r["say_en"]}"'
    return state, replies


def play_story(state=None):
    state = state or clean_slate()
    for cid in DEMO["story"]:
        state, _ = play(state, CASES[cid], MORNING + timedelta(days=CASES[cid]["day"]))
    return state


def test_the_full_story_plays_as_scripted():
    state = play_story()
    assert [f["person_id"] for f in state["db"]["anm"]] == ["p01"]
    assert state["step"] == "home"


@pytest.mark.parametrize("case", MESSY, ids=[c["id"] for c in MESSY])
def test_each_messy_case_works_from_a_clean_slate(case):
    play(clean_slate(), case)


def test_messy_cases_work_in_any_order_and_after_the_story():
    state = play_story()
    day2 = MORNING + timedelta(days=1)
    for case in MESSY + MESSY[::-1]:
        state, _ = play(state, case, day2)


def test_a_messy_case_can_interrupt_a_story_case_half_way():
    state = clean_slate()
    for step in CASES["A"]["steps"][:2]:                      # Sunita's visit is waiting for "haan"
        state = engine.turn(state, {"kind": "typed", "text": step["say"]}, MORNING)["state"]
    for case in MESSY:
        state, _ = play(state, case)


def test_case_a_can_be_run_twice_on_the_same_day():
    state, _ = play(clean_slate(), CASES["A"])
    state, replies = play(state, CASES["A"], check=False)
    assert "The slip is ready." in replies[-1]
    assert not any("Sorry" in r for r in replies)


def test_case_a_in_the_evening_ends_with_an_emergency_token():
    evening = MORNING.replace(hour=19, minute=0)
    state = clean_slate()
    reply = ""
    for i, step in enumerate(CASES["A"]["steps"][:4]):
        r = engine.turn(state, {"kind": "typed", "text": step["say"], "fresh": i == 0}, evening)
        state, reply = r["state"], r["say_en"]
    assert "PHC Rampur is closed now. Emergency token" in reply and state["step"] == "home"


def test_every_step_is_explained():
    for case in DEMO["cases"]:
        assert case["title"] and case["story"] and case["short"]
        for step in case["steps"]:
            assert step["say"] and step["means"] and step["expect"]


def test_every_demo_line_has_a_recorded_clip():
    """So the organisers' copy, which has no key, speaks the whole demo in the recorded voice."""
    import importlib.util

    from app import speech

    path = Path(__file__).parent.parent / "scripts" / "make_clips.py"
    spec = importlib.util.spec_from_file_location("make_clips", path)
    make_clips = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_clips)
    missing = [line for line in make_clips.wanted_lines() if not speech.recorded(line)]
    assert not missing, f"Run scripts/make_clips.py with SARVAM_API set. No clip for: {missing[:3]}"
