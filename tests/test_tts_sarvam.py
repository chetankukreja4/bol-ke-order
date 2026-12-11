"""The owner's chosen read-back voice (11 Dec 2026): Sarvam Bulbul v3 "ritu", picked from the
9 Dec voice samples, while the app had always spoken in Piper "pratham". Sarvam speaks when
the key is set; Piper when there is no key, when BKO_TTS=piper, or when Sarvam fails."""
import base64
import os

os.environ["BKO_NO_DOTENV"] = "1"

import httpx
import pytest

from app import tts

MP3 = b"ID3fake-mp3"


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {"request_id": "r1", "audios": [base64.b64encode(MP3).decode()]}
        self.request = httpx.Request("POST", tts.SARVAM_TTS_URL)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=self.request, response=httpx.Response(self.status_code))

    def json(self):
        return self._body


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    tts._cache.clear()
    monkeypatch.delenv("BKO_TTS", raising=False)
    monkeypatch.delenv("BKO_TTS_SPEAKER", raising=False)
    yield
    tts._cache.clear()


def test_with_the_key_the_chosen_sarvam_voice_speaks(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    sent = []
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: sent.append((url, kw)) or _Resp())
    audio, kind = tts.speak("ABC Traders, 10 carton Lux Soap. Sahi hai? Haan pakka bolein.")
    assert (audio, kind) == (MP3, "audio/mpeg")
    url, kw = sent[0]
    assert url == "https://api.sarvam.ai/text-to-speech" and kw["headers"]["api-subscription-key"] == "test-key"
    body = kw["json"]
    assert body["model"] == "bulbul:v3" and body["speaker"] == "ritu" and body["language_code"] == "hi-IN"
    assert body["output_audio_codec"] == "mp3"
    assert "सही है" in body["text"] and "Lux Soap" in body["text"]  # Hindi words in Devanagari, names as they are
    tts.speak("ABC Traders, 10 carton Lux Soap. Sahi hai? Haan pakka bolein.")
    assert len(sent) == 1  # the same line again comes from the cache: paid once


def test_sarvam_failing_falls_back_to_piper(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: _Resp(status=429))
    monkeypatch.setattr(tts, "piper_available", lambda: True)
    monkeypatch.setattr(tts, "_synthesize", lambda line: (b"RIFFwav", "audio/wav"))
    assert tts.speak("Order 6 save ho gaya.") == (b"RIFFwav", "audio/wav")


def test_piper_only_when_asked_or_without_a_key(monkeypatch):
    called = []
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: called.append(url) or _Resp())
    monkeypatch.setattr(tts, "_synthesize", lambda line: (b"RIFFwav", "audio/wav"))
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setenv("BKO_TTS", "piper")
    assert tts.engine() == "piper" and tts.speak("Theek hai.")[1] == "audio/wav"
    monkeypatch.delenv("BKO_TTS")
    monkeypatch.delenv("SARVAM_API_KEY")
    assert tts.engine() == "piper" and tts.speak("Theek hai.")[1] == "audio/wav"
    assert called == []


def test_speaker_can_be_changed(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setenv("BKO_TTS_SPEAKER", "Shubh")
    sent = []
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: sent.append(kw["json"]) or _Resp())
    tts.speak("Theek hai.")
    assert sent[0]["speaker"] == "shubh"
