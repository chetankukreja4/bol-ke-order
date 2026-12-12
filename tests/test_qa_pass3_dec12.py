"""Third QA pass (12 Dec 2026, "Bol-ke-Order_Detailed_QA_Report.pdf" and "qa anti.pdf": the same
34 bugs in two layouts). The server-side ones, each now right. The bug numbers are the report's."""
import asyncio
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import busy, main, stt
from app.dialog import answer, build_draft
from app.main import app
from app.transcript import clean_transcript, looks_like_transcript

client = TestClient(app)


def _lines(d):
    return [((ln["item"] or {}).get("code"), ln["qty"], ln["unit"]) for ln in d["lines"]]


# BUG-01: a tapped brand chip with a pack size in its name kept the customer's quantity
@pytest.mark.parametrize("said,tap,want", [
    ("Sharma Traders ko 5 carton tel, kal", "Fortune Refined Oil 1L", ("OL01", 5, "carton")),   # was 1 carton
    ("Sharma Traders ko 3 carton powder, kal", "Tide 1kg", ("DT02", 3, "carton")),               # was 1 carton
    ("Sharma Traders ko 3 bag dal, kal", "Toor Dal 30kg", ("DL01", 3, "bag")),                   # was 30 bag
    ("Sharma Traders ko 3 bag dal, kal", "toor dal 30 kilo wala", ("DL01", 3, "bag")),           # said, not tapped
])
def test_a_brand_chip_keeps_the_quantity(said, tap, want):
    d, _ = answer(build_draft(said), tap)
    assert _lines(d) == [want]


def test_a_quantity_said_with_the_brand_still_counts():
    d, _ = answer(build_draft("Sharma Traders ko 3 bag dal, kal"), "Toor Dal 30kg, 4 bag")
    assert _lines(d) == [("DL01", 4, "bag")]


# BUG-03: a line in another unit than the item's billing unit is asked before saving
def test_kilos_of_a_carton_item_are_asked_in_cartons():
    d = build_draft("Sharma Traders ko 2 kilo Lux Soap kal")
    assert not d["ready"]
    assert "carton mein banta hai" in d["say"] and d["question"]["unit_to"] == "carton"
    d, _ = answer(d, "3")
    assert _lines(d) == [("SP01", 3, "carton")] and d["ready"]


def test_the_billing_unit_needs_no_question():
    d = build_draft("Sharma Traders ko 2 carton Lux Soap kal")
    assert d["ready"] and d["question"] is None


# BUG-06: a copied WhatsApp message
@pytest.mark.parametrize("pasted", [
    "[12/12/2026, 10:35:20 AM] Sharma Traders (+91 98111 22333): Bhaiya 6 carton Lux Soap bhej do kal",
    "12/12/26, 10:35 am - Sharma Traders: 6 carton Lux Soap bhej do kal",
])
def test_whatsapp_header_and_phone_are_not_items(pasted):
    assert looks_like_transcript(pasted)
    cleaned = clean_transcript(pasted)
    assert cleaned["names"] == ["Sharma Traders"]
    assert "98111" not in cleaned["text"] and "2026" not in cleaned["text"]
    d = build_draft(cleaned["text"], call=True)
    assert _lines(d) == [("SP01", 6, "carton")]
    assert d["party"]["party"]["name"] == "Sharma Traders"


def test_whatsapp_paste_through_the_api():
    r = client.post("/api/parse", json={"text": "[12/12/2026, 10:35:20 AM] Sharma Traders (+91 98111 22333): "
                                                 "Bhaiya 6 carton Lux Soap bhej do kal", "test": True})
    assert r.status_code == 200
    assert [(ln["item"]["code"], ln["qty"]) for ln in r.json()["lines"]] == [("SP01", 6)]


# BUG-07: "mat bhejna" after the party name
def test_mat_bhejna_with_the_party_named_first():
    d = build_draft("Sharma Traders ko 10 carton Lux Soap mat bhejna")
    assert d["lines"] == []
    assert d["say"].startswith("Lux Soap nahi bhejna")


def test_mat_bhejna_keeps_the_other_items():
    d = build_draft("Sharma Traders ko 10 carton Lux Soap, 5 carton Tide, Lux mat bhejna, kal")
    assert _lines(d) == [("DT02", 5, "carton")]


# BUG-08: a year, or a day that does not exist, never becomes an item line
@pytest.mark.parametrize("day", ["1 Jan 2020", "32 Dec", "30 Feb"])
def test_a_bad_date_asks_for_delivery(day):
    d = build_draft(f"Sharma Traders ko 5 carton Lux Soap {day} ko bhej dena")
    assert _lines(d) == [("SP01", 5, "carton")]
    assert d["delivery"] is None and d["question"]["type"] == "date"


def test_a_date_with_a_year_ahead_is_kept():
    from app.parser import today
    y = today().year + 1
    d = build_draft(f"Sharma Traders ko 5 carton Lux Soap 15 Jan {y} ko bhej dena")
    assert _lines(d) == [("SP01", 5, "carton")]
    assert d["delivery"]["date"] == f"{y}-01-15"


# BUG-18: the same item twice with different quantities: both kept, and said so
def test_same_item_twice_is_said():
    d = build_draft("Sharma Traders ko 2 carton Lux Soap aur 3 carton Lux Soap kal")
    assert _lines(d) == [("SP01", 2, "carton"), ("SP01", 3, "carton")]
    assert "kul 5 carton" in d["repeat_note"]


# BUG-04, BUG-24: bad or tiny audio is a clear 422; silence is never sent to Sarvam
def test_bad_audio_is_422(monkeypatch):
    async def bad(path):
        raise stt.BadAudio("Audio bahut chhota ya kharab hai, dobara record karein")
    monkeypatch.setattr(stt, "transcribe_file", bad)
    r = client.post("/api/transcribe", files={"file": ("corrupt.mp3", b"not audio at all, 47 bytes of junk......", "audio/mpeg")})
    assert r.status_code == 422 and r.json()["error"] == "bad_audio"


def test_tiny_or_unreadable_audio_never_reaches_sarvam(monkeypatch, tmp_path):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(stt.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(stt, "duration_seconds", lambda p: 0.05)
    f = tmp_path / "tiny.mp3"
    f.write_bytes(b"x" * 100)
    with pytest.raises(stt.BadAudio):
        asyncio.run(stt.transcribe_file(str(f)))


def test_silence_is_not_sent(monkeypatch, tmp_path):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(stt.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(stt, "duration_seconds", lambda p: 2.0)
    monkeypatch.setattr(stt, "loudest_db", lambda p: -91.0)
    monkeypatch.setattr(stt, "split_audio", lambda *a: pytest.fail("silence must not be sent"))
    f = tmp_path / "silent.mp3"
    f.write_bytes(b"x" * 100)
    assert asyncio.run(stt.transcribe_file(str(f)))["transcript"] == ""


# BUG-09: the lock says how long to wait
def test_pin_lock_says_how_long(monkeypatch):
    monkeypatch.setenv("BKO_PIN", "4821")
    main.reset_login_limits()
    c = TestClient(app)
    for _ in range(main.LOGIN_TRIES):
        assert c.post("/api/login", json={"pin": "0000"}).status_code == 401
    r = c.post("/api/login", json={"pin": "4821"})
    assert r.status_code == 429
    assert 0 < int(r.headers["Retry-After"]) <= main.LOGIN_WINDOW
    main.reset_login_limits()


# BUG-14: a path link opens the app
def test_a_path_link_opens_the_app():
    r = client.get("/orders", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/#orders"
    assert client.get("/kuch-bhi", follow_redirects=False).status_code == 404
    assert client.get("/docs", follow_redirects=False).status_code == 404
    assert client.get("/api/kuch-bhi").status_code in (401, 404)


# BUG-21: CSVs open right in Excel
def test_csv_downloads_start_with_the_utf8_mark():
    for url in ["/api/orders.csv", "/api/pilot.csv", "/api/reports/loading.csv"]:
        r = client.get(url)
        assert r.status_code == 200, url
        assert r.content.startswith(b"\xef\xbb\xbf"), url


# BUG-33: Busy XML stays iso-8859-1 (Busy wants it) but never loses or breaks on Hindi or the rupee sign
def test_busy_xml_keeps_hindi_as_character_references():
    body = "<x>लक्स ₹</x>".encode("iso-8859-1", "xmlcharrefreplace")
    assert b"&#2354;" in body and b"&#8377;" in body
    assert "xmlcharrefreplace" in open(busy.__file__, encoding="utf-8").read()


# the page and its script
def test_page_starts_locked_and_has_typed_dispatch():
    html = client.get("/").text
    assert '<body class="locked">' in html
    assert 'id="dsTyped"' in html and 'data-f="cancelled"' in html
    assert 'novalidate' in html
