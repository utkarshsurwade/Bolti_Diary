"""Every line the app speaks, written in Devanagari.

Hindi voices (Bulbul and the phones' own) read romanised Hindi badly, so the
spoken text is always Devanagari. Numbers stay as digits, which every voice reads.
"""

from __future__ import annotations

from datetime import date, datetime

from .people import VACCINE_NAMES_HI, display_name, village_hi

NUM_HI = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पांच", 6: "छह", 7: "सात", 8: "आठ", 9: "नौ", 10: "दस"}
ORDINAL_MONTH_HI = {1: "पहला", 2: "दूसरा", 3: "तीसरा", 4: "चौथा", 5: "पांचवां", 6: "छठा", 7: "सातवां",
                    8: "आठवां", 9: "नौवां"}

SYMPTOM_HI = {
    "fever": "बुखार", "cough": "खांसी", "swelling": "सूजन", "headache": "सिर दर्द",
    "blurred_vision": "धुंधला दिखना", "bleeding": "खून आना", "fits": "झटके", "breathing_fast": "तेज़ सांस",
    "sleepy": "बहुत सुस्ती", "loose_motions": "दस्त", "vomiting": "उल्टी",
    "not_feeding": "दूध या खाना नहीं ले रहा", "blood_in_stool": "दस्त में खून",
}
MEDICINE_HI = {"iron": "आयरन की गोली", "calcium": "कैल्शियम की गोली", "ors": "ओआरएस", "zinc": "ज़िंक की गोली",
               "paracetamol": "बुखार की गोली"}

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

# --- fixed lines (also recorded as clips) ------------------------------------
HOME = "नमस्ते दीदी। माइक दबाकर विज़िट के बारे में बोलिए।"
UNCLEAR = "आवाज़ साफ़ नहीं आई, फिर से बोलिए।"
EXAMPLE = "ऐसे बोलिए: सुनीता देवी, सातवां महीना, बीपी 140 बाय 90।"
ASK_NAME = "किसका विज़िट है? नाम बोलिए।"
ASK_GROUP = "ये गर्भवती महिला हैं, पांच साल से छोटा बच्चा, या कोई और?"
YES_OR_NO = "हां या नहीं बोलिए।"
WHAT_IS_WRONG = "क्या ग़लत है? सही बात बोलिए।"
DISCARDED = "ठीक है, नहीं लिखा।"
SAVED = "विज़िट लिख लिया।"
TRANSPORT_ASK = "गाड़ी चाहिए?"
TRANSPORT_102 = "102 का बटन दबाइए। पर्ची पर गाड़ी लिख दी।"
TRANSPORT_NOTED = "पर्ची पर 102 गाड़ी लिख दी।"
SLIP_READY = "ठीक है। पर्ची तैयार है।"
BOOKING_SKIPPED = "बुकिंग नहीं की। विज़िट लिख लिया है।"
GREEN = "अभी ख़तरे के लक्षण नहीं मिले। दो दिन बाद फिर देखें। तबीयत बिगड़े तो तुरंत पीएचसी।"
GREEN_RECHECK = "अब ठीक है। आगे दोबारा देखने की ज़रूरत नहीं।"
NOTHING_DUE = "आज कोई काम बाकी नहीं है।"
NO_APPOINTMENT = "इनका कोई अपॉइंटमेंट नहीं मिला।"
APPOINTMENT_KEPT = "ठीक है, अपॉइंटमेंट वैसा ही है।"
WHICH_TIME = "कौन सा समय? फिर से बोलिए।"
ANM_ADDED = "एएनएम को बताने की लिस्ट में जोड़ दिया।"
CHECK_TIME = "आज का टाइम देखूं?"
RECHECK_BP = "बीपी कितना है?"
RECHECK_SICK = "क्या अब भी बुखार या कोई ख़तरे का लक्षण है?"

QUESTIONS = {
    "danger_general": "खून आना, झटके, तेज़ सिर दर्द या धुंधला दिखना, इनमें से कुछ है?",
    "feeding": "बच्चा दूध या खाना ले रहा है?",
    "breathing": "सांस तेज़ चल रही है?",
    "fits_sleepy": "झटके आए, या बच्चा बहुत सुस्त है?",
    "duration": "कितने दिन से है?",
}


def num(n) -> str:
    return NUM_HI.get(n, str(n)) if isinstance(n, int) else str(n)


def name_place(p: dict) -> str:
    v = village_hi(p)
    return f"{display_name(p)}, {v}" if v else display_name(p)


def ask_about(p: dict) -> str:
    return f"{display_name(p)} के बारे में क्या देखा? बोलिए।"


def pick_person(cands: list[dict]) -> str:
    first = cands[0]
    same = display_name(first).split()[0]
    village = village_hi(first)
    options = []
    for p in cands[:3]:
        rel = {"pati": "पति", "maa": "मां", "pita": "पिता"}.get(p.get("relation", ""), "")
        options.append(f"{display_name(p)}, {rel} {p.get('relative_hi', '')}".strip(", ") if rel else display_name(p))
    count = num(len(cands))
    where = f"{village} में " if all(village_hi(p) == village for p in cands) else ""
    return f"{where}{count} {same} हैं। " + ", या ".join(options) + "?"


def not_found(name: str) -> str:
    return f"{name} आपकी सूची में नहीं हैं। नया नाम जोड़ूं?"


def added(name: str) -> str:
    return f"{name} को सूची में जोड़ दिया। अब बताइए क्या देखा।"


def doubtful(item: dict) -> str:
    heard = item.get("heard", "").replace(" by ", " बाय ")
    label = {"bp": "बीपी", "month": "महीना", "weight": "वज़न"}.get(item["field"], "")
    return f"{label} {heard} सुना। {label} फिर से बोलिए।"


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
        if i == 0 and days:
            parts.append(f"{num(days)} दिन से {word}")
        else:
            parts.append(word)
    for m, status in f.get("medicines", {}).items():
        word = MEDICINE_HI.get(m, m)
        parts.append(f"{word} चाहिए" if status == "needed" else f"{word} दी")
    for v in f.get("vaccines", []):
        parts.append(f"{VACCINE_NAMES_HI.get(v, v)} का टीका लगा")
    return parts


def readback(p: dict, f: dict) -> str:
    parts = [name_place(p)] + field_parts(p, f)
    return "। ".join(parts) + "। सही है?"


def correction(f: dict) -> str:
    parts = field_parts(None, f)
    return ("। ".join(parts) + "। सही है?") if parts else "सही है?"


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


def result(level: str, reasons: list[str], fields: dict) -> str:
    why = reasons_text(reasons, fields)
    if level == "red":
        return f"ध्यान दें। {why}। आज ही पीएचसी ले जाना ज़रूरी है।"
    if level == "yellow":
        return f"{why}। कल पीएचसी में दिखाएं।"
    return GREEN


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


def day_word(d: date, today: date) -> str:
    delta = (d - today).days
    return {0: "आज", 1: "कल", -1: "कल"}.get(delta, d.strftime("%d/%m"))


def when(dt: datetime, today: date) -> str:
    return f"{day_word(dt.date(), today)} {clock(dt)}"


def _times(slots: list[datetime]) -> str:
    """'दोपहर 3 बजे या साढ़े 3 बजे': the period word is said once when it does not change."""
    out, last = [], None
    for s in slots:
        period, t = clock(s).split(" ", 1)
        out.append(t if period == last else f"{period} {t}")
        last = period
    return " या ".join(out)


def offer(phc_hi: str, slots: list[datetime], today: date) -> str:
    day = day_word(slots[0].date(), today)
    return f"{phc_hi} में {day} {_times(slots)}। कौन सा बुक करूं?"


def offer_again(slots: list[datetime], today: date) -> str:
    return f"कौन सा समय? {_times(slots)}?"


def booked(p: dict, appt_time: datetime, token: int, phc_hi: str, today: date, ask_transport: bool) -> str:
    line = f"टोकन {token}। {display_name(p)}, {when(appt_time, today)}, {phc_hi}।"
    return line + (" गाड़ी चाहिए?" if ask_transport else " पर्ची तैयार है।")


def emergency(token: int, phc_hi: str, call: bool) -> str:
    line = f"{phc_hi} अभी बंद है। इमरजेंसी टोकन {token}, अभी के लिए।"
    return line + (" 108 का बटन दबाइए और तुरंत ले जाइए।" if call else " तुरंत ले जाइए।")


def went_question(p: dict) -> str:
    verb = "गया था" if p.get("sex") == "m" else "गई थी"
    return f"{display_name(p)} कल पीएचसी {verb}?"


def tablets_question(p: dict) -> str:
    return "गोली रोज़ ले रही है?" if p.get("sex") != "m" else "दवा रोज़ ले रहा है?"


def bp_confirm(bp: dict) -> str:
    return f"बीपी {bp['sys']} बाय {bp['dia']}। सही है?"


def recheck_red(reasons: list[str]) -> str:
    return f"{reasons_text(reasons)}। {ANM_ADDED} {CHECK_TIME}"


def recheck_yellow(reasons: list[str]) -> str:
    return f"{reasons_text(reasons)}। {ANM_ADDED} {CHECK_TIME}"


def moved(p: dict, dt: datetime, token: int, today: date) -> str:
    return f"{display_name(p)} का अपॉइंटमेंट अब {when(dt, today)}। टोकन {token}।"


def cancel_confirm(p: dict, dt: datetime, today: date) -> str:
    return f"{display_name(p)} का {when(dt, today)} का अपॉइंटमेंट कैंसल करूं?"


def cancelled(p: dict) -> str:
    return f"{display_name(p)} का अपॉइंटमेंट कैंसल कर दिया।"


def slot_taken(dt: datetime) -> str:
    return f"{clock(dt)} खाली नहीं है। कोई और समय बोलिए।"


def due_list(items: list[dict], today: date) -> str:
    if not items:
        return NOTHING_DUE
    head = f"आज {num(len(items))} काम हैं।"
    first = items[0]
    rest = items[1:]
    out = f"{head} पहले {first['line']}।"
    if rest:
        out += " फिर " + ", ".join(i["short"] for i in rest) + "।"
    if first.get("can_start"):
        out += f" {first['short']} से शुरू करें?"
    return out


def summary(s: dict) -> str:
    verb = "हुआ" if s["visits"] == 1 else "हुए"
    line = f"आज {num(s['visits'])} विज़िट {verb}। {num(s['referrals'])} को पीएचसी भेजा।"
    if s["anm"]:
        names = ", ".join(a["name_hi"] for a in s["anm"])
        line += f" एएनएम को बताएं: {names}।"
    else:
        line += " एएनएम को बताने के लिए कोई नहीं।"
    return line
