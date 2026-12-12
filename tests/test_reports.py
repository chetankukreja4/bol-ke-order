"""Reports and the 8 Dec improvements: loading sheet, late, demand, not-on-list words,
checked accuracy, repeat order, duplicate note, dispatch of all due orders, "das das"."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db, importer, reports
from app.main import app
from app.parser import today

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def fresh():
    with db._conn() as c:
        c.execute("DELETE FROM orders")
        c.execute("DELETE FROM missed")
    yield


def _parse(text, **kw):
    return client.post("/api/parse", json={"text": text, "source": "typed", **kw}).json()


def _save(text, test=False, when=None):
    d = _parse(text, test=test)
    assert d["ready"], d["say"]
    o = client.post("/api/orders", json={"draft": d}).json()
    if when:
        with db._conn() as c:
            c.execute("UPDATE orders SET delivery_date=? WHERE id=?", (when, o["id"]))
    return o


def test_loading_sheet_adds_up_per_item_and_unit_with_parties():
    t = today()
    a = _save("ABC ko 10 carton lux kal", when=t.isoformat())
    b = _save("Gupta ko 5 carton lux kal", when=(t - timedelta(days=2)).isoformat())  # late: still loads
    _save("ABC ko 7 carton lux kal", when=(t + timedelta(days=3)).isoformat())  # later: not today
    _save("ABC ko 9 carton lux kal", test=True, when=t.isoformat())  # practice: left out
    r = client.get("/api/reports/loading").json()
    lux = next(i for i in r["items"] if i["name"] == "Lux Soap")
    assert lux["total"] == 15 and {p["order_id"] for p in lux["parties"]} == {a["id"], b["id"]}
    assert [o["id"] for o in r["late"]] == [b["id"]] and r["late"][0]["days_late"] == 2
    with_practice = client.get("/api/reports/loading?practice=1").json()
    assert next(i for i in with_practice["items"] if i["name"] == "Lux Soap")["total"] == 24


def test_different_units_never_add_up():
    orders = [{"id": 1, "party": "A", "status": "confirmed", "delivery_date": "2026-12-08", "stats": None,
               "lines": [{"code": "P1", "name": "Pipe", "qty": 4, "unit": "piece"}]},
              {"id": 2, "party": "B", "status": "confirmed", "delivery_date": "2026-12-08", "stats": None,
               "lines": [{"code": "P1", "name": "Pipe", "qty": 2, "unit": "bundle"}]}]
    rows = reports.loading(orders, date(2026, 12, 8))["items"]
    assert sorted((r["unit"], r["total"]) for r in rows) == [("bundle", 2), ("piece", 4)]


def test_dispatched_per_vehicle_and_csv():
    o = _save("ABC ko 3 carton surf kal", when=today().isoformat())
    client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo"})
    r = client.get("/api/reports/loading").json()
    assert r["dispatched"]["vehicles"][0]["mode"] == "tempo"
    assert r["items"] == []
    csv = client.get("/api/reports/loading.csv").text
    assert csv.lstrip("\ufeff").startswith("item_code,item_name,total")


def test_demand_counts_recent_orders():
    _save("ABC ko 10 carton lux aur 2 carton surf kal")
    _save("Gupta ko 5 carton lux kal")
    r = client.get("/api/reports/demand?days=7").json()
    assert r["orders"] == 2 and r["items"][0]["name"] == "Lux Soap" and r["items"][0]["total"] == 15
    assert "Lux Soap" in client.get("/api/reports/demand.csv").text
    assert client.get("/api/reports/demand?days=0").status_code == 400


def test_words_not_on_the_list_are_counted_and_marked_when_taught():
    for _ in range(2):
        d = _parse("ABC ko 10 carton zumba kal")
    _parse("ABC ko 10 carton zumba kal", test=True)  # practice: not counted
    m = client.get("/api/reports/missed").json()["words"]
    assert m[0]["words"] == "zumba" and m[0]["times"] == 2 and not m[0]["taught_code"]
    client.post("/api/teach", json={"draft": d, "line_id": d["lines"][0]["id"], "code": "SP01", "learn": False})
    assert client.get("/api/reports/missed").json()["words"][0]["taught_code"] == "SP01"
    assert "zumba" in client.get("/api/reports/missed.csv").text


def test_checked_accuracy_counts_only_checked_orders():
    a, b, _ = _save("ABC ko 1 carton lux kal"), _save("ABC ko 2 carton lux kal"), _save("ABC ko 3 carton lux kal")
    assert client.post(f"/api/orders/{a['id']}/checked").json()["checked"] == "right"
    client.post(f"/api/orders/{b['id']}/wrong", json={"reason": "qty"})
    s = client.get("/api/pilot").json()["scorecard"]
    assert (s["checked"], s["checked_right"], s["checked_wrong"], s["unchecked"]) == (2, 1, 1, 1)
    assert s["pct_right_of_checked"] == 50


def test_repeat_order_makes_a_new_draft_and_asks_the_day():
    o = _save("ABC ko 10 carton lux aur 5 carton surf kal")
    d = client.post(f"/api/orders/{o['id']}/repeat", json={}).json()
    assert d["repeat_of"] == o["id"] and d.get("edit_of") is None and d["delivery"] is None
    assert d["question"] and not d["ready"] and "Delivery" in d["question"]["text"]
    d = client.post("/api/answer", json={"draft": d, "text": "parso"}).json()["draft"]
    assert d["ready"]
    n = client.post("/api/orders", json={"draft": d}).json()
    assert n["id"] != o["id"] and [ln["qty"] for ln in n["lines"]] == [10, 5]
    assert client.get(f"/api/orders/{o['id']}/csv").status_code == 200  # the old one is untouched


def test_repeat_order_by_voice():
    o = _save("ABC ko 4 carton dettol kal")
    d = _parse("ABC ka pichla order dobara bhej do, parso")
    assert d["repeat_of"] == o["id"] and d["ready"] and d["lines"][0]["qty"] == 4
    assert d["delivery"]["label"] == "parso"


def test_a_likely_duplicate_is_pointed_out_but_can_be_saved():
    o = _save("ABC ko 10 carton lux kal")
    d = _parse("ABC ko 10 carton lux kal")
    assert f"#{o['id']}" in d["dup_note"] and d["say"].startswith("Dhyaan")
    assert client.post("/api/orders", json={"draft": d}).status_code == 200
    assert _parse("Gupta ko 10 carton lux kal")["dup_note"] is None


def test_dispatch_all_orders_due_today():
    t = today().isoformat()
    a, b = _save("ABC ko 1 carton lux kal", when=t), _save("Gupta ko 2 carton lux kal", when=t)
    _save("ABC ko 3 carton lux kal", when=(today() + timedelta(days=2)).isoformat())
    r = client.post("/api/dispatch/parse", json={"text": "aaj ke saare order truck se", "order_ids": []}).json()
    assert r["ok"] and r["mode"] == "truck" and [o["id"] for o in r["orders"]] == [a["id"], b["id"]]


@pytest.mark.parametrize("text", ["ABC ko das das carton lux aur dettol kal", "ABC ko 10 10 carton lux aur dettol kal"])
def test_das_das_means_each(text):
    d = _parse(text)
    assert [(ln["item"]["name"], ln["qty"], ln["unit"]) for ln in d["lines"]] == \
        [("Lux Soap", 10, "carton"), ("Dettol Soap", 10, "carton")]


def test_one_number_still_asks_for_the_next_item():
    d = _parse("ABC ko 10 carton lux aur dettol kal")
    assert d["lines"][1]["qty"] is None


def test_an_item_said_twice_is_pointed_out():
    d = _parse("ABC ko 10 carton lux aur 10 carton lux kal")
    assert len(d["lines"]) == 1 and "do baar" in d["repeat_note"] and "20" in d["repeat_note"]


def test_party_alias_has_no_lone_symbols():
    parties, _ = importer.to_parties([{"name": "Ram & Sons"}])
    assert "ram &" not in parties[0]["aliases"]


def test_a_repeat_is_not_called_a_duplicate_of_its_own_order():
    o = _save("ABC ko 4 carton dettol kal")
    d = client.post(f"/api/orders/{o['id']}/repeat", json={}).json()
    assert d["dup_note"] is None
