"""Voice out (recorded clips, cache, live Sarvam Bulbul) and voice in (Sarvam Saaras).

Everything here is optional. Without SARVAM_API the recorded clips in
static/audio still play, and the browser falls back to Chrome's recognition and
the phone's own voice. The key is only read here, on the server.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from pathlib import Path

import httpx

log = logging.getLogger("bolti.speech")

AUDIO_DIR = Path(__file__).parent / "static" / "audio"
CACHE_DIR = Path(os.environ.get("CLIP_CACHE_DIR", Path(__file__).resolve().parent.parent / "cache"))
TTS_URL = "https://api.sarvam.ai/text-to-speech"
STT_URL = "https://api.sarvam.ai/speech-to-text"
TTS_MODEL = os.environ.get("BULBUL_MODEL", "bulbul:v4-flash")
TTS_SPEAKER = os.environ.get("BULBUL_SPEAKER", "ritu_hi_medical")
STT_MODEL = os.environ.get("SAARAS_MODEL", "saaras:v4")
TIMEOUT = httpx.Timeout(20.0, connect=5.0)


def key() -> str:
    return os.environ.get("SARVAM_API", "").strip()


def clip_id(text: str) -> str:
    return hashlib.sha1(f"{TTS_MODEL}|{TTS_SPEAKER}|{text}".encode()).hexdigest()[:20]


def _recorded_index() -> dict:
    try:
        return json.loads((AUDIO_DIR / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


_INDEX = _recorded_index()


def available(text: str) -> bool:
    """Whether /api/tts can answer for this line: a clip exists, or live Bulbul is possible."""
    name = _INDEX.get(text)
    return bool(key()) or bool(name and (AUDIO_DIR / name).is_file()) or (CACHE_DIR / f"{clip_id(text)}.mp3").is_file()


def recorded(text: str) -> bytes | None:
    name = _INDEX.get(text)
    if name:
        path = AUDIO_DIR / name
        if path.is_file():
            return path.read_bytes()
    return None


def cached(text: str) -> bytes | None:
    path = CACHE_DIR / f"{clip_id(text)}.mp3"
    return path.read_bytes() if path.is_file() else None


def bulbul(text: str) -> bytes | None:
    """Generate speech with Sarvam Bulbul. None if no key or the call fails."""
    if not key():
        return None
    try:
        r = httpx.post(
            TTS_URL,
            headers={"api-subscription-key": key()},
            json={"text": text, "target_language_code": "hi-IN", "model": TTS_MODEL, "speaker": TTS_SPEAKER,
                  "output_audio_codec": "mp3"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        audio = base64.b64decode(r.json()["audios"][0])
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning("Bulbul failed: %s", type(e).__name__)
        return None
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"{clip_id(text)}.mp3").write_bytes(audio)
    except OSError:
        pass
    return audio


def clip(text: str) -> tuple[bytes | None, str]:
    """(audio, source): recorded clip, then cache, then live Bulbul."""
    audio = recorded(text)
    if audio:
        return audio, "recorded"
    audio = cached(text)
    if audio:
        return audio, "cache"
    audio = bulbul(text)
    if audio:
        return audio, "bulbul"
    return None, "none"


def saaras(audio: bytes, content_type: str) -> str | None:
    """Transcribe up to 30 seconds of audio with Sarvam Saaras. None if no key or the call fails."""
    if not key():
        return None
    data = {"model": STT_MODEL, "language_code": "hi-IN", "mode": "transcribe"}
    try:
        r = httpx.post(
            STT_URL,
            headers={"api-subscription-key": key()},
            files={"file": ("speech.webm", audio, content_type or "audio/webm")},
            data=data,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        return r.json().get("transcript", "")
    except (httpx.HTTPError, ValueError) as e:
        log.warning("Saaras failed: %s", type(e).__name__)
        return None
