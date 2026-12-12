"""Round 4 live QA (13 Dec, owner's PDF "Round4 QA and Competitor Report v5"): six gaps found off-script."""
import os
import re
import tempfile
from pathlib import Path

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

from fastapi.testclient import TestClient

from app import ask, db
from app.main import app
from app.parser import _STOP

client = TestClient(app)
STATIC = Path(__file__).resolve().parent.parent / "static"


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


def test_gap02_stock_rate_udhaar_are_not_pending_orders():
    _fresh()
    _order("Sharma Traders ko 10 carton Lux Soap aaj")
    for q in ["Lux ka kitna stock bacha hai?", "Lux ka rate kya hai?", "Gupta ka udhaar kitna hai?",
              "godown mein kitna maal bacha hai", "Sharma ka bakaya kitna hai?"]:
        a = _ask(q)["answer"]
        assert a["kind"] == "outside" and "Busy ya Tally" in a["text"], q
    assert _ask("kitne order baaki hain?")["answer"]["kind"] == "pending"  # still answered as before


def test_gap01_jodo_is_not_part_of_the_item():
    assert {"jod", "jodo"} <= _STOP
    d = _ask("ABC Traders ko 4 carton Dettol Soap kal")
    for said in ["2 carton Colgate bhi jodo", "2 carton Colgate jodo", "2 carton Colgate jod do"]:
        r = client.post("/api/answer", json={"draft": d, "text": said}).json()["draft"]
        assert [(ln["qty"], ln["item"]["name"]) for ln in r["lines"]][-1] == (2, "Colgate Toothpaste"), said


def test_gap03_which_party_comes_with_options():
    a = _ask("Sharma ji ka order gaya kya?")["answer"]
    assert a["kind"] == "party" and a["options"] == ["Sharma Traders", "Sharma General Store"]
    # what the page sends for the next turn (a chip, or a short answer said on the mic)
    assert _ask("Sharma Traders ka order kahan hai?")["answer"]["kind"] == "party"


def test_gap04_top_items_bills_and_help():
    _fresh()
    _order("Sharma Traders ko 10 carton Lux Soap aaj")
    _order("Gupta Kirana ko 5 carton Lux Soap aur 2 carton Maggi kal")
    r = _ask("Sabse zyada kya bik raha hai?")["answer"]
    assert r["kind"] == "top" and r["text"].startswith("Pichhle 7 din mein sabse zyada order: Lux Soap (2 order, 15 carton)")
    r = _ask("Aaj kitne bill Busy mein gaye?")["answer"]
    assert r["kind"] == "bills" and "Busy file mein" in r["text"] and "Tally file mein" in r["text"]
    # any other question that makes no order: what can be asked, not "Awaaz saaf nahi aayi"
    r = _ask("mausam kaisa hai aaj?")["answer"]
    assert r["kind"] == "help" and r["text"] == ask.HELP
    assert "answer" not in _ask("Sharma Traders ko 3 carton Maggi kal")  # an order is still an order


def test_gap05_and_06_page_bits():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "$('answerLive').textContent = ''; // a new order" in js
    assert "setAttribute('aria-pressed'" in js and "setAttribute('aria-selected'" in js
    assert "data-party" in js and "state.askOptions" in js
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert re.search(r'id="micOrder"[^>]*aria-label="Order boliye', html)
    assert html.count('role="tab" aria-selected=') == 5
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert re.search(r"@media \(max-width: 350px\) \{ \.seg \{ flex-wrap: wrap; \}", css)
