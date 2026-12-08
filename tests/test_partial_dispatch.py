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
