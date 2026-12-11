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
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "orders.db"))  # kept voice files go to a temp folder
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
    assert "Lux Soap" in body["text"]  # names as they are
    assert "सही है" in sent[1][1]["json"]["text"]  # the fixed tail, in Devanagari, made apart
    tts.speak("ABC Traders, 10 carton Lux Soap. Sahi hai? Haan pakka bolein.")
    assert len(sent) == 2  # the same line again comes from the cache: paid once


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


def _mp3(tag):
    return b"ID3\x03\x00\x00\x00\x00\x00\x02xx" + b"\xff\xf3" + tag.encode()


def test_fixed_sentences_are_made_once_and_kept_on_disk(monkeypatch, tmp_path):
    """Owner, 11 Dec: the fixed lines are made once; an order pays only for its own part."""
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "orders.db"))
    sent = []

    def post(url, **kw):
        sent.append(kw["json"]["text"])
        return _Resp(body={"audios": [base64.b64encode(_mp3(kw["json"]["text"][:6])).decode()]})
    monkeypatch.setattr(tts.httpx, "post", post)

    audio, kind = tts.speak("Gupta Kirana, 10 carton Lux Soap, delivery kal. Sahi hai? Haan pakka bolein.")
    assert kind == "audio/mpeg" and len(sent) == 2
    assert "Sahi hai" not in sent[0] and "सही है" in sent[1]  # order part, then the fixed tail
    assert audio.count(b"ID3") == 1  # one tag at the front: the pieces join into one stream
    assert list((tmp_path / "voice-cache" / "ritu").glob("*.mp3"))  # the tail is on disk

    sent.clear()
    tts._cache.clear()  # even after a restart (memory cache gone) the tail comes from disk
    tts.speak("Jain Brothers, 4 carton Colgate Toothpaste, delivery parso. Sahi hai? Haan pakka bolein.")
    assert len(sent) == 1 and "Jain Brothers" in sent[0] and "सही" not in sent[0]

    sent.clear()
    tts._cache.clear()
    tts.speak("Awaaz saaf nahi aayi, dobara bolein.")
    tts._cache.clear()
    tts.speak("Awaaz saaf nahi aayi, dobara bolein.")
    assert len(sent) == 1  # a whole fixed line: paid once, ever


def test_split_heads_and_tails():
    assert tts._split("Samjha nahi. Haan pakka bolein.") == ("Samjha nahi.", "", "Haan pakka bolein.")
    assert tts._split("Pehle ye batayein: Kaun sa soap brand?") == ("Pehle ye batayein:", "Kaun sa soap brand?", "")
    assert tts._split("Boliye, main sun raha hoon.") == ("", "", "Boliye, main sun raha hoon.")
    assert tts._split("Order 6 save ho gaya.") == ("", "Order 6 save ho gaya.", "")


def test_prewarm_makes_every_fixed_sentence(monkeypatch, tmp_path):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "orders.db"))
    monkeypatch.setattr(tts.httpx, "post", lambda url, **kw: _Resp())
    n = tts.prewarm()
    assert n == len(tts.FIXED_LINES + tts.FIXED_TAILS + tts.FIXED_HEADS)
    assert len(list((tmp_path / "voice-cache" / "ritu").glob("*.mp3"))) == n
