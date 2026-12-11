"""The app's spoken read-back in a local Hindi voice (Piper, hi_IN "pratham").

The browser's own voice sounds robotic and mangles Hinglish. Piper runs on the
server's CPU (about 0.1 s per line), needs no key and no internet, and costs
nothing per order. Without the voice model the browser voice is used, so the
app still starts and works with nothing downloaded.

The Hindi voice reads Roman letters as English. So the Hinglish words the app
says ("Sahi hai? Haan pakka bolein.") are turned into Devanagari first, while
item and party names stay in Roman letters, where the English reading is what
shops say ("Lux Soap", "Fortune Refined Oil"). Digits are read in Hindi.

Get the model: python scripts/get_voice.py (the Docker image does it at build).

The owner's chosen voice (from the samples on 9 Dec: Sarvam Bulbul v3 "ritu",
a woman's voice) is used when SARVAM_API_KEY is set: Sarvam's text-to-speech,
online and paid (about Rs 3 per 1,000 characters, so a read-back line costs
paise; every line is cached). If Sarvam fails or there is no key, Piper speaks.
BKO_TTS=piper keeps Piper only; BKO_TTS_SPEAKER picks another Bulbul voice.
"""
import io
import os
import re
import shutil
import subprocess
import threading
import wave
from collections import OrderedDict

import base64

import httpx

ROOT = os.path.join(os.path.dirname(__file__), "..")
VOICE = "hi_IN-pratham-medium"
MODEL_PATH = os.getenv("BKO_VOICE_MODEL", os.path.join(ROOT, "models", f"{VOICE}.onnx"))
MAX_CHARS = 600  # a read-back is a few hundred characters
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_TTS_MODEL = "bulbul:v3"

# Sentences the app says again and again, word for word. In the Sarvam voice each is
# made once and kept on disk (next to the database, so it survives restarts); a line
# that starts or ends with one pays only for the part in between. (Owner, 11 Dec.)
FIXED_LINES = (
    "Boliye, main sun raha hoon.", "Awaaz saaf nahi aayi, dobara bolein.",
    "Saari lines hat gayi. Order dobara bolein.", "Theek hai, cancel.",
    "Kis party ka maal gaya? Party ka naam ya order number bolein.",
    "Kis item ki quantity badalni hai? Item ka naam bolein.", "Aaj jaane wala koi order baaki nahi hai.",
)
FIXED_TAILS = ("Sahi hai? Haan pakka bolein.", "Delivery kab? Aaj, kal ya parso?", "Haan pakka bolein.")
FIXED_HEADS = ("Theek hai, kuch nahi badla.", "Samjha nahi.", "Pehle ye batayein:")


def _store_dir():
    db = os.getenv("DB_PATH", os.path.join(ROOT, "data", "orders.db"))
    return os.path.join(os.path.dirname(os.path.abspath(db)), "voice-cache")
CACHE_SIZE = 300

# Every Hinglish word the app itself says, in Devanagari. Names and English
# words (order, party, carton, delivery, truck) are left as they are.
HINGLISH = {
    "aaj": "आज", "aapne": "आपने", "aaya": "आया", "aayi": "आई", "alag": "अलग", "aur": "और", "awaaz": "आवाज़",
    "badalni": "बदलनी", "badla": "बदला", "bahut": "बहुत", "batayein": "बताएँ", "bheja": "भेजा", "bolein": "बोलें",
    "boliye": "बोलिए", "bolo": "बोलो", "chahiye": "चाहिए", "chuka": "चुका", "do": "दो", "dobara": "दोबारा",
    "doosri": "दूसरी", "ek": "एक", "gaya": "गया", "gaye": "गए", "haan": "हाँ", "hai": "है", "hain": "हैं",
    "hi": "ही", "ho": "हो", "hoon": "हूँ", "hota": "होता", "ja": "जा", "ji": "जी", "ka": "का", "kab": "कब",
    "kahe": "कहे", "kaise": "कैसे", "kal": "कल", "karein": "करें", "kaun": "कौन", "ke": "के", "khula": "खुला",
    "khule": "खुले", "ki": "की", "kis": "किस", "kitna": "कितना", "ko": "को", "koi": "कोई", "kuch": "कुछ",
    "kya": "क्या", "maal": "माल", "main": "मैं", "matlab": "मतलब", "mila": "मिला", "naam": "नाम",
    "nahi": "नहीं", "nahin": "नहीं", "pakka": "पक्का", "par": "पर", "parso": "परसों", "pehle": "पहले",
    "raha": "रहा", "saaf": "साफ़", "sa": "सा", "sahi": "सही", "samjha": "समझा", "se": "से", "sun": "सुन",
    "sune": "सुने", "theek": "ठीक", "wala": "वाला", "ya": "या", "ye": "ये", "zyada": "ज़्यादा",
    "dal": "दाल", "sabun": "साबुन", "tel": "तेल", "tarikh": "तारीख",
}

_WORD = re.compile(r"[A-Za-z]+")
_cache = OrderedDict()
_voice = None
_lock = threading.Lock()


def clean(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").replace("🔊", "")).strip()
    return text[:MAX_CHARS]


def _names():
    """Item and party names as the app says them (full, and without size words
    like '1L'), longest first, so "Main Road Stores" is never turned into Hindi."""
    from .catalog import CATALOG, PARTIES
    out = set()
    for n in [i["name"] for i in CATALOG] + [p["name"] for p in PARTIES]:
        out.add(n)
        short = " ".join(w for w in n.split() if not any(ch.isdigit() for ch in w))
        if short:
            out.add(short)
    return sorted(out, key=len, reverse=True)


def to_speech_text(text: str) -> str:
    """'Sahi hai? Haan pakka bolein.' -> 'सही है? हाँ पक्का बोलें।'"""
    text = clean(text)
    # "Pakka nahi hoon. 'mini champ 1' matlab ...": quotes round what was heard, not inch marks
    text = re.sub(r"(?<!\w)'([a-z][^']*)'(?=\s+matlab\b)", r"\1", text)
    kept = []

    def hold(m):
        kept.append(m.group(0))
        return f"\x00{len(kept) - 1}\x00"

    names = [n for n in _names() if any(w.lower() in HINGLISH for w in _WORD.findall(n))]
    if names:
        text = re.sub(r"\b(?:" + "|".join(re.escape(n) for n in names) + r")\b", hold, text, flags=re.I)
    text = _WORD.sub(lambda m: HINGLISH.get(m.group(0).lower(), m.group(0)), text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)
    text = spoken_sizes(text)
    return re.sub(r"(?<!\d)\.(?!\d)", "।", text)  # a full stop, not a decimal point


# Sizes in item names, the way a shop says them: 'Elbow 3/4"' -> "पौना इंच",
# "Bush 2x1''" -> "2 बाय 1 इंच", "1.5hp" -> "डेढ़ hp". Without this the voice says
# "teen slash chaar", "do x ek", "ek dashamlav paanch", and drops the inch.
_INCH_MARK = r"(?:''|\"|”|″|’’|'|’)"


def _say_number(v):
    whole, part = int(v), round(v - int(v), 2)
    if part == 0:
        return str(whole)
    if whole == 0:
        return {0.25: "पाव", 0.5: "आधा", 0.75: "पौना"}.get(part)
    if part == 0.5:
        return {1: "डेढ़", 2: "ढाई"}.get(whole, f"साढ़े {whole}")
    if part == 0.25:
        return f"सवा {whole}"
    if part == 0.75:
        return f"पौने {whole + 1}"
    return None


def _say(m, v):
    return _say_number(v) or m.group(0)


def spoken_sizes(text):
    if not re.search(r"\d", text):
        return text
    t = re.sub(r"(\d)\s*mm\s*(?=[xX]\s*\d)", r"\1", text, flags=re.I)  # "110mmx63mm" = 110 by 63 mm
    t = re.sub(r"(\d)\s*[*×xX]\s*(?=\d)", r"\1 बाय ", t)  # 2x1, 1*1/2
    t = re.sub(r"(\d)\*", r"\1 डिग्री", t)  # "Elbow 1'' 45*": the bend angle
    t = re.sub(r"(?<![\d.])(\d)\s+(\d{1,2})\s*/\s*(2|4|8)(?![\d/])",  # 1 1/2
               lambda m: _say(m, int(m[1]) + int(m[2]) / int(m[3])), t)
    t = re.sub(r"(?<![\d./])(\d{1,2})\s*/\s*(2|4|8)(?![\d/])",  # 3/4
               lambda m: _say(m, int(m[1]) / int(m[2])) if int(m[1]) < int(m[2]) else m[0], t)
    t = re.sub(r"(?<![\d.])(\d+)\.(25|5|75)(?![\d.])", lambda m: _say(m, float(m[0])), t)  # 1.5, 1.25
    t = re.sub(r"(?<=[\dऀ-ॿ])\s*" + _INCH_MARK, " इंच", t)
    t = re.sub(r"(?<=[\dऀ-ॿ])\s*kgs?\b", " किलो", t, flags=re.I)  # "6kg ISI" was "chhah k g"
    t = re.sub(r"(?<=\d)\s*ltrs?\b", " लीटर", t, flags=re.I)  # tank "1000 Ltr", "500ltr"
    t = re.sub(r"(?<=\d)\s*/\s*L\b", " लेयर", t)  # "Ten-X 10/L" = 10 layer
    t = re.sub(r"(?<=\d)\s*mm\b", " एमएम", t, flags=re.I)  # "110mm"
    t = re.sub(r"\bPn\s*-?\s*(?=\d)", "पीएन ", t, flags=re.I)  # "Pn-6"
    return re.sub(r"([ऀ-ॿ])(?=[A-Za-z])", r"\1 ", t)  # "डेढ़hp" -> "डेढ़ hp"


def engine() -> str:
    """'sarvam' (the owner's chosen voice, needs the key) or 'piper' (local)."""
    want = os.getenv("BKO_TTS", "").strip().lower()
    if want != "piper" and os.getenv("SARVAM_API_KEY"):
        return "sarvam"
    return "piper"


def speaker() -> str:
    return os.getenv("BKO_TTS_SPEAKER", "").strip().lower() or "ritu"


def available() -> bool:
    """Some server voice can speak: Sarvam (key set) or the local Piper model."""
    return engine() == "sarvam" or piper_available()


def piper_available() -> bool:
    if not os.path.exists(MODEL_PATH):
        return False
    try:
        import piper  # noqa: F401
    except ImportError:
        return False
    return True


def reset():
    """Forget the loaded voice and cached audio (tests, or after changing the model)."""
    global _voice
    _voice = None
    _cache.clear()


def _load():
    global _voice
    if _voice is None:
        from piper import PiperVoice
        _voice = PiperVoice.load(MODEL_PATH)
    return _voice


def _synthesize(text: str):
    """(audio bytes, content type) for one line already in speech text. mp3 when
    ffmpeg is there (smaller on mobile data), otherwise wav."""
    with _lock:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            _load().synthesize_wav(text, wf)
    wav = buf.getvalue()
    if shutil.which("ffmpeg"):
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "wav", "-i", "pipe:0", "-b:a", "48k", "-f", "mp3", "pipe:1"],
                           input=wav, capture_output=True)
        if r.returncode == 0 and r.stdout:
            return r.stdout, "audio/mpeg"
    return wav, "audio/wav"


def _sarvam(text: str):
    """(mp3 bytes, content type) from Sarvam Bulbul in the chosen voice."""
    r = httpx.post(SARVAM_TTS_URL, timeout=20, headers={"api-subscription-key": os.getenv("SARVAM_API_KEY", "")},
                   json={"text": text, "language_code": "hi-IN", "model": SARVAM_TTS_MODEL,
                         "speaker": speaker(), "output_audio_codec": "mp3", "pace": 1.0})
    r.raise_for_status()
    audios = r.json().get("audios") or []
    if not audios:
        raise ValueError("Sarvam gave no audio")
    return base64.b64decode("".join(audios)), "audio/mpeg"


def _split(text: str):
    """(head, middle, tail) of a line in the app's own words: head / tail are fixed
    sentences (or ""), the middle is what changes from order to order."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if t in FIXED_LINES or t in FIXED_TAILS:
        return "", "", t
    head = next((h for h in FIXED_HEADS if t.startswith(h + " ")), "")
    if head:
        t = t[len(head):].strip()
    if t in FIXED_TAILS:
        return head, "", t
    tail = next((x for x in FIXED_TAILS if t.endswith(" " + x)), "")
    if tail:
        t = t[: -len(tail)].strip()
    return head, t, tail


def _fixed(text: str):
    """mp3 of a fixed sentence in the Sarvam voice: from disk, else made once and kept."""
    import hashlib
    name = hashlib.sha1(f"{SARVAM_TTS_MODEL}|{speaker()}|{text}".encode()).hexdigest()[:20] + ".mp3"
    path = os.path.join(_store_dir(), speaker(), name)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    audio, _ = _sarvam(to_speech_text(text))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(audio)
    os.replace(tmp, path)
    return audio


def _strip_id3(mp3: bytes) -> bytes:
    """An mp3 piece without its leading ID3 tag, so pieces join into one clean stream."""
    if mp3[:3] == b"ID3" and len(mp3) > 10:
        size = (mp3[6] << 21) | (mp3[7] << 14) | (mp3[8] << 7) | mp3[9]
        return mp3[10 + size:]
    return mp3


def _sarvam_line(text: str):
    """The whole line in the Sarvam voice, fixed parts from disk, the rest made now."""
    head, middle, tail = _split(text)
    parts = []
    if head:
        parts.append(_fixed(head))
    if middle:
        parts.append(_sarvam(to_speech_text(middle))[0])
    if tail:
        parts.append(_fixed(tail))
    return parts[0] + b"".join(_strip_id3(p) for p in parts[1:]), "audio/mpeg"


def prewarm():
    """Make every fixed sentence once (run after a deploy, or it happens on first use)."""
    done = 0
    for t in FIXED_LINES + FIXED_TAILS + FIXED_HEADS:
        _fixed(t)
        done += 1
    return done


last_problem = None  # why the chosen Sarvam voice did not speak the last line (None = it did)


def speak(text: str):
    """Audio for one line the app says, from the cache when said before: the chosen
    Sarvam voice when the key is set, else (or when Sarvam fails) Piper."""
    line = to_speech_text(text)
    use = engine()
    key = (use, speaker() if use == "sarvam" else "", line)
    global last_problem
    if key in _cache:
        _cache.move_to_end(key)
        if use == "sarvam":
            last_problem = None
        return _cache[key]
    out = None
    if use == "sarvam":
        try:
            out = _sarvam_line(clean(text))
            last_problem = None
        except (httpx.HTTPError, ValueError, KeyError, OSError) as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            last_problem = "Sarvam ke credits khatam" if code == 402 else f"Sarvam awaaz nahi de raha ({code or type(e).__name__})"
            print(f"WARNING: Sarvam text-to-speech failed: {last_problem}", flush=True)
            if not piper_available():
                raise
    if out is None:
        out = _synthesize(line)
        key = ("piper", "", line)
    _cache[key] = out
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return out
