"""QA report 4 (12 Dec 2026, "qa2.0.pdf", 15 bugs): the server-side fixes. Bug numbers are the report's."""
import copy
import os
import tempfile
from datetime import timedelta

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import db, main
from app.dialog import answer, build_draft
from app.main import app
from app.parser import today
from app.transcript import clean_transcript

client = TestClient(app)


def _lines(d):
    return [((ln["item"] or {}).get("code"), ln["qty"], ln["unit"]) for ln in d["lines"]]


TWO = "Sharma Traders ko 10 carton Lux Soap, 5 carton Fortune tel, kal bhej dena"


# bug 3: a bare quantity, then the item's name, changes that item and nothing else
@pytest.mark.parametrize("first,then", [
    ("nahi, aath carton", "Fortune Refined Oil"),
    ("aath carton", "Fortune Refined Oil 1L"),
    ("nahi aath", "tel"),
])
def test_quantity_then_item_name(first, then):
    d = build_draft(TWO)
    d, _ = answer(d, first)
    assert d["say"].startswith("Kis item")
    d, act = answer(d, then)
    assert act == "updated" and _lines(d) == [("SP01", 10, "carton"), ("OL01", 8, "carton")]
    assert d["say"].startswith("Fortune Refined Oil ab 8 carton")


def test_the_kept_quantity_is_for_one_answer_only():
    d = build_draft(TWO)
    d, _ = answer(d, "aath carton")
    d, _ = answer(d, "pura order sunao")
    d, _ = answer(d, "Fortune Refined Oil")
    assert _lines(d) == [("SP01", 10, "carton"), ("OL01", 5, "carton")]


def test_correction_after_the_last_brand_answer():
    d = build_draft("Sharma ji ko 10 carton sabun, 5 carton tel, kal bhej dena")
    for a in ["Sharma Traders", "Lux Soap", "Fortune Refined Oil 1L"]:
        d, _ = answer(d, a)
    d, _ = answer(copy.deepcopy(d), "nahi, aath carton")
    assert _lines(d) == [("SP01", 10, "carton"), ("OL01", 8, "carton")]


# bug 4: "Speaker 1 00:03 ..." on one line, and a pack size after the item
def test_speaker_label_and_time_on_the_same_line():
    c = clean_transcript("Speaker 1 00:03 Sharma Traders ko 4 carton Lux Soap, 2 carton Tide 1kg\n"
                         "Speaker 2 00:07 Kal bhej dena")
    assert c["text"] == "Sharma Traders ko 4 carton Lux Soap, 2 carton Tide 1kg. Kal bhej dena"
    d = build_draft(c["text"], call=True)
    assert _lines(d) == [("SP01", 4, "carton"), ("DT02", 2, "carton")] and d["ready"]


def test_pack_size_after_the_item_is_not_a_line():
    d = build_draft("Sharma Traders ko 2 carton Tide 1kg kal")
    assert _lines(d) == [("DT02", 2, "carton")]


def test_a_different_quantity_after_the_item_still_counts():
    d = build_draft("Sharma Traders ko 2 carton Tide, 3 kg cheeni kal")
    assert len(d["lines"]) == 2


# bug 7: minus, huge, and a day that has gone
def test_minus_quantity_keeps_the_item_and_asks():
    d = build_draft("Sharma Traders ko 10 carton Lux, -5 carton Lifebuoy kal")
    assert _lines(d) == [("SP01", 10, "carton"), ("SP02", None, "carton")]
    assert not d["ready"] and "Lifebuoy" in d["question"]["text"]


def test_a_range_with_a_dash_is_still_a_range():
    d = build_draft("Sharma Traders ko 10 - 12 carton Lux kal")
    assert d["lines"][0]["qty_alts"] == [10, 12]


def test_a_huge_quantity_is_asked_before_saving():
    d = build_draft("Sharma Traders ko 99999999 carton Sugar kal")
    assert not d["ready"] and "bahut zyada" in d["say"]


def test_a_day_just_gone_asks_for_delivery():
    gone = today() - timedelta(days=2)
    d = build_draft(f"Sharma Traders ko 5 carton Lux {gone.day} {gone.strftime('%B')} ko bhejna")
    assert d["delivery"] is None and d["question"]["type"] == "date"
    assert "wala din nikal gaya" in d["say"]


# bug 5: a dispatch can be taken back the same day
def _order(text):
    d = client.post("/api/parse", json={"text": text, "source": "typed", "test": True}).json()
    return client.post("/api/orders", json={"draft": d}).json()["id"]


def test_undo_a_whole_dispatch():
    oid = _order("Sharma Traders ko 5 carton Lux Soap kal")
    assert client.post(f"/api/orders/{oid}/dispatch", json={"mode": "truck"}).json()["status"] == "dispatched"
    back = client.post(f"/api/orders/{oid}/undispatch", json={})
    assert back.status_code == 200
    b = back.json()
    assert b["status"] == "confirmed" and not b["dispatch_mode"] and b["lines"][0]["left"] == 5 and b["dispatches"] == []
    assert client.post(f"/api/orders/{oid}/undispatch", json={}).status_code == 409  # nothing more to take back


def test_undo_only_the_last_part():
    oid = _order("Sharma Traders ko 5 carton Lux Soap aur 3 carton Lux Soap kal")  # the same code twice
    client.post(f"/api/orders/{oid}/dispatch", json={"mode": "tempo", "qtys": [2, 0]})
    client.post(f"/api/orders/{oid}/dispatch", json={"mode": "truck", "qtys": [0, 3]})
    b = client.post(f"/api/orders/{oid}/undispatch", json={}).json()
    assert [ln["sent"] for ln in b["lines"]] == [2, 0] and b["dispatch_mode"] == "tempo"


# bug 6: the page knows when to show the lock button; logout ends the session
def test_config_says_if_there_is_a_pin(monkeypatch):
    monkeypatch.delenv("BKO_PIN", raising=False)
    assert client.get("/api/config").json()["pin"] is False
    monkeypatch.setenv("BKO_PIN", "4821")
    main.reset_login_limits()
    c = TestClient(app)
    assert c.post("/api/login", json={"pin": "4821"}).status_code == 200
    assert c.get("/api/config").json()["pin"] is True
    assert c.post("/api/logout", json={}).status_code == 200
    assert c.get("/api/learned").status_code == 401


def test_page_has_the_new_buttons():
    html = client.get("/").text
    assert 'id="lockBtn"' in html and 'id="dnUndo"' in html


# found while checking imports (13 Dec): an item from the Excel template said in another word order
def test_same_words_in_another_order_is_that_item():
    from app import catalog
    keep = [dict(i, aliases=list(i["aliases"])) for i in catalog.CATALOG]
    try:
        db.replace_items(keep + [{"code": "LX9", "name": "Lux Gold", "unit": "carton",
                                  "aliases": ["lux gold", "gold wala lux"], "group": None}])
        catalog.replace_items(db.list_items())
        for said in ["gold wala lux", "lux gold"]:
            d = build_draft(f"Sharma Traders ko 4 carton {said} aaj")
            assert _lines(d) == [("LX9", 4, "carton")], said
        assert _lines(build_draft("Sharma Traders ko 4 carton lux aaj")) == [("SP01", 4, "carton")]
    finally:
        db.replace_items(keep)
        catalog.replace_items(db.list_items())


# live test (12 Dec): "Haldiram Bhujia" was asked as "matlab Aashirvaad Atta, Tata Tea, Toor Dal?"
def test_unknown_word_names_no_far_items_but_close_ones_still_asked():
    d = build_draft("Sharma Traders ko 5 peti Haldiram Bhujia aaj")
    q = d["question"]
    assert q["options"] == [] and "'haldiram bhujia' list mein nahi mila" in q["text"].lower()
    assert "Atta" not in q["text"] and "Tea" not in q["text"]
    d = build_draft("Sharma Traders ko 2 carton lifbo aaj")  # close to Lifebuoy: still offered
    assert d["question"]["type"] == "item" and d["question"]["options"]
