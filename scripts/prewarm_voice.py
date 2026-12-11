"""Make the app's fixed sentences once in the Sarvam voice and keep them on disk
(next to the database), so they are never paid for again. Needs SARVAM_API_KEY.

    python scripts/prewarm_voice.py
    # on the VPS: sudo docker compose exec bol-ke-order python scripts/prewarm_voice.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import tts  # noqa: E402

if __name__ == "__main__":
    if tts.engine() != "sarvam":
        raise SystemExit("Sarvam voice is off (no SARVAM_API_KEY, or BKO_TTS=piper): nothing to make")
    n = tts.prewarm()
    print(f"{n} fixed sentences ready in {tts._store_dir()} ({tts.speaker()})")
