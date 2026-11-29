# Bolti Diary: architecture

Bolti Diary is a voice-first phone web app for ASHA workers. At a home visit she speaks what she found in Hindi or Hinglish. The app reads it back, asks the danger-sign questions, says how urgent it is, books the PHC visit by voice, and writes the diary entry and referral slip for her.

This document describes how the prototype is built. Status: design, written before the code. Where a value is a default we chose rather than a fact, it says so.

Terms: **ASHA** = Accredited Social Health Activist, the village health worker. **PHC** = Primary Health Centre. **ANM** = Auxiliary Nurse Midwife, the ASHA's supervisor.

---

## 1. Constraints that shape the design

| Constraint | Consequence |
|---|---|
| The app must start with `docker compose up` and show its main screen with no `.env` file and no keys | The whole core flow works with no key. Paid services are upgrades that switch on when a key is present. |
| Voice-first: the user gives input by voice | Every step can be completed by speaking. Typing and tap buttons are fallbacks, not the main path. |
| A misheard number in a health record is worse than no number | Rule-based understanding that cannot invent values, range checks, and a spoken read-back before anything is saved or checked. |
| Cheap Android phones, patchy internet, noisy courtyards | Short spoken lines, large text, one big microphone button, and the text of every spoken line on screen. |
| Device voices differ by phone (some have no good Hindi voice) | The app's voice comes from recorded clips where possible, not from the device. |
| Patient data is sensitive | The server keeps no patient data. People and visits stay in the phone's browser. |

## 2. System overview

```mermaid
flowchart LR
  subgraph Phone["Phone browser (Chrome)"]
    UI["app.js<br/>screens, mic button,<br/>local storage"]
    WSR["Web Speech API<br/>recognition (hi-IN)"]
    AUD["Audio player<br/>+ device voice fallback"]
  end

  subgraph Server["Python server (FastAPI, Docker)"]
    API["main.py<br/>/api/turn /api/tts<br/>/api/stt /api/status"]
    ENG["engine.py<br/>conversation state machine"]
    PAR["parser.py"]
    PPL["people.py"]
    TRI["triage.py"]
    BOOK["booking.py"]
    FUP["followup.py"]
    LINES["lines.py<br/>every spoken line"]
    SPEECH["speech.py<br/>Sarvam client + clip cache"]
    CLIPS[("static/audio<br/>recorded clips")]
  end

  GOOGLE(["Google speech service<br/>(used by Chrome)"])
  SAARAS(["Sarvam Saaras<br/>speech to text"])
  BULBUL(["Sarvam Bulbul<br/>text to speech"])

  UI -- "what she said + state" --> API
  API --> ENG
  ENG --> PAR & PPL & TRI & BOOK & FUP & LINES
  API -- "reply text, clip URL,<br/>screen, new state" --> UI
  UI --> WSR --> GOOGLE
  UI -- "audio (optional)" --> API --> SPEECH --> SAARAS
  AUD -- "GET clip" --> API
  SPEECH --> CLIPS
  SPEECH -. "only for lines with no clip,<br/>only when a key is set" .-> BULBUL
```

Two rules hold everywhere:

1. **The browser handles the microphone and speaker. Python decides what to say.** The browser never contains rules, wording or keys.
2. **Every external service has a fallback that needs no key.** Section 9 lists them.

## 3. Components

### Browser: `app/static/`

| File | Job |
|---|---|
| `index.html` | One page. Marked `lang="hi" translate="no"` with `<meta name="google" content="notranslate">`, so Chrome does not translate the Hindi into English. |
| `styles.css` | Large text (20 px and up), touch targets of 56 px and up, high contrast, red, yellow and green result screens. |
| `app.js` | Microphone button and speech recognition, audio playback, screens, demo mode, typing box, local storage, and the "heard log" used in voice testing. |
| `audio/` | Recorded Bulbul clips and `index.json`, which maps each line's text to its file. |

`app.js` is deliberately thin. For each turn it sends the transcript and the current state to `/api/turn`, then plays and shows what comes back.

### Server: `app/`

| Module | Job |
|---|---|
| `main.py` | FastAPI app. Serves the page and static files, and the four endpoints in section 6. Reads `PORT` and `SARVAM_API` from the environment. |
| `engine.py` | The conversation state machine (section 5). A pure function: `turn(state, input, now) -> (new_state, reply)`. No I/O. |
| `parser.py` | Turns Hindi or Hinglish text into fields (section 7). |
| `people.py` | The 12 made-up people in two villages, name matching, same-name handling, adding a new person. |
| `triage.py` | The danger-sign questions and the red, yellow or green result (section 8). |
| `booking.py` | PHC slots, tokens, referral slips, the transport note, moving and cancelling bookings. |
| `followup.py` | Rechecks of red and yellow cases, missed appointments, the tablet question and the "ANM ko batayein" list. |
| `lines.py` | Every line the app speaks, written in Devanagari, as templates with named blanks. |
| `speech.py` | The Sarvam client for Saaras and Bulbul, and the cache of generated clips. Used only when `SARVAM_API` is set. |

### Scripts and tests

| Path | Job |
|---|---|
| `scripts/make_clips.py` | Renders every fixed line, and every full sentence of the demo cases, with Bulbul and writes `static/audio/`. Run once by a developer with the key. The clips are committed, so nobody else needs the key. |
| `tests/` | `pytest` suites for the parser, rules, booking, follow-up, and Cases A, B and C replayed turn by turn. |

## 4. One turn, end to end

```mermaid
sequenceDiagram
  participant A as ASHA
  participant B as Browser (app.js)
  participant G as Chrome recognition
  participant S as Server (/api/turn)
  participant C as Clips (/api/tts)

  A->>B: taps the mic and speaks
  B->>G: audio stream (hi-IN)
  G-->>B: transcript, e.g. "सुनीता देवी, सातवां महीना, बीपी 140 बाय 90 …"
  B->>S: POST {transcript, state, now}
  S->>S: parse → match person → validate → next state
  S-->>B: {say, clip_url, screen, state, listen}
  B->>C: GET clip_url
  C-->>B: MP3 (recorded, cached or freshly generated)
  B->>A: plays the read-back and shows it on screen
  Note over B: the mic reopens only after playback ends,<br/>so the app never hears itself
```

When a Sarvam key is set and Saaras is enabled, the browser records the audio itself and posts it to `/api/stt` instead of using Chrome's recognition. Everything after the transcript is the same.

## 5. Conversation state machine

`engine.py` keeps the conversation in an explicit state. Every transition is a pure function, so tests can replay a whole visit without a browser.

```mermaid
stateDiagram-v2
  [*] --> Home
  Home --> Capture: mic tapped
  Home --> DueList: "aaj ki list"
  Home --> Change: "appointment … kar do / cancel karo"

  Capture --> Clarify: name missing, two matches,<br/>value out of range, unclear audio
  Clarify --> Capture: answer received
  Capture --> Confirm: fields extracted

  Confirm --> Confirm: correction ("nahi, BP 150 by 90")
  Confirm --> Home: "rehne do" (discard)
  Confirm --> Saved: "haan"

  Saved --> Check: pregnant woman or child under 5
  Saved --> Home: everyone else (record only)

  Check --> Check: next question that can change the result
  Check --> Result

  Result --> Route: red
  Result --> Book: yellow
  Result --> Home: green (recheck added to due list)

  Route --> Book: transport answered
  Book --> Booked: slot chosen
  Booked --> Home: token and slip ready

  DueList --> Recheck: recheck or missed appointment due
  Recheck --> Check: visited?, vitals, tablets
  Change --> Home: booking moved or cancelled
```

Notes:

- **The visit is saved at "haan",** before the check, so the record survives if she stops halfway.
- **Corrections change only the named field** and read back only that field.
- **An unclear answer to a check question is asked once more.** If it is still unclear, the sign is treated as present and the more cautious result is chosen.
- **The engine is stateless on the server.** The browser sends the whole state each turn and stores what comes back.

## 6. Server API

All endpoints are JSON unless noted. None of them stores patient data.

### `POST /api/turn`

Request:

```json
{
  "input": { "kind": "speech", "text": "सुनीता देवी, सातवां महीना, बीपी 140 बाय 90" },
  "state": { "...": "the state object from the previous reply" },
  "now": "2026-11-30T10:42:00+05:30"
}
```

`input.kind` is `speech`, `typed` or `tap` (a demo or fallback button, with `text` set to the button's reply). `now` comes from the phone, so slots follow the user's clock and time zone, not the server's.

Response:

```json
{
  "say": "सुनीता देवी, रामपुर। सातवां महीना। बीपी 140 बाय 90। … सही है?",
  "clip_url": "/api/tts?text=…&sig=…",
  "screen": { "kind": "confirm", "fields": { "...": "..." }, "level": null, "buttons": ["हां", "नहीं"] },
  "listen": true,
  "state": { "...": "new state for the browser to store" }
}
```

`listen` tells the browser whether to reopen the microphone after the line has played.

### `GET /api/tts?text=…&sig=…`

Returns an MP3 for a line the server produced. It looks in three places in order: the recorded clips in the repo, the server's cache of earlier generated clips, then Sarvam Bulbul if `SARVAM_API` is set. With no clip and no key it returns `404 {"error": "key not set"}`, and the browser uses the device's voice.

`sig` is an HMAC of the text with a random secret created when the server starts. The endpoint rejects text it did not produce, so the live link cannot be used to generate arbitrary speech on our Sarvam credit.

### `POST /api/stt` (multipart audio)

Sends recorded audio (WebM from the browser, at most 30 seconds) to Sarvam Saaras with `language_code=hi-IN` and the names of her people as key terms, and returns `{"text": "…"}`. Without a key it returns `503 {"error": "key not set"}` and the browser stays on Chrome's recognition. Only built if build step 10 goes ahead.

### `GET /api/status`

Returns `{"sarvam": true|false}`, so the page can show "Sarvam key not set" and choose its voice-in path.

## 7. Understanding speech: `parser.py`

The parser is rule-based. It never makes up a value: anything it cannot read is left empty and asked for.

Pipeline:

1. **Normalise.** Unicode-normalise, lower-case Latin text, unify punctuation, and map Devanagari and Latin spellings of the same word to one form (Chrome returns Devanagari; typing and demo mode are often Latin).
2. **Numbers.** Digits in either script, and number words in Hindi and English ("एक सौ चालीस", "saadhe paanch", "seventh").
3. **Patterns.** BP ("140 by 90", "140/90", "upar 140 neeche 90"), pregnancy month ("saatvaan mahina"), weight, duration ("teen din se"), times ("teen baje", "saadhe chaar", "kal subah").
4. **Word lists.** Symptoms with synonyms (बुखार/ताप, सूजन/सुजन), medicines given or needed, vaccines, yes and no ("haan", "sahi", "theek hai", "nahi"), discard ("rehne do"), and intents to move or cancel a booking.
5. **Negation.** A symptom followed or preceded by a negation in the same clause ("bukhar nahi hai") is not recorded.
6. **Range checks.** Systolic 70–220, diastolic 40–140, month 1–9, weight 1–150 kg. A value outside its range is dropped and asked for again ("BP 410 suna. Phir se boliye.").

Output is a plain dictionary of fields plus a list of what is missing or doubtful, which the engine turns into the next question.

Matching a person (`people.py`) uses the name and, if given, the village or husband's name. Two close matches lead to a spoken choice; no match leads to an offer to add a new person.

## 8. Rules: triage, booking and follow-up

**Triage** (`triage.py`) applies these sample rules to the confirmed fields and the answers to its questions. It asks only the questions whose answer could change the result.

| Who | Red: PHC today | Yellow: PHC within a day | Green: home care and recheck |
|---|---|---|---|
| Pregnant woman | BP 140/90 or higher; bleeding; fits; swelling with headache or blurred vision | Fever; swelling with no other sign | None of these |
| Child under 5 | Not feeding or drinking; fast or difficult breathing; fits; very sleepy; blood in stool | Fever, cough or loose motions for 3 days or more | None of these |
| Recheck after a red or yellow visit | BP still 140/90 or higher; a red case that did not go to the PHC | A missed yellow appointment; tablets not taken | Back to normal |
| Everyone else | Record only | | |

These are sample rules for the prototype, not medical guidance. The app never names a disease or a medicine; it only says how soon to go to the PHC.

**Booking** (`booking.py`):

- Slots are generated from the phone's clock. Default PHC hours are 9 am to 4 pm in half-hour slots, set in one place (`booking.py`); this is our default, not a real PHC's timetable.
- A red result offers the next two slots today. After hours it gives an emergency token for now.
- A yellow result offers two slots the next morning.
- Tokens count up per PHC per day.
- The slip holds the name, village, result, reason, time, token and transport note, as text she can copy or share.
- Moving or cancelling a booking frees its slot for the next booking.

**Emergency routing:** a red screen shows two buttons, "102 gaadi" (free ambulance for pregnant women and infants) and "108 ambulance". They are `tel:` links that open the phone's dialler. The app never places a call. The numbers are configurable per state.

**Follow-up** (`followup.py`):

- Every red or yellow visit adds a recheck to the due list.
- At a recheck the app asks whether she went to the PHC, the key vitals again and whether she is taking her tablets.
- A recheck that is still red, a red case that did not go to the PHC, a missed yellow appointment, or tablets not taken goes on the "ANM ko batayein" list in the day summary.
- The morning due list orders work by urgency: red rechecks, today's PHC appointments, missed appointments, yellow rechecks, overdue vaccines.

## 9. Voice in and voice out

### Voice in

| Order | Engine | When |
|---|---|---|
| 1 | Sarvam Saaras via `/api/stt` | Only if `SARVAM_API` is set and Saaras is enabled |
| 2 | Chrome's Web Speech API, `lang = "hi-IN"` | Default everywhere it exists |
| 3 | Typing box and tap buttons | No microphone, no speech support, or the user prefers it |

The browser stops listening while the app speaks and reopens the mic after playback ends. Every transcript goes into the heard log for testing.

### Voice out

| Order | Source | Notes |
|---|---|---|
| 1 | Recorded Bulbul clip in `static/audio/` | All fixed lines and every full sentence in the demo cases. Same voice on every phone, no key needed. |
| 2 | Server cache | Lines generated live earlier. |
| 3 | Live Bulbul through `/api/tts` | Only with a key. The result is cached. |
| 4 | The device's Hindi voice | Prefers a voice whose name contains "Google", then any `hi-IN` voice. If playback ends much faster than the text could be spoken (about 0.03 s per character), the line counts as skipped and the next voice is tried. |

The text of every line is always on screen, so a silent device still works.

All spoken lines are written in Devanagari: Hindi voices, including Bulbul, read romanised Hindi badly.

## 10. Data

Everything below lives in the browser's local storage and travels to the server inside `state` on each turn. The server keeps nothing between requests.

| Record | Fields |
|---|---|
| Person | `id`, `name`, `husband_or_parent`, `village`, `group` (pregnant, child under 5, other), `pregnancy_month` or `date_of_birth`, `vaccines_due[]` |
| Visit | `id`, `person_id`, `time`, `transcript`, `fields`, `result_level`, `answers`, `confirmed` |
| Appointment | `id`, `person_id`, `phc`, `time`, `token`, `transport`, `status` (booked, moved, cancelled, attended, missed) |
| Recheck | `person_id`, `due_date`, `reason`, `from_visit_id` |
| ANM flag | `person_id`, `reason`, `time` |
| Conversation | `step` (state in section 5), `pending` fields, `question_queue`, `tries` |

Seed data: 12 made-up people in Rampur and Sonpur, including two Sunitas in Rampur, five pregnant women, five infants with vaccine schedules (two overdue), one child with fever and one elder. Demo mode can move the app's date forward one day to show Case C.

## 11. Configuration and keys

| Variable | Default | Used for |
|---|---|---|
| `PORT` | `3000` | The port the server listens on |
| `SARVAM_API` | empty | Sarvam Saaras and live Bulbul. Empty means "key not set" and the keyless fallbacks. |

- `.env.example` lists both with no values. The real `.env` is ignored by git.
- `docker-compose.yml` passes `SARVAM_API: ${SARVAM_API:-}`, so a missing `.env` gives an empty value instead of an error.
- On the live link the key is set in the host's secret settings.
- The key is only ever read by the server. It never reaches the browser, the repo or the logs.

## 12. Deployment

- **Local and organisers:** `docker compose up` builds a `python:3.12-slim` image, installs pinned packages from `requirements.txt`, and serves the app at http://localhost:3000.
- **Live link:** the same image on Render or Railway, with HTTPS, which phones require before they allow the microphone. Free tiers sleep when idle, so the first request after a quiet spell is slow.

## 13. Failure handling

| Failure | Behaviour |
|---|---|
| No key | Chrome recognition; recorded clips, then device voice; status line says "Sarvam key not set". The full flow still works. |
| Sarvam down or out of credit | Same as no key, decided per request. |
| No internet | Saved visits stay on the phone. Recognition and live voice stop; recorded clips that are already loaded still play; typing and tap buttons still work if the page is loaded. |
| No microphone or no speech support | Typing box and tap buttons drive the same engine. |
| Device voice missing or skipping lines | Recorded clip, else the next voice, else text only. |
| Server unreachable from the live link | The page shows that it cannot reach the server; data already in the phone is kept. |
| Unclear speech | Asks again, then speaks an example sentence after two tries. |

## 14. Security and privacy

- No patient data is stored or logged on the server. Transcripts are processed in memory only.
- All people in the prototype are made up.
- `/api/tts` speaks only signed text that the server itself produced (section 6).
- `/api/tts` and `/api/stt` are rate-limited per client on the live link to protect the Sarvam credit.
- The call buttons and slip sharing use the phone's own dialler and share sheet. Nothing is sent automatically.
- The app's voice is AI-generated (Sarvam Bulbul) and the page says so.

## 15. Testing

| Level | What |
|---|---|
| Unit | Parser on every test sentence in both scripts, negation, corrections, ranges; name matching; triage tables; slot and token rules; follow-up rules. |
| Conversation | Cases A, B and C replayed turn by turn through `engine.turn`, checking each spoken line and the final records. |
| API | FastAPI test client: each endpoint with and without a key (Sarvam mocked). |
| Start-up | `docker compose up` from a fresh clone with no `.env` shows the main screen. |
| Voice | Manual: test sentences said three times on Android and iPhone; transcripts from the heard log become new parser tests. |

## 16. Repository layout

```
app/
  main.py
  engine.py
  parser.py
  people.py
  triage.py
  booking.py
  followup.py
  lines.py
  speech.py
  static/
    index.html
    styles.css
    app.js
    audio/
scripts/
  make_clips.py
tests/
Dockerfile
docker-compose.yml
requirements.txt
.env.example
README.md
architecture.md
```

## 17. Key decisions

| Decision | Why | Cost |
|---|---|---|
| Rule-based parser, no LLM | Cannot invent a value; no key; instant; testable | Misses phrasings outside its word lists, which are then asked again |
| Chrome recognition by default, Saaras optional | Only engine that works with no key on the organisers' copy | Chrome and Edge only; audio goes to Google; cannot take name hints |
| Recorded Bulbul clips first | Same natural voice on every phone, no key at run time | New sentences need the key or fall back to the device voice |
| Stateless server, data in the browser | No patient data on the server; restarts lose nothing | The browser sends the whole state each turn (a few kilobytes) |
| Python server, thin JavaScript client | Team's language; strong testing; good base for later speech models | Needs a server host for the live link, not static hosting |
| Explicit state machine | Every turn is predictable and replayable in tests | More code than a free-form conversation |

## 18. Open items

- Which Bulbul voice to use (five auditioned).
- Whether to build Sarvam Saaras for voice in, decided after the phone voice test.
- Whether to add an optional LLM fallback for sentences the rules cannot read. If added, it runs on the server, only when its key is set, and its output goes through the same range checks and read-back.
