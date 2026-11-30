# Bolti Diary

[![A talking diary saying "I've got a lot to say!"](docs/cover.jpg)](https://youtu.be/HUm8k5B4ous)

**Didi bole, diary likhe.** (Didi speaks, the diary writes.)

Bolti Diary is a voice-first phone web app for ASHA workers, India's village health workers. At a home visit she says what she found, in Hindi or mixed Hindi and English. The app reads it back, asks the danger-sign questions aloud, says how urgent it is, books the visit at the Primary Health Centre (PHC) by voice, and writes the diary entry and referral slip for her. The next morning it reads out her due list, rechecks high-risk people, and flags anyone who missed the PHC to her supervisor (the ANM).

**Who uses it:** the health worker, on her own phone, at the doorstep. Not patients or doctors.

Built for **Build for Bharat** (Scaler × Wispr Flow), theme: Healthcare access.

**Live link:** https://bolti-diary-hk1i.onrender.com/ (free hosting, so the first load can take up to a minute)

**Demo video (under 3 minutes):** https://youtu.be/HUm8k5B4ous

## Run it

```bash
docker compose up --build
```

Open http://localhost:3000. No API keys or `.env` file are needed: the whole flow works without them.

## Try it in one minute

1. **Watch:** press **▶ Play the full story** in the demo panel. The app runs two home visits and the next morning's follow-up by itself, speaking Hindi, with the English meaning under every line.
2. **Tap:** open a case in the demo panel and tap its steps in order. Each step is a sentence the health worker would say.
3. **Talk:** tap the microphone and speak in Hindi or Hinglish, for example "Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan". You can also type the same sentence.

The intro at the top of the page explains the words you will see (ASHA, PHC, ANM, 102/108).

### What is on the pages

- **Diary** (`/`): the conversation. A big microphone, the app's reply in Hindi and English, and buttons that mean the same as speaking.
- **Families** (`/families`): the ASHA's register of the people she looks after (12 made-up people to start), with what is due for each: appointments, rechecks, vaccines. You can add, change and remove people. When she says a name in the diary, or just "Mohan's son", the app looks the person up here.
- **Demo panel** (on the Diary page): the cases, and the app's own clock. The health centre gives appointments from 9 am to 5 pm, so the demo can pretend it is morning (or evening, to see the after-hours path) and can jump to the next day.

### Voice

Open **Voice settings** under the microphone to choose:

| | Options |
|---|---|
| Listening (voice in) | **Sarvam Saaras** (needs the Sarvam key; works in any browser; stops when you pause) or **Chrome's speech recognition** (free, no key, Chrome only) |
| Speaking (voice out) | **Sarvam Bulbul** (a natural Hindi voice) or **this device's own voice** |

With **no key**, listening uses Chrome and speaking uses the recorded Sarvam clips in this repo. Every line of the demo is recorded, so "Play the full story" speaks in the same natural voice on any machine. Lines outside the demo fall back to the device's voice, and the Sarvam choices say "key not set". The text of every line is always on screen.

Phones only allow the microphone over HTTPS (or on `localhost`).

### Optional: Sarvam key

Copy `.env.example` to `.env` and set `SARVAM_API`. With a key, every line is spoken live by Sarvam Bulbul and Sarvam Saaras becomes the default for listening.

### Without Docker

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --port 3000
.venv/bin/pytest
```

## How it works

```
Phone browser                             Python server (FastAPI)
  mic → Sarvam Saaras or Chrome (hi-IN)     /api/turn      engine.py: conversation state machine
  transcript + stored state  ───────────▶                  parser.py: Hindi/Hinglish → fields
  plays clips, shows screens ◀───────────                  people.py, triage.py, booking.py, followup.py
  keeps people and visits in localStorage   /api/families  the register, with what is due
                                            /api/people    add, change, remove a person
                                            /api/tts       recorded clip → cache → Sarvam Bulbul (key)
                                            /api/stt       Sarvam Saaras (key)
```

- **Rule-based understanding today.** The rules cannot invent a value. Every value is read back before anything is saved or checked, and readings outside sane ranges are asked again. An LLM is planned for sentences the rules cannot read; it will be optional, and what it returns will go through the same checks and read-back.
- **The server keeps no patient data.** People and visits live in the phone's browser and travel with each request.
- **Every paid service has a free fallback**, so the app runs on the organisers' copy with no keys.

See [architecture.md](architecture.md) for the full design.

## What is real and what is simulated

| Real | Simulated |
|---|---|
| Voice in and out, Hindi and Hinglish, both scripts | PHC slots and tokens (no real booking system) |
| Read-back, correction by voice, discard | The 12 people the app starts with are made up |
| Danger-sign questions and red / yellow / green result | The list for the ANM is shown, not sent |
| Booking, moving and cancelling by voice | Call buttons open the dialler; nothing dials by itself |
| Due list, rechecks, day summary, register text, CSV | The demo's clock (it can also use the real one) |
| The register of families: add, change, remove | |

**The check rules are samples for a prototype, not medical guidance.** Before any pilot they must be replaced by the official protocols ASHAs are trained on and reviewed by a medical officer. The app never names a disease or a medicine; it only says how soon to go to the PHC. The app's voice is AI-generated (Sarvam Bulbul).

## What comes next

- **An LLM for understanding.** Today the app understands speech with our own rules. Next, an LLM will handle free-form sentences the rules cannot read, so the ASHA can speak naturally. Every value it returns will still be range-checked and read back before it is saved.
- **More languages.** Hindi and Hinglish today; next, other Indian languages and dialects, so the same conversation works for ASHAs across states.
- **A trial with real ASHAs**, then an 8-week pilot with 20.

## Project layout

```
app/
  main.py        FastAPI app and endpoints
  engine.py      conversation state machine
  parser.py      Hindi and Hinglish text → fields (Devanagari and Latin)
  people.py      the register: sample people, name matching, add / change / remove
  triage.py      danger-sign questions and result levels
  booking.py     slots, tokens, referral slip, moving and cancelling
  followup.py    rechecks, due list, ANM list, day summary, CSV, the Families view
  lines.py       every spoken line, in Devanagari, with its English meaning
  speech.py      Sarvam Bulbul and Saaras, clip cache
  static/
    index.html, app.js          the Diary page
    families.html, families.js  the Families page
    common.js                   storage, the app clock, server calls
    demo.json                   the demo cases (also replayed by the tests)
    styles.css
    audio/                      recorded voice clips
scripts/make_clips.py   records the fixed lines and every demo reply with Bulbul (needs the key)
tests/                  pytest: parser, rules, conversation, register, API, and a replay of demo.json
```
