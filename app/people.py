"""The ASHA's list of people, and matching a spoken name to one of them.

All people here are made up. Dates are set relative to the day the app is first
opened, so the due list always has something due.
"""

from __future__ import annotations

from datetime import date, timedelta

from .parser import Tokens, latin_name, phrases, skeleton

VILLAGES = {"Rampur": "रामपुर", "Sonpur": "सोनपुर"}
DEFAULT_VILLAGE = "Rampur"

VACCINE_NAMES_HI = {
    "penta1": "पेंटा 1", "penta2": "पेंटा 2", "penta3": "पेंटा 3",
    "opv1": "ओपीवी 1", "opv2": "ओपीवी 2", "opv3": "ओपीवी 3",
    "rota1": "रोटा 1", "rota2": "रोटा 2", "rota3": "रोटा 3",
    "mr1": "खसरा", "mr2": "खसरा 2", "bcg": "बीसीजी", "vitamin_a": "विटामिन ए",
}

# (id, name, name_hi, relation, relative, relative_hi, village, group, extra)
# extra: pregnancy month, or (age in days, [(vaccine, due in days from today)])
_SEED = [
    ("p01", "Sunita Devi", "सुनीता देवी", "pati", "Ramesh", "रमेश", "Rampur", "pregnant", 7),
    ("p02", "Sunita Kumari", "सुनीता कुमारी", "pati", "Suresh", "सुरेश", "Rampur", "pregnant", 4),
    ("p03", "Geeta Devi", "गीता देवी", "pati", "Mahesh", "महेश", "Rampur", "pregnant", 8),
    ("p04", "Kamla Devi", "कमला देवी", "pati", "Shyam", "श्याम", "Rampur", "other", None),
    ("p05", "Aarav", "आरव", "maa", "Rekha", "रेखा", "Rampur", "child", (98, [("penta3", 5)])),
    ("p06", "Pinki", "पिंकी", "pita", "Rajesh", "राजेश", "Rampur", "child", (118, [("penta3", -8)])),
    ("p07", "Pooja Yadav", "पूजा यादव", "pati", "Anil", "अनिल", "Sonpur", "pregnant", 6),
    ("p08", "Meena Kumari", "मीना कुमारी", "pati", "Sanjay", "संजय", "Sonpur", "pregnant", 3),
    ("p09", "Chhotu", "छोटू", "maa", "Ramvati", "रामवती", "Sonpur", "child", (760, [])),
    ("p10", "Golu", "गोलू", "pita", "Mohan", "मोहन", "Sonpur", "child", (72, [("penta2", 4)])),
    ("p11", "Anjali", "अंजलि", "maa", "Sita", "सीता", "Sonpur", "child", (300, [("mr1", -26)])),
    ("p12", "Raju", "राजू", "pita", "Dinesh", "दिनेश", "Sonpur", "child", (190, [("mr1", 80)])),
]

RELATION_HI = {"pati": "पति", "maa": "मां", "pita": "पिता"}
GROUPS = ("pregnant", "child", "other")
_BOYS = {"p05", "p09", "p10", "p12"}


def seed(today: date) -> list[dict]:
    people = []
    for pid, name, name_hi, rel, relative, relative_hi, village, group, extra in _SEED:
        p = {
            "id": pid, "name": name, "name_hi": name_hi, "relation": rel,
            "relative": relative, "relative_hi": relative_hi, "village": village, "group": group,
            "sex": "m" if pid in _BOYS else "f",
        }
        if group == "pregnant":
            p["month"] = extra
        elif group == "child":
            age_days, vaccines = extra
            p["dob"] = (today - timedelta(days=age_days)).isoformat()
            p["vaccines_due"] = [
                {"name": v, "due": (today + timedelta(days=d)).isoformat()} for v, d in vaccines
            ]
        people.append(p)
    return people


def display_name(p: dict) -> str:
    return p.get("name_hi") or p["name"]


def village_hi(p: dict) -> str:
    return VILLAGES.get(p.get("village", ""), p.get("village", ""))


_CHILD_WORDS = phrases("beta", "beti", "bachcha", "bachchi", "baby", "बेटा", "बेटी", "बच्चा", "बच्ची")
_OF = {skeleton(w) for w in ("ka", "ki", "ke", "का", "की", "के")}


def _name_keys(p: dict) -> list[str]:
    return [skeleton(w) for w in p["name"].split()]


def known_villages(people: list[dict] | None = None) -> list[str]:
    """The villages in her list, the two sample villages first."""
    out = list(VILLAGES)
    for p in people or []:
        v = p.get("village")
        if v and v not in out:
            out.append(v)
    return out


def _villages_said(words: set[str], people: list[dict] | None) -> set[str]:
    said = set()
    for v in known_villages(people):
        keys = [skeleton(w) for w in v.split()]
        if keys and all(k in words for k in keys):
            said.add(v)
    return said


def match(text: str, people: list[dict], within: list[str] | None = None) -> list[dict]:
    """People the utterance most likely refers to, best first.

    One result: a clear match. Several: same score, ask which. None: not in the list.
    """
    tok = Tokens(text)
    words = set(tok.skel)
    villages_said = _villages_said(words, people)
    scored = []
    for p in people:
        if within is not None and p["id"] not in within:
            continue
        keys = _name_keys(p)
        score = 0
        if keys[0] in words:
            score += 2
            score += sum(1 for k in keys[1:] if k in words)
        rel = skeleton(p.get("relative", "")) if p.get("relative") else ""
        if rel and rel in words:
            i = tok.skel.index(rel)
            # "Mohan ka beta": the child of Mohan
            if p["group"] == "child" and i + 1 < len(tok.skel) and tok.skel[i + 1] in _OF \
                    and any(tok.find(c, i + 1) in (i + 2, i + 3) for c in _CHILD_WORDS):
                score += 3
            elif score:
                score += 1
            elif within is not None:
                score += 1  # "Ramesh wali" when choosing between two
        if score == 0:
            continue
        if villages_said:
            if p["village"] not in villages_said:
                continue
            score += 1
        scored.append((score, p))
    if not scored:
        return []
    best = max(s for s, _ in scored)
    return [p for s, p in scored if s == best]


def _next_id(people: list[dict]) -> str:
    used = [int(p["id"][1:]) for p in people if p["id"].startswith("n") and p["id"][1:].isdigit()]
    return f"n{max(used, default=0) + 1:02d}"


def new_person(people: list[dict], name: str, group: str, village: str | None, today: date,
               sex: str = "f") -> dict:
    p = {
        "id": _next_id(people), "name": name, "name_hi": name, "relation": "", "relative": "",
        "relative_hi": "", "village": village or DEFAULT_VILLAGE, "group": group, "sex": sex,
        "added": today.isoformat(),
    }
    if group == "child":
        p["vaccines_due"] = []
    return p


def villages_in(text: str, people: list[dict] | None = None) -> str | None:
    said = _villages_said(set(Tokens(text).skel), people)
    return next((v for v in known_villages(people) if v in said), None)


# ---------------------------------------------------------------------------
# Keeping the list up to date (the Families page)
# ---------------------------------------------------------------------------

DAYS_PER_MONTH = 30.44
MAX_CHILD_MONTHS = 59


def _clean(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _village(value, people: list[dict]) -> str:
    """A typed village name, matched to one she already has ("rampur", "रामपुर" -> "Rampur")."""
    typed = _clean(value, 40)
    if not typed:
        return DEFAULT_VILLAGE
    for v in known_villages(people):
        if typed.lower() == v.lower() or typed == VILLAGES.get(v) or skeleton(typed) == skeleton(v):
            return v
    name = latin_name(typed)
    return name[:1].upper() + name[1:]


def age_months(p: dict, today: date) -> int | None:
    if not p.get("dob"):
        return None
    return max(0, round((today - date.fromisoformat(p["dob"])).days / DAYS_PER_MONTH))


def person_fields(data: dict, people: list[dict], today: date, current: dict | None = None) -> dict:
    """Checked fields for a person typed into the Families form. Raises ValueError with a message for the form."""
    name = _clean(data.get("name"), 60)
    if not name:
        raise ValueError("Please enter the person's name.")
    group = data.get("group")
    if group not in GROUPS:
        raise ValueError("Please choose who this person is.")
    fields: dict = {
        "name": latin_name(name), "name_hi": name, "group": group, "village": _village(data.get("village"), people),
        "sex": "f" if group == "pregnant" else ("m" if data.get("sex") == "m" else "f"),
        "relation": "", "relative": "", "relative_hi": "",
    }
    relative = _clean(data.get("relative"), 40)
    if data.get("relation") in RELATION_HI and relative:
        fields.update({"relation": data["relation"], "relative": latin_name(relative), "relative_hi": relative})
    if group == "pregnant" and str(data.get("month") or "").strip():
        try:
            month = int(data["month"])
        except (TypeError, ValueError):
            month = 0
        if not 1 <= month <= 9:
            raise ValueError("The pregnancy month must be between 1 and 9.")
        fields["month"] = month
    if group == "child":
        try:
            months = int(data.get("age_years") or 0) * 12 + int(data.get("age_months") or 0)
        except (TypeError, ValueError):
            raise ValueError("Please enter the child's age in years and months.") from None
        if not 0 <= months <= MAX_CHILD_MONTHS:
            raise ValueError("A child in this list must be under 5 years old.")
        if current and age_months(current, today) == months:
            fields["dob"] = current["dob"]  # unchanged age: keep the exact date of birth
        else:
            fields["dob"] = (today - timedelta(days=round(months * DAYS_PER_MONTH))).isoformat()
    same = [p for p in people if p is not current and skeleton(p["name"]) == skeleton(fields["name"])
            and p["village"] == fields["village"] and skeleton(p.get("relative", "")) == skeleton(fields["relative"])]
    if same:
        raise ValueError(f"{fields['name']} of {fields['village']} is already in the list.")
    return fields


def add_person(db: dict, data: dict, today: date) -> dict:
    fields = person_fields(data, db["people"], today)
    p = new_person(db["people"], fields["name"], fields["group"], fields["village"], today, fields["sex"])
    p.update(fields)
    db["people"].append(p)
    return p


def update_person(db: dict, pid: str, data: dict, today: date) -> dict:
    p = next((x for x in db["people"] if x["id"] == pid), None)
    if not p:
        raise ValueError("That person is no longer in the list.")
    fields = person_fields(data, db["people"], today, current=p)
    p.update(fields)
    if fields["group"] != "pregnant" or "month" not in fields:
        p.pop("month", None)
    if fields["group"] == "child":
        p.setdefault("vaccines_due", [])
    else:
        p.pop("dob", None)
        p.pop("vaccines_due", None)
    return p


def remove_person(db: dict, pid: str) -> dict:
    """Take a person off the list. Her past visits stay in the record; bookings and rechecks are closed."""
    p = next((x for x in db["people"] if x["id"] == pid), None)
    if not p:
        raise ValueError("That person is no longer in the list.")
    db["people"].remove(p)
    for a in db["appointments"]:
        if a["person_id"] == pid and a["status"] == "booked":
            a["status"] = "cancelled"
    for r in db["rechecks"]:
        if r["person_id"] == pid and r["status"] == "open":
            r["status"] = "removed"
    db["anm"] = [f for f in db["anm"] if f["person_id"] != pid]
    return p
