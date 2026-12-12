"""Bugs found in the 10-11 Dec 2026 bug hunt (HANDOFF section 0), each proved first."""
import os
import sys
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import catalog, db, importer
from app.main import app

client = TestClient(app, raise_server_exceptions=False)
KEYS = ("busy_items", "busy_parties", "busy_units", "busy_company", "tally_items", "tally_parties", "tally_units",
        "tally_rates")


@pytest.fixture(autouse=True)
def fresh():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    import demo
    with db._conn() as c:
        c.execute("DELETE FROM orders")
        for k in KEYS:
            c.execute("DELETE FROM meta WHERE k=?", (k,))
    demo.busy_setup()
    demo.tally_setup()
    yield
    db.replace_items([dict(i, aliases=list(i["aliases"])) for i in catalog.SAMPLE_ITEMS])
    catalog.replace_items(db.list_items())
    db.replace_parties([dict(p, aliases=list(p["aliases"])) for p in catalog.SAMPLE_PARTIES])
    catalog.replace_parties(db.list_parties())
    with db._conn() as c:
        for k in KEYS:
            c.execute("DELETE FROM meta WHERE k=?", (k,))


def _order(text):
    d = client.post("/api/parse", json={"text": text, "source": "typed"}).json()
    assert d["ready"], d["say"]
    return client.post("/api/orders", json={"draft": d}).json()


@pytest.mark.parametrize("kind,tag", [("busy", b"<Sale>"), ("tally", b"<VOUCHER ")])
def test_second_download_leaves_out_orders_already_in_a_file(kind, tag):
    """Each download gave every order again: importing the file twice made every bill twice."""
    o1 = _order("Gupta ji ko das peti Lux kal")
    first = client.get(f"/api/{kind}/sales.xml?day=today&mark=1").content
    assert first.count(tag) == 1
    o2 = _order("Jain brothers ko 4 carton Colgate kal")
    pre = client.get(f"/api/{kind}/sales?day=today").json()
    assert pre["orders"] == [o2["id"]]
    assert [a["id"] for a in pre["already"]] == [o1["id"]]  # the box says it went before
    assert client.get(f"/api/{kind}/sales.xml?day=today&mark=1").content.count(tag) == 1  # only the new one
    assert client.get(f"/api/{kind}/sales.xml?day=today&again=1").content.count(tag) == 2  # on purpose: all


def test_busy_and_tally_files_are_counted_apart():
    """Each button gives its own software's file (12 Dec, owner): a Busy file never empties
    the Tally one or the other way round; each still never repeats its own bills."""
    o = _order("Gupta ji ko das peti Lux kal")
    client.get("/api/busy/sales.xml?day=today&mark=1")
    assert o["id"] not in client.get("/api/busy/sales?day=today").json()["orders"]  # no Busy bill twice
    tally = client.get("/api/tally/sales?day=today").json()
    assert o["id"] in tally["orders"] and not [x for x in tally["already"] if x["id"] == o["id"]]
    client.get("/api/tally/sales.xml?day=today&mark=1")
    tally = client.get("/api/tally/sales?day=today").json()
    assert o["id"] not in tally["orders"] and [x for x in tally["already"] if x["id"] == o["id"]][0]["at"]
    p = _order("Jain brothers ko 4 carton Colgate kal")
    client.get("/api/tally/sales.xml?day=today&mark=1")  # Tally first this time
    assert p["id"] in client.get("/api/busy/sales?day=today").json()["orders"]
    r = client.post(f"/api/orders/{p['id']}/cancel", json={})  # a Tally file alone still warns
    assert r.status_code == 200 and "cancel karein" in r.json()["billing_note"]


def test_cancel_or_edit_after_the_file_warns():
    o = _order("Gupta ji ko das peti Lux kal")
    other = _order("Jain brothers ko 4 carton Colgate kal")
    r = client.post(f"/api/orders/{other['id']}/cancel", json={})
    assert r.status_code == 200 and r.json()["billing_note"] is None  # not sent yet: nothing to say
    client.get("/api/busy/sales.xml?day=today&mark=1")
    dr = client.get(f"/api/orders/{o['id']}/draft").json()
    dr["lines"][0]["qty"] = 3
    r = client.post("/api/orders", json={"draft": dr})
    assert r.status_code == 200 and "Busy/Tally mein uska bill bhi" in r.json()["billing_note"]
    r = client.post(f"/api/orders/{o['id']}/cancel", json={})
    assert r.status_code == 200 and "cancel karein" in r.json()["billing_note"]


@pytest.mark.parametrize("name,data", [
    ("busy.xml", b"<?xml version='1.0'?><!--" + b"x" * 2100 + b"--><!DOCTYPE BusyData [<!ENTITY a 'AAAA'>]>"
                 b"<BusyData><Items><Item><Name>&a;</Name><MainUnit>Pcs.</MainUnit></Item></Items></BusyData>"),
    ("Master.xml", ("<ENVELOPE><!--" + "y" * 2100 + "--><!DOCTYPE ENVELOPE [<!ENTITY a 'Z'>]><BODY><STOCKITEM NAME='&a;'>"
                    "<BASEUNITS>Nos</BASEUNITS></STOCKITEM></BODY></ENVELOPE>").encode("utf-16")),
])
def test_entities_are_refused_anywhere_in_the_file(name, data):
    """The guard looked only at the first 2000 bytes; a long comment put the DOCTYPE past it."""
    r = client.post("/api/items/import?commit=0", files={"file": (name, data, "application/octet-stream")})
    assert r.status_code == 400 and "XML file nahi lagti" in r.json()["detail"]


def test_tally_nos_unit_is_a_piece_not_unknown():
    rows = [{"name": "Lux Soap", "unit": "Nos"}, {"name": "Tap", "unit": "Pcs"}]
    assert importer.unknown_units(rows) == {}
    assert importer._unit("Nos") == "piece"


def test_supplier_groups_are_not_customers():
    assert not importer._customer_group("Pipe Suppliers")
    assert not importer._customer_group("Local Vendors")
    assert importer._customer_group("Delhi Customers") and importer._customer_group("Sundry Debtors")


def _busy_qtys(xml):
    import re
    out = {}
    for sale in re.findall(rb"<Sale>.*?</Sale>", xml, re.S):
        party = re.search(rb"<MasterName1>([^<]+)", sale).group(1).decode()
        out[party] = [float(q) for q in re.findall(rb"<Qty>([^<]+)", sale)]
    return out


@pytest.mark.parametrize("kind", ["busy", "tally"])
def test_partial_dispatch_bills_only_what_went_and_the_balance_later(kind):
    """Owner, 11 Dec: in a part dispatch only the goods that went are billed; the rest stays a
    pending order and is billed when it goes."""
    import re
    o = _order("Bittu ko pandrah carton Dettol aur 7 carton Wheel kal")
    assert client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo", "qtys": [5, 0]}).status_code == 200
    pre = client.get(f"/api/{kind}/sales?day=today").json()
    assert pre["orders"] == [o["id"]]
    assert pre["pending"][0]["id"] == o["id"] and "10 carton Dettol Soap" in pre["pending"][0]["left"]
    x = client.get(f"/api/{kind}/sales.xml?day=today&mark=1").content
    if kind == "busy":
        assert _busy_qtys(x) == {"Bittu Store": [5.0]}  # Wheel did not go: not billed
    else:
        assert [q.strip() for q in re.findall(rb"<BILLEDQTY>([^<]+)", x)] == [b"5 Ctn"]
    assert client.get(f"/api/{kind}/sales?day=today").json()["orders"] == []  # nothing new
    # the rest goes: only the balance is billed
    assert client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "truck"}).status_code == 200
    x = client.get(f"/api/{kind}/sales.xml?day=today&mark=1").content
    if kind == "busy":
        assert _busy_qtys(x) == {"Bittu Store": [10.0, 7.0]}
    else:
        assert [q.strip() for q in re.findall(rb"<BILLEDQTY>([^<]+)", x)] == [b"10 Ctn", b"7 Ctn"]
    pre = client.get(f"/api/{kind}/sales?day=today").json()
    assert pre["orders"] == [] and pre["pending"] == [] and [a["id"] for a in pre["already"]] == [o["id"]]


def test_order_billed_before_it_went_is_not_billed_again_when_it_goes():
    o = _order("Gupta ji ko das peti Lux kal")
    assert _busy_qtys(client.get("/api/busy/sales.xml?day=today&mark=1").content) == {"Gupta Kirana": [10.0]}
    client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo", "qtys": [4]})
    client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo"})
    assert client.get("/api/busy/sales?day=today").json()["orders"] == []


def test_balance_sent_on_a_later_day_is_billed_that_day():
    from datetime import timedelta
    from app.parser import today
    o = _order("Bittu ko pandrah carton Dettol kal")
    client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo", "qtys": [5]})
    client.get("/api/busy/sales.xml?day=today&mark=1")
    later = (today() + timedelta(days=1)).isoformat()
    with db._conn() as c:  # the balance goes tomorrow
        c.execute("INSERT INTO dispatches (order_id, mode, day, at, lines) VALUES (?, 'truck', ?, ?, '[]')",
                  (o["id"], later, later + "T10:00:00+05:30"))
        c.execute("UPDATE orders SET status='dispatched', sent=? WHERE id=?", ("[15]", o["id"]))
    assert _busy_qtys(client.get(f"/api/busy/sales.xml?day={later}").content) == {"Bittu Store": [10.0]}


def test_edit_of_a_billed_order_never_makes_a_second_bill():
    o = _order("Gupta ji ko das peti Lux kal")
    client.get("/api/busy/sales.xml?day=today&mark=1")
    dr = client.get(f"/api/orders/{o['id']}/draft").json()
    dr["lines"][0]["qty"] = 12  # staff change the Busy bill by hand (they are told)
    assert client.post("/api/orders", json={"draft": dr}).status_code == 200
    assert client.get("/api/busy/sales?day=today").json()["orders"] == []
