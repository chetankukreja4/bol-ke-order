"""Busy's own XML: loading items and parties from its masters export, and the day's
orders as Sales bills Busy can import (the pilot shop makes Sales bills, never Sales
Orders). Names here are made up; the shape follows a real Busy 21 export."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

from datetime import date
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from app import busy, catalog, db
from app.importer import ImportProblem, read_table, to_items, to_parties
from app.main import app
from app.parser import today

client = TestClient(app, raise_server_exceptions=False)

MASTERS = """<?xml version="1.0" encoding="iso-8859-1"?><BusyData FinYear="01-04-2026">
<Accounts>
 <Account><Name>Cash</Name><ParentGroup>Cash-in-hand</ParentGroup></Account>
 <Account><Name>Sharma Sanitary Store</Name><ParentGroup>Sundry Debtors</ParentGroup><StateName></StateName></Account>
 <Account><Name>Ram &amp; Sons Hardware</Name><ParentGroup>Sundry Debtors</ParentGroup></Account>
 <Account><Name>Pipe Mills Pvt Ltd</Name><ParentGroup>Sundry Creditors</ParentGroup></Account>
</Accounts>
<Items>
 <Item><Name>Lux Soap</Name><Alias>LUX</Alias><ParentGroup>Soaps</ParentGroup><MainUnit>Pcs.</MainUnit></Item>
 <Item><Name>Tata Salt 1kg</Name><ParentGroup>General</ParentGroup><MainUnit>Pcs.</MainUnit></Item>
 <Item><Name>Ball Valve 1/2" Brass</Name><ParentGroup>Valves</ParentGroup><MainUnit>Pcs.</MainUnit></Item>
 <Item><Name>Solvent Tin</Name><ParentGroup>General</ParentGroup><MainUnit>Kg</MainUnit></Item>
</Items>
<Config><CurDecimal>2</CurDecimal><BillByBill>True</BillByBill></Config>
<MasterConfiguration><AccMastConfig><X>1</X></AccMastConfig></MasterConfiguration>
<Version><MajorVer>21</MajorVer><MinorVer>0</MinorVer><RevisionNo>15.0</RevisionNo><SubRevisionNo /></Version>
</BusyData>""".encode("iso-8859-1")


@pytest.fixture(autouse=True)
def fresh():
    with db._conn() as c:
        c.execute("DELETE FROM orders")
        for k in ("busy_items", "busy_parties", "busy_units", "busy_company"):
            c.execute("DELETE FROM meta WHERE k=?", (k,))
    yield
    db.replace_items([dict(i, aliases=list(i["aliases"])) for i in catalog.SAMPLE_ITEMS])
    catalog.replace_items(db.list_items())
    db.replace_parties([dict(p, aliases=list(p["aliases"])) for p in catalog.SAMPLE_PARTIES])
    catalog.replace_parties(db.list_parties())
    with db._conn() as c:
        for k in ("busy_items", "busy_parties", "busy_units", "busy_company"):
            c.execute("DELETE FROM meta WHERE k=?", (k,))


def test_masters_xml_gives_items_with_busy_units_and_aliases():
    items, skipped = to_items(read_table("garg_MSAll.DAT", MASTERS, "items"))
    assert [i["name"] for i in items] == ["Lux Soap", "Tata Salt 1kg", 'Ball Valve 1/2" Brass', "Solvent Tin"]
    assert items[0]["unit"] == "piece" and items[3]["unit"] == "kg"  # Busy "Pcs." / "Kg"
    assert items[0]["group"] == "soap"
    assert not skipped


def test_masters_xml_parties_are_only_customers():
    parties, skipped = to_parties(read_table("masters.xml", MASTERS, "parties"))
    assert [p["name"] for p in parties] == ["Sharma Sanitary Store", "Ram & Sons Hardware"]
    assert {s["name"] for s in skipped} == {"Cash", "Pipe Mills Pvt Ltd"}


def test_not_busy_xml_is_refused_in_plain_words():
    with pytest.raises(ImportProblem, match="Busy"):
        read_table("x.xml", b"<?xml version='1.0'?><Other/>", "items")
    with pytest.raises(ImportProblem):
        read_table("x.xml", b"<?xml version='1.0'?><BusyData>", "items")
    with pytest.raises(ImportProblem, match="nahi lagti"):  # no entity tricks
        read_table("x.xml", b"<?xml version='1.0'?><!DOCTYPE a [<!ENTITY b 'c'>]><BusyData/>", "items")
    with pytest.raises(ImportProblem, match="items nahi"):
        read_table("x.xml", b"<?xml version='1.0'?><BusyData><Accounts/></BusyData>", "items")


def _order(oid, party, lines, **kw):
    return {"id": oid, "party": party, "status": "confirmed", "stats": None,
            "lines": [{"code": c, "name": n, "qty": q, "unit": u} for c, n, q, u in lines], **kw}


KNOWN = {"items": {"lux soap", "tata salt 1kg", 'ball valve 1/2" brass', "solvent tin"},
         "parties": {"sharma sanitary store", "ram & sons hardware"},
         "units": {"lux soap": "Pcs.", "tata salt 1kg": "Pcs.", 'ball valve 1/2" brass': "Pcs.", "solvent tin": "Kg"}}
UNITS = {"I1": "piece", "I2": "piece", "I3": "piece", "I4": "kg"}


def test_sales_xml_is_a_busy_sales_bill_with_quantities_only():
    o = _order(7, "Ram & Sons Hardware", [("I1", "Lux Soap", 10, "piece"), ("I3", 'Ball Valve 1/2" Brass', 2.5, "piece"),
                                          ("I4", "Solvent Tin", 3, "kg")])
    data, done, left = busy.sales_xml([o], date(2026, 12, 10), UNITS, KNOWN)
    assert done == [7] and left == []
    root = ET.fromstring(data)
    assert root.tag == "BusyData" and root.get("FinYear") == "01-04-2026"
    sale = root.find("Sales/Sale")
    assert sale.findtext("VchType") == "9" and sale.findtext("Date") == "10-12-2026"
    assert sale.findtext("VchSeriesName") == "Main" and sale.findtext("STPTName") == "L/GST-18%"
    assert sale.findtext("MasterName1") == "Ram & Sons Hardware" and sale.findtext("MasterName2") == "Main Store"
    rows = [(d.findtext("ItemName"), d.findtext("Qty"), d.findtext("UnitName"), d.findtext("MC"))
            for d in sale.findall("ItemEntries/ItemDetail")]
    assert rows == [("Lux Soap", "10", "Pcs.", "Main Store"), ('Ball Valve 1/2" Brass', "2.5", "Pcs.", "Main Store"),
                    ("Solvent Tin", "3", "Kg", "Main Store")]
    assert b"Price" not in data and b"Amt" not in data  # the app never knows a rate
    assert data.startswith(b'<?xml version="1.0" encoding="iso8859-1"?>')
    # Busy counts the bills from VchsSummary; without it the import screen shows Sale 0
    assert root.findtext("VchsSummary/VchDet/VchType") == "9" and root.findtext("VchsSummary/VchDet/NoOfVch") == "1"
    assert root.findtext("Version/MajorVer") == "21"


def test_company_settings_from_masters_go_into_the_bill_file():
    company = busy.company_blocks(MASTERS)
    assert company.startswith("<Config>") and "<MasterConfiguration>" in company and "<Version>" in company
    data, _, _ = busy.sales_xml([_order(1, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")])],
                                date(2026, 12, 10), UNITS, KNOWN, company=company)
    root = ET.fromstring(data)
    assert root.findtext("Config/BillByBill") == "True" and len(root.findall("Version")) == 1
    assert busy.company_blocks(b"<?xml version='1.0'?><BusyData><Items/></BusyData>") is None


def test_names_outside_latin1_are_kept_as_references():
    o = _order(1, "Gupta ₹ Store", [("I1", "Lux Soap", 1, "piece")])
    data, _, _ = busy.sales_xml([o], date(2026, 12, 10), UNITS, {"items": None, "parties": None, "units": {}})
    assert b"&#8377;" in data and ET.fromstring(data).findtext("Sales/Sale/MasterName1") == "Gupta ₹ Store"


def test_financial_year_before_april():
    data, _, _ = busy.sales_xml([], date(2027, 2, 1), UNITS, KNOWN)
    assert ET.fromstring(data).get("FinYear") == "01-04-2026"


def test_orders_busy_would_not_take_are_left_out_with_why():
    ok = _order(1, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")])
    stranger = _order(2, "Naya Customer", [("I1", "Lux Soap", 1, "piece")])
    not_in_busy = _order(3, "Sharma Sanitary Store", [("S9", "Maggi Noodles", 1, "piece")])
    cartons = _order(4, "Sharma Sanitary Store", [("I1", "Lux Soap", 2, "carton")])
    practice = _order(5, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")], stats={"test": True})
    gone = _order(6, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")], status="cancelled")
    _, done, left = busy.sales_xml([ok, stranger, not_in_busy, cartons, practice, gone], date(2026, 12, 10), UNITS, KNOWN)
    assert done == [1]
    why = {x["id"]: x["reason"] for x in left}
    assert "Naya Customer" in why[2] and "Busy list mein nahi" in why[2]
    assert "Maggi Noodles" in why[3]
    assert "carton" in why[4] and "piece" in why[4]
    assert why[5] == "practice order" and why[6] == "cancel ho chuka"


def test_lists_not_from_busy_are_not_checked_but_unit_must_be_known():
    known = {"items": None, "parties": None, "units": {}}
    a = _order(1, "Koi Bhi", [("I1", "Lux Soap", 1, "piece")])
    b = _order(2, "Koi Bhi", [("X", "Atta", 2, "bag")])  # no Busy name known for "bag"
    data, done, left = busy.sales_xml([a, b], date(2026, 12, 10), {"I1": "piece", "X": "bag"}, known)
    assert done == [1] and left[0]["id"] == 2 and "bag" in left[0]["reason"]
    assert ET.fromstring(data).findtext("Sales/Sale/ItemEntries/ItemDetail/UnitName") == "Pcs."


def test_settings_come_from_env(monkeypatch):
    monkeypatch.setenv("BKO_BUSY_SALE_TYPE", "L/GST-ItemWise")
    monkeypatch.setenv("BKO_BUSY_GODOWN", "Godown 2")
    data, _, _ = busy.sales_xml([_order(1, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")])],
                                date(2026, 12, 10), UNITS, KNOWN)
    sale = ET.fromstring(data).find("Sales/Sale")
    assert sale.findtext("STPTName") == "L/GST-ItemWise" and sale.findtext("MasterName2") == "Godown 2"
    assert sale.findtext("ItemEntries/ItemDetail/MC") == "Godown 2"


def _import(kind, add=0):
    r = client.post(f"/api/{kind}/import?commit=1&add={add}",
                    files={"file": ("garg bros_MSAll.DAT", MASTERS, "application/octet-stream")})
    assert r.status_code == 200, r.text
    return r.json()


def test_api_busy_masters_then_day_file(monkeypatch):
    assert _import("items")["count"] == 4
    assert _import("parties")["count"] == 2
    d = client.post("/api/parse", json={"text": "Sharma Sanitary ko 10 lux soap kal", "source": "typed"}).json()
    assert d["ready"], d["say"]
    o = client.post("/api/orders", json={"draft": d}).json()
    pre = client.get("/api/busy/sales?day=today").json()
    assert pre["orders"] == [o["id"]] and pre["left_out"] == []
    assert pre["checked"] == {"items": True, "parties": True} and pre["company"] is True
    r = client.get("/api/busy/sales.xml?day=today&mark=1")
    assert r.status_code == 200 and ".DAT" in r.headers["content-disposition"]  # Busy's dialog lists .dat only
    root = ET.fromstring(r.content)
    assert root.findtext("Config/CurDecimal") == "2"
    sale = root.find("Sales/Sale")
    assert sale.findtext("MasterName1") == "Sharma Sanitary Store"
    assert sale.findtext("ItemEntries/ItemDetail/ItemName") == "Lux Soap"
    assert sale.findtext("ItemEntries/ItemDetail/UnitName") == "Pcs."
    assert sale.findtext("Date") == today().strftime("%d-%m-%Y")
    assert db.get_order(o["id"])["busy_exported_at"]


def test_csv_list_after_busy_xml_turns_the_check_off():
    _import("items")
    client.post("/api/items/import?commit=1", files={"file": ("i.csv", b"Name,Unit\nLux Soap,pcs\n", "text/csv")})
    pre = client.get("/api/busy/sales?day=today").json()
    assert pre["checked"]["items"] is False and pre["company"] is True  # settings stay from the XML


def test_bad_day_is_refused():
    assert client.get("/api/busy/sales?day=kal").status_code == 400
    assert client.get("/api/busy/sales.xml?day=2026-13").status_code == 400


def test_one_store_company_bills_have_no_godown():
    company = "<Config><MultiGodown>False</MultiGodown></Config>"
    data, _, _ = busy.sales_xml([_order(1, "Sharma Sanitary Store", [("I1", "Lux Soap", 1, "piece")])],
                                date(2026, 12, 10), UNITS, KNOWN, company=company)
    sale = ET.fromstring(data).find("Sales/Sale")
    assert sale.find("MasterName2") is None and sale.find("ItemEntries/ItemDetail/MC") is None
    assert busy.settings(company)["godown"] == "" and busy.settings()["godown"] == "Main Store"


def test_busy_unit_names_with_dots_are_understood():
    from app.importer import _unit
    assert [_unit(u) for u in ("Pcs.", "Kgs.", "Ctn.", "Pkt.", "Ltr.", "Bag")] == \
        ["piece", "kg", "carton", "packet", "litre", "bag"]


def test_demo_masters_script_makes_a_busy_file_of_sample_names():
    import importlib.util
    spec = importlib.util.spec_from_file_location("demo", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                       "busy_demo_masters.py"))
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    out = demo.build(MASTERS)
    items = busy.master_rows(out, "items")
    parties = busy.master_rows(out, "parties")
    assert [i["name"] for i in items] == [i["name"] for i in catalog.SAMPLE_ITEMS]
    assert {p["name"] for p in parties} == {p["name"] for p in catalog.SAMPLE_PARTIES}
    assert {i["unit"] for i in items} <= {"Ctn.", "Bag", "Pkt.", "Pcs.", "Kgs.", "Ltr.", "Dozen"}
    assert busy.company_blocks(out) == busy.company_blocks(MASTERS)  # the company's own settings


def test_fixed_bill_date_goes_on_the_bills(monkeypatch):
    """BKO_BUSY_BILL_DATE: the day's orders still, but the bills carry that date (the demo:
    Busy's Demo Copy takes only 1-15 April). A bad value is ignored."""
    _import("items")
    _import("parties")
    d = client.post("/api/parse", json={"text": "Sharma Sanitary ko 10 lux soap kal", "source": "typed"}).json()
    o = client.post("/api/orders", json={"draft": d}).json()
    monkeypatch.setenv("BKO_BUSY_BILL_DATE", "2026-04-01")
    pre = client.get("/api/busy/sales?day=today").json()
    assert pre["orders"] == [o["id"]] and pre["bill_date"] == "2026-04-01" and pre["day"] == today().isoformat()
    sale = ET.fromstring(client.get("/api/busy/sales.xml?day=today").content).find("Sales/Sale")
    assert sale.findtext("Date") == "01-04-2026"
    monkeypatch.setenv("BKO_BUSY_BILL_DATE", "kal")
    assert client.get("/api/busy/sales?day=today").json()["bill_date"] == today().isoformat()


def _script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(__file__), "..", "scripts",
                                                                      f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_demo_busy_company_takes_a_spoken_order(monkeypatch):
    """demo.cmd: the made-up Busy company's names and settings, its sale type and an April date."""
    demo = _script("demo")
    demo.busy_setup()
    monkeypatch.setenv("BKO_BUSY_SALE_TYPE", "Local-18%")
    monkeypatch.setenv("BKO_BUSY_BILL_DATE", demo.april_first(date(2026, 12, 10)))
    d = client.post("/api/parse", json={"text": "Gupta ji ko das peti Lux parso", "source": "typed"}).json()
    assert d["ready"], d["say"]
    o = client.post("/api/orders", json={"draft": d}).json()
    pre = client.get("/api/busy/sales?day=today").json()
    assert pre["orders"] == [o["id"]] and pre["checked"] == {"items": True, "parties": True} and pre["company"]
    assert pre["settings"]["godown"] == ""  # the demo company has one store
    root = ET.fromstring(client.get("/api/busy/sales.xml?day=today").content)
    sale = root.find("Sales/Sale")
    assert sale.findtext("Date") == "01-04-2026" and sale.findtext("STPTName") == "Local-18%"
    assert sale.findtext("MasterName1") == "Gupta Kirana"
    assert sale.findtext("ItemEntries/ItemDetail/UnitName") == "Ctn."  # the demo company's unit
    assert sale.find("ItemEntries/ItemDetail/MC") is None
    assert root.find("Config") is not None and root.find("Version") is not None


def test_april_first_is_in_the_financial_year():
    demo = _script("demo")
    assert demo.april_first(date(2026, 12, 10)) == "2026-04-01"
    assert demo.april_first(date(2027, 2, 1)) == "2026-04-01"
    assert demo.april_first(date(2026, 4, 1)) == "2026-04-01"
