"""Every line the app speaks, in Devanagari, with its English meaning for the screen.

Hindi voices (Bulbul and the phones' own) read romanised Hindi badly, so the
spoken text is always Devanagari. Numbers stay as digits, which every voice reads.

Each line is a `Line`: a normal string holding the Hindi to speak, with the
English shown under it on screen in `.en`. Because it is a plain string, clip
lookup and comparisons use the Hindi.
"""

from __future__ import annotations

from datetime import date, datetime

import re

from .parser import deva_to_latin
from .people import VACCINE_NAMES_HI, display_name, village_hi


def latin_name(name: str) -> str:
    """A Devanagari name spelled in Latin letters for the English text: "रामकली" -> "Ramakali"."""
    if not re.search(r"[\u0900-\u097F]", name):
        return name
    out = deva_to_latin(name).replace("aa", "a").replace("ii", "i").replace("uu", "u")
    return " ".join(w[:1].upper() + w[1:] for w in out.split())


class Line(str):
    """Hindi text to speak, carrying its English meaning in `.en`."""

    en: str

    def __new__(cls, hi: str, en: str = ""):
        obj = super().__new__(cls, hi)
        obj.en = en
        return obj


def en(line) -> str:
    return getattr(line, "en", "") or ""


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


NUM_HI = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पांच", 6: "छह", 7: "सात", 8: "आठ", 9: "नौ", 10: "दस"}
ORDINAL_MONTH_HI = {1: "पहला", 2: "दूसरा", 3: "तीसरा", 4: "चौथा", 5: "पांचवां", 6: "छठा", 7: "सातवां",
                    8: "आठवां", 9: "नौवां"}


def ordinal_en(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


SYMPTOM_HI = {
    "fever": "बुखार", "cough": "खांसी", "swelling": "सूजन", "headache": "सिर दर्द",
    "blurred_vision": "धुंधला दिखना", "bleeding": "खून आना", "fits": "झटके", "breathing_fast": "तेज़ सांस",
    "sleepy": "बहुत सुस्ती", "loose_motions": "दस्त", "vomiting": "उल्टी",
    "not_feeding": "दूध या खाना नहीं ले रहा", "blood_in_stool": "दस्त में खून",
}
SYMPTOM_EN = {
    "fever": "fever", "cough": "cough", "swelling": "swelling", "headache": "headache",
    "blurred_vision": "blurred vision", "bleeding": "bleeding", "fits": "fits", "breathing_fast": "fast breathing",
    "sleepy": "very sleepy", "loose_motions": "loose motions", "vomiting": "vomiting",
    "not_feeding": "not feeding", "blood_in_stool": "blood in stool",
}
MEDICINE_HI = {"iron": "आयरन की गोली", "calcium": "कैल्शियम की गोली", "ors": "ओआरएस", "zinc": "ज़िंक की गोली",
               "paracetamol": "बुखार की गोली"}
MEDICINE_EN = {"iron": "iron tablets", "calcium": "calcium tablets", "ors": "ORS", "zinc": "zinc tablets",
               "paracetamol": "fever tablets"}
VACCINE_NAMES_EN = {
    "penta1": "Penta 1", "penta2": "Penta 2", "penta3": "Penta 3", "opv1": "OPV 1", "opv2": "OPV 2", "opv3": "OPV 3",
    "rota1": "Rota 1", "rota2": "Rota 2", "rota3": "Rota 3", "mr1": "Measles (MR)", "mr2": "Measles (MR) 2",
    "bcg": "BCG", "vitamin_a": "Vitamin A",
}
RELATION_EN = {"pati": "husband", "maa": "mother", "pita": "father"}
RELATION_HI = {"pati": "पति", "maa": "मां", "pita": "पिता"}

REASON_HI = {
    "bp_high": "बीपी ज़्यादा है",
    "bleeding": "खून आ रहा है",
    "fits": "झटके आए हैं",
    "swelling_headache": "सूजन के साथ सिर दर्द या धुंधला दिखना है",
    "danger_sign": "ख़तरे का लक्षण है",
    "swelling": "सूजन है",
    "fever": "बुखार है",
    "not_feeding": "बच्चा दूध या खाना नहीं ले रहा",
    "breathing_fast": "सांस तेज़ चल रही है",
    "fits_sleepy": "झटके या बहुत सुस्ती है",
    "sleepy": "बच्चा बहुत सुस्त है",
    "blood_in_stool": "दस्त में खून है",
    "bp_still_high": "बीपी अभी भी ज़्यादा है",
    "missed_appointment": "पीएचसी का अपॉइंटमेंट छूट गया",
    "not_went": "पीएचसी नहीं गई",
    "not_went_m": "पीएचसी नहीं गया",
    "no_tablets": "गोली रोज़ नहीं ले रही",
    "no_tablets_m": "दवा रोज़ नहीं ले रहा",
    "still_sick": "तबीयत अभी ठीक नहीं है",
}
REASON_EN = {
    "bp_high": "BP is high",
    "bleeding": "there is bleeding",
    "fits": "there were fits",
    "swelling_headache": "swelling with headache or blurred vision",
    "danger_sign": "a danger sign is present",
    "swelling": "there is swelling",
    "fever": "there is fever",
    "not_feeding": "the child is not taking milk or food",
    "breathing_fast": "breathing is fast",
    "fits_sleepy": "fits or very sleepy",
    "sleepy": "the child is very sleepy",
    "blood_in_stool": "there is blood in the stool",
    "bp_still_high": "BP is still high",
    "missed_appointment": "the PHC appointment was missed",
    "not_went": "she did not go to the PHC",
    "not_went_m": "he did not go to the PHC",
    "no_tablets": "she is not taking her tablets daily",
    "no_tablets_m": "he is not taking his medicine daily",
    "still_sick": "still unwell",
}

# --- fixed lines (also recorded as clips) ------------------------------------
HOME = Line("नमस्ते दीदी। माइक दबाकर विज़िट के बारे में बोलिए।", "Namaste didi. Tap the mic and tell me about the visit.")
UNCLEAR = Line("आवाज़ साफ़ नहीं आई, फिर से बोलिए।", "I couldn't hear that clearly. Please say it again.")
NOT_UNDERSTOOD = Line("माफ़ कीजिए, समझ नहीं आया।", "Sorry, I didn't understand that.")
EXAMPLE = Line("ऐसे बोलिए: सुनीता देवी, सातवां महीना, बीपी 140 बाय 90।",
               "Say it like this: Sunita Devi, 7th month, BP 140 by 90.")
ASK_NAME = Line("किसका विज़िट है? नाम बोलिए।", "Whose visit is this? Say the name.")
ASK_GROUP = Line("ये गर्भवती महिला हैं, पांच साल से छोटा बच्चा, या कोई और?",
                 "Is this a pregnant woman, a child under five, or someone else?")
YES_OR_NO = Line("हां या नहीं बोलिए।", "Please say yes or no.")
WHAT_IS_WRONG = Line("क्या ग़लत है? सही बात बोलिए, जैसे बीपी 150 बाय 90।",
                     "What is wrong? Say the correct value, for example \"BP 150 by 90\". Or tap Discard to start again.")
DISCARDED = Line("ठीक है, नहीं लिखा।", "OK, nothing was recorded.")
SAVED = Line("विज़िट लिख लिया।", "Visit recorded.")
OK = Line("ठीक है।", "OK.")
TRANSPORT_ASK = Line("गाड़ी चाहिए?", "Do you need a vehicle?")
TRANSPORT_102 = Line("102 का बटन दबाइए। पर्ची पर गाड़ी लिख दी।", "Press the 102 button. Vehicle noted on the slip.")
TRANSPORT_NOTED = Line("पर्ची पर 102 गाड़ी लिख दी।", "102 vehicle noted on the slip.")
SLIP_READY = Line("ठीक है। पर्ची तैयार है।", "OK. The slip is ready.")
BOOKING_SKIPPED = Line("बुकिंग नहीं की। विज़िट लिख लिया है।", "Not booked. The visit is recorded.")
GREEN = Line("अभी ख़तरे के लक्षण नहीं मिले। दो दिन बाद फिर देखें। तबीयत बिगड़े तो तुरंत पीएचसी।",
             "No danger signs for now. Check again in two days. If it gets worse, go to the PHC at once.")
GREEN_RECHECK = Line("अब ठीक है। आगे दोबारा देखने की ज़रूरत नहीं।", "Fine now. No more rechecks needed.")
NOTHING_DUE = Line("आज कोई काम बाकी नहीं है।", "Nothing is due today.")
NO_APPOINTMENT = Line("इनका कोई अपॉइंटमेंट नहीं मिला।", "No appointment found for this person.")
APPOINTMENT_KEPT = Line("ठीक है, अपॉइंटमेंट वैसा ही है।", "OK, the appointment stays as it is.")
WHICH_TIME = Line("कौन सा समय? फिर से बोलिए।", "Which time? Please say it again.")
ANM_ADDED = Line("एएनएम को बताने की लिस्ट में जोड़ दिया।", "Added to the list for the ANM.")
CHECK_TIME = Line("आज का टाइम देखूं?", "Shall I find a time today?")
RECHECK_BP = Line("बीपी कितना है?", "What is the BP?")
RECHECK_SICK = Line("क्या अब भी बुखार या कोई ख़तरे का लक्षण है?", "Is there still fever or any danger sign?")

QUESTIONS = {
    "danger_general": Line("खून आना, झटके, तेज़ सिर दर्द या धुंधला दिखना, इनमें से कुछ है?",
                           "Any bleeding, fits, severe headache or blurred vision?"),
    "feeding": Line("बच्चा दूध या खाना ले रहा है?", "Is the child taking milk or food?"),
    "breathing": Line("सांस तेज़ चल रही है?", "Is the breathing fast?"),
    "fits_sleepy": Line("झटके आए, या बच्चा बहुत सुस्त है?", "Any fits, or is the child very sleepy?"),
    "duration": Line("कितने दिन से है?", "For how many days?"),
}


def num(n) -> str:
    return NUM_HI.get(n, str(n)) if isinstance(n, int) else str(n)


def _join_en(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


# --- people and fields ---------------------------------------------------------

def name_place(p: dict) -> str:
    v = village_hi(p)
    return f"{display_name(p)}, {v}" if v else display_name(p)


def name_place_en(p: dict) -> str:
    return f"{p['name']}, {p['village']}" if p.get("village") else p["name"]


def _parent(p: dict) -> bool:
    return p.get("group") == "child" and p.get("relation") in ("maa", "pita") and bool(p.get("relative"))


def who(p: dict) -> str:
    """For a read-back: a child is named with the parent, so "Mohan ka beta" visibly becomes Golu."""
    if not _parent(p):
        return name_place(p)
    child = "का बेटा" if p.get("sex") == "m" else "की बेटी"
    return f"{display_name(p)}, {p['relative_hi']} {child}, {village_hi(p)}"


def who_en(p: dict) -> str:
    if not _parent(p):
        return name_place_en(p)
    child = "son" if p.get("sex") == "m" else "daughter"
    return f"{p['name']}, {child} of {p['relative']}, {p['village']}"


def age_en(dob: str, today: date) -> str:
    born = date.fromisoformat(dob)
    months = (today.year - born.year) * 12 + today.month - born.month - (today.day < born.day)
    if months < 3:
        weeks = (today - born).days // 7
        return f"{weeks} weeks old"
    if months < 24:
        return f"{months} months old"
    return f"{months // 12} years old"


def person_note_en(p: dict, today: date) -> str:
    """Where the app's details come from: her list of people, not the sentence she said."""
    parts = ["New person, added today" if p.get("added") else "Found in the ASHA's list"]
    if p.get("village"):
        parts.append(p["village"])
    if p.get("relation") in RELATION_EN and p.get("relative"):
        parts.append(f"{RELATION_EN[p['relation']]} {p['relative']}")
    group = p.get("group")
    if group == "pregnant":
        parts.append(f"pregnant, {ordinal_en(p['month'])} month" if p.get("month") else "pregnant")
    elif group == "child":
        parts.append(f"child, {age_en(p['dob'], today)}" if p.get("dob") else "child under 5")
    return " · ".join(parts)


def ask_about(p: dict) -> Line:
    return Line(f"{display_name(p)} के बारे में क्या देखा? बोलिए।", f"What did you find for {p['name']}? Tell me.")


def pick_person(cands: list[dict]) -> Line:
    first = cands[0]
    same = display_name(first).split()[0]
    village = village_hi(first)
    same_village = all(village_hi(p) == village for p in cands)
    hi_opts, en_opts = [], []
    for p in cands[:3]:
        rel = p.get("relation", "")
        if rel in RELATION_HI:
            hi_opts.append(f"{display_name(p)}, {RELATION_HI[rel]} {p.get('relative_hi', '')}".strip())
            en_opts.append(f"{p['name']}, {RELATION_EN[rel]} {p.get('relative', '')}".strip())
        else:
            hi_opts.append(display_name(p))
            en_opts.append(p["name"])
    where_hi = f"{village} में " if same_village else ""
    where_en = f" in {first['village']}" if same_village else ""
    hi = f"{where_hi}{num(len(cands))} {same} हैं। " + ", या ".join(hi_opts) + "?"
    en_ = f"There are {len(cands)} {first['name'].split()[0]}s{where_en}. " + ", or ".join(en_opts) + "?"
    return Line(hi, en_)


def not_found(name: str) -> Line:
    return Line(f"{name} आपकी सूची में नहीं हैं। नया नाम जोड़ूं?",
                f"{latin_name(name)} is not in your list. Add as a new person?")


def added(name: str) -> Line:
    return Line(f"{name} को सूची में जोड़ दिया। अब बताइए क्या देखा।",
                f"Added {latin_name(name)} to the list. Now tell me what you found.")


def doubtful(item: dict) -> Line:
    heard = item.get("heard", "")
    field = item["field"]
    label_hi = {"bp": "बीपी", "month": "महीना", "weight": "वज़न"}.get(field, "")
    label_en = {"bp": "BP", "month": "month", "weight": "weight"}.get(field, field)
    return Line(f"{label_hi} {heard.replace(' by ', ' बाय ')} सुना। {label_hi} फिर से बोलिए।",
                f"I heard {label_en} {heard}. That doesn't look right. Please say the {label_en} again.")


def field_parts(p: dict | None, f: dict) -> list[str]:
    parts = []
    if f.get("month"):
        parts.append(f"{ORDINAL_MONTH_HI.get(f['month'], f['month'])} महीना")
    if f.get("bp"):
        parts.append(f"बीपी {f['bp']['sys']} बाय {f['bp']['dia']}")
    if f.get("weight"):
        parts.append(f"वज़न {f['weight']} किलो")
    days = f.get("days")
    for i, s in enumerate(f.get("symptoms", [])):
        word = SYMPTOM_HI.get(s, s)
        parts.append(f"{num(days)} दिन से {word}" if i == 0 and days else word)
    for m, status in f.get("medicines", {}).items():
        word = MEDICINE_HI.get(m, m)
        parts.append(f"{word} चाहिए" if status == "needed" else f"{word} दी")
    for v in f.get("vaccines", []):
        parts.append(f"{VACCINE_NAMES_HI.get(v, v)} का टीका लगा")
    return parts


def field_parts_en(f: dict) -> list[str]:
    parts = []
    if f.get("month"):
        parts.append(f"{ordinal_en(f['month'])} month")
    if f.get("bp"):
        parts.append(f"BP {f['bp']['sys']}/{f['bp']['dia']}")
    if f.get("weight"):
        parts.append(f"Weight {f['weight']} kg")
    days = f.get("days")
    for i, s in enumerate(f.get("symptoms", [])):
        word = _cap(SYMPTOM_EN.get(s, s))
        parts.append(f"{word} for {days} day{'s' if days != 1 else ''}" if i == 0 and days else word)
    for m, status in f.get("medicines", {}).items():
        word = _cap(MEDICINE_EN.get(m, m))
        parts.append(f"{word} needed" if status == "needed" else f"{word} given")
    for v in f.get("vaccines", []):
        parts.append(f"{VACCINE_NAMES_EN.get(v, v)} vaccine given")
    return parts


def readback(p: dict, f: dict) -> Line:
    hi = "। ".join([who(p)] + field_parts(p, f)) + "। सही है?"
    en_ = ". ".join([who_en(p)] + field_parts_en(f)) + ". Is that right?"
    return Line(hi, en_)


def correction(f: dict) -> Line:
    hi_parts, en_parts = field_parts(None, f), field_parts_en(f)
    if not hi_parts:
        return Line("सही है?", "Is that right?")
    return Line("। ".join(hi_parts) + "। सही है?", ". ".join(en_parts) + ". Is that right?")


# --- results -------------------------------------------------------------------

def reasons_text(reasons: list[str], fields: dict | None = None) -> str:
    out = []
    for r in reasons:
        if r.startswith("long:"):
            sym = r.split(":", 1)[1]
            days = (fields or {}).get("days")
            out.append(f"{num(days)} दिन से {SYMPTOM_HI.get(sym, sym)} है" if days else f"{SYMPTOM_HI.get(sym, sym)} है")
        else:
            out.append(REASON_HI.get(r, r))
    if len(out) > 1:
        return ", ".join(out[:-1]) + " और " + out[-1]
    return out[0] if out else ""


def reasons_en(reasons: list[str], fields: dict | None = None) -> str:
    out = []
    for r in reasons:
        if r.startswith("long:"):
            sym = r.split(":", 1)[1]
            days = (fields or {}).get("days")
            out.append(f"{SYMPTOM_EN.get(sym, sym)} for {days} days" if days else SYMPTOM_EN.get(sym, sym))
        else:
            out.append(REASON_EN.get(r, r))
    return _join_en(out)


def result(level: str, reasons: list[str], fields: dict) -> Line:
    why, why_en = reasons_text(reasons, fields), _cap(reasons_en(reasons, fields))
    if level == "red":
        return Line(f"ध्यान दें। {why}। आज ही पीएचसी ले जाना ज़रूरी है।", f"Attention. {why_en}. Must go to the PHC today.")
    if level == "yellow":
        return Line(f"{why}। कल पीएचसी में दिखाएं।", f"{why_en}. Show at the PHC tomorrow.")
    return GREEN


# --- time ----------------------------------------------------------------------

def clock(dt: datetime) -> str:
    h, m = dt.hour, dt.minute
    h12 = h % 12 or 12
    if m == 0:
        t = f"{h12} बजे"
    elif m == 30:
        t = {1: "डेढ़ बजे", 2: "ढाई बजे"}.get(h12, f"साढ़े {h12} बजे")
    elif m == 15:
        t = f"सवा {h12} बजे"
    elif m == 45:
        t = f"पौने {(h12 % 12) + 1} बजे"
    else:
        t = f"{h12}:{m:02d} बजे"
    period = "सुबह" if h < 12 else "दोपहर" if h < 16 else "शाम" if h < 20 else "रात"
    return f"{period} {t}"


def clock_en(dt: datetime) -> str:
    h12 = dt.hour % 12 or 12
    ampm = "am" if dt.hour < 12 else "pm"
    return f"{h12} {ampm}" if dt.minute == 0 else f"{h12}:{dt.minute:02d} {ampm}"


def day_word(d: date, today: date) -> str:
    delta = (d - today).days
    return {0: "आज", 1: "कल", -1: "कल"}.get(delta, d.strftime("%d/%m"))


def day_word_en(d: date, today: date) -> str:
    delta = (d - today).days
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(delta, d.strftime("%d %b"))


def when(dt: datetime, today: date) -> str:
    return f"{day_word(dt.date(), today)} {clock(dt)}"


def when_en(dt: datetime, today: date) -> str:
    return f"{day_word_en(dt.date(), today)} at {clock_en(dt)}"


def _times(slots: list[datetime]) -> str:
    """'दोपहर 3 बजे या साढ़े 3 बजे': the period word is said once when it does not change."""
    out, last = [], None
    for s in slots:
        period, t = clock(s).split(" ", 1)
        out.append(t if period == last else f"{period} {t}")
        last = period
    return " या ".join(out)


def _times_en(slots: list[datetime]) -> str:
    return " or ".join(clock_en(s) for s in slots)


def offer(phc_hi: str, slots: list[datetime], today: date, phc_en: str = "") -> Line:
    day = day_word(slots[0].date(), today)
    return Line(f"{phc_hi} में {day} {_times(slots)}। कौन सा बुक करूं?",
                f"{phc_en} {day_word_en(slots[0].date(), today)}: {_times_en(slots)}. Which one should I book?")


def offer_again(slots: list[datetime], today: date) -> Line:
    return Line(f"कौन सा समय? {_times(slots)}?", f"Which time? {_times_en(slots)}?")


def booked(p: dict, appt_time: datetime, token: int, phc_hi: str, today: date, ask_transport: bool,
           phc_en: str = "") -> Line:
    hi = f"टोकन {token}। {display_name(p)}, {when(appt_time, today)}, {phc_hi}।"
    en_ = f"Token {token}. {p['name']}, {when_en(appt_time, today)}, {phc_en}."
    if ask_transport:
        return Line(hi + " गाड़ी चाहिए?", en_ + " Do you need a vehicle?")
    return Line(hi + " पर्ची तैयार है।", en_ + " The slip is ready.")


def emergency(token: int, phc_hi: str, call: bool, phc_en: str = "") -> Line:
    hi = f"{phc_hi} अभी बंद है। इमरजेंसी टोकन {token}, अभी के लिए।"
    en_ = f"{phc_en} is closed now. Emergency token {token}, for right now."
    if call:
        return Line(hi + " 108 का बटन दबाइए और तुरंत ले जाइए।", en_ + " Press 108 and go at once.")
    return Line(hi + " तुरंत ले जाइए।", en_ + " Go at once.")


# --- rechecks ------------------------------------------------------------------

def went_question(p: dict) -> Line:
    verb = "गया था" if p.get("sex") == "m" else "गई थी"
    return Line(f"{display_name(p)} कल पीएचसी {verb}?", f"Did {p['name']} go to the PHC yesterday?")


def tablets_question(p: dict) -> Line:
    if p.get("sex") == "m":
        return Line("दवा रोज़ ले रहा है?", "Is he taking his medicine daily?")
    return Line("गोली रोज़ ले रही है?", "Is she taking her tablets daily?")


def bp_confirm(bp: dict) -> Line:
    return Line(f"बीपी {bp['sys']} बाय {bp['dia']}। सही है?", f"BP {bp['sys']}/{bp['dia']}. Is that right?")


def recheck_red(reasons: list[str]) -> Line:
    return Line(f"{reasons_text(reasons)}। {ANM_ADDED} {CHECK_TIME}",
                f"{_cap(reasons_en(reasons))}. {ANM_ADDED.en} {CHECK_TIME.en}")


recheck_yellow = recheck_red


# --- moving and cancelling -------------------------------------------------------

def moved(p: dict, dt: datetime, token: int, today: date) -> Line:
    return Line(f"{display_name(p)} का अपॉइंटमेंट अब {when(dt, today)}। टोकन {token}।",
                f"{p['name']}'s appointment is now {when_en(dt, today)}. Token {token}.")


def cancel_confirm(p: dict, dt: datetime, today: date) -> Line:
    return Line(f"{display_name(p)} का {when(dt, today)} का अपॉइंटमेंट कैंसल करूं?",
                f"Cancel {p['name']}'s appointment {when_en(dt, today)}?")


def cancelled(p: dict) -> Line:
    return Line(f"{display_name(p)} का अपॉइंटमेंट कैंसल कर दिया।", f"{p['name']}'s appointment is cancelled.")


def slot_taken(dt: datetime) -> Line:
    return Line(f"{clock(dt)} खाली नहीं है। कोई और समय बोलिए।", f"{clock_en(dt)} is not free. Say another time.")


# --- due list and summary ----------------------------------------------------------

def due_list(items: list[dict], today: date) -> Line:
    if not items:
        return NOTHING_DUE
    first, rest = items[0], items[1:]
    hi = f"आज {num(len(items))} काम हैं। पहले {first['line']}।"
    en_ = f"{len(items)} tasks today. First, {first['line_en']}."
    if rest:
        hi += " फिर " + ", ".join(i["short"] for i in rest) + "।"
        en_ += " Then " + _join_en([i["name"] for i in rest]) + "."
    if first.get("can_start"):
        hi += f" {first['short']} से शुरू करें?"
        en_ += f" Start with {first['name']}?"
    return Line(hi, en_)


def summary(s: dict) -> Line:
    verb = "हुआ" if s["visits"] == 1 else "हुए"
    hi = f"आज {num(s['visits'])} विज़िट {verb}। {num(s['referrals'])} को पीएचसी भेजा।"
    en_ = f"{s['visits']} visit{'s' if s['visits'] != 1 else ''} today. {s['referrals']} sent to the PHC."
    if s["anm"]:
        hi += " एएनएम को बताएं: " + ", ".join(a["name_hi"] for a in s["anm"]) + "।"
        en_ += " Tell the ANM about: " + _join_en([a["name"] for a in s["anm"]]) + "."
    else:
        hi += " एएनएम को बताने के लिए कोई नहीं।"
        en_ += " Nobody to report to the ANM."
    return Line(hi, en_)
