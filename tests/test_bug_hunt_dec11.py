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


def test_busy_and_tally_share_the_sent_tick():
    """A shop uses one of them; a file from either counts as sent."""
    _order("Gupta ji ko das peti Lux kal")
    client.get("/api/tally/sales.xml?day=today&mark=1")
    assert client.get("/api/busy/sales?day=today").json()["orders"] == []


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
