"""Bugs found in the 6 Dec code audit: one test each."""
import json
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import catalog, db, main
from app.main import app, safe_cell

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def clean():
    yield
    with db._conn() as c:
        c.execute("DELETE FROM learned")
    db.replace_items([dict(i, aliases=list(i["aliases"])) for i in catalog.SAMPLE_ITEMS])
    catalog.replace_items(db.list_items())


def _draft():
    d = client.post("/api/parse", json={"text": "ABC ko 10 carton lux kal", "source": "typed", "test": True}).json()
    assert d["ready"]
    return d


def _save_raw(body):
    return client.post("/api/orders", content=body, headers={"content-type": "application/json"})


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", '"abc"', "null", "true", "[10]"])
def test_a_quantity_that_is_not_a_number_is_refused(bad):
    """NaN was saved, and then every order list failed with a 500."""
    body = json.dumps({"draft": _draft()}).replace('"qty": 10', '"qty": ' + bad, 1)
    r = _save_raw(body)
    assert r.status_code == 400
    assert client.get("/api/orders").status_code == 200


def test_a_quantity_as_text_is_saved_as_a_number():
    d = _draft()
    d["lines"][0]["qty"] = "10"
    r = client.post("/api/orders", json={"draft": d})
    assert r.status_code == 200 and r.json()["lines"][0]["qty"] == 10


@pytest.mark.parametrize("draft", [{"party": "x"}, {"lines": "x"}, {"party": {"status": "ok"}, "lines": [{}]}, []])
def test_a_broken_draft_is_a_400_not_a_500(draft):
    assert client.post("/api/orders", json={"draft": draft}).status_code in (400, 422)


def test_learned_words_survive_a_new_item_import():
    d = client.post("/api/parse", json={"text": "ABC ko 10 carton zumba kal", "source": "typed"}).json()
    r = client.post("/api/teach", json={"draft": d, "line_id": d["lines"][0]["id"], "code": "SP01"}).json()
    assert r["learned"]
    csv = "Name,Unit\nLux Soap,carton\nDettol Soap,carton\n"
    r = client.post("/api/items/import?commit=1", files={"file": ("i.csv", csv.encode(), "text/csv")})
    assert r.status_code == 200
    lux = next(i for i in client.get("/api/items").json() if i["name"] == "Lux Soap")
    assert "zumba" in lux["aliases"]
    d = client.post("/api/parse", json={"text": "ABC ko 5 carton zumba kal", "source": "typed"}).json()
    assert d["lines"][0]["item"]["name"] == "Lux Soap"  # the taught word still works


def test_an_upload_over_the_limit_is_refused(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD", 100)
    r = client.post("/api/transcribe", files={"file": ("a.m4a", b"x" * 500, "audio/mp4")})
    assert r.status_code == 413


@pytest.mark.parametrize("v,want", [("=HYPERLINK(1)", "'=HYPERLINK(1)"), ("+91", "'+91"), ("@x", "'@x"),
                                    ("-1", "'-1"), ("Lux Soap", "Lux Soap"), (10, 10), (None, None)])
def test_csv_cells_never_run_as_formulas(v, want):
    assert safe_cell(v) == want


class _Req:
    def __init__(self, peer, fwd=None):
        self.client = type("C", (), {"host": peer})()
        self.headers = {"x-forwarded-for": fwd} if fwd else {}


def test_pin_tries_counted_per_phone_behind_a_proxy():
    assert main._client(_Req("10.0.0.5", "49.36.1.2, 10.0.0.1")) == "49.36.1.2"  # Render's proxy
    assert main._client(_Req("49.36.1.2", "1.2.3.4")) == "49.36.1.2"  # a phone cannot fake it
    assert main._client(_Req("10.0.0.5")) == "10.0.0.5"


@pytest.fixture
def sample_parties():
    yield
    db.replace_parties([dict(p, aliases=list(p["aliases"])) for p in catalog.SAMPLE_PARTIES])
    catalog.replace_parties(db.list_parties())


def _parties(csv_text, q):
    return client.post(f"/api/parties/import?{q}", files={"file": ("p.csv", csv_text.encode(), "text/csv")})


def test_a_second_party_file_can_be_added(sample_parties):
    """Busy gives one file per customer group; the second must not wipe the first."""
    before = {p["name"] for p in client.get("/api/parties").json()}
    r = _parties("Name\nAurora Traders\nGupta Kirana\n", "add=1").json()  # preview only
    assert r["count"] == 1 and not r["committed"]
    assert any(s["name"] == "Gupta Kirana" and "pehle se" in s["reason"] for s in r["skipped"])
    assert _parties("Name\nAurora Traders\nGupta Kirana\n", "add=1&commit=1").json()["committed"]
    after = {p["name"] for p in client.get("/api/parties").json()}
    assert after == before | {"Aurora Traders"}
    assert build_draft_party("Aurora Traders ko 10 carton lux kal") == "Aurora Traders"
    codes = [p["code"] for p in client.get("/api/parties").json()]
    assert len(codes) == len(set(codes))


def test_a_party_file_without_add_still_replaces(sample_parties):
    assert _parties("Name\nAurora Traders\n", "commit=1").json()["committed"]
    assert [p["name"] for p in client.get("/api/parties").json()] == ["Aurora Traders"]


def build_draft_party(text):
    d = client.post("/api/parse", json={"text": text, "source": "typed"}).json()
    return (d["party"].get("party") or {}).get("name")
