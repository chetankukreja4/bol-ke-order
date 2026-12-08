"""Auto basket (lite): when a party is known, show what it orders again and again
but is missing from the new order. Only a reminder; nothing is added on its own."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import db, reports
from app.main import app

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def fresh():
    with db._conn() as c:
        for t in ("orders", "dispatches", "missed"):
            c.execute(f"DELETE FROM {t}")
    yield


def _parse(text, **kw):
    return client.post("/api/parse", json={"text": text, "source": "typed", **kw}).json()


def _save(text, test=False):
    d = _parse(text, test=test)
    assert d["ready"], d["say"]
    return client.post("/api/orders", json={"draft": d}).json()


def test_usual_items_are_shown_but_not_added():
    _save("ABC ko 10 carton lux aur 2 carton dettol kal")
    _save("ABC ko 12 carton lux aur 3 carton dettol kal")
    _save("ABC ko 1 carton surf kal")  # once only: not "usual"
    d = _parse("ABC ko 5 carton lux kal")
    names = [u["name"].lower() for u in d["usual"]]
    assert len(names) == 1 and "dettol" in names[0]  # lux is already in the order, surf only once
    assert d["usual"][0]["orders"] == 2 and d["usual"][0]["last_qty"] == 3
    assert len(d["lines"]) == 1  # never added on its own


def test_no_usual_items_for_unknown_party_or_other_party():
    _save("ABC ko 10 carton lux kal")
    _save("ABC ko 10 carton lux kal")
    assert _parse("Gupta ko 1 carton dettol kal")["usual"] is None
    assert _parse("10 carton dettol kal")["usual"] is None


def test_practice_orders_do_not_feed_real_orders():
    _save("ABC ko 10 carton lux kal", test=True)
    _save("ABC ko 10 carton lux kal", test=True)
    assert _parse("ABC ko 1 carton dettol kal")["usual"] is None
    assert _parse("ABC ko 1 carton dettol kal", test=True)["usual"]  # practice sees practice


def test_cancelled_orders_do_not_count():
    a = _save("ABC ko 10 carton lux kal")
    _save("ABC ko 10 carton lux kal")
    client.post(f"/api/orders/{a['id']}/cancel")
    assert _parse("ABC ko 1 carton dettol kal")["usual"] is None


def test_usual_items_ranking():
    o = lambda i, codes: {"id": i, "status": "confirmed", "stats": None,
                          "lines": [{"code": c, "name": c, "unit": "carton", "qty": i} for c in codes]}
    r = reports.usual_items([o(1, "ab"), o(2, "ab"), o(3, "bc"), o(4, "b")], skip_codes={"c"})
    assert [x["code"] for x in r["items"]] == ["b", "a"] and r["items"][0]["last_qty"] == 4
