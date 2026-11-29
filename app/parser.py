"""Turn spoken Hindi or Hinglish into structured fields.

Chrome's Hindi recognition returns Devanagari ("बीपी 140 बाय 90"), while typing
and demo mode are usually Latin ("BP 140 by 90"). Both are reduced to the same
"skeleton" form, a rough phonetic key, so one word list covers both scripts and
the common spelling variants (soojan / sujan / सूजन).

The parser never invents a value. Anything it cannot read is left out, and a
value outside its sane range is reported as doubtful so it can be asked again.
"""

from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# Devanagari to Latin
# ---------------------------------------------------------------------------

_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "ळ": "l",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}
_NUKTA_FORMS = {"क": "k", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f", "य": "y"}
_NUKTA, _VIRAMA = "़", "्"
_NASALS = {"ं": "n", "ँ": "n"}  # anusvara, chandrabindu
_VISARGA = "ः"
_DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _is_deva_sign(ch: str) -> bool:
    return ch in _MATRAS or ch in _NASALS or ch in (_VIRAMA, _NUKTA, _VISARGA)


def deva_to_latin(text: str) -> str:
    """Rough transliteration, with the inherent 'a' dropped at the end of a word."""
    text = unicodedata.normalize("NFD", text).translate(_DEVA_DIGITS)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in _CONSONANTS:
            base = _CONSONANTS[ch]
            i += 1
            if i < n and text[i] == _NUKTA:
                base = _NUKTA_FORMS.get(ch, base)
                i += 1
            nxt = text[i] if i < n else ""
            if nxt in _MATRAS:
                out.append(base + _MATRAS[nxt])
                i += 1
            elif nxt == _VIRAMA:
                out.append(base)
                i += 1
            elif nxt and (nxt in _CONSONANTS or nxt in _VOWELS or _is_deva_sign(nxt)):
                out.append(base + "a")
            else:  # end of word: schwa deletion
                out.append(base)
        elif ch in _VOWELS:
            out.append(_VOWELS[ch])
            i += 1
        elif ch in _MATRAS:
            out.append(_MATRAS[ch])
            i += 1
        elif ch in _NASALS:
            out.append(_NASALS[ch])
            i += 1
        elif ch == _VISARGA:
            out.append("h")
            i += 1
        elif ch in "।॥":
            out.append(".")
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


# ---------------------------------------------------------------------------
# Skeletons and tokens
# ---------------------------------------------------------------------------

def skeleton(word: str) -> str:
    """A phonetic key: spelling variants of one word map to the same key."""
    w = deva_to_latin(word).lower()
    if not w or w.isdigit():
        return w
    w = w.replace("ee", "i").replace("oo", "u")
    w = re.sub(r"(.)\1+", r"\1", w)
    for a, b in (("chh", "ch"), ("ph", "f"), ("w", "v"), ("z", "j"), ("q", "k"), ("ck", "k"), ("x", "ks")):
        w = w.replace(a, b)
    w = w[0] + w[1:].replace("a", "")
    w = re.sub(r"(.)\1+", r"\1", w)
    return w


def _split(text: str) -> list[str]:
    text = deva_to_latin(text).lower()
    text = re.sub(r"(\d)\s*/\s*(\d)", r"\1 by \2", text)
    text = re.sub(r"(\d+)\.(\d+)", r"\1_\2", text)  # keep 52.5 together
    return [t.replace("_", ".") for t in re.findall(r"[a-z0-9_]+", text)]


class Tokens:
    """The words of an utterance, as Latin text and as skeletons."""

    def __init__(self, text: str):
        self.text = text
        self.words = _split(text)
        self.skel = [skeleton(w) for w in self.words]
        _numbers_to_digits(self)

    def __len__(self) -> int:
        return len(self.skel)

    def find(self, phrase: tuple[str, ...], start: int = 0) -> int:
        """Index of the first occurrence of a skeleton phrase, or -1."""
        k = len(phrase)
        for i in range(start, len(self.skel) - k + 1):
            if tuple(self.skel[i:i + k]) == phrase:
                return i
        return -1

    def has_any(self, phrases) -> bool:
        return any(self.find(p) >= 0 for p in phrases)

    def number_at(self, i: int):
        if 0 <= i < len(self.skel):
            m = re.fullmatch(r"\d+(?:\.\d+)?", self.skel[i])
            if m:
                v = float(self.skel[i])
                return int(v) if v.is_integer() else v
        return None


def phrases(*items: str) -> list[tuple[str, ...]]:
    """Skeleton phrases from words written in either script."""
    return [tuple(skeleton(w) for w in _split(item)) for item in items]


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------

_UNITS_HI = {
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chhah": 6, "chah": 6, "chheh": 6, "saat": 7, "sat": 7, "aath": 8, "aat": 8,
    "nau": 9, "nao": 9, "das": 10, "dus": 10, "gyarah": 11, "gyaarah": 11, "barah": 12, "baarah": 12,
    "terah": 13, "chaudah": 14, "pandrah": 15, "pandraah": 15, "solah": 16, "satrah": 17,
    "atharah": 18, "unnis": 19, "unees": 19, "bees": 20, "bis": 20, "pachchis": 25, "pachis": 25,
    "tees": 30, "tis": 30, "paintis": 35, "chalis": 40, "chaalis": 40, "chalees": 40,
    "pachas": 50, "pachaas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90, "nabbey": 90,
    "sau": 100, "dedh": 1.5, "dhai": 2.5, "dhaai": 2.5,
}
_UNITS_EN = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
_NUMBER_WORDS: dict[str, float] = {}
for _w, _v in list(_UNITS_HI.items()) + list(_UNITS_EN.items()):
    _NUMBER_WORDS[skeleton(_w)] = _v
for _w, _v in {"एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6,
               "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14,
               "पंद्रह": 15, "सोलह": 16, "बीस": 20, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60,
               "सत्तर": 70, "अस्सी": 80, "नब्बे": 90, "सौ": 100, "डेढ़": 1.5, "ढाई": 2.5}.items():
    _NUMBER_WORDS[skeleton(_w)] = _v

# Words that are also ordinary Hindi words ("kar do", "ke saath", "sat"): only read
# as numbers when a unit follows or "sau" precedes.
_AMBIGUOUS = {skeleton(w) for w in ("do", "saath", "sat", "tin", "nau", "char", "ek")}
_UNIT_WORDS = {skeleton(w) for w in (
    "din", "dino", "dinon", "baje", "baj", "mahina", "mahine", "mahena", "month", "months", "hafte",
    "hafta", "saal", "kilo", "kg", "by", "bay", "bai", "sau", "ghante", "number", "ka", "ki", "ke",
    "दिन", "बजे", "महीना", "महीने", "हफ्ते", "साल", "किलो", "बाय",
)}
_VACCINE_PREFIX = {skeleton(w) for w in ("penta", "opv", "rota", "pcv", "ipv", "dpt")}


def _numbers_to_digits(tok: Tokens) -> None:
    out_w: list[str] = []
    out_s: list[str] = []
    i = 0
    s = tok.skel
    while i < len(s):
        word = s[i]
        val = _NUMBER_WORDS.get(word)
        if val is None:
            out_w.append(tok.words[i])
            out_s.append(word)
            i += 1
            continue
        nxt = s[i + 1] if i + 1 < len(s) else ""
        prev = out_s[-1] if out_s else ""
        hundred = _NUMBER_WORDS.get(nxt) == 100
        time_prefix = prev in _HALF or prev in _QUARTER_PAST or prev in _QUARTER_TO
        if word in _AMBIGUOUS and not (nxt in _UNIT_WORDS or hundred or prev in _VACCINE_PREFIX
                                       or nxt in _NUMBER_WORDS or time_prefix or len(s) == 1):
            out_w.append(tok.words[i])
            out_s.append(word)
            i += 1
            continue
        # "ek sau chaalis" -> 140, "dedh sau" -> 150
        if hundred:
            total = val * 100
            i += 2
            if i < len(s) and s[i] in _NUMBER_WORDS and _NUMBER_WORDS[s[i]] < 100:
                total += _NUMBER_WORDS[s[i]]
                i += 1
            elif i < len(s) and s[i].isdigit() and int(s[i]) < 100:
                total += int(s[i])
                i += 1
            val = total
        elif val == 100 and i + 1 < len(s) and s[i + 1].isdigit():
            val = 100 + int(s[i + 1])
            i += 2
        else:
            i += 1
        text = str(int(val)) if float(val).is_integer() else str(val)
        out_w.append(text)
        out_s.append(text)
    tok.words, tok.skel = out_w, out_s


# ---------------------------------------------------------------------------
# Word lists
# ---------------------------------------------------------------------------

YES = phrases("haan", "ha", "han", "haa", "haanji", "haan ji", "ji haan", "ji", "sahi", "sahi hai", "theek",
              "thik", "theek hai", "ok", "okay", "yes", "bilkul", "zaroor", "jee", "kar do", "karo",
              "हां", "हाँ", "हा", "जी", "जी हां", "सही", "सही है", "ठीक", "ठीक है", "बिल्कुल", "ओके", "हम्म")
NO = phrases("nahi", "nahin", "nai", "na", "no", "galat", "mat", "नहीं", "नही", "ना", "गलत", "ग़लत", "मत")
DONT_KNOW = phrases("pata nahi", "pata nahin", "nahi pata", "maloom nahi", "malum nahi", "nahi maloom", "pta nahi",
                    "पता नहीं", "नहीं पता", "मालूम नहीं", "नहीं मालूम")
DISCARD = phrases("rehne do", "rahne do", "rehne dijiye", "rahne dijiye", "rehne dein", "chhodo", "chhod do",
                  "chhod dijiye", "jaane do", "mat likho", "cancel karo visit",
                  "रहने दो", "रहने दीजिए", "रहने दें", "छोड़ो", "छोड़ दो", "छोड़ दीजिए", "जाने दो", "मत लिखो")
NEGATION = phrases("nahi", "nahin", "nai", "na", "no", "koi nahi", "नहीं", "नही", "ना")

SYMPTOMS: dict[str, list[tuple[str, ...]]] = {
    "fever": phrases("bukhar", "bukhaar", "bukar", "taap", "fever", "बुखार", "ताप", "बुख़ार"),
    "cough": phrases("khansi", "khaansi", "cough", "खांसी", "खाँसी"),
    "swelling": phrases("soojan", "sujan", "sujun", "swelling", "sooje", "sooja", "sooj gaye", "sooj gaya",
                        "सूजन", "सुजन", "सूजे", "सूजा", "सूज गए", "सूज गया"),
    "headache": phrases("sir dard", "sirdard", "sar dard", "sardard", "sir mein dard", "headache",
                        "सिर दर्द", "सिरदर्द", "सर दर्द", "सिर में दर्द"),
    "blurred_vision": phrases("dhundhla", "dhundla", "dhundhala", "blurred", "dikhai nahi", "aankh",
                              "धुंधला", "धुँधला", "आंख", "आँख"),
    "bleeding": phrases("khoon", "khun", "bleeding", "khoon aa", "खून", "ख़ून", "रक्तस्राव", "ब्लीडिंग"),
    "fits": phrases("jhatke", "jhatka", "daura", "dora", "fits", "fit", "convulsion", "झटके", "झटका", "दौरा"),
    "breathing_fast": phrases("saans tez", "tez saans", "saans phool", "saans ki dikkat", "saans lene",
                              "breathing", "सांस तेज", "तेज सांस", "सांस फूल", "सांस लेने", "साँस तेज़"),
    "sleepy": phrases("sust", "susti", "behosh", "bahut sota", "sleepy", "सुस्त", "बेहोश"),
    "loose_motions": phrases("dast", "loose motion", "loose motions", "patle dast", "दस्त", "लूज मोशन"),
    "vomiting": phrases("ulti", "ultee", "vomit", "vomiting", "उल्टी", "उलटी"),
    "not_feeding": phrases("doodh nahi", "khana nahi", "nahi pee", "doodh nahi le", "दूध नहीं", "खाना नहीं"),
}
# Symptoms whose phrase itself contains a negation word; never treated as negated.
_SELF_NEGATING = {"not_feeding"}
_STOOL = phrases("potty", "latrine", "shauch", "mal", "dast", "पॉटी", "लैट्रिन", "शौच", "दस्त")

MEDICINES: dict[str, list[tuple[str, ...]]] = {
    "iron": phrases("iron", "ayran", "aayran", "ifa", "iron ki goli", "आयरन", "आइरन", "आयरन की गोली"),
    "calcium": phrases("calcium", "kalsiyam", "कैल्शियम"),
    "ors": phrases("ors", "o r s", "ओआरएस"),
    "zinc": phrases("zinc", "jinc", "जिंक"),
    "paracetamol": phrases("paracetamol", "pcm", "bukhar ki goli", "पैरासिटामोल", "बुखार की गोली"),
}
_NEED = phrases("khatam", "chahiye", "nahi hai", "nahi bachi", "khatm", "ख़त्म", "खत्म", "चाहिए")
_GIVEN = phrases("di", "diya", "de di", "dee", "dia", "दी", "दिया", "दे दी")

VACCINES = {
    "penta": phrases("penta", "pentavalent", "पेंटा"),
    "opv": phrases("opv", "polio", "ओपीवी", "पोलियो"),
    "rota": phrases("rota", "रोटा"),
    "pcv": phrases("pcv", "पीसीवी"),
    "mr": phrases("mr", "measles", "khasra", "khasara", "खसरा", "एमआर"),
    "bcg": phrases("bcg", "बीसीजी"),
    "vitamin_a": phrases("vitamin a", "vitamin", "विटामिन"),
}
_VACCINE_WORD = phrases("teeka", "tika", "tikka", "vaccine", "injection", "टीका", "टिका", "टीके")
_GIVEN_VACCINE = phrases("laga", "lagaya", "lag gaya", "diya", "di", "लगा", "लगाया", "लग गया", "दिया")

_BP = phrases("bp", "bipi", "b p", "blood pressure", "बीपी", "बी पी", "ब्लड प्रेशर")
# "140 by 90", and the everyday Hindi "140 bata 90" (बटा, बटे: "over")
_BP_JOIN = {skeleton(w) for w in ("by", "bay", "bai", "baay", "over", "upon", "par", "aur", "bata", "bate",
                                  "बाय", "बाई", "बटा", "बटे")}
_UPPER = phrases("upar", "upper", "ऊपर")
_LOWER = phrases("neeche", "niche", "lower", "नीचे")
_BP_FILLER = {skeleton(w) for w in ("ka", "ki", "wala", "wali", "का", "की", "वाला", "वाली")}   # "upar ka 140", "neeche wala 90"


def _number_after(tok: "Tokens", i: int):
    """The number at position i, or just after one or two filler words there."""
    for _ in range(3):
        n = tok.number_at(i)
        if n is not None:
            return n
        if i >= len(tok.skel) or tok.skel[i] not in _BP_FILLER:
            return None
        i += 1
    return None
_MONTH = {skeleton(w) for w in ("mahina", "mahine", "maheena", "mahena", "month", "months",
                                "महीना", "महीने", "माह", "mah")}
_ORDINALS = {skeleton(w): v for w, v in {
    "pehla": 1, "pahla": 1, "doosra": 2, "dusra": 2, "teesra": 3, "tisra": 3, "chautha": 4,
    "paanchva": 5, "paanchvaan": 5, "panchvan": 5, "chhatha": 6, "chhatva": 6, "chhathvaan": 6,
    "saatva": 7, "saatvaan": 7, "satvan": 7, "saatvan": 7, "aathva": 8, "aathvaan": 8, "athvan": 8,
    "nauva": 9, "nauvaan": 9, "nauvan": 9, "first": 1, "second": 2, "third": 3, "fourth": 4,
    "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
    "पहला": 1, "दूसरा": 2, "तीसरा": 3, "चौथा": 4, "पांचवां": 5, "पाँचवाँ": 5, "छठा": 6, "छठवां": 6,
    "सातवां": 7, "सातवाँ": 7, "आठवां": 8, "आठवाँ": 8, "नौवां": 9, "नौवाँ": 9,
}.items()}
_WEIGHT = {skeleton(w) for w in ("kilo", "kg", "kilogram", "kilograms", "किलो", "केजी")}
_DAYS = {skeleton(w) for w in ("din", "dino", "dinon", "day", "days", "दिन", "दिनों")}
_WEEKS = {skeleton(w) for w in ("hafte", "hafta", "week", "weeks", "हफ्ते", "हफ़्ते", "हफ्ता")}
_SINCE_YESTERDAY = phrases("kal se", "कल से")
_SINCE_TODAY = phrases("aaj se", "आज से")

RANGES = {"sys": (70, 220), "dia": (40, 140), "month": (1, 9), "weight": (1, 150), "days": (0, 60)}
MIN_PULSE_PRESSURE = 15


# ---------------------------------------------------------------------------
# Field extraction
# ---------------------------------------------------------------------------

def _negated(tok: Tokens, start: int, length: int) -> bool:
    """A negation right before the phrase, or within two words after it."""
    before = range(max(0, start - 1), start)
    after = range(start + length, min(len(tok), start + length + 3))
    for j in list(before) + list(after):
        for neg in NEGATION:
            if tuple(tok.skel[j:j + len(neg)]) == neg:
                return True
    return False


def _find_all(tok: Tokens, phrase: tuple[str, ...]):
    i = tok.find(phrase)
    while i >= 0:
        yield i
        i = tok.find(phrase, i + 1)


def _symptoms(tok: Tokens, fields: dict) -> None:
    found: list[str] = []
    negated: list[str] = []
    for key, plist in SYMPTOMS.items():
        hit = None
        for p in plist:
            for i in _find_all(tok, p):
                if key in _SELF_NEGATING or not _negated(tok, i, len(p)):
                    hit = True
                    break
                hit = hit or False
            if hit:
                break
        if hit:
            found.append(key)
        elif hit is False:
            negated.append(key)
    # Blood near a stool word means blood in stool, not bleeding.
    if "bleeding" in found and tok.has_any(_STOOL):
        found.remove("bleeding")
        found.append("blood_in_stool")
    # A "fits" match on English "fit" inside "fit hai" (fine) is too risky to trust alone.
    if "fits" in found and tok.find(("fit",)) >= 0 and not tok.has_any(phrases("fits", "jhatke", "daura", "झटके", "दौरा")):
        found.remove("fits")
    if found:
        fields["symptoms"] = found
    if negated:
        fields["negated"] = negated


def _bp(tok: Tokens, fields: dict, doubtful: list) -> None:
    pairs = []
    s = tok.skel
    for i in range(len(s)):
        a = tok.number_at(i)
        if a is None:
            continue
        j = i + 1
        if j < len(s) and s[j] in _BP_JOIN:
            j += 1
        b = tok.number_at(j)
        if b is None:
            continue
        joined = j == i + 2
        near_bp = any(tok.find(p, max(0, i - 3)) in range(max(0, i - 3), i) for p in _BP)
        if joined or near_bp:
            pairs.append((a, b))
            break
    if not pairs:
        # "upar 140 neeche 90", "upar ka 140, neeche ka 90"
        for up in _UPPER:
            iu = tok.find(up)
            if iu >= 0 and _number_after(tok, iu + len(up)) is not None:
                for lo in _LOWER:
                    il = tok.find(lo, iu)
                    if il >= 0 and _number_after(tok, il + len(lo)) is not None:
                        pairs.append((_number_after(tok, iu + len(up)), _number_after(tok, il + len(lo))))
    if not pairs:
        if tok.has_any(_BP):
            # "BP 140" with no second number: heard, but incomplete
            for p in _BP:
                k = tok.find(p)
                if k >= 0 and tok.number_at(k + len(p)) is not None:
                    doubtful.append({"field": "bp", "heard": str(tok.number_at(k + len(p)))})
                    return
        return
    sys_, dia = pairs[0]
    lo_s, hi_s = RANGES["sys"]
    lo_d, hi_d = RANGES["dia"]
    # The two readings must also be a believable distance apart (150/140 is not).
    if lo_s <= sys_ <= hi_s and lo_d <= dia <= hi_d and sys_ - dia >= MIN_PULSE_PRESSURE:
        fields["bp"] = {"sys": int(sys_), "dia": int(dia)}
    else:
        doubtful.append({"field": "bp", "heard": f"{sys_} by {dia}"})


def _month(tok: Tokens, fields: dict, doubtful: list) -> None:
    s = tok.skel
    for i, w in enumerate(s):
        if w not in _MONTH:
            continue
        val = None
        for j in (i - 1, i - 2):
            if j < 0:
                continue
            if s[j] in _ORDINALS:
                val = _ORDINALS[s[j]]
                break
            m = re.fullmatch(r"(\d+)(?:st|nd|rd|th|v|va|vn|van|vm|vi|vin|ve)?", tok.words[j]) or \
                re.fullmatch(r"(\d+)(?:st|nd|rd|th|v|va|vn|van|vm|vi|vin|ve)?", s[j])
            if m:
                val = int(m.group(1))
                break
        if val is None:
            continue
        lo, hi = RANGES["month"]
        if lo <= val <= hi:
            fields["month"] = val
        else:
            doubtful.append({"field": "month", "heard": str(val)})
        return


def _weight(tok: Tokens, fields: dict, doubtful: list) -> None:
    for i, w in enumerate(tok.skel):
        if w in _WEIGHT and i > 0 and tok.number_at(i - 1) is not None:
            val = tok.number_at(i - 1)
            lo, hi = RANGES["weight"]
            if lo <= val <= hi:
                fields["weight"] = val
            else:
                doubtful.append({"field": "weight", "heard": str(val)})
            return


def parse_days(tok: Tokens):
    """Duration in days: 'teen din se' -> 3, 'do hafte' -> 14, 'kal se' -> 1."""
    for i, w in enumerate(tok.skel):
        n = tok.number_at(i - 1) if i > 0 else None
        if n is not None and w in _DAYS:
            return int(n)
        if n is not None and w in _WEEKS:
            return int(n * 7)
    if tok.has_any(_SINCE_YESTERDAY):
        return 1
    if tok.has_any(_SINCE_TODAY):
        return 0
    return None


def _medicines(tok: Tokens, fields: dict) -> None:
    meds = {}
    for key, plist in MEDICINES.items():
        for p in plist:
            i = tok.find(p)
            if i < 0:
                continue
            window = Tokens.__new__(Tokens)
            window.skel = tok.skel[i:i + len(p) + 4]
            window.words = tok.words[i:i + len(p) + 4]
            if window.has_any(_NEED):
                meds[key] = "needed"
            else:
                meds[key] = "given"
            break
    if meds:
        fields["medicines"] = meds


def _vaccines(tok: Tokens, fields: dict) -> None:
    given = []
    mentions_vaccine = tok.has_any(_VACCINE_WORD) or tok.has_any(_GIVEN_VACCINE)
    for key, plist in VACCINES.items():
        for p in plist:
            i = tok.find(p)
            if i < 0:
                continue
            if key == "vitamin_a" and not mentions_vaccine:
                continue
            dose = tok.number_at(i + len(p))
            if dose is None:
                m = re.fullmatch(r"[a-z]+(\d)", tok.words[i]) if i < len(tok.words) else None
                dose = int(m.group(1)) if m else None
            name = key if dose is None or key in ("bcg", "vitamin_a") else f"{key}{int(dose)}"
            given.append(name)
            break
    if given and mentions_vaccine:
        fields["vaccines"] = given


def parse_visit(text: str) -> dict:
    """Fields found in a visit description, plus what was heard but doubtful."""
    tok = Tokens(text)
    fields: dict = {}
    doubtful: list = []
    _bp(tok, fields, doubtful)
    _month(tok, fields, doubtful)
    _weight(tok, fields, doubtful)
    _symptoms(tok, fields)
    days = parse_days(tok)
    if days is not None and fields.get("symptoms"):
        lo, hi = RANGES["days"]
        if lo <= days <= hi:
            fields["days"] = days
    _medicines(tok, fields)
    _vaccines(tok, fields)
    if doubtful:
        fields["doubtful"] = doubtful
    return fields


# ---------------------------------------------------------------------------
# Short answers and intents
# ---------------------------------------------------------------------------

def yes_no(text: str):
    """'yes', 'no' or None. A clear 'no' wins over a 'yes' in the same reply."""
    tok = Tokens(text)
    if not len(tok) or tok.has_any(DONT_KNOW):
        return None
    if tok.has_any(NO):
        return "no"
    if tok.has_any(YES):
        return "yes"
    return None


# People often answer a question by repeating it ("le raha hai", "saans theek hai", "chahiye") instead of saying
# yes or no. These are the repeats each question understands; "yes" always means yes to the question as asked.
_ECHO = {
    "feeding": {"yes": phrases("le raha", "le rahi", "pee raha", "pee rahi", "pi raha", "pi rahi", "kha raha", "kha rahi",
                               "ले रहा", "ले रही", "पी रहा", "पी रही", "खा रहा", "खा रही")},
    "breathing": {"yes": phrases("tez", "tej", "phool", "तेज़", "तेज", "फूल"),
                  "no": phrases("saans theek", "saans normal", "theek chal", "normal chal", "aaram se",
                                "सांस ठीक", "साँस ठीक", "सांस नॉर्मल", "ठीक चल", "नॉर्मल चल", "आराम से")},
    "fits_sleepy": {"yes": phrases("jhatke aaye", "jhatka aaya", "sust hai", "bahut sust",
                                   "झटके आए", "झटका आया", "सुस्त है", "बहुत सुस्त")},
    "sick": {"yes": phrases("abhi bhi", "bukhar hai", "अभी भी", "बुखार है"),
             "no": phrases("ab theek", "theek ho gaya", "theek ho gayi", "utar gaya", "अब ठीक", "ठीक हो गया", "ठीक हो गई",
                           "उतर गया")},
    "went": {"yes": phrases("gayi thi", "gaya tha", "gayi", "gaya", "dikha aayi", "ho aayi",
                            "गई थी", "गया था", "गई", "गया", "दिखा आई", "हो आई")},
    "tablets": {"yes": phrases("le rahi", "le raha", "kha rahi", "kha raha", "ले रही", "ले रहा", "खा रही", "खा रहा")},
    "vehicle": {"yes": phrases("chahiye", "chahie", "bula do", "bulao", "bhej do", "चाहिए", "बुला दो", "बुलाओ", "भेज दो")},
}
# Questions where "yes" means a danger sign is there. For these, "theek hai" is not taken as a yes: it more likely
# means "it is fine". It is asked again instead of guessed (and counts as the sign being there only if still unclear).
DANGER_QUESTIONS = {"danger_general", "breathing", "fits_sleepy", "sick"}
_ALL_FINE = phrases("sab theek", "sab thik", "सब ठीक")
_FINE = set(phrases("theek", "thik", "theek hai", "sahi", "sahi hai", "ok", "okay", "ठीक", "ठीक है", "सही", "सही है", "ओके"))
_PLAIN_YES = [y for y in YES if y not in _FINE]


def answer(question: str, text: str):
    """'yes', 'no' or None for a reply to one of the app's own questions (see _ECHO)."""
    tok = Tokens(text)
    if not len(tok) or tok.has_any(DONT_KNOW):
        return None
    echo = _ECHO.get(question, {})
    danger = question in DANGER_QUESTIONS
    if tok.has_any(NO) or tok.has_any(echo.get("no", [])) or (danger and tok.has_any(_ALL_FINE)):
        return "no"
    if tok.has_any(echo.get("yes", [])):
        return "yes"
    if tok.has_any(_PLAIN_YES if danger else YES):
        return "yes"
    return None


def is_discard(text: str) -> bool:
    return Tokens(text).has_any(DISCARD)


_INTENTS = {
    "due_list": phrases("aaj ki list", "aaj ka kaam", "aaj ke kaam", "kaam ki list", "due list", "list sunao",
                        "aaj kya karna", "kiske paas jana", "kis ke paas jana", "kahan jana", "kisko dekhna",
                        "आज की लिस्ट", "आज का काम", "आज के काम", "लिस्ट", "किसके पास जाना", "कहां जाना", "कहाँ जाना",
                        "किसको देखना"),
    "summary": phrases("aaj ka saar", "saar", "saransh", "saaransh", "summary", "hisaab", "aaj ka hisaab", "din ka saar",
                       "आज का सार", "सार", "सारांश", "हिसाब", "समरी"),
    "cancel": phrases("cancel", "radd", "kainsal", "kainsil", "kensal", "cancil", "कैंसल", "कैंसिल", "केंसल", "केंसिल",
                      "कैन्सल", "कैन्सिल", "रद्द"),
    "move": phrases("kar do", "badal do", "badlo", "shift", "move", "कर दो", "बदल दो", "बदलो"),
    "appointment": phrases("appointment", "apointment", "booking", "time", "अपॉइंटमेंट", "अप्वाइंटमेंट", "अपोइंटमेंट",
                           "एपॉइंटमेंट", "अपाइंटमेंट", "बुकिंग", "टाइम"),
    "recheck": phrases("recheck", "dobara", "phir se dekh", "दोबारा", "रीचेक"),
}


def intent(text: str) -> str | None:
    """Home-screen intents: due_list, summary, cancel, move, recheck, or None for a visit."""
    tok = Tokens(text)
    if tok.has_any(_INTENTS["due_list"]):
        return "due_list"
    if tok.has_any(_INTENTS["summary"]):
        return "summary"
    if tok.has_any(_INTENTS["appointment"]):
        if tok.has_any(_INTENTS["cancel"]):
            return "cancel"
        if parse_time(text) is not None:
            return "move"
    if tok.has_any(_INTENTS["recheck"]) and not parse_visit(text).get("bp"):
        return "recheck"
    return None


_BAJE = {skeleton(w) for w in ("baje", "baj", "bje", "o clock", "बजे", "बजा")}
_HALF = {skeleton(w) for w in ("saadhe", "sadhe", "sare", "saade", "साढ़े", "साढे")}
_QUARTER_PAST = {skeleton(w) for w in ("sava", "savaa", "सवा")}
_QUARTER_TO = {skeleton(w) for w in ("paune", "पौने")}
_ORDINAL_PICK = {
    0: phrases("pehla", "pehle", "pahla", "pehli", "pahle wala", "pehle wala", "first", "पहला", "पहले", "पहली"),
    1: phrases("doosra", "dusra", "doosre", "dusre", "doosri", "second", "दूसरा", "दूसरे", "दूसरी"),
}


def parse_time(text: str):
    """(hour, minute) said in a reply such as 'teen baje' or 'saadhe chaar'. Hour is 1-12 or 0-23."""
    tok = Tokens(text)
    s = tok.skel
    for i, w in enumerate(s):
        n = tok.number_at(i)
        if n is None:
            continue
        prev = s[i - 1] if i > 0 else ""
        nxt = s[i + 1] if i + 1 < len(s) else ""
        minute = 0
        if isinstance(n, float):  # dedh = 1.5, dhaai = 2.5
            n, minute = int(n), 30
        if prev in _HALF:
            minute = 30
        elif prev in _QUARTER_PAST:
            minute = 15
        elif prev in _QUARTER_TO:
            n, minute = n - 1, 45
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", tok.words[i])
        if m:
            return int(m.group(1)), int(m.group(2))
        if nxt in _BAJE or minute or prev in _HALF or (len(s) <= 2 and 1 <= n <= 12):
            if 0 <= n <= 23:
                return int(n), minute
    for w in tok.words:
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", w)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def parse_pick(text: str):
    """0 for 'pehla', 1 for 'doosra', else None."""
    tok = Tokens(text)
    for idx, plist in _ORDINAL_PICK.items():
        if tok.has_any(plist):
            return idx
    return None


_GROUP_WORDS = {
    "pregnant": phrases("garbhvati", "garbhwati", "pregnant", "pet se", "mahina", "mahine", "गर्भवती", "पेट से",
                        "महीना", "महीने"),
    "child": phrases("bachcha", "bacha", "bachchi", "bachi", "baby", "beta", "beti", "shishu", "child",
                     "बच्चा", "बच्ची", "बेटा", "बेटी", "शिशु", "बच्चे"),
    "other": phrases("koi aur", "aur koi", "buzurg", "other", "kuch aur", "कोई और", "बुजुर्ग", "बुज़ुर्ग"),
}


def parse_group(text: str):
    tok = Tokens(text)
    for key, plist in _GROUP_WORDS.items():
        if tok.has_any(plist):
            return key
    return None


_NAME_STOP = {skeleton(w) for w in (
    "ko", "ka", "ki", "ke", "ne", "hai", "he", "se", "aur", "bp", "bipi", "को", "का", "की", "के", "है",
    "aai", "aayi", "aaya", "aaye", "thi", "tha", "the", "hain", "unko", "usko", "unki", "uski", "unka", "uska",
    "ka", "mila", "mili", "dekha", "आई", "आया", "आए", "थी", "था", "थे", "हैं", "उनको", "उसको", "उनकी", "उसकी",
    "उनका", "उसका", "मिली", "मिला", "देखा")}
# Words that often open a sentence but are not part of a name ("Aaj Sumitra Tai aayi thi").
_NAME_LEAD = {skeleton(w) for w in (
    "aaj", "kal", "abhi", "haan", "ha", "to", "toh", "ek", "yeh", "ye", "wo", "woh", "mere", "meri", "hamare",
    "naya", "nayi", "visit", "arey", "are", "arre", "accha", "achha", "oh", "sorry", "wait", "ruko", "suno",
    "dekho", "matlab", "didi", "madam", "ji", "jee", "namaste", "hello",
    "आज", "कल", "अभी", "हां", "हाँ", "तो", "एक", "ये", "यह", "वो", "मेरे", "मेरी", "नया", "नई", "विज़िट",
    "अरे", "अच्छा", "सुनो", "देखो", "मतलब", "दीदी", "जी", "नमस्ते")}


def leading_name(text: str) -> str:
    """The first words of a sentence, up to the first comma or grammar word, as a new person's name."""
    first = re.split(r"[,।.!?]", text.strip(), maxsplit=1)[0]
    words = []
    for w in first.split():
        sk = skeleton(w)
        if not words and sk in _NAME_LEAD:
            continue
        if not sk or sk in _NAME_STOP or sk.isdigit() or any(c.isdigit() for c in sk):
            break
        if sk in _VOCAB:  # a word the parser gives a meaning to is never part of a name
            break
        words.append(w.strip(" ,"))
        if len(words) == 3:
            break
    return " ".join(words).strip()


def latin_name(name: str) -> str:
    """A Devanagari name spelled in Latin letters for English text: "रामकली" -> "Ramakali"."""
    if not re.search(r"[\u0900-\u097F]", name):
        return name
    out = deva_to_latin(name).replace("aa", "a").replace("ii", "i").replace("uu", "u")
    return " ".join(w[:1].upper() + w[1:] for w in out.split())


def _vocabulary() -> set[str]:
    """Every word the parser gives a meaning to. None of them can be part of a person's name."""
    words: set[str] = (set(_NUMBER_WORDS) - _AMBIGUOUS) | set(_ORDINALS) | _MONTH | _WEIGHT | _DAYS | _WEEKS | _BAJE \
        | _HALF | _QUARTER_PAST | _QUARTER_TO | _BP_JOIN | _NAME_STOP
    lists = [YES, NO, DONT_KNOW, DISCARD, NEGATION, _NEED, _GIVEN, _VACCINE_WORD, _GIVEN_VACCINE, _BP, _UPPER, _LOWER,
             _STOOL, _SINCE_YESTERDAY, _SINCE_TODAY]
    for group in (SYMPTOMS, MEDICINES, VACCINES, _INTENTS, _ORDINAL_PICK, _GROUP_WORDS):
        lists.extend(group.values())
    for plist in lists:
        for phrase in plist:
            words.update(phrase)
    words.update(skeleton(w) for w in (
        "weight", "vajan", "wazan", "pairon", "pair", "mein", "bhi", "bahut", "thoda", "hua", "hui", "gaya", "gayi",
        "वज़न", "वजन", "पैरों", "पैर", "में", "भी", "बहुत", "थोड़ा", "हुआ", "हुई", "गया", "गई"))
    return words - {""}


_VOCAB = _vocabulary()
