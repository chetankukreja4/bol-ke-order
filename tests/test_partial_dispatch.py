"""Partial dispatch: part of an order goes today, the rest stays pending."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.parser import today

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def fresh():
    with db._conn() as c:
        c.execute("DELETE FROM orders")
        c.execute("DELETE FROM dispatches")
    yield


def _order(text="ABC ko 10 carton lux aur 4 carton surf kal"):
    d = client.post("/api/parse", json={"text": text, "source": "typed"}).json()
    o = client.post("/api/orders", json={"draft": d}).json()
    with db._conn() as c:
        c.execute("UPDATE orders SET delivery_date=? WHERE id=?", (today().isoformat(), o["id"]))
    return o


def _send(o, mode="tempo", qtys=None):
    return client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": mode, **({"qtys": qtys} if qtys else {})})


def test_part_goes_and_the_rest_stays_pending():
    o = _order()
    r = _send(o, qtys=[6, 0]).json()
    assert r["status"] == "confirmed" and r["part_sent"]
    assert [(ln["sent"], ln["left"]) for ln in r["lines"]] == [(6, 4), (0, 4)]
    r = _send(o, "truck", [4, 4]).json()
    assert r["status"] == "dispatched" and not r["part_sent"] and r["dispatch_mode"] == "truck"
    assert [d["mode"] for d in r["dispatches"]] == ["tempo", "truck"]
    assert r["dispatches"][0]["lines"] == [{"code": "SP01", "name": "Lux Soap", "unit": "carton", "qty": 6}]


def test_the_rest_without_quantities_sends_all_that_is_left():
    o = _order()
    _send(o, qtys=[6, 1])
    r = _send(o).json()
    assert r["status"] == "dispatched" and r["dispatches"][-1]["lines"][0]["qty"] == 4


@pytest.mark.parametrize("qtys", [[11, 0], [0, 0], [-1, 2], [1], ["x", 0]])
def test_a_wrong_part_is_refused(qtys):
    o = _order()
    r = _send(o, qtys=qtys)
    assert r.status_code in (400, 422)
    assert db.get_order(o["id"])["lines"][0]["sent"] == 0


def test_more_than_is_left_is_refused_after_a_part():
    o = _order()
    _send(o, qtys=[6, 0])
    r = _send(o, qtys=[5, 0])
    assert r.status_code == 400 and "4" in r.json()["detail"]


def test_a_part_sent_order_cannot_be_edited_or_cancelled():
    o = _order()
    _send(o, qtys=[6, 0])
    assert client.post(f"/api/orders/{o['id']}/cancel").status_code == 409
    assert client.get(f"/api/orders/{o['id']}/draft").status_code == 409
    assert db.cancel_order(o["id"]) is None  # the database refuses too


def test_reports_load_only_what_is_left_and_show_the_balance():
    o = _order()
    _send(o, qtys=[6, 0])
    r = client.get("/api/reports/loading").json()
    lux = next(i for i in r["items"] if i["name"] == "Lux Soap")
    assert lux["total"] == 4
    assert r["balance"][0]["id"] == o["id"] and r["balance"][0]["first_sent"] == today().isoformat()
    gone = r["dispatched"]["vehicles"][0]
    assert gone["mode"] == "tempo" and gone["items"] == [
        {"code": "SP01", "name": "Lux Soap", "unit": "carton", "total": 6, "orders": 1, "parties": []}]
    assert "Lux Soap" in client.get("/api/reports/balance.csv").text


def test_dispatch_talk_reads_back_only_what_is_left():
    o = _order()
    _send(o, qtys=[6, 4])
    r = client.post("/api/dispatch/parse", json={"text": f"order {o['id']} truck se", "order_ids": []}).json()
    assert r["ok"] and r["items"][0].endswith("4 carton Lux Soap")


def test_two_phones_cannot_send_the_same_rest_twice(monkeypatch):
    """The other phone sends between this one's read and write: this write must not land."""
    o = _order()
    real_today = db.today

    def other_phone_first():
        monkeypatch.setattr(db, "today", real_today)
        db.mark_dispatched(o["id"], "truck", [10, 0])  # the other phone, in between
        return real_today()

    monkeypatch.setattr(db, "today", other_phone_first)
    assert db.mark_dispatched(o["id"], "tempo", [10, 0]) is None
    got = db.get_order(o["id"])
    assert got["lines"][0]["sent"] == 10 and [d["mode"] for d in got["dispatches"]] == ["truck"]


# ---- part dispatch by voice (Action Plan v2, 12 Dec): "Order 4 mein se 5 carton Lux auto se gaya"

def _talk(text, prev=None):
    prev = prev or {}
    return client.post("/api/dispatch/parse", json={"text": text, "order_ids": [o["id"] for o in prev.get("orders") or []],
                                                     "mode": prev.get("mode"), "qtys": prev.get("qtys")}).json()


def test_voice_part_reads_back_what_goes_and_what_stays():
    o = _order()
    r = _talk(f"Order {o['id']} mein se 6 carton Lux auto se gaya")
    assert r["ok"] and r["mode"] == "auto" and r["qtys"] == [6, 0]
    assert r["say"] == (f"Order {o['id']} ABC Traders mein se 6 carton Lux Soap auto se gaya. "
                        "Baaki rahega 4 carton Lux Soap, 4 carton Surf Excel 1kg. Pakka?")
    done = _send(o, mode=r["mode"], qtys=r["qtys"]).json()
    assert done["status"] == "confirmed" and [ln["left"] for ln in done["lines"]] == [4, 4]


def test_voice_part_by_party_and_two_items():
    _order()
    r = _talk("ABC ka 2 peti Lux aur do carton surf rickshaw se gaya")
    assert r["ok"] and r["qtys"] == [2, 2] and r["mode"] == "rickshaw"


def test_voice_part_asks_the_mode_then_keeps_the_quantities():
    o = _order()
    r = _talk(f"order {o['id']} mein se 3 carton lux gaya")
    assert not r["ok"] and r["qtys"] == [3, 0] and "Kaise bheja" in r["say"]
    r2 = _talk("tempo se", r)
    assert r2["ok"] and r2["qtys"] == [3, 0] and r2["mode"] == "tempo"
    r3 = _talk("haan pakka", r2)
    assert r3["action"] == "confirm" and r3["qtys"] == [3, 0]


def test_voice_part_refuses_more_than_is_left_and_items_not_in_the_order():
    o = _order()
    r = _talk(f"order {o['id']} mein se 12 carton lux auto se")
    assert not r["ok"] and "sirf 10 carton baaki" in r["say"]
    r = _talk(f"order {o['id']} mein se 2 carton colgate auto se")
    assert not r["ok"] and "'colgate' nahi hai" in r["say"]


def test_voice_all_of_it_or_no_quantity_sends_the_whole_order():
    o = _order()
    r = _talk(f"order {o['id']} mein se 10 carton lux aur 4 carton surf truck se")
    assert r["ok"] and r.get("qtys") is None
    r = _talk(f"Order {o['id']} gaya, rickshaw se")
    assert r["ok"] and r.get("qtys") is None and r["say"].startswith("ABC Traders order")


def test_voice_part_needs_one_order():
    a, b = _order(), _order("Jain brothers ko 5 carton lux kal")
    r = _talk(f"order {a['id']} aur {b['id']} mein se 2 carton lux truck se")
    assert not r["ok"] and "ek hi order" in r["say"]
