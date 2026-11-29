"""PHC slots, tokens, referral slips, moving and cancelling bookings.

SIMULATED: no real PHC booking system is connected. In a pilot this would be a
referral message to the PHC or the ANM. Opening hours below are our default,
not a real PHC's timetable.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta

from .people import VILLAGES, display_name, village_hi

OPEN = time(9, 0)
CLOSE = time(17, 0)          # last slot starts 30 minutes before
SLOT_MINUTES = 30
LEAD_MINUTES = 30            # earliest slot is at least this far from now
NEXT_MORNING = (time(10, 0), time(11, 0), time(9, 0), time(12, 0), time(10, 30), time(11, 30))
ACTIVE = ("booked",)

PHONE_102 = "102"
PHONE_108 = "108"


def phc_for(person: dict) -> str:
    return person.get("village") or "Rampur"


def phc_hi(phc: str) -> str:
    return f"पीएचसी {VILLAGES.get(phc, phc)}"


def phc_en(phc: str) -> str:
    return f"PHC {phc}"


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _taken(appointments: list[dict], phc: str) -> set[str]:
    return {a["time"][:16] for a in appointments if a["phc"] == phc and a["status"] in ACTIVE}


def _day_slots(day: date, tz) -> list[datetime]:
    out = []
    t = datetime.combine(day, OPEN, tzinfo=tz)
    end = datetime.combine(day, CLOSE, tzinfo=tz) - timedelta(minutes=SLOT_MINUTES)
    while t <= end:
        out.append(t)
        t += timedelta(minutes=SLOT_MINUTES)
    return out


def offer_slots(level: str, now: datetime, appointments: list[dict], phc: str, count: int = 2) -> list[datetime]:
    """Red: the next free slots today. Yellow: tomorrow morning. Empty list: PHC closed for today."""
    taken = _taken(appointments, phc)
    if level == "red":
        earliest = now + timedelta(minutes=LEAD_MINUTES)
        free = [s for s in _day_slots(now.date(), now.tzinfo) if s >= earliest and s.isoformat()[:16] not in taken]
        return free[:count]
    day = now.date() + timedelta(days=1)
    free = [datetime.combine(day, t, tzinfo=now.tzinfo) for t in NEXT_MORNING]
    free = [s for s in free if s.isoformat()[:16] not in taken]
    return sorted(free[:count])


def free_slot_at(day: date, hour: int, minute: int, now: datetime, appointments: list[dict], phc: str):
    """The slot at a spoken time on a given day, reading 1-7 as afternoon. None if closed or taken."""
    taken = _taken(appointments, phc)
    for h in (hour, hour + 12) if hour < 12 else (hour,):
        try:
            cand = datetime.combine(day, time(h, minute), tzinfo=now.tzinfo)
        except ValueError:
            continue
        if OPEN <= cand.time() < CLOSE and cand > now and cand.isoformat()[:16] not in taken:
            return cand
    return None


def pick(slots: list[datetime], hour_minute, index) -> datetime | None:
    """Match a reply to one of the offered slots, by time ('teen baje') or position ('pehla')."""
    if hour_minute:
        h, m = hour_minute
        for s in slots:
            if s.hour % 12 == h % 12 and (m == 0 and s.minute in (0,) or s.minute == m):
                return s
        for s in slots:  # "teen" when only 3:30 is on offer
            if s.hour % 12 == h % 12:
                return s
        return None
    if index is not None and index < len(slots):
        return slots[index]
    return None


def _base_token(phc: str) -> int:
    """Other patients are also booked at a real PHC, so each day's tokens start at a plausible number.

    It depends only on the PHC, not the date, so the demo story says the same token every day
    (which lets those lines be recorded once).
    """
    h = int(hashlib.sha256(phc.encode()).hexdigest(), 16)
    return 4 + h % 9


def next_token(appointments: list[dict], phc: str, day: date) -> int:
    used = [a["token"] for a in appointments if a["phc"] == phc and a["time"][:10] == day.isoformat()]
    return (max(used) + 1) if used else _base_token(phc)


def book(appointments: list[dict], person: dict, slot: datetime, level: str, reasons: list[str],
         visit_id: str | None, now: datetime, emergency: bool = False) -> dict:
    phc = phc_for(person)
    appt = {
        "id": f"a{len(appointments) + 1:03d}",
        "person_id": person["id"],
        "phc": phc,
        "time": slot.isoformat(),
        "token": next_token(appointments, phc, slot.date()),
        "transport": None,
        "status": "booked",
        "level": level,
        "reasons": reasons,
        "visit_id": visit_id,
        "booked_at": now.isoformat(),
        "emergency": emergency,
    }
    appointments.append(appt)
    return appt


def upcoming(appointments: list[dict], person_id: str, now: datetime) -> dict | None:
    """The person's next active booking (or today's, even if its time has passed)."""
    cands = [a for a in appointments if a["person_id"] == person_id and a["status"] in ACTIVE
             and _dt(a["time"]).date() >= now.date()]
    return min(cands, key=lambda a: a["time"]) if cands else None


def move(appointments: list[dict], appt: dict, slot: datetime) -> dict:
    appt["status"] = "moved"
    new = dict(appt)
    new.update({
        "id": f"a{len(appointments) + 1:03d}",
        "time": slot.isoformat(),
        "token": next_token(appointments, appt["phc"], slot.date()),
        "status": "booked",
        "moved_from": appt["id"],
    })
    appointments.append(new)
    return new


def cancel(appt: dict) -> None:
    appt["status"] = "cancelled"


LEVEL_TEXT = {"red": "आज ही पीएचसी (लाल)", "yellow": "एक दिन में पीएचसी (पीला)", "green": "घर पर देखभाल (हरा)"}
LEVEL_EN = {"red": "PHC today (red)", "yellow": "PHC within a day (yellow)", "green": "Home care (green)"}
TRANSPORT_HI = {"102": "102 गाड़ी", "108": "108 एम्बुलेंस", "own": "अपनी गाड़ी", "none": "नहीं"}
TRANSPORT_EN = {"102": "102 ambulance", "108": "108 ambulance", "own": "Own vehicle", "none": "Not needed"}


def slip(person: dict, appt: dict, reasons_hi: str, today: date, reasons_en: str = "") -> dict:
    """The referral slip, in Hindi and English, as lines she can read out, copy or share."""
    from .lines import when, when_en  # local import: lines imports people only

    t = _dt(appt["time"])
    transport = appt.get("transport") or ""
    rows = [
        ("नाम", display_name(person)),
        ("गांव", village_hi(person)),
        ("नतीजा", LEVEL_TEXT.get(appt.get("level"), "")),
        ("कारण", reasons_hi),
        ("समय", when(t, today)),
        ("जगह", phc_hi(appt["phc"])),
        ("टोकन", str(appt["token"])),
        ("गाड़ी", TRANSPORT_HI.get(transport, "पूछा नहीं")),
    ]
    rows_en = [
        ("Name", person["name"]),
        ("Village", person.get("village", "")),
        ("Result", LEVEL_EN.get(appt.get("level"), "")),
        ("Reason", reasons_en[:1].upper() + reasons_en[1:]),
        ("Time", when_en(t, today)),
        ("Place", phc_en(appt["phc"])),
        ("Token", str(appt["token"])),
        ("Vehicle", TRANSPORT_EN.get(transport, "Not asked")),
    ]
    text = ("Referral slip (Bolti Diary)\n" + "\n".join(f"{k}: {v}" for k, v in rows_en) +
            "\n\nरेफ़रल पर्ची\n" + "\n".join(f"{k}: {v}" for k, v in rows))
    return {"rows": rows, "rows_en": rows_en, "text": text}
