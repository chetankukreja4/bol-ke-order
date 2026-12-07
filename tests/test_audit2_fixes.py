"""Bugs found in the 8 Dec code audit: one test each."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import importer
from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def _lines(text):
    d = client.post("/api/parse", json={"text": text, "source": "typed"}).json()
    return [(ln["item"]["name"], ln["qty"]) for ln in d["lines"] if ln["item"]]


@pytest.mark.parametrize("drop", ["surf nahi chahiye", "surf cancel karo", "surf mat bhejna", "surf rehne do"])
def test_an_item_cancelled_in_the_same_breath_is_not_on_the_order(drop):
    """It stayed on the order; only the read-back could catch it."""
    assert _lines(f"ABC ko 10 carton lux aur 5 carton surf, {drop}, kal") == [("Lux Soap", 10)]


def test_a_quantity_with_nahi_chahiye_is_not_ordered():
    assert _lines("ABC ko 10 carton lux, 5 carton surf nahi chahiye, kal") == [("Lux Soap", 10)]


@pytest.mark.parametrize("swap", ["lux ki jagah dettol", "lux ke badle dettol", "dettol instead of lux", "lux nahi dettol"])
def test_an_item_swapped_in_the_same_breath(swap):
    """'Lux ki jagah Dettol' kept Lux and dropped Dettol."""
    assert _lines(f"ABC ko 10 carton lux, {swap}, kal") == [("Dettol Soap", 10)]


def test_a_swap_reaches_a_line_said_earlier():
    assert _lines("ABC ko 10 carton lux aur 5 carton surf, lux ki jagah dettol, kal")[0] == ("Dettol Soap", 10)


def test_a_swap_to_an_unknown_item_changes_nothing():
    assert _lines("ABC ko 10 carton lux, lux ki jagah zumba, kal")[0] == ("Lux Soap", 10)


def _preview(csv_text, name="i.csv"):
    return client.post("/api/items/import", files={"file": (name, csv_text.encode(), "text/csv")})


def test_an_unknown_unit_is_shown_in_the_preview():
    """'set' became 'piece' with no word in the preview."""
    r = _preview("Name,Unit\nTap A,set\nTap B,set\nLux Soap,carton\nPipe,mtr\n").json()
    assert r["unknown_units"] == {"set": 2, "mtr": 1}
    assert {i["name"]: i["unit"] for i in r["sample"]}["Tap A"] == "piece"


def test_known_units_give_no_warning():
    assert _preview("Name,Unit\nLux Soap,cartons\nDal,kg\n").json()["unknown_units"] == {}


def test_a_semicolon_csv_is_read():
    r = _preview("Name;Unit\nLux Soap;carton\nDal;kg\n").json()
    assert r["count"] == 2 and {i["unit"] for i in r["sample"]} == {"carton", "kg"}


@pytest.mark.parametrize("head", ["Naam,Ikai", "नाम,इकाई"])
def test_hindi_headers_are_read(head):
    r = _preview(f"{head}\nLux Soap,carton\n").json()
    assert r["count"] == 1 and r["sample"][0]["unit"] == "carton"


def test_a_one_column_csv_still_reads():
    assert len(importer.read_table("p.csv", "Name\nAurora Traders\nGupta Kirana\n".encode())) == 2
