# Bolti Diary: architecture

Bolti Diary is a voice-first phone web app for ASHA workers. At a home visit she speaks what she found in Hindi or Hinglish. The app reads it back, asks the danger-sign questions, says how urgent it is, books the PHC visit by voice, and writes the diary entry and referral slip for her.

This document describes how the prototype is built. Status: built and tested; it was first written as the design and has been updated to match the code. Where a value is a default we chose rather than a fact, it says so.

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

![System overview: phone browser, Python server and outside services][system-diagram]

<sub>Image: `docs/diagrams/system.png`. Source: `docs/diagrams/system.mmd`.</sub>

"Rule modules" stands for `parser.py`, `people.py`, `triage.py`, `booking.py`, `followup.py` and `lines.py`; section 3 describes each. The browser plays clips itself and falls back to the device's voice.

Two rules hold everywhere:

1. **The browser handles the microphone and speaker. Python decides what to say.** The browser never contains rules, wording or keys.
2. **Every external service has a fallback that needs no key.** Section 9 lists them.

## 3. Components

### Browser: `app/static/`

| File | Job |
|---|---|
| `index.html` | The diary page. The screens are in English; every spoken line is shown in Hindi with its English meaning underneath. Marked `translate="no"` with `<meta name="google" content="notranslate">`, so Chrome does not translate the Hindi. |
| `families.html`, `families.js` | The Families page at `/families`: the ASHA's register, with what is due for each person, and adding, changing and removing people. |
| `common.js` | Shared by both pages: local storage, the app clock (demo morning, demo evening or the real clock; day 1 to 3) and server calls. |
| `app.js` | The diary page: microphone and speech recognition (Sarvam Saaras or Chrome), audio playback, screens, voice settings, the demo panel with "Play the full story", the typing box, and the heard log used in voice testing. |
| `demo.json` | The demo cases: what the ASHA says at each step, what it means, and what the app should answer. Read by the demo panel, by `scripts/make_clips.py` and by `tests/test_demo.py`, so the three cannot drift apart. |
| `styles.css` | Large text (about 20 px), touch targets of 44 to 56 px, high contrast, red, yellow and green result screens, a two-column layout on laptops. |
| `audio/` | Recorded Bulbul clips and `index.json`, which maps each line's text to its file. |

The browser code is deliberately thin. For each turn it sends the transcript and the stored state to `/api/turn`, then plays and shows what comes back.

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
| `scripts/make_clips.py` | Records every fixed line and every reply in the demo cases with Bulbul into `static/audio/`, and removes clips for lines the app no longer says. Run by a developer with the key. The clips are committed, so nobody else needs the key. |
| `tests/` | `pytest` suites for the parser, the rules, the conversation (Cases A, B and C turn by turn, and every bug found in testing), the Families register, the API, and a replay of `demo.json`. |

## 4. One turn, end to end

![One turn, end to end][turn-diagram]

<sub>Image: `docs/diagrams/turn.png`. Source: `docs/diagrams/turn.mmd`.</sub>

When a Sarvam key is set and Saaras is enabled, the browser records the audio itself and posts it to `/api/stt` instead of using Chrome's recognition. Everything after the transcript is the same.

## 5. Conversation state machine

`engine.py` keeps the conversation in an explicit state. Every transition is a pure function, so tests can replay a whole visit without a browser.

A visit:

![Conversation states for one visit][visit-diagram]

<sub>Image: `docs/diagrams/visit.png`. Source: `docs/diagrams/visit.mmd`.</sub>

Every finished conversation returns to the home screen. From there she can also:

| She says or taps | Path |
|---|---|
| "Aaj ki list" | The due list is read out. Picking a recheck or missed appointment asks whether the person went to the PHC, then the vitals and tablets, and then enters the diagram above at **Check**. |
| "… ka appointment 11 baje kar do" or "… cancel karo" | The booking is moved or cancelled, the freed slot goes back to the pool, and the app confirms aloud. |
| "Aaj ka saar" | The day summary and the "ANM ko batayein" list are read out. |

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
  "input": { "kind": "speech", "text": "सुनीता देवी, सातवां महीना, बीपी 140 बाय 90", "fresh": false },
  "state": { "...": "the state object from the previous reply" },
  "now": "2026-11-30T10:42:00+05:30"
}
```

`input.kind` is `speech`, `typed` or `tap` (an on-screen button, with `text` set to the reply it stands for), `person` (open a visit for a person by id, from the Families page or the due list), or `start`, `home` and `reset`. `fresh` starts from the home screen whatever the conversation was doing; the first step of a demo case sets it. `now` comes from the phone, so slots follow the user's clock and time zone, not the server's.

Response:

```json
{
  "say": "सुनीता देवी, रामपुर। सातवां महीना। बीपी 140 बाय 90। … सही है?",
  "say_en": "Sunita Devi, Rampur. 7th month. BP 140/90. … Is that right?",
  "parts": [{ "text": "…", "en": "…", "clip_url": "/api/tts?text=…&sig=…" }],
  "screen": { "kind": "confirm", "title": "Sunita Devi, Rampur", "note": "Found in the ASHA's list · …", "rows": ["7th month", "BP 140/90"], "level": null, "buttons": [{ "label": "Yes, it's correct", "text": "हां" }] },
  "listen": true,
  "state": { "...": "new state for the browser to store" }
}
```

`parts` holds each spoken sentence with its own clip, so recorded clips can be reused across replies. `clip_url` is `null` when there is no clip and no key; the browser then uses the device voice at once. A button shows its English `label` and sends its `text`, so tapping and speaking take the same path. `listen` tells the browser whether to reopen the microphone after the line has played.

### `POST /api/families` and `POST /api/people`

`/api/families` takes `{state, now}` and returns the state (seeded with the sample list on a first visit) plus a view of the register: each person with what is due (appointments, rechecks, vaccines, flags for the ANM) and the last visit. `/api/people` takes `{action: "add" | "update" | "remove", person, state, now}`, checks the form (a mistake comes back as `422 {"error": "…"}` in plain words) and returns the new state and view. Like `/api/turn`, both work only on the state the browser sent.

### `GET /api/tts?text=…&sig=…`

Returns an MP3 for a line the server produced. It looks in three places in order: the recorded clips in the repo, the server's cache of earlier generated clips, then Sarvam Bulbul if `SARVAM_API` is set. With no clip and no key it returns `404 {"error": "key not set"}`, and the browser uses the device's voice.

`sig` is an HMAC of the text with a random secret created when the server starts. The endpoint rejects text it did not produce, so the live link cannot be used to generate arbitrary speech on our Sarvam credit.

### `POST /api/stt` (multipart audio)

Sends recorded audio (WebM or MP4 from the browser, at most 30 seconds) to Sarvam Saaras (`saaras:v4`, `language_code=hi-IN`, `mode=transcribe`) and returns `{"text": "…"}`. The content type is sent without parameters: Sarvam rejects `audio/webm;codecs=opus`, which is what Chrome's recorder reports, but accepts `audio/webm`. Without a key it returns `503 {"error": "key not set"}` and the browser stays on Chrome's recognition.

### `GET /api/status`

Returns `{"sarvam": true|false, "saaras": true|false, "recorded_clips": n, …}`, so the voice settings can say "Sarvam key not set" and offer only what works.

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

- Slots are generated from the phone's clock. Default PHC hours are 9 am to 5 pm in half-hour slots (last slot 4:30 pm), set in one place (`booking.py`); this is our default, not a real PHC's timetable.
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

The person chooses in **Voice settings** on the diary page. The default is the first one that is available.

| Order | Engine | When |
|---|---|---|
| 1 | Sarvam Saaras via `/api/stt` | When `SARVAM_API` is set. The browser records, watches the sound level to stop about 1.4 seconds after she stops talking, and sends the clip. Works in any browser that can record. |
| 2 | Chrome's Web Speech API, `lang = "hi-IN"` | Always in Chrome, with no key. The only choice on a server with no key. |
| 3 | Typing box, on-screen buttons and demo steps | No microphone, no speech support, or the user prefers it |

The browser stops listening while the app speaks and reopens the mic after playback ends, but only while she is answering by voice: a tap or typing turns that off. Silence is never sent as an answer. Every transcript goes into the heard log for testing.

In a test on 29 Nov with 26 recordings of the test sentences (two synthetic voices), Saaras returned every sentence correctly except one number (130/80 heard as 130/82), which is the case the read-back exists for.

### Voice out

| Order | Source | Notes |
|---|---|---|
| 1 | Recorded Bulbul clip in `static/audio/` | All fixed lines and every reply in the demo cases, including "Play the full story" end to end (the demo clock makes its slot times and tokens the same on any date). Same voice on every phone, no key needed. |
| 2 | Server cache | Lines generated live earlier, held in memory only (never on disk) and reused. |
| 3 | Live Bulbul through `/api/tts` | Only with a key. The result is cached. |
| 4 | The device's Hindi voice | Prefers a voice whose name contains "Google", then any `hi-IN` voice. If playback ends much faster than the text could be spoken (about 0.03 s per character), the line counts as skipped and the next voice is tried. |

The person can also choose "This device's own voice" in Voice settings, which skips sources 1 to 3. The text of every line is always on screen, so a silent device still works.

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

- No patient data is stored or logged on the server. Transcripts are processed in memory only, the request log is switched off (a request line would contain the spoken text), and voice clips generated live are kept in memory, not on disk.
- All people in the prototype are made up.
- `/api/tts` speaks only signed text that the server itself produced (section 6).
- `/api/tts` and `/api/stt` are rate-limited per client on the live link to protect the Sarvam credit.
- The call buttons and slip sharing use the phone's own dialler and share sheet. Nothing is sent automatically.
- The app's voice is AI-generated (Sarvam Bulbul) and the page says so.

## 15. Testing

| Level | What |
|---|---|
| Unit | Parser on every test sentence in both scripts, negation, corrections, ranges, and the transcripts Sarvam Saaras really returned; name matching; triage tables; slot and token rules; follow-up rules. |
| Conversation | Cases A, B and C replayed turn by turn through `engine.turn`, checking each spoken line and the final records; every bug found in hands-on testing is a test. |
| Demo | `tests/test_demo.py` replays `demo.json`: the full story, each short case alone, in any order, and interrupting another case half way. It also checks that every demo line has a recorded clip. |
| Register | Adding, changing and removing people; form mistakes; what the Families page shows as due. |
| API | FastAPI test client: each endpoint with and without a key (Sarvam mocked). |
| Browser | Headless Chromium runs "Play the full story", every case, the Families page and both layouts, with no console errors. Sarvam listening is tested end to end with a recording as the microphone. |
| Start-up | `docker compose up` from a fresh clone with no `.env` shows the main screen. |
| Voice | Manual: test sentences said on a laptop and a phone; transcripts from the heard log become new parser tests. |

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
    index.html      the diary page
    families.html   the Families page
    common.js
    app.js
    families.js
    demo.json
    styles.css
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
docs/
  diagrams/
```

## 17. Key decisions

| Decision | Why | Cost |
|---|---|---|
| Rule-based parser first | Cannot invent a value; no key; instant; testable | Misses phrasings outside its word lists, which are then asked again (an LLM is planned for these, see section 18) |
| Sarvam Saaras when a key is set, Chrome's recognition with no key | Chrome's is the only engine that works with no key on the organisers' copy; Saaras is more accurate with Hindi names and numbers and works in any browser | Two listening paths to keep working; Chrome's sends audio to Google and Saaras to Sarvam |
| Recorded Bulbul clips first | Same natural voice on every phone, no key at run time | New sentences need the key or fall back to the device voice |
| Stateless server, data in the browser | No patient data on the server; restarts lose nothing | The browser sends the whole state each turn (a few kilobytes) |
| Python server, thin JavaScript client | Team's language; strong testing; good base for later speech models | Needs a server host for the live link, not static hosting |
| Explicit state machine | Every turn is predictable and replayable in tests | More code than a free-form conversation |

## 18. Open items

- A voice test on an Android phone over HTTPS (it needs the live link).
- Planned: an LLM for sentences the rules cannot read. It runs on the server, only when its key is set, and its output goes through the same range checks and read-back. Without the key the app works as it does today.

Settled since the design: the voice is Bulbul v4 Flash, "Ritu" (medical style); Sarvam Saaras is built and is the default listener when a key is set.

<!-- Diagram images. Regenerate from docs/diagrams/*.mmd. -->

[system-diagram]: docs/diagrams/system.png

[turn-diagram]: docs/diagrams/turn.png

[visit-diagram]: docs/diagrams/visit.png
