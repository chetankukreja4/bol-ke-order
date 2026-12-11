"""12 Dec 2026: Sarvam ran out of credits (402) the day before the finale. The app spoke in the
local male Piper voice without saying why, and on Android the mic gave nothing. Now both say so,
and the phone switches to its own recogniser."""
import asyncio
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["BKO_NO_DOTENV"] = "1"

import httpx
import pytest
from fastapi.testclient import TestClient

from app import stt, tts
from app.main import app

client = TestClient(app)
ROOT = os.path.join(os.path.dirname(__file__), "..")


class _Resp:
    def __init__(self, status):
        self.status_code = status
        self.request = httpx.Request("POST", "https://api.sarvam.ai/x")
        self.text = '{"error":{"message":"No credits available."}}'

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=self.request, response=httpx.Response(self.status_code))

    def json(self):
        return {}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    tts.reset()
    tts.last_problem = None
    yield
    tts.reset()
    tts.last_problem = None


def test_no_credits_voice_is_said_not_hidden(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: _Resp(402))
    monkeypatch.setattr(tts, "piper_available", lambda: True)
    monkeypatch.setattr(tts, "_synthesize", lambda line: (b"RIFFwav", "audio/wav"))
    r = client.post("/api/speak", json={"text": "Lux Soap ab 8 carton."})
    assert r.status_code == 200 and r.content == b"RIFFwav"
    assert r.headers["x-voice-note"] == "Sarvam ke credits khatam"  # the page shows it once
    assert r.headers["cache-control"] == "no-store"  # the stand-in voice is not kept by the phone


def test_voice_note_goes_once_sarvam_speaks_again(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    tts.last_problem = "Sarvam ke credits khatam"
    monkeypatch.setattr(tts, "_sarvam_line", lambda text: (b"ID3mp3", "audio/mpeg"))
    r = client.post("/api/speak", json={"text": "Theek hai."})
    assert r.status_code == 200 and "x-voice-note" not in r.headers


def test_no_credits_speech_to_text_is_one_quick_clear_error(monkeypatch, tmp_path):
    calls = []

    class _Client:
        async def post(self, *a, **kw):
            calls.append(1)
            return _Resp(402)

    clip = tmp_path / "a.wav"
    clip.write_bytes(b"RIFF....")
    with pytest.raises(stt.NoCredits):
        asyncio.run(stt._transcribe_chunk(_Client(), str(clip), "test-key"))
    assert len(calls) == 1  # no slow retries


def test_transcribe_says_no_credits(monkeypatch):
    async def none_left(path):
        raise stt.NoCredits("Sarvam ke credits khatam")
    monkeypatch.setattr(stt, "transcribe_file", none_left)
    r = client.post("/api/transcribe", files={"file": ("mic.webm", b"\x1aE\xdf\xa3 audio", "audio/webm")})
    assert r.status_code == 503 and r.json()["error"] == "no_credits"


def test_the_page_switches_to_the_phones_recogniser():
    js = open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8").read()
    assert "if (sarvamOk && !state.sttDown) return 'sarvam';" in js
    assert "e?.data?.error !== 'no_credits'" in js
    assert "r.headers.get('X-Voice-Note')" in js
