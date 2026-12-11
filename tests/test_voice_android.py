"""Android Chrome/Edge (11 Dec 2026): the server's Piper voice came back (200 in the logs)
but the phone spoke in its default voice. A new Audio() started after the fetch counts as
autoplay and can be blocked, and the app then fell back to the browser voice silently.
Now one audio element is unlocked on the first tap and reused, a blocked play says why,
and the read-back line replays on a tap."""
import base64
import os
import re

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")


def _js():
    with open(os.path.join(STATIC, "app.js"), encoding="utf-8") as f:
        return f.read()


def _speak(js):
    return js[js.index("async function speak(text)"):js.index("async function browserSpeak(text)")]


def test_server_voice_reuses_one_unlocked_audio_element():
    js = _js()
    assert "new Audio(url)" not in js  # a fresh element per read-back was the blocked autoplay
    assert "const a = voiceEl;" in _speak(js)
    assert re.search(r"\['pointerdown', 'touchend', 'keydown'\]\.forEach\(\(ev\) => document\.addEventListener\(ev, unlockVoice", js)


def test_unlock_clip_is_a_real_short_silent_wav():
    m = re.search(r"const SILENT_WAV = 'data:audio/wav;base64,([^']+)'", _js())
    wav = base64.b64decode(m.group(1))
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE" and len(wav) < 1000
    assert set(wav[44:]) == {128}  # 8-bit silence


def test_blocked_voice_is_reported_not_silent():
    body = _speak(_js())
    assert "voiceIssue(why)" in body and "e.name" in body  # e.g. NotAllowedError shown to staff


def test_read_back_line_replays_on_tap():
    assert "$('cfSay').onclick = () => speak(d.say)" in _js()
