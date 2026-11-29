"""The ASHA's list of people, and matching a spoken name to one of them.

All people here are made up. Dates are set relative to the day the app is first
opened, so the due list always has something due.
"""

from __future__ import annotations

from datetime import date, timedelta

from .parser import Tokens, phrases, skeleton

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


def match(text: str, people: list[dict], within: list[str] | None = None) -> list[dict]:
    """People the utterance most likely refers to, best first.

    One result: a clear match. Several: same score, ask which. None: not in the list.
    """
    tok = Tokens(text)
    words = set(tok.skel)
    villages_said = {v for v in VILLAGES if skeleton(v) in words}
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


def new_person(people: list[dict], name: str, group: str, village: str | None, today: date,
               sex: str = "f") -> dict:
    n = sum(1 for p in people if p["id"].startswith("n")) + 1
    p = {
        "id": f"n{n:02d}", "name": name, "name_hi": name, "relation": "", "relative": "",
        "relative_hi": "", "village": village or DEFAULT_VILLAGE, "group": group, "sex": sex,
        "added": today.isoformat(),
    }
    if group == "child":
        p["vaccines_due"] = []
    return p


def villages_in(text: str) -> str | None:
    words = set(Tokens(text).skel)
    for v in VILLAGES:
        if skeleton(v) in words:
            return v
    return None
