"""The rest of the 8 Dec review: Busy reconciliation, backup/restore, side-by-side
duplicate, suggestions in the not-on-list report, counts behind the Pilot %, and
closing the rest of a part-sent order."""
import os
import sqlite3
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import catalog, db
from app.main import app
from app.parser import today

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def fresh():
    with db._conn() as c:
        for t in ("orders", "dispatches", "missed"):
            c.execute(f"DELETE FROM {t}")
    yield


def _save(text="ABC ko 10 carton lux kal", test=False):
    d = client.post("/api/parse", json={"text": text, "source": "typed", "test": test}).json()
    return client.post("/api/orders", json={"draft": d}).json()


def test_busy_report_follows_csv_and_ticks():
    a, b, c = _save(), _save("Gupta ko 2 carton surf kal"), _save("Jain ko 1 carton dettol kal")
    _save("ABC ko 9 carton dettol kal", test=True)  # practice: never in Busy
    r = client.get("/api/reports/busy").json()
    assert r["orders"] == 3 and r["exported"] == 0 and len(r["not_exported"]) == 3
    assert client.get("/api/orders.csv?day=today").status_code == 200  # without mark: nothing noted
    assert client.get("/api/reports/busy").json()["exported"] == 0
    client.get("/api/orders.csv?day=today&mark=1")
    r = client.get("/api/reports/busy").json()
    assert r["exported"] == 3 and [o["id"] for o in r["waiting"]] == [a["id"], b["id"], c["id"]]
    assert client.post("/api/busy/entered", json={"ids": [a["id"], b["id"]]}).json()["changed"] == 2
    r = client.get("/api/reports/busy").json()
    assert r["entered"] == 2 and [o["id"] for o in r["waiting"]] == [c["id"]]


def test_busy_report_says_what_to_change_in_busy():
    a, b = _save(), _save("Gupta ko 2 carton surf kal")
    client.post("/api/busy/entered", json={"ids": [a["id"], b["id"]]})
    client.post(f"/api/orders/{a['id']}/cancel")
    d = client.get(f"/api/orders/{b['id']}/draft").json()
    d = client.post("/api/answer", json={"draft": d, "text": "surf 5 kar do"}).json()["draft"]
    with db._conn() as c:  # the edit comes a moment after the tick
        c.execute("UPDATE orders SET busy_entered_at='2000-01-01T00:00:00' WHERE id=?", (b["id"],))
    assert client.post("/api/orders", json={"draft": d}).status_code == 200
    fix = {o["id"]: o["why"] for o in client.get("/api/reports/busy").json()["fix"]}
    assert "cancel" in fix[a["id"]] and "badla" in fix[b["id"]]


def test_backup_and_restore_bring_everything_back(tmp_path):
    a = _save()
    r = client.get("/api/backup")
    assert r.status_code == 200 and r.content[:15] == b"SQLite format 3"
    backup = r.content
    _save("Gupta ko 2 carton surf kal")
    assert client.post("/api/restore", files={"file": ("b.db", backup)}, data={"confirm": "no"}).status_code == 400
    r = client.post("/api/restore", files={"file": ("b.db", backup)}, data={"confirm": "RESTORE"})
    assert r.status_code == 200 and r.json()["orders"] == 1
    assert [o["id"] for o in client.get("/api/orders").json()] == [a["id"]]
    assert catalog.ITEMS_BY_CODE  # the item list is loaded again
    kept = os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)), r.json()["old_copy"])
    assert len(sqlite3.connect(kept).execute("SELECT id FROM orders").fetchall()) == 2  # the old data was kept


@pytest.mark.parametrize("junk", [b"not a database", b""])
def test_a_wrong_file_is_not_restored(junk):
    _save()
    r = client.post("/api/restore", files={"file": ("x.db", junk)}, data={"confirm": "RESTORE"})
    assert r.status_code == 400
    assert len(client.get("/api/orders").json()) == 1


def test_a_database_of_something_else_is_not_restored(tmp_path):
    p = tmp_path / "other.db"
    sqlite3.connect(p).execute("CREATE TABLE x (a)")
    r = client.post("/api/restore", files={"file": ("o.db", p.read_bytes())}, data={"confirm": "RESTORE"})
    assert r.status_code == 400 and "backup nahi" in r.json()["detail"]


def test_a_duplicate_comes_with_the_earlier_order_to_compare():
    o = _save()
    d = client.post("/api/parse", json={"text": "ABC ko 10 carton lux kal", "source": "typed"}).json()
    assert d["dup_of"]["id"] == o["id"] and d["dup_of"]["lines"][0]["name"] == "Lux Soap"


def test_not_on_list_words_carry_the_nearest_item():
    client.post("/api/parse", json={"text": "ABC ko 10 carton colget kal", "source": "typed"})
    client.post("/api/parse", json={"text": "ABC ko 10 carton zqx kal", "source": "typed"})
    words = {m["words"]: m.get("suggest") for m in client.get("/api/reports/missed").json()["words"]}
    assert words["colget"]["name"] == "Colgate Toothpaste"
    assert words["zqx"] is None  # far from everything: no guess


def test_pilot_percent_comes_with_its_counts():
    _save(), _save("Gupta ko 2 carton surf kal")
    p = client.get("/api/pilot").json()
    assert p["n_with_stats"] == 2 and p["n_not_reported_wrong"] == 2 and "n_no_questions" in p and "n_timed" in p


def test_the_rest_of_a_part_sent_order_can_be_closed():
    o = _save("ABC ko 10 carton lux aur 4 carton surf kal")
    assert client.post(f"/api/orders/{o['id']}/close").status_code == 409  # nothing went yet: use cancel
    client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": "tempo", "qtys": [6, 4]})
    r = client.post(f"/api/orders/{o['id']}/close").json()
    assert r["status"] == "dispatched" and r["short_closed_at"] and r["lines"][0]["left"] == 4
    rep = client.get("/api/reports/loading").json()
    assert rep["balance"] == [] and all(i["name"] != "Lux Soap" for i in rep["items"])
    assert client.post(f"/api/orders/{o['id']}/close").status_code == 409
