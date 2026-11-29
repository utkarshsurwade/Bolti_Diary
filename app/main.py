"""Bolti Diary server: serves the two pages and the JSON endpoints.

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

from typing import Literal

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engine, followup, lines, speech

STATIC = Path(__file__).parent / "static"
SECRET = secrets.token_bytes(32)  # signs clip URLs; new on every start
MAX_AUDIO_BYTES = 2_000_000
MAX_JSON_BYTES = 512_000    # the browser's whole state is a few kilobytes
RATE = {"tts": (40, 60), "stt": (20, 60)}  # requests per window (seconds), per client

app = FastAPI(title="Bolti Diary", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_hits: dict[tuple[str, str], deque] = defaultdict(deque)


@app.middleware("http")
async def limit_json_body(request: Request, call_next):
    length = request.headers.get("content-length", "")
    if request.method == "POST" and request.url.path != "/api/stt" and length.isdigit() and int(length) > MAX_JSON_BYTES:
        return JSONResponse({"error": "request too large"}, status_code=413)
    return await call_next(request)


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
    kind: str = Field(default="speech", pattern="^(speech|typed|tap|person|start|home|reset|command)$")
    text: str = Field(default="", max_length=600)
    fresh: bool = False   # start from the home screen whatever the conversation was doing


class TurnRequest(BaseModel):
    input: TurnInput
    state: dict | None = None
    now: str | None = Field(default=None, max_length=40)


class FamiliesRequest(BaseModel):
    state: dict | None = None
    now: str | None = Field(default=None, max_length=40)


class PeopleRequest(FamiliesRequest):
    action: Literal["add", "update", "remove"]
    person: dict = Field(default_factory=dict)


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/families", include_in_schema=False)
def families_page() -> FileResponse:
    return FileResponse(STATIC / "families.html", headers={"Cache-Control": "no-cache"})


@app.post("/api/families")
def api_families(req: FamiliesRequest) -> dict:
    """The ASHA's list with what is due for each person. Seeds the sample list on a first visit."""
    now = engine.parse_now(req.now)
    state = engine.valid_state(req.state, now)
    return {"state": state, "families": followup.families_view(state["db"], now)}


@app.post("/api/people")
def api_people(req: PeopleRequest):
    """Add, update or remove a person. Like every endpoint, it works on the state the browser sent."""
    now = engine.parse_now(req.now)
    try:
        state, person = engine.edit_people(req.state, req.action, req.person, now)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    return {"state": state, "person": person, "families": followup.families_view(state["db"], now)}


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
        audio = speech.generate(text)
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
            "recorded_clips": len(speech._INDEX), "tts_voice": f"{speech.TTS_MODEL} / {speech.TTS_SPEAKER}",
            "stt_model": speech.STT_MODEL}


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict:
    return {"ok": True}
