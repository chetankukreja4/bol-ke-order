"""Bol-ke-Poochho (12 Dec): a question on the order mic is answered from the saved orders, never made
into an order, and an order is never taken for a question."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

from fastapi.testclient import TestClient

from app import db
from app.main import app

client = TestClient(app)


def _ask(text):
    return client.post("/api/parse", json={"text": text, "source": "typed"}).json()


def _order(text):
    d = _ask(text)
    assert d.get("ready"), d
    return client.post("/api/orders", json={"draft": d}).json()["id"]


def _fresh():
    with db._conn() as c:
        c.execute("DELETE FROM orders")
        c.execute("DELETE FROM dispatches")


def test_questions_get_answers_from_the_orders():
    _fresh()
    assert _ask("aaj kitne order baaki hain?")["answer"]["text"] == "Aaj ka koi order baaki nahi. Sab chala gaya."
    a = _order("Sharma Traders ko 10 carton Lux Soap aur 4 carton Surf Excel aaj")
    b = _order("Gupta Kirana ko 5 carton Tata Salt kal")
    x = _order("Bittu Store ko 3 carton Maggi aaj")
    assert client.post(f"/api/orders/{a}/dispatch", json={"mode": "tempo", "qtys": [6, 0]}).status_code == 200
    assert client.post(f"/api/orders/{x}/dispatch", json={"mode": "truck"}).status_code == 200
    r = _ask("aaj kitne order baaki hain?")["answer"]
    assert r["kind"] == "pending" and "1 order baaki hai" in r["text"] and "Sharma Traders" in r["text"]
    r = _ask("Sharma Traders ka order gaya kya?")["answer"]["text"]
    assert "thoda maal gaya: 6 carton Lux Soap" in r and "Baaki hai: 4 carton Lux Soap, 4 carton Surf Excel" in r
    assert "abhi nahi gaya. Delivery kal: 5 carton Tata Salt" in _ask("Gupta ji ka maal gaya kya")["answer"]["text"]
    assert "chala gaya" in _ask("Bittu ka order kahan hai")["answer"]["text"]
    r = _ask("kal ki loading kya hai")["answer"]["text"]
    assert r.startswith("Kal tak 2 order jaane hain") and "5 carton Tata Salt" in r
    assert _ask("aaj kya jaana hai")["answer"]["text"].startswith("Aaj 1 order jaana hai: Sharma Traders")
    assert _ask("aaj kitne order aaye")["answer"]["text"] == "Aaj 3 order aaye: 1 gaye, 2 baaki."
    assert _ask("आज कितने ऑर्डर बाकी हैं")["answer"]["kind"] == "pending"  # Devanagari too
    assert _ask("Sharma ka order kahan hai")["answer"]["text"].startswith("Kaun si party?")  # two Sharmas
    assert b


def test_an_order_is_never_a_question():
    d = _ask("Sharma Traders ko 10 carton Lux kya kal")
    assert "answer" not in d and d["ready"]
    d = _ask("Gupta ji kya haal hai, 5 carton Lux aaj bhej dena")
    assert "answer" not in d and d["lines"][0]["qty"] == 5
    assert "answer" not in _ask("ABC ka pichla order dobara, parso")


def test_an_unknown_question_says_what_can_be_asked():
    assert "aaj kya jaana hai" in _ask("order kya hai bhai")["answer"]["text"]


def test_today_none_left_names_the_later_orders():
    """Deck slide 13 (audit, 12 Dec): a parso order, then "aaj kitne order baaki hain?"."""
    _fresh()
    _order("Gupta ji ko das peti Lux aur pachees bori cheeni parso")
    r = _ask("aaj kitne order baaki hain?")["answer"]
    assert r["kind"] == "pending"
    assert r["text"] == "Aaj bhejne wala koi order baaki nahi. Aage ke 1 order baaki hai: Gupta Kirana."
    assert "1 order baaki hai" in _ask("kitne order baaki hain?")["answer"]["text"]
