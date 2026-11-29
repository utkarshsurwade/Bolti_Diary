"""Bolti Diary server: serves the page and the four JSON endpoints.

No patient data is stored or logged here. The browser sends its whole state with
each turn and keeps what comes back.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engine, lines, speech

STATIC = Path(__file__).parent / "static"
SECRET = secrets.token_bytes(32)  # signs clip URLs; new on every start
MAX_AUDIO_BYTES = 2_000_000
RATE = {"tts": (40, 60), "stt": (20, 60)}  # requests per window (seconds), per client

app = FastAPI(title="Bolti Diary", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_hits: dict[tuple[str, str], deque] = defaultdict(deque)


def sign(text: str) -> str:
    return hmac.new(SECRET, text.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def clip_url(text: str) -> str:
    return f"/api/tts?text={quote(text)}&sig={sign(text)}"


def _limited(request: Request, kind: str) -> bool:
    limit, window = RATE[kind]
    client = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (
        request.client.host if request.client else "?")
    q = _hits[(kind, client)]
    now = time.monotonic()
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


class TurnInput(BaseModel):
    kind: str = Field(default="speech", pattern="^(speech|typed|tap|start|home|reset|command)$")
    text: str = Field(default="", max_length=600)


class TurnRequest(BaseModel):
    input: TurnInput
    state: dict | None = None
    now: str | None = Field(default=None, max_length=40)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.post("/api/turn")
def api_turn(req: TurnRequest) -> dict:
    now = engine.parse_now(req.now)
    reply = engine.turn(req.state, req.input.model_dump(), now)
    # No clip and no key: send no URL, and the browser goes straight to the phone's voice.
    reply["parts"] = [{"text": str(t), "en": lines.en(t), "clip_url": clip_url(t) if speech.available(t) else None}
                      for t in reply["parts"]]
    return reply


@app.get("/api/tts")
def api_tts(text: str, sig: str, request: Request) -> Response:
    if not hmac.compare_digest(sign(text), sig):
        raise HTTPException(status_code=403, detail="unsigned text")
    audio = speech.recorded(text) or speech.cached(text)
    if audio is None:
        if not speech.key():
            return JSONResponse({"error": "key not set"}, status_code=404)
        if _limited(request, "tts"):
            return JSONResponse({"error": "rate limited"}, status_code=429)
        audio = speech.bulbul(text)
        if audio is None:
            return JSONResponse({"error": "voice unavailable"}, status_code=503)
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/stt")
async def api_stt(request: Request, file: UploadFile = File(...)) -> JSONResponse:
    if not speech.key():
        return JSONResponse({"error": "key not set"}, status_code=503)
    if _limited(request, "stt"):
        return JSONResponse({"error": "rate limited"}, status_code=429)
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        return JSONResponse({"error": "audio too long"}, status_code=413)
    text = speech.saaras(audio, file.content_type or "audio/webm")
    if text is None:
        return JSONResponse({"error": "recognition unavailable"}, status_code=503)
    return JSONResponse({"text": text})


@app.get("/api/status")
def api_status() -> dict:
    has_key = bool(speech.key())
    return {"sarvam": has_key, "saaras": has_key and os.environ.get("SAARAS", "1") != "0",
            "recorded_clips": len(speech._INDEX)}


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}
