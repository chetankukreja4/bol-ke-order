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


# ---- second review (8 Dec, pasted): one test each


@pytest.fixture
def sample_items():
    from app import catalog, db
    yield
    db.replace_items([dict(i, aliases=list(i["aliases"])) for i in catalog.SAMPLE_ITEMS])
    catalog.replace_items(db.list_items())


def _import_items(csv_text, q="commit=1"):
    return client.post(f"/api/items/import?{q}", files={"file": ("i.csv", csv_text.encode(), "text/csv")}).json()


def _codes():
    return {i["name"]: i["code"] for i in client.get("/api/items").json()}


def test_the_same_item_file_again_keeps_its_codes(sample_items):
    """Test Elbow was EL77, then I001 after the same file was imported again."""
    f = "Code,Name,Unit\nEL77,Test Elbow,piece\n,Test Tee,piece\n"
    assert _import_items(f)["committed"]
    first = _codes()
    assert first["Test Elbow"] == "EL77"
    r = _import_items(f)
    assert r["committed"] and r["code_notes"] == []
    assert _codes() == first


def test_a_code_that_belongs_to_another_item_is_shown(sample_items):
    _import_items("Code,Name,Unit\nEL77,Test Elbow,piece\n")
    r = _import_items("Code,Name,Unit\nEL77,Test Elbow,piece\nEL77,Test Bend,piece\n", "")
    assert any("Test Bend" in n and "EL77" in n for n in r["code_notes"])
    assert {i["name"]: i["code"] for i in r["sample"]}["Test Elbow"] == "EL77"


def _save(text, test=False):
    d = client.post("/api/parse", json={"text": text, "source": "typed", "test": test}).json()
    assert d["ready"], d
    return client.post("/api/orders", json={"draft": d}).json()


def test_a_practice_order_stays_out_of_the_busy_csv():
    real, practice = _save("ABC ko 3 carton lux kal"), _save("ABC ko 4 carton dettol kal", test=True)
    day = client.get("/api/orders.csv?day=today").text
    assert f"\n{real['id']}," in day and f"\n{practice['id']}," not in day
    review = client.get("/api/orders.csv").text
    assert any(ln.startswith(f"{practice['id']},") and "(practice)" in ln for ln in review.splitlines())


def test_dispatch_after_another_phone_cancelled_is_refused():
    """The check and the write were apart: a cancelled order could become dispatched."""
    from app import db
    o = _save("ABC ko 5 carton lux kal")
    db.cancel_order(o["id"])  # the other phone, after this one read "confirmed"
    assert db.mark_dispatched(o["id"], "tempo") is None
    assert db.get_order(o["id"])["status"] == "cancelled"
    assert client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo"}).status_code == 409


def test_cancel_and_edit_after_dispatch_are_refused_by_the_database():
    from app import db
    o = _save("ABC ko 6 carton lux kal")
    assert db.mark_dispatched(o["id"], "truck")["status"] == "dispatched"
    assert db.cancel_order(o["id"]) is None
    d = client.get(f"/api/orders/{o['id']}/draft")
    assert d.status_code == 409


def test_discount_talk_is_not_saved_in_the_heard_words():
    """'prices and discounts are never stored': the heard text kept 'discount 2 percent'."""
    o = _save("ABC ko 10 carton lux, discount 2 percent dena, kal")
    assert "discount" not in o["heard_text"] and "percent" not in o["heard_text"]
    assert "10 carton lux" in o["heard_text"].lower()


@pytest.mark.parametrize("said,kept", [
    ("10 carton lux 500 rupaye wala, aur 5 surf. kal bhejna", "10 carton lux wala, aur 5 surf. kal bhejna"),
    ("Gupta ko 5 bori, rate kya hai? kal", "Gupta ko 5 bori, kal"),
    ("ABC ko 10 carton lux kal", "ABC ko 10 carton lux kal"),
])
def test_price_words_leave_the_order_words(said, kept):
    from app.parser import without_price_talk
    assert without_price_talk(said) == kept
