# Bolti Diary

**Didi bole, diary likhe.** (Didi speaks, the diary writes.)

Bolti Diary is a voice-first phone web app for ASHA workers, India's village health workers. At a home visit she says what she found, in Hindi or mixed Hindi and English. The app reads it back, asks the danger-sign questions aloud, says how urgent it is, books the visit at the Primary Health Centre (PHC) by voice, and writes the diary entry and referral slip for her. The next morning it reads out her due list, rechecks high-risk people, and flags anyone who missed the PHC to her supervisor (the ANM).

Built for **Build for Bharat** (Scaler × Wispr Flow), theme: Healthcare access.

## Run it

```bash
docker compose up --build
```

Open http://localhost:3000. No API keys or `.env` file are needed: the whole flow works without them.

- **Voice in:** Chrome's built-in speech recognition (Hindi). Use Chrome on Android or desktop.
- **Voice out:** recorded Sarvam Bulbul clips where available, otherwise the phone's own Hindi voice. The text of every line is always on screen.
- **No microphone?** Open **Demo mode and testing** at the bottom and tap the sample sentences, or type in the box. Hinglish typing works too ("Sunita Devi, BP 140 by 90").
- **Language:** the screens are in English. The app speaks Hindi, and each spoken line is shown in Hindi with its English meaning underneath.

Phones only allow the microphone over HTTPS (or on `localhost`).

### Optional: Sarvam key

Copy `.env.example` to `.env` and set `SARVAM_API`. With a key, lines without a recorded clip are spoken live by Sarvam Bulbul, and "Use Sarvam speech recognition" in demo mode uses Sarvam Saaras. Without a key the status line says "Sarvam key not set" and everything else works.

### Without Docker

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 3000
.venv/bin/pytest
```

## Try it: Case A

Tap the microphone and say (or tap in demo mode):

1. "Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam."
2. The app reads it back. Correct it by voice: "Nahi, BP 150 by 90."
3. "Haan." The screen turns red: PHC today. 102 and 108 buttons open the phone's dialler.
4. "Gaadi chahiye?" → "Haan." Then pick a slot: "Teen baje." You get a token and a referral slip.

Also try: a child with fever ("Chhotu ko teen din se bukhar hai, khansi bhi hai"), two people with the same name ("Sunita, Rampur, BP 130 by 80"), an impossible reading ("BP 410 by 90"), and the next morning (demo mode → Next day → "Aaj ki list").

## How it works

```
Phone browser (app.js)                 Python server (FastAPI)
  mic → Chrome recognition (hi-IN)       /api/turn  engine.py: conversation state machine
  transcript + stored state  ─────────▶             parser.py: Hindi/Hinglish → fields
  plays clips, shows screens ◀─────────             people.py, triage.py, booking.py, followup.py
  keeps people and visits in localStorage /api/tts  recorded clip → cache → Sarvam Bulbul (key)
                                          /api/stt  Sarvam Saaras (key)
```

- **Rule-based understanding, no LLM.** It cannot invent a value. Every value is read back before anything is saved or checked, and readings outside sane ranges are asked again.
- **The server keeps no patient data.** People and visits live in the phone's browser and travel with each turn.
- **Every paid service has a free fallback**, so the app runs on the organisers' copy with no keys.

See [architecture.md](architecture.md) for the full design.

## What is real and what is simulated

| Real | Simulated |
|---|---|
| Voice in and out, Hindi and Hinglish, both scripts | PHC slots and tokens (no real booking system) |
| Read-back, correction by voice, discard | The 12 people in the app are made up |
| Danger-sign questions and red / yellow / green result | The "ANM ko batayein" list is shown, not sent |
| Booking, moving and cancelling by voice | Call buttons open the dialler; nothing dials by itself |
| Due list, rechecks, day summary, register text, CSV | |

**The check rules are samples for a prototype, not medical guidance.** Before any pilot they must be replaced by the official protocols ASHAs are trained on and reviewed by a medical officer. The app never names a disease or a medicine; it only says how soon to go to the PHC. The app's voice is AI-generated (Sarvam Bulbul).

## Project layout

```
app/
  main.py        FastAPI app and endpoints
  engine.py      conversation state machine
  parser.py      Hindi and Hinglish text → fields (Devanagari and Latin)
  people.py      sample people, name matching, same-name handling
  triage.py      danger-sign questions and result levels
  booking.py     slots, tokens, referral slip, moving and cancelling
  followup.py    rechecks, due list, ANM list, day summary, CSV
  lines.py       every spoken line, in Devanagari
  speech.py      Sarvam Bulbul and Saaras, clip cache
  static/        index.html, styles.css, app.js, audio/
scripts/make_clips.py   renders the fixed lines with Bulbul (needs the key, run once)
tests/                  pytest: parser, rules, Cases A, B and C turn by turn, API
```
