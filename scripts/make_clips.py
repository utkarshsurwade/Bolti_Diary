"""Record the app's fixed lines and the demo-case lines with Sarvam Bulbul.

Run once by a developer with the key; the clips are committed so nobody else
needs it:

    SARVAM_API=... python scripts/make_clips.py            # record missing clips
    SARVAM_API=... python scripts/make_clips.py --dry-run  # list lines and characters only

Lines that depend on the clock (slot times, tokens) are skipped: they are spoken
live by Bulbul when the server has a key, or by the phone's voice otherwise.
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

CLOCK_WORDS = ("बजे", "टोकन")

DEMO = [
    ["Sunita Devi, saatvaan mahina, BP 140 by 90, pairon mein soojan, iron ki goli khatam.", "Nahi, BP 150 by 90.",
     "Haan.", "Haan.", "Teen baje."],
    ["Chhotu ko teen din se bukhar hai, khansi bhi hai.", "Haan.", "Haan.", "Nahi.", "Nahi.", "Das baje.", "Haan."],
    ["Sunita, Rampur, BP 130 by 80.", "Sunita Kumari", "rehne do"],
    ["Sunita Devi, BP 410 by 90", "rehne do"],
    ["Mohan ka beta, Penta do ka teeka laga.", "haan"],
    ["रामकली, पांचवां महीना, बीपी 120 बाय 80", "haan", "haan", "nahi"],
    ["Geeta Devi, BP 120 by 80", "haan", "nahi"],
]
NEXT_DAY = ["aaj ki list", "haan", "Nahi.", "145 by 92.", "Haan.", "Haan.", "Haan", "Do baje.", "Haan.",
            "Chhotu ka appointment cancel karo.", "haan", "aaj ka saar"]


def fixed_lines() -> list[str]:
    out = [v for k, v in vars(lines).items() if k.isupper() and isinstance(v, str)]
    out += list(lines.QUESTIONS.values())
    return out


def demo_lines() -> list[str]:
    day1 = datetime.fromisoformat("2026-11-30T13:40:00+05:30")
    state = engine.turn(None, {"kind": "start"}, day1)["state"]
    said: list[str] = []
    for script in DEMO:
        for text in script:
            r = engine.turn(state, {"kind": "speech", "text": text}, day1)
            state = r["state"]
            said += r["parts"]
    day2 = day1 + timedelta(days=1, hours=-4)
    for text in NEXT_DAY:
        r = engine.turn(state, {"kind": "speech", "text": text}, day2)
        state = r["state"]
        said += r["parts"]
    return said


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    wanted: list[str] = []
    for line in fixed_lines() + demo_lines():
        if line and line not in wanted and not any(w in line for w in CLOCK_WORDS):
            wanted.append(line)

    index_path = speech.AUDIO_DIR / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    stale = [t for t in index if t not in wanted]
    if stale and not args.dry_run:
        for text in stale:  # lines the app no longer says
            (speech.AUDIO_DIR / index.pop(text)).unlink(missing_ok=True)
        index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"removed {len(stale)} stale clip(s)")
    todo = [t for t in wanted if t not in index]
    print(f"{len(wanted)} lines, {len(todo)} to record, {sum(len(t) for t in todo)} characters "
          f"(voice {speech.TTS_MODEL} / {speech.TTS_SPEAKER})")
    if args.dry_run:
        for t in todo:
            print(" ", t)
        return
    if not speech.key():
        sys.exit("SARVAM_API is not set")

    speech.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    for i, text in enumerate(todo, 1):
        audio = speech.bulbul(text)
        if not audio:
            print(f"  failed: {text}")
            continue
        name = f"{speech.clip_id(text)}.mp3"
        (speech.AUDIO_DIR / name).write_bytes(audio)
        index[text] = name
        index_path.write_text(json.dumps(index, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        print(f"  {i}/{len(todo)} {text}")


if __name__ == "__main__":
    os.environ.setdefault("CLIP_CACHE_DIR", str(ROOT / "cache"))
    main()
