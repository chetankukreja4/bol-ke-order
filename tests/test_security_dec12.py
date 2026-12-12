"""Security reports of 12 Dec 2026 (without and with the PIN): the fixes made before the finale."""
import os
import sqlite3
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

from fastapi.testclient import TestClient

from app import db, main
from app.main import app

client = TestClient(app)


def _pin_client(monkeypatch):
    monkeypatch.setenv("BKO_PIN", "4821")
    main.reset_login_limits()
    c = TestClient(app)
    assert c.post("/api/login", json={"pin": "4821"}).status_code == 200
    return c


def test_cookie_does_not_give_away_the_pin(monkeypatch):  # H-01
    c = _pin_client(monkeypatch)
    cookie = c.cookies.get(main.PIN_COOKIE)
    assert cookie != main._pin_hash("4821") and "4821" not in cookie
    assert c.get("/api/learned").status_code == 200
    # the old kind of cookie (a hash of the PIN) no longer opens anything
    old = TestClient(app, cookies={main.PIN_COOKIE: main._pin_hash("4821")})
    assert old.get("/api/learned").status_code == 401


def test_cookie_runs_out_and_can_be_ended(monkeypatch):  # H-01, P-07
    c = _pin_client(monkeypatch)
    stale = main._session("4821", issued=1_000_000)  # long ago
    assert TestClient(app, cookies={main.PIN_COOKIE: stale}).get("/api/learned").status_code == 401
    other = _pin_client(monkeypatch)
    assert c.post("/api/logout", json={"all": True}).status_code == 200
    assert other.get("/api/learned").status_code == 401  # every phone signed out
    assert c.get("/api/learned").status_code == 401


def test_cookie_is_secure_on_https(monkeypatch):
    monkeypatch.setenv("BKO_PIN", "4821")
    main.reset_login_limits()
    r = TestClient(app, base_url="https://testserver").post("/api/login", json={"pin": "4821"})
    assert "secure" in r.headers["set-cookie"].lower()
    assert r.headers["strict-transport-security"].startswith("max-age=")


def test_no_public_api_docs_and_safety_headers():  # M-03, M-02
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
    h = client.get("/").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
    assert "microphone=(self)" in h["permissions-policy"]


def test_long_pin_and_bad_json_are_refused_short(monkeypatch):  # L-02, I-02
    monkeypatch.setenv("BKO_PIN", "4821")
    r = client.post("/api/login", json={"pin": "1" * 5000})
    assert r.status_code == 422 and "1111" not in r.text
    r = client.post("/api/login", json={"pin": 123})
    assert r.status_code == 422 and "input" not in r.text


def test_no_500_on_odd_input():  # P-06
    assert client.get("/api/orders/99999999999999999999/draft").status_code == 400
    assert client.get("/api/tally/sales?day=2026-13-45").status_code == 400
    d = client.post("/api/parse", json={"text": "ABC ko 10 carton Lux kal"}).json()
    for bad in ("abc", 10 ** 20, True):
        r = client.post("/api/orders", json={"draft": dict(d, edit_of=bad)})
        assert r.status_code == 400


def test_order_size_and_quantity_limits():  # P-04
    d = client.post("/api/parse", json={"text": "ABC ko 10 carton Lux kal"}).json()
    one = d["lines"][0]
    r = client.post("/api/orders", json={"draft": dict(d, lines=[dict(one, id=str(i)) for i in range(101)])})
    assert r.status_code == 400
    r = client.post("/api/orders", json={"draft": dict(d, lines=[dict(one, qty=0.000000001)])})
    assert r.status_code == 400
    assert client.post("/api/dispatch/parse", json={"text": "haan", "order_ids": list(range(1, 30))}).status_code == 422


def test_pilot_numbers_cannot_be_forged():  # P-02
    d = client.post("/api/parse", json={"text": "ABC ko 7 carton Lux kal", "source": "mic"}).json()
    d["stats"].update(started_at="2020-01-01T04:00:00+05:30", questions=-50, corrections=-9,
                      uncertain_start=-3, source="hacker")
    o = client.post("/api/orders", json={"draft": d}).json()
    s = o["stats"]
    assert s["questions"] == 0 and s["corrections"] == 0 and s["uncertain_start"] == 0
    assert s["source"] == "typed" and o["seconds_to_confirm"] is None


def test_a_verb_is_never_learned_and_old_ones_go():  # P-05
    assert main._learnable("laga") == "" and main._learnable("bhej do") == ""
    db.add_learned("TP01", "laga", "answer")
    item = db.get_item("TP01")
    db.save_item(dict(item, aliases=item["aliases"] + ["laga"]), old_code="TP01")
    main._forget_bad_learned()
    assert all(r["words"] != "laga" for r in db.list_learned())
    assert "laga" not in db.get_item("TP01")["aliases"]


def test_formula_names_refused():  # P-08
    r = client.post("/api/items", json={"code": "ZZ9", "name": "=cmd|' /C calc'!A0", "unit": "carton"})
    assert r.status_code == 400


def test_restore_refuses_a_trigger(tmp_path):  # M-04
    bad = tmp_path / "bad.db"
    db.backup_to(str(bad))
    c = sqlite3.connect(bad)
    c.execute("CREATE TRIGGER wipe AFTER INSERT ON orders BEGIN DELETE FROM orders; END")
    c.commit()
    c.close()
    r = client.post("/api/restore", files={"file": ("b.db", bad.read_bytes())}, data={"confirm": "RESTORE"})
    assert r.status_code == 400 and "trigger" in r.json()["detail"]


def test_paid_voice_calls_are_limited(monkeypatch):  # M-06, P-03
    main._paid_calls.clear()
    monkeypatch.setitem(main.PAID_LIMITS, "speak", 2)
    codes = [client.post("/api/speak", json={"text": "Sahi hai?"}).status_code for _ in range(3)]
    assert codes[-1] == 429
    main._paid_calls.clear()


def test_zip_bomb_excel_refused():  # L-03
    import io
    import zipfile
    from app.importer import ImportProblem, _grid
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/big.xml", b"0" * (70 * 1024 * 1024))
    try:
        _grid("items.xlsx", buf.getvalue())
        assert False, "should refuse"
    except ImportProblem as e:
        assert "bahut badi" in str(e)


def test_session_check_is_open_and_says_if_the_pin_is_needed(monkeypatch):
    # the page asks this first, so a locked app makes no 401 in the console (live report, 12 Dec)
    monkeypatch.delenv("BKO_PIN", raising=False)
    assert TestClient(app).get("/api/session").json() == {"pin": False, "ok": True}
    monkeypatch.setenv("BKO_PIN", "4821")
    main.reset_login_limits()
    fresh = TestClient(app)
    r = fresh.get("/api/session")
    assert r.status_code == 200 and r.json() == {"pin": True, "ok": False}
    assert fresh.get("/api/config").status_code == 401  # everything else stays locked
    assert _pin_client(monkeypatch).get("/api/session").json() == {"pin": True, "ok": True}
