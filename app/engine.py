"""The conversation state machine.

`turn(state, input, now)` is a pure function: it takes the state the browser sent,
what the ASHA said (or tapped), and the phone's clock, and returns what to say,
what to show and the new state. The server keeps nothing between turns.
"""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

from . import booking, followup, lines, parser, people, triage

VERSION = 1
IST = timezone(timedelta(hours=5, minutes=30))
VISIT_KEYS = ("bp", "month", "weight", "symptoms", "medicines", "vaccines")


def button(label: str, text: str) -> dict:
    """An on-screen reply: an English label that sends text the parser understands."""
    return {"label": label, "text": text}


YES_NO = [button("Yes", "हां"), button("No", "नहीं")]


def yes_no(yes: str, no: str) -> list[dict]:
    """Yes/No buttons whose labels say what the answer means."""
    return [button(yes, "हां"), button(no, "नहीं")]


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

def new_state(now: datetime) -> dict:
    return {
        "v": VERSION,
        "step": "home",
        "ctx": {},
        "tries": 0,
        "db": {
            "people": people.seed(now.date()),
            "visits": [],
            "appointments": [],
            "rechecks": [],
            "anm": [],
        },
    }


def valid_state(state: dict | None, now: datetime) -> dict:
    """A private copy of the browser's state, or a fresh one if it is missing or from an older version."""
    if state and state.get("v") == VERSION and isinstance(state.get("db"), dict):
        return copy.deepcopy(state)
    return new_state(now)


def edit_people(state: dict | None, action: str, data: dict, now: datetime) -> tuple[dict, dict]:
    """Add, update or remove a person from the Families page. Returns (new state, the person)."""
    state = valid_state(state, now)
    db = state["db"]
    if action == "add":
        person = people.add_person(db, data, now.date())
    elif action == "update":
        person = people.update_person(db, str(data.get("id", "")), data, now.date())
    elif action == "remove":
        person = people.remove_person(db, str(data.get("id", "")))
        ctx = state.get("ctx", {})
        if ctx.get("person_id") == person["id"] or person["id"] in ctx.get("candidates", []):
            state.update({"step": "home", "ctx": {}, "tries": 0})
            state.pop("last_screen", None)
    else:
        raise ValueError("Unknown action.")
    return state, person


def parse_now(value: str | None) -> datetime:
    if value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=IST)
        except ValueError:
            pass
    return datetime.now(IST)


class Turn:
    """Builds one reply."""

    def __init__(self, state: dict, now: datetime):
        self.s = state
        self.now = now
        self.today = now.date()
        self.db = state["db"]
        self.ctx = state["ctx"]
        self.say_parts: list[str] = []
        # A question asked again keeps the screen it was asked on.
        self.screen: dict = copy.deepcopy(state.get("last_screen")) or {"kind": "home"}
        self.listen = True
        self.heard = False  # set when the input had words, so "not understood" differs from "not heard"
        self.ended_person: str | None = None  # whose visit just finished, for the last screen

    # -- helpers ------------------------------------------------------------
    def say(self, text: str) -> None:
        if text:
            self.say_parts.append(text)

    def go(self, step: str, keep_ctx: bool = True) -> None:
        if not keep_ctx:
            self.s["ctx"] = self.ctx = {}
        if step != self.s["step"]:
            self.s["tries"] = 0
        self.s["step"] = step

    def home(self, screen: dict | None = None, listen: bool = False) -> None:
        self.ended_person = self.ctx.get("person_id")
        self.go("home", keep_ctx=False)
        self.screen = screen if screen is not None else {"kind": "home"}
        self.listen = listen

    def person(self, pid: str | None = None) -> dict | None:
        pid = pid or self.ctx.get("person_id")
        return next((p for p in self.db["people"] if p["id"] == pid), None)

    def sorry(self) -> str:
        return lines.NOT_UNDERSTOOD if self.heard else lines.UNCLEAR

    def unclear(self, again: str, example: bool = False) -> None:
        self.s["tries"] += 1
        self.say(self.sorry())
        self.say(lines.EXAMPLE if self.s["tries"] >= 2 and example else again)

    def reply(self) -> dict:
        return {
            "say": " ".join(self.say_parts),
            "say_en": " ".join(lines.en(x) for x in self.say_parts if lines.en(x)),
            "parts": list(self.say_parts),
            "screen": self.screen,
            "listen": self.listen,
            "state": self.s,
        }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def turn(state: dict | None, inp: dict, now: datetime) -> dict:
    state = valid_state(state, now)
    t = Turn(state, now)
    kind = inp.get("kind", "speech")
    text = (inp.get("text") or "").strip()
    if inp.get("fresh"):
        # The first step of a demo case, or anything that should not depend on what came before.
        t.go("home", keep_ctx=False)
        t.screen = {"kind": "home"}

    if kind == "reset":
        t = Turn(new_state(now), now)
        t.say(lines.HOME)
        t.screen = home_screen(t)
        return t.reply()
    if kind in ("start", "home") or (kind == "command" and text == "home"):
        t.home(home_screen(t), listen=False)
        t.say(lines.HOME)
        return t.reply()
    if kind == "person":
        # Opened from the Families page or the due list: a visit for this person, by id.
        t.heard = True
        p = t.person(text)
        if not p:
            t.home(home_screen(t))
            t.say(lines.HOME)
        elif followup.open_recheck(t.db, p["id"], t.today):
            start_recheck(t, p)
        else:
            t.go("capture", keep_ctx=False)
            t.ctx["person_id"] = p["id"]
            t.say(lines.ask_about(p))
            t.screen = {"kind": "question", "title": lines.who_en(p)}
        return finish(t)
    if not text:
        t.unclear("", example=state["step"] in ("home", "capture"))
        t.screen = state.get("last_screen") or home_screen(t)
        t.listen = state["tries"] < 2  # stop reopening the mic after two silent tries
        return finish(t)

    t.heard = True
    step = state["step"]
    handler = STEPS.get(step, step_home)
    # A new visit for someone else, said mid-flow, starts afresh. An unsaved draft is dropped;
    # a visit already saved at "haan" is kept.
    if step not in ("home", "due_offer") and starts_new_visit(t, text):
        t.go("home", keep_ctx=False)
        handler = step_home
    # "Aaj ki list" and "aaj ka saar" work from anywhere; a visit saved at "haan" is kept.
    if step != "home" and parser.intent(text) in ("due_list", "summary"):
        t.go("home", keep_ctx=False)
        handler = step_home
    # "Rehne do" works everywhere.
    if parser.is_discard(text) and step not in ("home", "due_offer"):
        discard(t)
    else:
        handler(t, text)
    return finish(t)


def starts_new_visit(t: Turn, text: str) -> bool:
    """Said in the middle of a visit: is this the start of a visit for somebody else?

    Yes when it carries findings and names another person from her list, or an unknown
    name with a full description (two or more kinds of finding; a correction changes one).
    """
    fields = parser.parse_visit(text)
    if not (meaningful(fields) or fields.get("doubtful")):
        return False
    cands = people.match(text, t.db["people"])
    if cands:
        return all(c["id"] != t.ctx.get("person_id") for c in cands)
    name = parser.leading_name(text)
    kinds = sum(1 for k in VISIT_KEYS if fields.get(k))
    return bool(name) and kinds >= 2 and parser.yes_no(name) is None


def finish(t: Turn) -> dict:
    if t.screen.get("kind") == "home":
        t.screen = home_screen(t)
    p = t.person() or (t.person(t.ended_person) if t.ended_person else None)
    if p and t.screen.get("title"):
        t.screen["note"] = lines.person_note_en(p, t.today)
        t.screen["person_id"] = p["id"]
    t.s["last_screen"] = t.screen
    return t.reply()


def home_screen(t: Turn) -> dict:
    items = followup.due_items(t.db, t.now)
    return {"kind": "home", "due_count": len(items), "buttons": [button("Today's list", "आज की लिस्ट"), button("Day summary", "आज का सार")]}


def discard(t: Turn) -> None:
    step = t.s["step"]
    if step in ("book", "route", "transport_after", "recheck_offer", "check"):
        t.say(lines.BOOKING_SKIPPED)
    else:
        t.say(lines.DISCARDED)
    t.home()


# ---------------------------------------------------------------------------
# Home and intents
# ---------------------------------------------------------------------------

def step_home(t: Turn, text: str) -> None:
    it = parser.intent(text)
    if it == "due_list":
        return due_list(t)
    if it == "summary":
        return summary(t)
    if it in ("cancel", "move", "recheck"):
        cands = people.match(text, t.db["people"])
        if len(cands) != 1:
            if not cands:
                t.say(lines.ASK_NAME)
                t.ctx.update({"pending_intent": it, "pending_text": text})
                return t.go("ask_name")
            return ask_pick(t, cands, {"pending_intent": it, "pending_text": text})
        return run_intent(t, it, cands[0], text)
    t.go("capture", keep_ctx=False)
    capture_text(t, text)


def run_intent(t: Turn, it: str, p: dict, text: str) -> None:
    if it == "recheck":
        return start_recheck(t, p)
    appt = booking.upcoming(t.db["appointments"], p["id"], t.now)
    if not appt:
        t.say(lines.NO_APPOINTMENT)
        return t.home()
    if it == "cancel":
        t.ctx.update({"person_id": p["id"], "appt_id": appt["id"]})
        t.say(lines.cancel_confirm(p, datetime.fromisoformat(appt["time"]), t.today))
        t.screen = {"kind": "question", "title": lines.who_en(p),
                    "buttons": yes_no("Yes, cancel it", "No, keep it")}
        return t.go("cancel_confirm")
    # move
    hm = parser.parse_time(text)
    when = datetime.fromisoformat(appt["time"])
    day = when.date()
    words = set(parser.Tokens(text).skel)
    if parser.skeleton("aaj") in words or parser.skeleton("आज") in words:
        day = t.today
    elif parser.skeleton("kal") in words or parser.skeleton("कल") in words:
        day = t.today + timedelta(days=1)
    slot = booking.free_slot_at(day, hm[0], hm[1], t.now, t.db["appointments"], appt["phc"]) if hm else None
    if not slot:
        t.say(lines.slot_taken(datetime.combine(day, datetime.min.time().replace(hour=hm[0] % 24, minute=hm[1]),
                                                tzinfo=t.now.tzinfo)) if hm else lines.WHICH_TIME)
        return t.home()
    new = booking.move(t.db["appointments"], appt, slot)
    followup.link_appointment(t.db, p["id"], new["id"])
    t.say(lines.moved(p, slot, new["token"], t.today))
    t.screen = slip_screen(t, p, new)
    t.home(t.screen)


def step_cancel_confirm(t: Turn, text: str) -> None:
    yn = parser.yes_no(text)
    p = t.person()
    appt = next((a for a in t.db["appointments"] if a["id"] == t.ctx.get("appt_id")), None)
    if yn == "yes" and p and appt:
        booking.cancel(appt)
        t.say(lines.cancelled(p))
        return t.home()
    if yn == "no":
        t.say(lines.APPOINTMENT_KEPT)
        return t.home()
    t.unclear(lines.YES_OR_NO)


def due_list(t: Turn) -> None:
    items = followup.due_items(t.db, t.now)
    t.say(lines.due_list(items, t.today))
    t.screen = {"kind": "due", "items": [{"name": i["name"], "line": i["line_en"], "kinds": i["kinds"],
                                          "person_id": i["person_id"]} for i in items]}
    if items and items[0]["can_start"]:
        t.go("due_offer", keep_ctx=False)
        t.ctx["person_id"] = items[0]["person_id"]
        t.screen["buttons"] = yes_no(f"Yes, start with {items[0]['name']}", "Not now")
    else:
        t.go("home", keep_ctx=False)
        t.listen = False


def step_due_offer(t: Turn, text: str) -> None:
    yn = parser.yes_no(text)
    if yn == "yes" and len(parser.Tokens(text)) <= 3:
        return start_recheck(t, t.person())
    if yn == "no" and len(parser.Tokens(text)) <= 2:
        t.say(lines.OK)
        return t.home()
    t.go("home", keep_ctx=False)
    step_home(t, text)


def summary(t: Turn) -> None:
    s = followup.summary(t.db, t.now)
    t.say(lines.summary(s))
    t.screen = {"kind": "summary", "summary": s}
    t.home(t.screen)


# ---------------------------------------------------------------------------
# Capture: who, and what was found
# ---------------------------------------------------------------------------

def meaningful(fields: dict) -> bool:
    return any(fields.get(k) for k in VISIT_KEYS)


def merge(base: dict, new: dict) -> dict:
    """Apply new fields over old ones. Returns only what changed, for a short read-back."""
    changed: dict = {}
    for k in ("bp", "month", "weight", "days"):
        if k in new and new[k] != base.get(k):
            base[k] = changed[k] = new[k]
    if new.get("symptoms"):
        added = [s for s in new["symptoms"] if s not in base.get("symptoms", [])]
        if added:
            base.setdefault("symptoms", []).extend(added)
            changed["symptoms"] = added
            if "days" in base and "days" not in changed and base["symptoms"][0] in added:
                changed["days"] = base["days"]
    if new.get("negated"):
        before = list(base.get("symptoms", []))
        base["symptoms"] = [s for s in before if s not in new["negated"]]
        if before != base["symptoms"]:
            changed["removed"] = [s for s in before if s in new["negated"]]
        if not base["symptoms"]:
            base.pop("symptoms")
    if new.get("medicines"):
        diff = {m: s for m, s in new["medicines"].items() if base.get("medicines", {}).get(m) != s}
        if diff:
            base.setdefault("medicines", {}).update(diff)
            changed["medicines"] = diff
    if new.get("vaccines"):
        added = [v for v in new["vaccines"] if v not in base.get("vaccines", [])]
        if added:
            base.setdefault("vaccines", []).extend(added)
            changed["vaccines"] = added
    return changed


def capture_text(t: Turn, text: str) -> None:
    """A visit description, possibly with the name. Works out who it is first."""
    fields = parser.parse_visit(text)
    t.ctx.setdefault("transcript", []).append(text)
    p = t.person()
    if not p:
        cands = people.match(text, t.db["people"])
        if len(cands) > 1:
            return ask_pick(t, cands, {"fields": fields})
        if not cands:
            name = parser.leading_name(text)
            if parser.parse_time(text) or parser.yes_no(text) or parser.intent(text):
                name = ""  # "das baje" or "haan" is an answer, not a name
            pending = t.ctx.get("fields", {})
            merge(pending, fields)
            if fields.get("doubtful"):
                pending["doubtful"] = fields["doubtful"]
            t.ctx["fields"] = pending
            if name and parser.yes_no(name) is None:
                t.ctx["new_name"] = name
                t.ctx["new_village"] = people.villages_in(text, t.db["people"])
                t.say(lines.not_found(name))
                t.screen = {"kind": "question", "title": lines.latin_name(name),
                            "buttons": yes_no("Yes, add this person", "No, I'll say the name again")}
                return t.go("add_person")
            if meaningful(pending) or pending.get("doubtful"):
                t.say(lines.ASK_NAME)
                return t.go("ask_name")
            return t.unclear(lines.ASK_NAME, example=True)
        p = cands[0]
        t.ctx["person_id"] = p["id"]
    pending = t.ctx.setdefault("fields", {})
    old_doubt = pending.pop("doubtful", None)
    merge(pending, fields)
    if fields.get("doubtful"):
        pending["doubtful"] = fields["doubtful"]
    elif old_doubt and not any(fields.get(d["field"]) for d in old_doubt):
        pending["doubtful"] = old_doubt  # still waiting for that value
    continue_capture(t)


def continue_capture(t: Turn) -> None:
    p = t.person()
    f = t.ctx.setdefault("fields", {})
    if f.get("doubtful"):
        item = f["doubtful"][0]
        t.ctx["doubt"] = item
        t.say(lines.doubtful(item))
        t.screen = {"kind": "question", "title": lines.who_en(p), "rows": lines.field_parts_en(f)}
        return t.go("clarify")
    if not meaningful(f):
        t.say(lines.ask_about(p))
        t.screen = {"kind": "question", "title": lines.who_en(p)}
        return t.go("capture")
    t.say(lines.readback(p, f))
    t.screen = confirm_screen(t, p, f)
    t.go("confirm")


def confirm_screen(t: Turn, p: dict, f: dict) -> dict:
    return {"kind": "confirm", "title": lines.who_en(p), "rows": lines.field_parts_en(f),
            "buttons": [button("Yes, it's correct", "हां"), button("No, change something", "नहीं"),
                        button("Discard this visit", "रहने दो")]}


def step_capture(t: Turn, text: str) -> None:
    capture_text(t, text)


def step_clarify(t: Turn, text: str) -> None:
    fields = parser.parse_visit(text)
    doubt = t.ctx.get("doubt", {})
    f = t.ctx["fields"]
    if fields.get("doubtful"):
        f["doubtful"] = fields["doubtful"]
        t.s["tries"] += 1
        return continue_capture(t)
    if doubt.get("field") == "bp" and not fields.get("bp"):
        # A bare "150 by 90" is read as BP here; parse_visit already does that.
        return t.unclear(lines.doubtful(doubt))
    f.pop("doubtful", None)
    merge(f, fields)
    continue_capture(t)


def ask_pick(t: Turn, cands: list[dict], extra: dict) -> None:
    t.ctx.update(extra)
    t.ctx["candidates"] = [c["id"] for c in cands]
    t.say(lines.pick_person(cands))
    t.screen = {"kind": "pick", "buttons": [button(c["name"], c["name"]) for c in cands]}
    t.go("pick_person")


def step_pick_person(t: Turn, text: str) -> None:
    ids = t.ctx.get("candidates", [])
    idx = parser.parse_pick(text)
    cands = people.match(text, t.db["people"], within=ids)
    p = None
    if len(cands) == 1:
        p = cands[0]
    elif idx is not None and idx < len(ids):
        p = t.person(ids[idx])
    if not p:
        t.s["tries"] += 1
        t.say(lines.pick_person([t.person(i) for i in ids]))
        return
    t.ctx["person_id"] = p["id"]
    t.ctx.pop("candidates", None)
    if t.ctx.get("pending_intent"):
        it, src = t.ctx.pop("pending_intent"), t.ctx.pop("pending_text", "")
        return run_intent(t, it, p, src)
    continue_capture(t)


def step_ask_name(t: Turn, text: str) -> None:
    if t.ctx.get("pending_intent"):
        cands = people.match(text, t.db["people"])
        if len(cands) == 1:
            it, src = t.ctx.pop("pending_intent"), t.ctx.pop("pending_text", "")
            return run_intent(t, it, cands[0], src)
        if len(cands) > 1:
            return ask_pick(t, cands, {})
        t.say(lines.NO_APPOINTMENT)
        return t.home()
    capture_text(t, text)


def step_add_person(t: Turn, text: str) -> None:
    yn = parser.yes_no(text)
    if yn == "yes":
        f = t.ctx.get("fields", {})
        if f.get("month"):
            return create_person(t, "pregnant")
        t.say(lines.ASK_GROUP)
        t.screen = {"kind": "question", "buttons": [button("Pregnant", "गर्भवती"), button("Child under 5", "बच्चा"), button("Someone else", "कोई और")]}
        return t.go("ask_group")
    if yn == "no":
        t.ctx.pop("new_name", None)
        t.say(lines.ASK_NAME)
        return t.go("ask_name")
    t.unclear(lines.not_found(t.ctx.get("new_name", "")))


def step_ask_group(t: Turn, text: str) -> None:
    g = parser.parse_group(text)
    if not g:
        return t.unclear(lines.ASK_GROUP)
    create_person(t, g)


def create_person(t: Turn, group: str) -> None:
    said = t.ctx.pop("new_name")
    p = people.new_person(t.db["people"], lines.latin_name(said), group, t.ctx.pop("new_village", None), t.today)
    p["name_hi"] = said  # spoken as she said it; shown in Latin letters in the English text
    t.db["people"].append(p)
    t.ctx["person_id"] = p["id"]
    if not meaningful(t.ctx.get("fields", {})):
        t.say(lines.added(p["name_hi"]))
        t.screen = {"kind": "question", "title": lines.who_en(p)}
        return t.go("capture")
    continue_capture(t)


def step_confirm(t: Turn, text: str) -> None:
    p = t.person()
    f = t.ctx["fields"]
    new = parser.parse_visit(text)
    # A different, unambiguous name in the reply switches the person.
    cands = people.match(text, t.db["people"])
    if len(cands) == 1 and cands[0]["id"] != p["id"]:
        t.ctx["person_id"] = cands[0]["id"]
        p = cands[0]
        if new.get("doubtful"):
            f["doubtful"] = new["doubtful"]
        merge(f, new)
        return continue_capture(t)
    if new.get("doubtful"):
        f["doubtful"] = new["doubtful"]
        return continue_capture(t)
    # Her name plus findings again: she is restating the visit, so it replaces the draft.
    if len(cands) == 1 and meaningful(new):
        t.ctx["fields"] = new
        t.ctx.setdefault("transcript", []).append(text)
        return continue_capture(t)
    if meaningful(new) or new.get("negated"):
        changed = merge(f, new)
        t.ctx.setdefault("transcript", []).append(text)
        if not meaningful(f):
            return continue_capture(t)
        shown = {k: v for k, v in changed.items() if k != "removed"}
        t.say(lines.correction(shown) if meaningful(shown) else lines.readback(p, f))
        t.screen = confirm_screen(t, p, f)
        t.s["tries"] = 0
        return
    yn = parser.yes_no(text)
    if yn == "yes":
        return save_visit(t)
    if yn == "no":
        t.say(lines.WHAT_IS_WRONG)
        t.screen = confirm_screen(t, p, f)
        return
    t.unclear(lines.YES_OR_NO)
    t.screen = confirm_screen(t, p, f)


# ---------------------------------------------------------------------------
# Saving, check and result
# ---------------------------------------------------------------------------

def save_visit(t: Turn) -> None:
    p = t.person()
    f = t.ctx["fields"]
    visit = {
        "id": f"v{len(t.db['visits']) + 1:03d}",
        "person_id": p["id"],
        "time": t.now.isoformat(),
        "transcript": t.ctx.get("transcript", []),
        "fields": f,
        "result_level": None,
        "reasons": [],
        "answers": {},
        "confirmed": True,
        "kind": "visit",
    }
    t.db["visits"].append(visit)
    t.ctx["visit_id"] = visit["id"]
    if f.get("month") and p["group"] == "pregnant":
        p["month"] = f["month"]
    for v in f.get("vaccines", []):
        due = p.get("vaccines_due", [])
        hit = next((d for d in due if d["name"] == v or d["name"].rstrip("0123456789") == v), None)
        if hit:
            due.remove(hit)
    if not triage.applies(p["group"], f):
        t.say(lines.SAVED)
        t.screen = {"kind": "done", "title": lines.who_en(p), "rows": lines.field_parts_en(f)}
        return t.home(t.screen)
    t.ctx["answers"] = {}
    t.go("check")
    advance_check(t)


def advance_check(t: Turn) -> None:
    p = t.person()
    f = t.ctx["fields"]
    answers = dict(t.ctx.get("answers", {}))
    if "duration" in answers:
        answers["duration"] = triage.duration_from_answer(answers["duration"])
    level, reasons, q = triage.assess(p["group"], f, answers)
    if q:
        t.ctx["question"] = q
        t.ctx["q_tries"] = 0
        t.say(lines.QUESTIONS[q])
        buttons = YES_NO if q != "duration" else [button("1 day", "एक दिन"), button("2 days", "दो दिन"), button("3+ days", "तीन दिन")]
        t.screen = {"kind": "question", "title": lines.who_en(p), "text": lines.QUESTIONS[q], "buttons": buttons}
        return
    if q is None and "duration" in t.ctx.get("answers", {}) and "days" not in f:
        f["days"] = answers["duration"]
    show_result(t, level, reasons)


def step_check(t: Turn, text: str) -> None:
    q = t.ctx.get("question")
    if q == "duration":
        days = parser.parse_days(parser.Tokens(text))
        if days is None:
            n = parser.Tokens(text).number_at(0)
            days = int(n) if isinstance(n, (int, float)) and len(parser.Tokens(text)) <= 2 else None
        value = days
    else:
        value = parser.answer(q, text)
    if value is None:
        if t.ctx.get("q_tries", 0) == 0:
            t.ctx["q_tries"] = 1
            t.say(t.sorry())
            t.say(lines.QUESTIONS[q])
            return
        value = None if q == "duration" else "unclear"
    t.ctx.setdefault("answers", {})[q] = value
    advance_check(t)


def show_result(t: Turn, level: str, reasons: list[str]) -> None:
    p = t.person()
    f = t.ctx["fields"]
    visit = next(v for v in t.db["visits"] if v["id"] == t.ctx["visit_id"])
    visit.update({"result_level": level, "reasons": reasons, "answers": t.ctx.get("answers", {}), "fields": f})
    t.ctx.update({"level": level, "reasons": reasons})
    reasons_hi = lines.reasons_text(reasons, f)
    t.screen = {"kind": "result", "level": level, "title": lines.who_en(p), "text": lines.result(level, reasons, f),
                "rows": lines.field_parts_en(f)}
    if level == "green":
        if p["group"] == "child":
            followup.add_recheck(t.db, p, visit, "green", t.now)
        t.say(lines.GREEN)
        return t.home(t.screen)
    followup.add_recheck(t.db, p, visit, level, t.now)
    t.say(lines.result(level, reasons, f))
    t.ctx["reasons_hi"] = reasons_hi
    if level == "red":
        t.screen["call"] = True
        t.screen["buttons"] = yes_no("Yes, need a vehicle", "No vehicle needed")
        t.say(lines.TRANSPORT_ASK)
        return t.go("route")
    t.ctx["ask_transport"] = True
    offer(t, "yellow")


def step_route(t: Turn, text: str) -> None:
    yn = parser.answer("vehicle", text)
    if yn is None and t.s["tries"] == 0:
        t.s["tries"] = 1
        t.say(lines.TRANSPORT_ASK)
        return
    if yn == "yes":
        t.ctx["transport"] = "102"
        t.say(lines.TRANSPORT_102)
    else:
        t.ctx["transport"] = "none"
    t.ctx["ask_transport"] = False
    t.screen = dict(t.s.get("last_screen") or {"kind": "question"})
    offer(t, "red")


def offer(t: Turn, level: str) -> None:
    p = t.person()
    phc = booking.phc_for(p)
    slots = booking.offer_slots(level, t.now, t.db["appointments"], phc)
    if not slots and level == "red":
        appt = booking.book(t.db["appointments"], p, t.now, "red", t.ctx.get("reasons", []),
                            t.ctx.get("visit_id"), t.now, emergency=True)
        has_ride = t.ctx.get("transport") == "102"
        appt["transport"] = "102" if has_ride else "108"
        followup.link_appointment(t.db, p["id"], appt["id"])
        t.say(lines.emergency(appt["token"], booking.phc_hi(phc), call=not has_ride, phc_en=booking.phc_en(phc)))
        t.screen = slip_screen(t, p, appt)
        t.screen["call"] = True
        return t.home(t.screen)
    if not slots:
        slots = booking.offer_slots("yellow", t.now + timedelta(days=1), t.db["appointments"], phc)
    t.ctx["slots"] = [s.isoformat() for s in slots]
    t.ctx["book_level"] = level
    t.say(lines.offer(booking.phc_hi(phc), slots, t.today, phc_en=booking.phc_en(phc)))
    screen = t.screen if t.screen.get("kind") == "result" else {"kind": "question", "title": lines.who_en(p)}
    screen["buttons"] = [button(lines.clock_en(s), lines.clock(s)) for s in slots]
    t.screen = screen
    t.go("book")


def step_book(t: Turn, text: str) -> None:
    p = t.person()
    slots = [datetime.fromisoformat(s) for s in t.ctx.get("slots", [])]
    hm = parser.parse_time(text)
    idx = parser.parse_pick(text)
    yn = parser.yes_no(text)
    choice = booking.pick(slots, hm, idx)
    if not choice and hm and slots:
        choice = booking.free_slot_at(slots[0].date(), hm[0], hm[1], t.now, t.db["appointments"], booking.phc_for(p))
        if not choice:
            t.say(lines.slot_taken(slots[0].replace(hour=(hm[0] + 12 if hm[0] < 8 else hm[0]) % 24, minute=hm[1])))
            t.say(lines.offer_again(slots, t.today))
            return
    if not choice and yn == "yes" and len(slots) == 1:
        choice = slots[0]
    if not choice and yn == "no":
        t.say(lines.BOOKING_SKIPPED)
        return t.home()
    if not choice:
        t.s["tries"] += 1
        t.say(lines.offer_again(slots, t.today))
        return
    level = t.ctx.get("book_level", t.ctx.get("level", "yellow"))
    appt = booking.book(t.db["appointments"], p, choice, t.ctx.get("level", level), t.ctx.get("reasons", []),
                        t.ctx.get("visit_id"), t.now)
    appt["transport"] = t.ctx.get("transport")
    followup.link_appointment(t.db, p["id"], appt["id"])
    t.ctx["appt_id"] = appt["id"]
    ask = t.ctx.get("ask_transport", False)
    t.say(lines.booked(p, choice, appt["token"], booking.phc_hi(appt["phc"]), t.today, ask_transport=ask,
                        phc_en=booking.phc_en(appt["phc"])))
    t.screen = slip_screen(t, p, appt)
    if ask:
        t.screen["buttons"] = yes_no("Yes, need a vehicle", "No vehicle needed")
        return t.go("transport_after")
    t.home(t.screen)


def step_transport_after(t: Turn, text: str) -> None:
    p = t.person()
    appt = next(a for a in t.db["appointments"] if a["id"] == t.ctx["appt_id"])
    yn = parser.answer("vehicle", text)
    if yn is None and t.s["tries"] == 0:
        t.s["tries"] = 1
        t.say(lines.TRANSPORT_ASK)
        return
    if yn == "yes":
        appt["transport"] = "102"
        t.say(lines.TRANSPORT_NOTED)
    else:
        appt["transport"] = "none"
        t.say(lines.SLIP_READY)
    t.screen = slip_screen(t, p, appt)
    t.home(t.screen)


def slip_screen(t: Turn, p: dict, appt: dict) -> dict:
    reasons = lines.reasons_text(appt.get("reasons", []), t.ctx.get("fields"))
    why_en = lines.reasons_en(appt.get("reasons", []), t.ctx.get("fields"))
    sl = booking.slip(p, appt, reasons, t.today, reasons_en=why_en)
    return {"kind": "slip", "level": appt.get("level"), "title": lines.who_en(p), "slip": sl,
            "call": appt.get("level") == "red"}


# ---------------------------------------------------------------------------
# Rechecks (Case C)
# ---------------------------------------------------------------------------

def start_recheck(t: Turn, p: dict | None) -> None:
    if not p:
        t.say(lines.ASK_NAME)
        return t.go("ask_name", keep_ctx=False)
    r = followup.open_recheck(t.db, p["id"], t.today) or next(
        (r for r in t.db["rechecks"] if r["person_id"] == p["id"] and r["status"] == "open"), None)
    t.go("capture", keep_ctx=False)
    t.ctx["person_id"] = p["id"]
    if not r:
        t.say(lines.ask_about(p))
        t.screen = {"kind": "question", "title": lines.who_en(p)}
        return
    t.ctx.update({"recheck_id": r["id"], "answers": {}, "fields": {}})
    appt = followup.recheck_appointment(t.db, r)
    if (appt and datetime.fromisoformat(appt["time"]) < t.now) or (not appt and r["level"] == "red"):
        t.ctx["appt_id"] = appt["id"] if appt else None
        return ask(t, "recheck_went", lines.went_question(p))
    next_recheck_question(t)


def ask(t: Turn, step: str, line: str, buttons=None) -> None:
    p = t.person()
    t.say(line)
    t.screen = {"kind": "question", "title": lines.who_en(p), "text": line, "buttons": YES_NO if buttons is None else list(buttons),
                "rows": lines.field_parts_en(t.ctx.get("fields", {}))}
    t.go(step)


def next_recheck_question(t: Turn) -> None:
    p = t.person()
    r = recheck(t)
    a = t.ctx["answers"]
    if r["kind"] == "bp":
        if not t.ctx["fields"].get("bp"):
            return ask(t, "recheck_bp", lines.RECHECK_BP, buttons=())
        if "tablets" not in a:
            return ask(t, "recheck_tablets", lines.tablets_question(p))
    elif "sick" not in a:
        return ask(t, "recheck_sick", lines.RECHECK_SICK)
    finish_recheck(t)


def recheck(t: Turn) -> dict:
    return next(r for r in t.db["rechecks"] if r["id"] == t.ctx["recheck_id"])


def yes_no_step(t: Turn, text: str, key: str, line: str) -> bool:
    yn = parser.answer(key, text)
    if yn is None:
        if t.s["tries"] == 0:
            t.s["tries"] = 1
            t.say(t.sorry())
            t.say(line)
            return False
        yn = "unclear"
    t.ctx["answers"][key] = yn
    return True


def step_recheck_went(t: Turn, text: str) -> None:
    if not yes_no_step(t, text, "went", lines.went_question(t.person())):
        return
    appt = next((a for a in t.db["appointments"] if a["id"] == t.ctx.get("appt_id")), None)
    if appt and appt["status"] == "booked":
        appt["status"] = "attended" if t.ctx["answers"]["went"] == "yes" else "missed"
    next_recheck_question(t)


def step_recheck_bp(t: Turn, text: str) -> None:
    f = parser.parse_visit(text)
    if f.get("doubtful"):
        t.say(lines.doubtful(f["doubtful"][0]))
        return
    if not f.get("bp"):
        return t.unclear(lines.RECHECK_BP)
    t.ctx["fields"]["bp"] = f["bp"]
    ask(t, "recheck_bp_confirm", lines.bp_confirm(f["bp"]))


def step_recheck_bp_confirm(t: Turn, text: str) -> None:
    f = parser.parse_visit(text)
    if f.get("bp"):
        t.ctx["fields"]["bp"] = f["bp"]
        return ask(t, "recheck_bp_confirm", lines.bp_confirm(f["bp"]))
    yn = parser.yes_no(text)
    if yn == "yes":
        return next_recheck_question(t)
    if yn == "no":
        t.ctx["fields"].pop("bp", None)
        return ask(t, "recheck_bp", lines.RECHECK_BP, buttons=())
    t.unclear(lines.bp_confirm(t.ctx["fields"]["bp"]))


def step_recheck_tablets(t: Turn, text: str) -> None:
    if yes_no_step(t, text, "tablets", lines.tablets_question(t.person())):
        next_recheck_question(t)


def step_recheck_sick(t: Turn, text: str) -> None:
    if yes_no_step(t, text, "sick", lines.RECHECK_SICK):
        next_recheck_question(t)


def finish_recheck(t: Turn) -> None:
    p = t.person()
    r = recheck(t)
    level, reasons = followup.evaluate_recheck(p, r, t.ctx["answers"], t.ctx["fields"])
    visit = {
        "id": f"v{len(t.db['visits']) + 1:03d}", "person_id": p["id"], "time": t.now.isoformat(),
        "transcript": [], "fields": t.ctx["fields"], "result_level": level, "reasons": reasons,
        "answers": t.ctx["answers"], "confirmed": True, "kind": "recheck", "recheck_id": r["id"],
    }
    t.db["visits"].append(visit)
    r["status"] = "done"
    t.ctx.update({"visit_id": visit["id"], "level": level, "reasons": reasons})
    t.screen = {"kind": "result", "level": level, "title": lines.who_en(p), "rows": lines.field_parts_en(t.ctx["fields"])}
    if level == "green":
        t.say(lines.GREEN_RECHECK)
        t.screen["text"] = lines.GREEN_RECHECK
        return t.home(t.screen)
    followup.flag_anm(t.db, p, reasons, t.now)
    followup.add_recheck(t.db, p, visit, level, t.now)
    line = lines.recheck_red(reasons) if level == "red" else lines.recheck_yellow(reasons)
    t.say(line)
    t.screen.update({"text": line, "call": level == "red", "buttons": yes_no("Yes, find a time today", "No, not now")})
    t.go("recheck_offer")


def step_recheck_offer(t: Turn, text: str) -> None:
    yn = parser.yes_no(text)
    if yn == "no":
        t.say(lines.BOOKING_SKIPPED)
        return t.home()
    if yn is None:
        return t.unclear(lines.CHECK_TIME)
    t.ctx["ask_transport"] = True
    t.screen = dict(t.s.get("last_screen") or {"kind": "question"})
    offer(t, "red")


STEPS = {
    "home": step_home,
    "due_offer": step_due_offer,
    "capture": step_capture,
    "clarify": step_clarify,
    "pick_person": step_pick_person,
    "ask_name": step_ask_name,
    "add_person": step_add_person,
    "ask_group": step_ask_group,
    "confirm": step_confirm,
    "check": step_check,
    "route": step_route,
    "book": step_book,
    "transport_after": step_transport_after,
    "cancel_confirm": step_cancel_confirm,
    "recheck_went": step_recheck_went,
    "recheck_bp": step_recheck_bp,
    "recheck_bp_confirm": step_recheck_bp_confirm,
    "recheck_tablets": step_recheck_tablets,
    "recheck_sick": step_recheck_sick,
    "recheck_offer": step_recheck_offer,
}
