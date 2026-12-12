"""Tally's own XML: loading items and parties from its masters export (UTF-16, as
TallyPrime writes it), and the day's orders as Sales vouchers Tally can import.
Names are made up; the shape follows a TallyPrime 7 export (10 Dec 2026)."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

from datetime import date
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from app import catalog, db, tally
from app.importer import ImportProblem, read_table, to_items, to_parties
from app.main import app
from app.parser import today

client = TestClient(app, raise_server_exceptions=False)


def _ledger(name, parent, alias=None):
    names = f"<NAME>{name}</NAME>" + (f"<NAME>{alias}</NAME>" if alias else "")
    return (f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><LEDGER NAME="{name}" RESERVEDNAME="">'
            + (f"<PARENT>{parent}</PARENT>" if parent else "<PARENT/>")
            + f"<LEDGERFBTCATEGORY>&#4; Not Applicable</LEDGERFBTCATEGORY><LANGUAGENAME.LIST>"
            f'<NAME.LIST TYPE="String">{names}</NAME.LIST><LANGUAGEID> 1033</LANGUAGEID>'
            f"</LANGUAGENAME.LIST></LEDGER></TALLYMESSAGE>")


def _item(name, unit, alias=None, prices=()):
    names = f"<NAME>{name}</NAME>" + (f"<NAME>{alias}</NAME>" if alias else "")
    price = "".join(f"<STANDARDPRICELIST.LIST><DATE>{d}</DATE><RATE>{r}</RATE></STANDARDPRICELIST.LIST>"
                    for d, r in prices) or "<STANDARDPRICELIST.LIST>      </STANDARDPRICELIST.LIST>"
    return (f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><STOCKITEM NAME="{name}" RESERVEDNAME=""><PARENT/>'
            f"<CATEGORY>&#4; Not Applicable</CATEGORY><BASEUNITS>{unit}</BASEUNITS>{price}"
            f'<LANGUAGENAME.LIST><NAME.LIST TYPE="String">{names}</NAME.LIST><LANGUAGEID> 1033</LANGUAGEID>'
            f"</LANGUAGENAME.LIST></STOCKITEM></TALLYMESSAGE>")


MASTERS_TEXT = (
    '<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>'
    "<REQUESTDESC><REPORTNAME>All Masters</REPORTNAME></REQUESTDESC><REQUESTDATA>"
    + _ledger("Cash", "Cash-in-Hand") + _ledger("Profit &amp; Loss A/c", None) + _ledger("Sales", "Sales Accounts")
    + _ledger("Sharma Sanitary Store", "Sundry Debtors", "Sharma Sanitary")
    + _ledger("Ram &amp; Sons Hardware", "Sundry Debtors") + _ledger("Pipe Mills Pvt Ltd", "Sundry Creditors")
    + _item("Lux Soap", "Nos", "LUX", [("20260401", "40.00/Nos"), ("20261101", "42.50/Nos")])
    + _item("Tata Salt 1kg", "Pcs", prices=[("20260401", "1,250.00/Pcs")]) + _item("Solvent Tin", "Kg")
    + "</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")
MASTERS = "﻿".encode("utf-16-le") + MASTERS_TEXT.encode("utf-16-le")  # as TallyPrime writes it

KNOWN = {"items": {"lux soap", "tata salt 1kg"}, "parties": {"sharma sanitary store"},
         "units": {"lux soap": "Nos", "tata salt 1kg": "Pcs"}, "rates": {"lux soap": 42.5, "tata salt 1kg": 1250.0}}
UNITS = {"I1": "piece", "I2": "piece"}


@pytest.fixture(autouse=True)
def fresh():
    keys = ("busy_items", "busy_parties", "busy_units", "busy_company", "tally_items", "tally_parties", "tally_units")
    with db._conn() as c:
        c.execute("DELETE FROM orders")
        for k in keys:
            c.execute("DELETE FROM meta WHERE k=?", (k,))
    yield
    db.replace_items([dict(i, aliases=list(i["aliases"])) for i in catalog.SAMPLE_ITEMS])
    catalog.replace_items(db.list_items())
    db.replace_parties([dict(p, aliases=list(p["aliases"])) for p in catalog.SAMPLE_PARTIES])
    catalog.replace_parties(db.list_parties())
    with db._conn() as c:
        for k in keys:
            c.execute("DELETE FROM meta WHERE k=?", (k,))


def _order(oid, party, lines, **kw):
    o = {"id": oid, "party": party, "status": "confirmed", "stats": {},
         "lines": [{"code": c, "name": n, "qty": q, "unit": u} for c, n, q, u in lines]}
    o.update(kw)
    return o


def test_utf16_masters_give_items_with_tally_units_and_aliases():
    assert tally.looks_like_tally(MASTERS)
    rows = read_table("Master.xml", MASTERS, "items")
    assert [(r["name"], r["unit"], r["alias"], r["rate"]) for r in rows] == \
        [("Lux Soap", "Nos", "LUX", 42.5), ("Tata Salt 1kg", "Pcs", "", 1250.0), ("Solvent Tin", "Kg", "", None)]
    assert tally.tally_rates(rows) == {"lux soap": 42.5, "tata salt 1kg": 1250.0}  # the latest price; none for the tin
    items, skipped = to_items(rows)
    assert {i["name"]: i["unit"] for i in items} == {"Lux Soap": "piece", "Tata Salt 1kg": "piece", "Solvent Tin": "kg"}


def test_masters_parties_are_only_customers():
    parties, _ = to_parties(read_table("Master.xml", MASTERS, "parties"))
    assert {p["name"] for p in parties} == {"Sharma Sanitary Store", "Ram & Sons Hardware"}


def test_utf8_masters_and_not_tally_files():
    assert tally.master_rows(MASTERS_TEXT.encode("utf-8"), "items")[0]["name"] == "Lux Soap"
    assert not tally.looks_like_tally(b"<BusyData></BusyData>")
    with pytest.raises(ImportProblem):
        read_table("Master.xml", "<ENVELOPE><BODY/></ENVELOPE>".encode("utf-16"), "items")


def test_sales_xml_is_a_tally_sales_invoice_at_the_selling_price():
    """Tally takes no voucher without values (TallyPrime, 10 Dec 2026), so each line
    carries the item's Standard Selling Price; the party is debited the total."""
    data, done, left = tally.sales_xml(
        [_order(5, "Sharma Sanitary Store", [("I1", "Lux Soap", 10, "piece"), ("I2", "Tata Salt 1kg", 2.5, "piece")])],
        date(2026, 4, 1), UNITS, KNOWN)
    assert done == [5] and left == []
    v = ET.fromstring(data).find("BODY/IMPORTDATA/REQUESTDATA/TALLYMESSAGE/VOUCHER")
    assert v.get("VCHTYPE") == "Sales" and v.findtext("DATE") == "20260401"
    assert v.findtext("PARTYLEDGERNAME") == "Sharma Sanitary Store" and v.findtext("ISINVOICE") == "Yes"
    inv = v.findall("ALLINVENTORYENTRIES.LIST")
    assert [(e.findtext("STOCKITEMNAME"), e.findtext("BILLEDQTY").strip(), e.findtext("RATE"), e.findtext("AMOUNT"))
            for e in inv] == [("Lux Soap", "10 Nos", "42.50/Nos", "425.00"), ("Tata Salt 1kg", "2.5 Pcs", "1250.00/Pcs", "3125.00")]
    assert inv[0].findtext("ACCOUNTINGALLOCATIONS.LIST/LEDGERNAME") == "Sales"
    assert inv[0].findtext("ACCOUNTINGALLOCATIONS.LIST/AMOUNT") == "425.00"
    assert v.findtext("LEDGERENTRIES.LIST/AMOUNT") == "-3550.00"  # party debit = the lines' total
    assert "#5" in v.findtext("NARRATION")


def test_orders_tally_would_not_take_are_left_out_with_why():
    orders = [_order(1, "Unknown Party", [("I1", "Lux Soap", 1, "piece")]),
              _order(2, "Sharma Sanitary Store", [("I9", "Surf Excel", 1, "piece")]),
              _order(3, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "carton")]),
              _order(4, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")], stats={"test": True}),
              _order(6, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")], status="cancelled"),
              _order(7, "Sharma Sanitary Store", [("I3", "Solvent Tin", 1, "kg")])]
    known = dict(KNOWN, items=KNOWN["items"] | {"solvent tin"}, units=dict(KNOWN["units"], **{"solvent tin": "Kg"}))
    _, done, left = tally.sales_xml(orders, date(2026, 4, 1), dict(UNITS, I3="kg"), known)
    assert done == []
    why = {x["id"]: x["reason"] for x in left}
    assert "Tally list mein nahi" in why[1] and "Tally list mein nahi" in why[2]
    assert "carton mein bola" in why[3] and why[4] == "practice order" and why[6] == "cancel ho chuka"
    assert "rate Tally mein nahi" in why[7]  # no selling price in Tally: never a made-up rate


def test_names_with_ampersand_are_escaped():
    known = {"items": None, "parties": None, "units": {}, "rates": {"lux soap": 10.0}}
    data, done, _ = tally.sales_xml([_order(1, "Ram & Sons Hardware", [("I1", "Lux Soap", 1, "piece")])],
                                    date(2026, 4, 1), UNITS, known)
    assert ET.fromstring(data).findtext(".//PARTYLEDGERNAME") == "Ram & Sons Hardware"


def _import(kind, data=MASTERS, add=0):
    r = client.post(f"/api/{kind}/import?commit=1&add={add}", files={"file": ("Master.xml", data, "text/xml")})
    assert r.status_code == 200, r.text
    return r.json()


def test_api_tally_masters_then_day_file(monkeypatch):
    assert _import("items")["count"] == 3
    assert _import("parties")["count"] == 2
    d = client.post("/api/parse", json={"text": "Sharma Sanitary ko 10 lux soap kal", "source": "typed"}).json()
    assert d["ready"], d["say"]
    o = client.post("/api/orders", json={"draft": d}).json()
    pre = client.get("/api/tally/sales?day=today").json()
    assert pre["orders"] == [o["id"]] and pre["left_out"] == [] and pre["checked"] == {"items": True, "parties": True}
    assert pre["bill_date"] == today().isoformat()
    # a Tally list turns the Busy check off: Busy's names are not known any more
    assert client.get("/api/busy/sales?day=today").json()["checked"] == {"items": False, "parties": False}
    monkeypatch.setenv("BKO_TALLY_BILL_DATE", "2026-04-01")
    r = client.get("/api/tally/sales.xml?day=today&mark=1")
    assert r.status_code == 200 and "tally-sales-" in r.headers["content-disposition"]
    v = ET.fromstring(r.content).find(".//VOUCHER")
    assert v.findtext("DATE") == "20260401" and v.findtext("PARTYLEDGERNAME") == "Sharma Sanitary Store"
    assert v.findtext("ALLINVENTORYENTRIES.LIST/BILLEDQTY").strip() == "10 Nos"
    assert v.findtext("ALLINVENTORYENTRIES.LIST/RATE") == "42.50/Nos"
    assert db.get_order(o["id"])["tally_billed_at"] and not db.get_order(o["id"])["busy_exported_at"]  # apart (12 Dec)


def test_csv_after_tally_turns_the_tally_check_off():
    _import("items")
    client.post("/api/items/import?commit=1", files={"file": ("i.csv", b"Name,Unit\nLux Soap,pcs\n", "text/csv")})
    assert client.get("/api/tally/sales?day=today").json()["checked"]["items"] is False


def test_tally_demo_masters_script_matches_the_sample_lists():
    import importlib.util
    spec = importlib.util.spec_from_file_location("tdemo", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                        "tally_demo_masters.py"))
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    out = demo.build()
    items = tally.master_rows(out, "items")
    parties = [p for p in tally.master_rows(out, "parties") if p["group"] == "Sundry Debtors"]
    assert [i["name"] for i in items] == [i["name"] for i in catalog.SAMPLE_ITEMS]
    assert {p["name"] for p in parties} == {p["name"] for p in catalog.SAMPLE_PARTIES}
    names, party_names, units = demo.known()
    assert units == {i["name"].lower(): i["unit"] for i in items}
    assert all(i["rate"] for i in items)  # made-up selling prices, so the demo bills import


def test_demo_cmd_tally_company_takes_an_order(monkeypatch):
    """demo.cmd: the made-up Tally company's names and prices, next to Busy's."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("demo", os.path.join(os.path.dirname(__file__), "..", "scripts", "demo.py"))
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    demo.busy_setup()
    demo.tally_setup()
    monkeypatch.setenv("BKO_TALLY_BILL_DATE", "2026-04-01")
    d = client.post("/api/parse", json={"text": "Gupta ji ko das peti Lux parso", "source": "typed"}).json()
    assert d["ready"], d["say"]
    o = client.post("/api/orders", json={"draft": d}).json()
    assert client.get("/api/busy/sales?day=today").json()["orders"] == [o["id"]]  # Busy still set
    pre = client.get("/api/tally/sales?day=today").json()
    assert pre["orders"] == [o["id"]] and pre["checked"] == {"items": True, "parties": True}
    v = ET.fromstring(client.get("/api/tally/sales.xml?day=today").content).find(".//VOUCHER")
    assert v.findtext("PARTYLEDGERNAME") == "Gupta Kirana" and v.findtext("DATE") == "20260401"
    assert v.findtext("ALLINVENTORYENTRIES.LIST/RATE") == "100.00/Ctn"  # Lux Soap's made-up price
    assert v.findtext("LEDGERENTRIES.LIST/AMOUNT") == "-1000.00"
