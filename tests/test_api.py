from fastapi.testclient import TestClient

from app import main, speech


def client(monkeypatch, key=""):
    monkeypatch.setenv("SARVAM_API", key)
    return TestClient(main.app)


def test_page_is_marked_not_to_translate(monkeypatch):
    r = client(monkeypatch).get("/")
    assert r.status_code == 200
    assert 'translate="no"' in r.text and 'content="notranslate"' in r.text


def test_turn_without_key(monkeypatch):
    c = client(monkeypatch)
    r = c.post("/api/turn", json={"input": {"kind": "speech", "text": "Sunita Devi, BP 150 by 90"},
                                  "now": "2026-11-30T11:00:00+05:30"}).json()
    assert r["say"] == "सुनीता देवी, रामपुर। बीपी 150 बाय 90। सही है?"
    assert r["parts"][0]["clip_url"] is None  # no clip, no key: the phone's voice speaks it
    assert r["state"]["step"] == "confirm"


def test_turn_with_key_offers_clip_url(monkeypatch):
    r = client(monkeypatch, key="k").post("/api/turn", json={"input": {"kind": "start"}}).json()
    url = r["parts"][0]["clip_url"]
    assert url.startswith("/api/tts?text=") and "sig=" in url


def test_tts_rejects_unsigned_text(monkeypatch):
    assert client(monkeypatch).get("/api/tts", params={"text": "kuch bhi", "sig": "0" * 32}).status_code == 403


def test_tts_without_key_says_key_not_set(monkeypatch):
    text = "कोई नई लाइन"
    r = client(monkeypatch).get("/api/tts", params={"text": text, "sig": main.sign(text)})
    assert r.status_code == 404 and r.json() == {"error": "key not set"}


def test_tts_with_key_uses_bulbul(monkeypatch):
    monkeypatch.setattr(speech, "bulbul", lambda text: b"ID3fake")
    text = "एक और लाइन"
    r = client(monkeypatch, key="test").get("/api/tts", params={"text": text, "sig": main.sign(text)})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"


def test_stt_without_key(monkeypatch):
    r = client(monkeypatch).post("/api/stt", files={"file": ("a.webm", b"x", "audio/webm")})
    assert r.status_code == 503 and r.json() == {"error": "key not set"}


def test_stt_with_key(monkeypatch):
    monkeypatch.setattr(speech, "saaras", lambda audio, ct: "सुनीता देवी")
    r = client(monkeypatch, key="test").post("/api/stt", files={"file": ("a.webm", b"x", "audio/webm")})
    assert r.json() == {"text": "सुनीता देवी"}


def test_status(monkeypatch):
    assert client(monkeypatch).get("/api/status").json()["sarvam"] is False
    assert client(monkeypatch, key="k").get("/api/status").json()["sarvam"] is True


def test_recorded_clips_play_without_key(monkeypatch):
    c = client(monkeypatch)
    r = c.post("/api/turn", json={"input": {"kind": "start"}}).json()
    url = r["parts"][0]["clip_url"]
    assert url, "the greeting has a recorded clip"
    audio = c.get(url)
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg"


def test_every_indexed_clip_exists():
    for text, name in speech._INDEX.items():
        assert (speech.AUDIO_DIR / name).is_file(), text


def test_saaras_sends_a_bare_content_type(monkeypatch):
    """Chrome reports "audio/webm;codecs=opus"; Sarvam only accepts the bare type."""
    sent = {}

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"transcript": "हाँ।"}

    def fake_post(url, headers, files, data, timeout):
        sent.update(files=files, data=data)
        return Reply()

    monkeypatch.setenv("SARVAM_API", "k")
    monkeypatch.setattr(speech.httpx, "post", fake_post)
    assert speech.saaras(b"audio", "audio/webm;codecs=opus") == "हाँ।"
    assert sent["files"]["file"][0] == "speech.webm" and sent["files"]["file"][2] == "audio/webm"
    speech.saaras(b"audio", "audio/mp4")
    assert sent["files"]["file"][0] == "speech.m4a" and sent["files"]["file"][2] == "audio/mp4"
    assert sent["data"]["language_code"] == "hi-IN"


def test_status_names_the_voices(monkeypatch):
    s = client(monkeypatch).get("/api/status").json()
    assert s["tts_voice"] == "bulbul:v4-flash / ritu_hi_medical" and s["stt_model"] == "saaras:v4"


def test_live_clips_are_kept_in_memory_not_on_disk(monkeypatch, tmp_path):
    """A spoken line can name a person, so nothing generated for a visit is written to disk."""
    calls = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            import base64
            return {"audios": [base64.b64encode(b"ID3audio").decode()]}

    def fake_post(url, headers, json, timeout):
        calls.append(json["text"])
        return Reply()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SARVAM_API", "k")
    monkeypatch.setattr(speech.httpx, "post", fake_post)
    monkeypatch.setattr(speech, "_cache", type(speech._cache)())
    text = "सुनीता देवी, रामपुर। बीपी 150 बाय 90। सही है? (test)"
    assert speech.generate(text) == b"ID3audio"
    assert speech.generate(text) == b"ID3audio"      # the second request reuses the clip
    assert calls == [text]
    assert list(tmp_path.iterdir()) == []
    assert not hasattr(speech, "CACHE_DIR")
