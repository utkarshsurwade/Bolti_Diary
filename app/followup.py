"""Rechecks of red and yellow cases, the morning due list, the ANM list and the day summary."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta

from . import lines, people as people_mod
from .people import VACCINE_NAMES_HI, display_name, village_hi

RECHECK_AFTER_DAYS = {"red": 1, "yellow": 1, "green": 2}

# Lower sorts first: the most urgent work leads the morning list.
PRIORITY = {"red_recheck": 0, "today_appt": 1, "missed": 2, "yellow_recheck": 3, "green_recheck": 4, "vaccine": 5}


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def _person(db: dict, pid: str) -> dict | None:
    return next((p for p in db["people"] if p["id"] == pid), None)


def add_recheck(db: dict, person: dict, visit: dict, level: str, now: datetime, appt_id: str | None = None) -> dict:
    # A newer recheck replaces any open one for the same person.
    for r in db["rechecks"]:
        if r["person_id"] == person["id"] and r["status"] == "open":
            r["status"] = "replaced"
    kind = "bp" if person["group"] == "pregnant" else "sick"
    r = {
        "id": f"r{len(db['rechecks']) + 1:03d}",
        "person_id": person["id"],
        "due": (now.date() + timedelta(days=RECHECK_AFTER_DAYS.get(level, 2))).isoformat(),
        "level": level,
        "kind": kind,
        "from_visit_id": visit["id"],
        "appointment_id": appt_id,
        "status": "open",
    }
    db["rechecks"].append(r)
    return r


def link_appointment(db: dict, person_id: str, appt_id: str) -> None:
    for r in db["rechecks"]:
        if r["person_id"] == person_id and r["status"] == "open":
            r["appointment_id"] = appt_id


def open_recheck(db: dict, person_id: str, today: date) -> dict | None:
    return next((r for r in db["rechecks"] if r["person_id"] == person_id and r["status"] == "open"
                 and _d(r["due"]) <= today), None)


def recheck_appointment(db: dict, recheck: dict) -> dict | None:
    """The PHC booking this recheck follows up, following moves to the latest one."""
    appt = next((a for a in db["appointments"] if a["id"] == recheck.get("appointment_id")), None)
    while appt and appt["status"] == "moved":
        appt = next((a for a in db["appointments"] if a.get("moved_from") == appt["id"]), None)
    return appt


def due_items(db: dict, now: datetime) -> list[dict]:
    today = now.date()
    by_person: dict[str, dict] = {}

    def add(pid: str, kind: str, part: str, part_en: str):
        item = by_person.setdefault(pid, {"person_id": pid, "kinds": [], "parts": [], "parts_en": []})
        item["kinds"].append(kind)
        item["parts"].append(part)
        item["parts_en"].append(part_en)

    missed_ids = set()
    for a in db["appointments"]:
        if a["status"] != "booked":
            continue
        t = datetime.fromisoformat(a["time"])
        if t.date() == today:
            add(a["person_id"], "today_appt", f"{lines.clock(t)} पीएचसी", f"PHC at {lines.clock_en(t)}")
        elif t.date() < today:
            missed_ids.add(a["id"])
            add(a["person_id"], "missed", f"{lines.day_word(t.date(), today)} पीएचसी का अपॉइंटमेंट था",
                f"had a PHC appointment {lines.day_word_en(t.date(), today)}")
    for r in db["rechecks"]:
        if r["status"] != "open" or _d(r["due"]) > today:
            continue
        part = "बीपी दोबारा देखना है" if r["kind"] == "bp" else "तबीयत दोबारा देखनी है"
        part_en = "recheck BP" if r["kind"] == "bp" else "check how the child is"
        add(r["person_id"], f"{r['level']}_recheck", part, part_en)
    for p in db["people"]:
        for v in p.get("vaccines_due", []):
            if _d(v["due"]) <= today:
                add(p["id"], "vaccine", f"{VACCINE_NAMES_HI.get(v['name'], v['name'])} का टीका बाकी",
                    f"{lines.VACCINE_NAMES_EN.get(v['name'], v['name'])} vaccine due")

    items = []
    for pid, item in by_person.items():
        p = _person(db, pid)
        if not p:
            continue
        item["priority"] = min(PRIORITY.get(k, 9) for k in item["kinds"])
        item["name_hi"] = display_name(p)
        item["line"] = f"{lines.name_place(p)}: " + ", ".join(item["parts"])
        item["short"] = display_name(p)
        item["name"] = p["name"]
        item["line_en"] = f"{lines.name_place_en(p)}: " + ", ".join(item["parts_en"])
        item["can_start"] = any(k.endswith("_recheck") or k == "missed" for k in item["kinds"])
        items.append(item)
    items.sort(key=lambda i: (i["priority"], i["name_hi"]))
    return items


def evaluate_recheck(person: dict, recheck: dict, answers: dict, fields: dict):
    """(level, reasons) for a recheck. Unclear answers count against the person (cautious)."""
    male = person.get("sex") == "m"
    red, yellow = [], []
    bp = fields.get("bp")
    if bp and (bp["sys"] >= 140 or bp["dia"] >= 90):
        red.append("bp_still_high")
    went = answers.get("went")
    if went in ("no", "unclear"):
        if recheck["level"] == "red":
            red.append("not_went_m" if male else "not_went")
        elif went == "no":
            yellow.append("missed_appointment")
    if answers.get("tablets") in ("no", "unclear"):
        yellow.append("no_tablets_m" if male else "no_tablets")
    if answers.get("sick") in ("yes", "unclear"):
        yellow.append("still_sick")
    if red:
        return "red", red + yellow
    if yellow:
        return "yellow", yellow
    return "green", []


def flag_anm(db: dict, person: dict, reasons: list[str], now: datetime) -> None:
    db["anm"] = [f for f in db["anm"] if f["person_id"] != person["id"] or f["time"][:10] != now.date().isoformat()]
    db["anm"].append({"person_id": person["id"], "reasons": reasons, "time": now.isoformat()})


def summary(db: dict, now: datetime) -> dict:
    today = now.date().isoformat()
    visits = [v for v in db["visits"] if v["time"][:10] == today and v.get("confirmed")]
    referred = {v["person_id"] for v in visits if v.get("result_level") in ("red", "yellow")}
    anm = []
    for f in db["anm"]:
        if f["time"][:10] != today:
            continue
        p = _person(db, f["person_id"])
        if p:
            anm.append({"person_id": p["id"], "name_hi": display_name(p), "name": p["name"],
                        "why": lines.reasons_text(f["reasons"]), "why_en": lines.reasons_en(f["reasons"])})
    return {
        "visits": len(visits), "referrals": len(referred), "anm": anm,
        "register": register_text(db, visits), "register_en": register_text_en(db, visits),
        "csv": to_csv(db, db["visits"]),
    }


def _visit_row(db: dict, v: dict) -> dict:
    p = _person(db, v["person_id"]) or {"name": "?", "village": ""}
    f = v.get("fields", {})
    appt = next((a for a in db["appointments"] if a.get("visit_id") == v["id"] and a["status"] == "booked"), None)
    bp = f.get("bp")
    return {
        "date": v["time"][:10], "time": v["time"][11:16], "name": p.get("name"), "village": p.get("village"),
        "group": p.get("group"), "month": f.get("month", ""),
        "bp": f"{bp['sys']}/{bp['dia']}" if bp else "", "weight": f.get("weight", ""),
        "symptoms": " ".join(f.get("symptoms", [])), "days": f.get("days", ""),
        "medicines": " ".join(f"{k}:{s}" for k, s in f.get("medicines", {}).items()),
        "vaccines": " ".join(f.get("vaccines", [])), "result": v.get("result_level") or "",
        "phc_time": appt["time"][:16].replace("T", " ") if appt else "", "token": appt["token"] if appt else "",
        "transport": (appt or {}).get("transport") or "",
    }


def to_csv(db: dict, visits: list[dict]) -> str:
    buf = io.StringIO()
    cols = ["date", "time", "name", "village", "group", "month", "bp", "weight", "symptoms", "days",
            "medicines", "vaccines", "result", "phc_time", "token", "transport"]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for v in visits:
        if v.get("confirmed"):
            w.writerow(_visit_row(db, v))
    return buf.getvalue()


LEVEL_HI = {"red": "लाल", "yellow": "पीला", "green": "हरा", "record": "", None: ""}


def register_text(db: dict, visits: list[dict]) -> str:
    out = []
    for i, v in enumerate(visits, 1):
        p = _person(db, v["person_id"])
        if not p:
            continue
        parts = lines.field_parts(p, v.get("fields", {}))
        level = LEVEL_HI.get(v.get("result_level"), "")
        row = f"{i}. {display_name(p)} ({village_hi(p)}) — " + ", ".join(parts)
        if level:
            row += f" — {level}"
        appt = next((a for a in db["appointments"] if a.get("visit_id") == v["id"] and a["status"] == "booked"), None)
        if appt:
            t = datetime.fromisoformat(appt["time"])
            row += f", पीएचसी {lines.when(t, date.fromisoformat(v['time'][:10]))}, टोकन {appt['token']}"
        out.append(row)
    return "\n".join(out)


LEVEL_EN = {"red": "red", "yellow": "yellow", "green": "green", "record": "", None: ""}


def register_text_en(db: dict, visits: list[dict]) -> str:
    out = []
    for i, v in enumerate(visits, 1):
        p = _person(db, v["person_id"])
        if not p:
            continue
        row = f"{i}. {lines.name_place_en(p)}: " + ", ".join(lines.field_parts_en(v.get("fields", {})))
        if v.get("kind") == "recheck":
            row += " (recheck)"
        level = LEVEL_EN.get(v.get("result_level"), "")
        if level:
            row += f". Result: {level}"
        appt = next((a for a in db["appointments"] if a.get("visit_id") == v["id"] and a["status"] == "booked"), None)
        if appt:
            t = datetime.fromisoformat(appt["time"])
            row += f". PHC {lines.when_en(t, date.fromisoformat(v['time'][:10]))}, token {appt['token']}"
        out.append(row)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# The Families page: her register, with what is due for each person
# ---------------------------------------------------------------------------

GROUP_EN = {"pregnant": "Pregnant woman", "child": "Child under 5", "other": "Adult"}
RESULT_EN = {"red": "health centre today", "yellow": "health centre within a day", "green": "no danger signs"}


def _on(d: date, today: date) -> str:
    """'today', 'tomorrow', 'yesterday' or 'on 2 Dec'."""
    word = {0: "today", 1: "tomorrow", -1: "yesterday"}.get((d - today).days)
    return word or f"on {d.day} {d.strftime('%b')}"


def person_status(db: dict, p: dict, now: datetime) -> dict:
    """What is due for one person and what her last visit found, in English for the screen."""
    today = now.date()
    due: list[dict] = []
    for a in db["appointments"]:
        if a["person_id"] != p["id"] or a["status"] != "booked":
            continue
        t = datetime.fromisoformat(a["time"])
        if t.date() < today:
            due.append({"kind": "missed", "urgent": True, "text": f"Missed the PHC appointment {_on(t.date(), today)}"})
        else:
            due.append({"kind": "appt", "urgent": t.date() == today,
                        "text": f"PHC appointment {_on(t.date(), today)} at {lines.clock_en(t)}, token {a['token']}"})
    for r in db["rechecks"]:
        if r["person_id"] != p["id"] or r["status"] != "open":
            continue
        d = _d(r["due"])
        what = "Recheck BP" if r["kind"] == "bp" else "Check again"
        text = f"{what} {_on(d, today)}" if d >= today else f"{what}: was due {_on(d, today)}"
        due.append({"kind": "recheck", "urgent": d <= today, "text": text})
    for v in p.get("vaccines_due", []):
        d = _d(v["due"])
        name = lines.VACCINE_NAMES_EN.get(v["name"], v["name"])
        if d < today:
            due.append({"kind": "vaccine", "urgent": True, "text": f"{name} vaccine overdue (was due {_on(d, today)})"})
        else:
            due.append({"kind": "vaccine", "urgent": d == today, "text": f"{name} vaccine due {_on(d, today)}"})
    for f in db["anm"]:
        if f["person_id"] == p["id"] and f["time"][:10] == today.isoformat():
            due.append({"kind": "anm", "urgent": True, "text": f"Flagged for the ANM: {lines.reasons_en(f['reasons'])}"})
    due.sort(key=lambda x: not x["urgent"])

    last = None
    visits = [v for v in db["visits"] if v["person_id"] == p["id"] and v.get("confirmed")]
    if visits:
        v = max(visits, key=lambda x: x["time"])
        found = ", ".join(lines.field_parts_en(v.get("fields", {}))) or "visit recorded"
        level = v.get("result_level")
        last = {"text": f"Last visit {_on(_d(v['time']), today)}: {found}", "level": level if level in RESULT_EN else None,
                "result": RESULT_EN.get(level, "")}
    return {"due": due, "last": last}


def families_view(db: dict, now: datetime) -> dict:
    today = now.date()
    rows = []
    for p in db["people"]:
        group = p.get("group")
        if group == "pregnant":
            who = f"Pregnant, {lines.ordinal_en(p['month'])} month" if p.get("month") else "Pregnant"
        elif group == "child":
            who = "Child, " + (lines.age_en(p["dob"], today) if p.get("dob") else "under 5")
            who += ", boy" if p.get("sex") == "m" else ", girl"
        else:
            who = "Adult"
        family = ""
        if p.get("relation") in lines.RELATION_EN and p.get("relative"):
            family = f"{lines.RELATION_EN[p['relation']]} {p['relative']}"
        months = people_mod.age_months(p, today)
        status = person_status(db, p, now)
        typed_name = p.get("name_hi") if p.get("name_hi") and p.get("added") else p["name"]
        rows.append({
            "id": p["id"], "name": p["name"], "name_hi": p.get("name_hi", ""), "village": p.get("village", ""),
            "group": group, "group_en": GROUP_EN.get(group, ""), "who": who, "family": family,
            "added": bool(p.get("added")), "due": status["due"], "last": status["last"],
            "form": {
                "name": typed_name, "village": p.get("village", ""), "group": group, "sex": p.get("sex", "f"),
                "relation": p.get("relation", ""), "relative": p.get("relative", ""),
                "month": p.get("month", ""),
                "age_years": months // 12 if months is not None else "",
                "age_months": months % 12 if months is not None else "",
            },
        })
    villages = people_mod.known_villages(db["people"])
    return {
        "people": rows,
        "villages": villages,
        "counts": {
            "total": len(rows),
            "pregnant": sum(1 for r in rows if r["group"] == "pregnant"),
            "child": sum(1 for r in rows if r["group"] == "child"),
            "other": sum(1 for r in rows if r["group"] == "other"),
            "need_attention": sum(1 for r in rows if any(d["urgent"] for d in r["due"])),
        },
    }
