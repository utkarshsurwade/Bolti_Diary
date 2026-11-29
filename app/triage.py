"""Danger-sign questions and the red / yellow / green result.

SAMPLE RULES FOR A PROTOTYPE, NOT MEDICAL GUIDANCE. Before any pilot they must be
replaced by the official protocols ASHAs are trained on and reviewed by a medical
officer. The app never names a disease or a medicine; it only says how soon to go
to the PHC.

Only questions whose answer could still change the result are asked. An answer
that stays unclear counts as the sign being present (the cautious choice).
"""

from __future__ import annotations

ILLNESS = {"fever", "cough", "loose_motions", "vomiting"}
LONG_ILLNESS = ("fever", "cough", "loose_motions")
CHILD_RED_SIGNS = ("not_feeding", "breathing_fast", "fits", "sleepy", "blood_in_stool")

# For each question: which answer means a danger sign. "unclear" always counts as danger.
DANGER_ANSWER = {"danger_general": "yes", "feeding": "no", "breathing": "yes", "fits_sleepy": "yes"}


def _danger(answers: dict, key: str) -> bool:
    a = answers.get(key)
    return a == "unclear" or a == DANGER_ANSWER.get(key)


def applies(group: str, fields: dict) -> bool:
    """Whether this visit gets a check at all."""
    if group == "pregnant":
        return True
    if group == "child":
        sy = set(fields.get("symptoms", []))
        return bool(sy & (ILLNESS | set(CHILD_RED_SIGNS)))
    return False


def _pregnant(fields: dict, answers: dict):
    sy = set(fields.get("symptoms", []))
    bp = fields.get("bp")
    red = []
    if bp and (bp["sys"] >= 140 or bp["dia"] >= 90):
        red.append("bp_high")
    if "bleeding" in sy:
        red.append("bleeding")
    if "fits" in sy:
        red.append("fits")
    if "swelling" in sy and ({"headache", "blurred_vision"} & sy):
        red.append("swelling_headache")
    if red:
        if "swelling" in sy and "swelling_headache" not in red:
            red.append("swelling")
        return "red", red, None
    if "danger_general" not in answers:
        return None, [], "danger_general"
    if _danger(answers, "danger_general"):
        return "red", ["danger_sign"], None
    yellow = [s for s in ("fever", "swelling") if s in sy]
    if yellow:
        return "yellow", yellow, None
    return "green", [], None


def _child(fields: dict, answers: dict):
    sy = set(fields.get("symptoms", []))
    red = [s for s in CHILD_RED_SIGNS if s in sy]
    if red:
        return "red", red, None
    for q, reason in (("feeding", "not_feeding"), ("breathing", "breathing_fast"), ("fits_sleepy", "fits_sleepy")):
        if q not in answers:
            return None, [], q
        if _danger(answers, q):
            return "red", [reason], None
    days = fields.get("days")
    if days is None:
        if "duration" not in answers:
            return None, [], "duration"
        days = answers["duration"]
    long_ = [s for s in LONG_ILLNESS if s in sy]
    if days is not None and days >= 3 and long_:
        return "yellow", [f"long:{long_[0]}"], None
    return "green", [], None


def assess(group: str, fields: dict, answers: dict):
    """(level, reasons, next_question). level is None while a question is pending."""
    if group == "pregnant":
        return _pregnant(fields, answers)
    if group == "child":
        return _child(fields, answers)
    return "record", [], None


def duration_from_answer(value):
    """An unclear duration counts as 3 days: the cautious reading for a long illness."""
    return 3 if value is None else value
