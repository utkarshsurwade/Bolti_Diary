"""Record the app's spoken lines with Sarvam Bulbul, so they play with no key.

Run once by a developer with the key; the clips are committed so nobody else needs it:

    SARVAM_API=... python scripts/make_clips.py            # record missing clips, drop stale ones
    python scripts/make_clips.py --dry-run                 # list what would be recorded

What gets recorded:
  - every fixed line in app/lines.py
  - every reply in the demo cases (app/static/demo.json), replayed at the demo clock.
    At that clock the slot times and tokens are the same on any date, so the whole
    "Play the full story" demo speaks in the recorded voice.
Anything else (a real visit at the real time) is spoken live by Bulbul when the server has
a key, or by the device's own voice otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import engine, lines, speech  # noqa: E402

DEMO = json.loads((ROOT / "app" / "static" / "demo.json").read_text(encoding="utf-8"))
CASES = {c["id"]: c for c in DEMO["cases"]}
MORNING = datetime.fromisoformat("2026-11-30T09:30:00+05:30")   # the demo clock; the date itself does not matter
EVENING = MORNING.replace(hour=19, minute=0)

# Other things people try first: the examples on the home screen, and the other answer at a choice.
EXTRAS = [
    (MORNING, ["Sunita Devi, BP 150 by 90, pairon mein soojan", "Haan", "Nahi", "Doosra wala"]),
    (MORNING, ["Chhotu ko teen din se bukhar hai", "Haan", "Haan", "Nahi", "Nahi", "Doosra wala", "Nahi"]),
    (MORNING, ["Aaj ki list"]),
    (MORNING, ["Aaj ka saar"]),
    (MORNING, ["Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam", "Nahi"]),
]


def fixed_lines() -> list[str]:
    out = [v for k, v in vars(lines).items() if k.isupper() and isinstance(v, str)]
    out += list(lines.QUESTIONS.values())
    return out


def _play(state, texts, now, fresh_first=True) -> tuple[dict, list[str]]:
    said: list[str] = []
    for i, text in enumerate(texts):
        r = engine.turn(state, {"kind": "typed", "text": text, "fresh": fresh_first and i == 0}, now)
        state = r["state"]
        said += [str(p) for p in r["parts"]]
    return state, said


def story_lines() -> list[str]:
    """Every line of "Play the full story": Cases A and B on day 1, Case C the next morning."""
    state = engine.turn(None, {"kind": "reset"}, MORNING)["state"]
    out: list[str] = []
    for cid in DEMO["story"]:
        case = CASES[cid]
        state, said = _play(state, [s["say"] for s in case["steps"]], MORNING + timedelta(days=case["day"]))
        out += said
    return out


def other_demo_lines() -> list[str]:
    out: list[str] = []
    for case in DEMO["cases"]:
        if case["group"] != "story":
            state = engine.turn(None, {"kind": "reset"}, MORNING)["state"]
            out += _play(state, [s["say"] for s in case["steps"]], MORNING)[1]
    # Case A after the health centre has closed: the emergency-token path, with and without a vehicle.
    for vehicle in ("Haan", "Nahi"):
        state = engine.turn(None, {"kind": "reset"}, EVENING)["state"]
        texts = [s["say"] for s in CASES["A"]["steps"][:3]] + [vehicle]
        out += _play(state, texts, EVENING)[1]
    for now, texts in EXTRAS:
        state = engine.turn(None, {"kind": "reset"}, now)["state"]
        out += _play(state, texts, now)[1]
    return out


def wanted_lines() -> list[str]:
    out: list[str] = []
    for line in fixed_lines() + story_lines() + other_demo_lines():
        line = str(line)
        if line and line not in out:
            out.append(line)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    wanted = wanted_lines()
    index_path = speech.AUDIO_DIR / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    stale = [t for t in index if t not in wanted]
    todo = [t for t in wanted if t not in index]
    print(f"{len(wanted)} lines wanted, {len(todo)} to record ({sum(len(t) for t in todo)} characters), "
          f"{len(stale)} stale (voice {speech.TTS_MODEL} / {speech.TTS_SPEAKER})")
    if args.dry_run:
        for t in todo:
            print("  +", t)
        for t in stale:
            print("  -", t)
        return
    if todo and not speech.key():
        sys.exit("SARVAM_API is not set")

    speech.AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    def save() -> None:
        index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    for text in stale:   # lines the app no longer says
        (speech.AUDIO_DIR / index.pop(text)).unlink(missing_ok=True)
    if stale:
        save()
        print(f"removed {len(stale)} stale clip(s)")
    for i, text in enumerate(todo, 1):
        audio = speech.bulbul(text)
        if not audio:
            print(f"  failed: {text}")
            continue
        name = f"{speech.clip_id(text)}.mp3"
        (speech.AUDIO_DIR / name).write_bytes(audio)
        index[text] = name
        save()
        print(f"  {i}/{len(todo)} {text}")


if __name__ == "__main__":
    os.environ.setdefault("CLIP_CACHE_DIR", str(ROOT / "cache"))
    main()
