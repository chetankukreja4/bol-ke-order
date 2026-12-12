"""The big kirana list (12 Dec, for the finale's off-script orders): app/kirana_items.py.

The rest of the tests run on the 20 samples (tests/conftest.py); these load the full
starting list the way a fresh database does, and put the 20 back afterwards."""
import json
import os
import sqlite3
import sys
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest

from app import catalog, db, matcher
from app.dialog import build_draft
from app.kirana_items import KIRANA_MORE
from app.samples import TEST_PHRASES

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))


@pytest.fixture
def big(monkeypatch):
    monkeypatch.setenv("BKO_KIRANA_ITEMS", "1")
    keep = [dict(i, aliases=list(i["aliases"])) for i in catalog.CATALOG]
    db.replace_items(catalog.seed_items())
    catalog.replace_items(db.list_items())
    yield catalog.CATALOG
    db.replace_items(keep)
    catalog.replace_items(db.list_items())


def _lines(d):
    return [((ln["item"] or {}).get("name"), ln["qty"], ln["unit"], ln["match"]) for ln in d["lines"]]


def test_list_is_names_only_and_well_formed():
    codes = [r[0] for r in KIRANA_MORE]
    assert len(KIRANA_MORE) >= 180 and len(set(codes)) == len(codes)
    sample = {i["code"] for i in catalog.SAMPLE_ITEMS}
    import busy_demo_masters
    import tally_demo_masters
    for code, name, unit, group, aliases in KIRANA_MORE:
        assert code not in sample and unit in busy_demo_masters.UNIT and unit in tally_demo_masters.UNIT
        assert group is None or group in catalog.GROUP_WORDS
        assert aliases and not any(a[:1].isdigit() for a in aliases), name  # "5 star" reads as a quantity
        assert "₹" not in name and "rs" not in name.lower().split()


def test_seed_off_keeps_the_20(monkeypatch):
    monkeypatch.setenv("BKO_KIRANA_ITEMS", "0")
    assert [i["code"] for i in catalog.seed_items()] == [i["code"] for i in catalog.SAMPLE_ITEMS]


def test_every_spoken_name_finds_its_own_item(big):
    wrong = []
    for it in big:
        for a in it["aliases"] + [it["name"]]:
            m = matcher.match_item(a)
            if m["status"] != "ok" or m["item"]["code"] != it["code"]:
                wrong.append((it["name"], a, m["status"]))
    assert wrong == []


def test_a_generic_word_with_several_brands_asks(big):
    for said, label in [("doodh", "doodh"), ("dahi", "dahi"), ("chai patti", "chai"), ("cold drink", "cold drink"),
                        ("biscuit", "biscuit"), ("shampoo", "shampoo"), ("ghee", "ghee"), ("atta", "atta"),
                        ("chawal", "chawal"), ("tel", "tel"), ("noodles", "noodles"), ("paste", "paste")]:
        d = build_draft(f"Gupta ji ko 4 carton {said} kal")
        assert d["lines"][0]["match"] == "choose" and d["question"]["text"] == f"Kaun sa {label} brand?", said


def test_off_script_orders_of_a_kirana(big):
    d = build_draft("Sharma Traders ko 5 peti Haldiram Bhujia, 2 carton Clinic Plus, 3 carton laks sabun kal bhej dena")
    assert _lines(d) == [("Haldiram Bhujia Sev 400g", 5, "carton", "ok"), ("Clinic Plus Shampoo", 2, "carton", "ok"),
                         ("Lux Soap", 3, "carton", "ok")]
    d = build_draft("Jain brothers ko 4 peti Pepsi, 2 peti Thums Up aur 3 peti Frooti parso")
    assert [n for n, *_ in _lines(d)] == ["Pepsi 2L", "Thums Up 2L", "Frooti 200ml"] and d["ready"]
    d = build_draft("ABC ko 6 carton Red Label chai aur 2 carton Nescafe kal")
    assert [n for n, *_ in _lines(d)] == ["Brooke Bond Red Label 1kg", "Nescafe Classic 50g"] and d["ready"]
    d = build_draft("Bittu ko 5 packet haldi, 5 packet lal mirch, 3 packet jeera aur 2 carton Amul makkhan aaj")
    assert [n for n, *_ in _lines(d)] == ["Haldi Powder 500g", "Lal Mirch Powder 500g", "Jeera 1kg", "Amul Butter 100g"]
    d = build_draft("Sharma Traders ko 5 bori maida, 10 packet besan aur 10 packet suji aaj")
    assert [n for n, *_ in _lines(d)] == ["Maida 50kg", "Besan 1kg", "Sooji (Rava) 1kg"] and d["ready"]


def test_demo_chips_and_seed_orders_need_no_question(big):
    import demo
    for text in demo.SEED_ORDERS:
        assert build_draft(text)["ready"], text
    for p in TEST_PHRASES:  # the chips: same items as on the 20 (a brand question where they expect one)
        d = build_draft(p["text"])
        want = [c for c, _ in p["expect"]["lines"]]
        got = [(ln["item"] or {}).get("code") for ln in d["lines"]]
        assert [g for g, w in zip(got, want) if not w.startswith("?")] == [w for w in want if not w.startswith("?")], p["text"]


def test_an_old_database_of_samples_gets_the_list_once(monkeypatch, tmp_path):
    path = str(tmp_path / "old.db")
    monkeypatch.setenv("BKO_KIRANA_ITEMS", "1")
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript("CREATE TABLE items (code TEXT PRIMARY KEY, name TEXT, unit TEXT, grp TEXT, aliases TEXT, pos INTEGER);"
                      "CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);")
    for n, i in enumerate(catalog.SAMPLE_ITEMS):
        con.execute("INSERT INTO items VALUES (?,?,?,?,?,?)", (i["code"], i["name"], i["unit"], None,
                                                              json.dumps(i["aliases"] + (["chai wali"] if i["code"] == "TE01" else [])), n))
    con.execute("INSERT INTO items VALUES ('IT01','Haldiram Bhujia','carton',NULL,'[\"haldiram bhujia\"]',99)")
    db._kirana_upgrade(con)
    rows = {r["code"]: r for r in con.execute("SELECT * FROM items")}
    assert len(rows) == 20 + 1 + len(KIRANA_MORE)
    tea = json.loads(rows["TE01"]["aliases"])
    assert rows["TE01"]["grp"] == "tea" and "chai" not in tea and "tata tea" in tea and "chai wali" in tea
    db._kirana_upgrade(con)  # once only
    assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == len(rows)


def test_a_shops_own_list_is_left_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("BKO_KIRANA_ITEMS", "1")
    con = sqlite3.connect(str(tmp_path / "shop.db"))
    con.row_factory = sqlite3.Row
    con.executescript("CREATE TABLE items (code TEXT PRIMARY KEY, name TEXT, unit TEXT, grp TEXT, aliases TEXT, pos INTEGER);"
                      "CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);"
                      "INSERT INTO items VALUES ('I001','Prakash Pipe 1 inch','piece',NULL,'[]',0);")
    db._kirana_upgrade(con)
    assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 1


def test_and_inside_a_name_is_one_item(big):
    d = build_draft("Bittu ko 2 carton Head and Shoulders and 3 carton Glow and Lovely aur 1 carton Hide and Seek kal")
    assert [(n, q) for n, q, *_ in _lines(d)] == [("Head & Shoulders Shampoo", 2), ("Glow & Lovely Cream", 3),
                                                   ("Parle Hide & Seek", 1)] and d["ready"]
    d = build_draft("ABC ko 2 carton Lux and 3 carton Surf kal")  # "and" between items still splits
    assert [(n, q) for n, q, *_ in _lines(d)] == [("Lux Soap", 2), ("Surf Excel 1kg", 3)]


def test_demo_busy_and_tally_bill_the_new_items(big, monkeypatch):
    import demo
    from fastapi.testclient import TestClient

    from app.main import app
    from app.parser import today
    monkeypatch.setenv("BKO_BUSY_SALE_TYPE", "Local-18%")
    with db._conn() as con:  # the shared test database is put back as it was
        meta = con.execute("SELECT k, v FROM meta").fetchall()
    demo.busy_setup()
    demo.tally_setup()
    c = TestClient(app)
    d = c.post("/api/parse", json={"text": "Gupta Kirana ko 2 carton Red Label, 3 carton Lays aur 1 carton Hide and Seek aaj",
                                   "source": "typed"}).json()  # a practice order is never billed
    oid = c.post("/api/orders", json={"draft": d}).json()["id"]
    day = today().isoformat()
    for kind in ("busy", "tally"):
        r = c.get(f"/api/{kind}/sales?day={day}").json()
        assert oid in r["orders"] and not [x for x in r["left_out"] if x["id"] == oid], (kind, r["left_out"])
    xml = c.get(f"/api/tally/sales.xml?day={day}").text
    assert "Parle Hide &amp; Seek" in xml and ("Lay&apos;s Classic Salted" in xml or "Lay's Classic Salted" in xml)
    with db._conn() as con:
        con.execute("DELETE FROM orders WHERE id=?", (oid,))
        con.execute("DELETE FROM meta")
        con.executemany("INSERT INTO meta (k, v) VALUES (?, ?)", [(r[0], r[1]) for r in meta])


def test_off_list_names_suggest_nothing_unrelated(big):
    """Audit (12 Dec): "Rooh Afza" asked "Maaza, Colgate Toothbrush, Bru?", "Fevicol" asked
    "Fevikwik, Wheel, Mortein?". A suggestion must sound like a word that was said."""
    for said in ["rooh afza", "fevicol sh", "zzzqwert xyzblorb", "xylo"]:
        assert matcher.match_item(said)["status"] == "unknown", said
        q = build_draft(f"Sharma Traders ko 2 carton {said} kal")["question"]
        assert "list mein nahi mila" in q["text"] and q["options"] == [], said
    near = {"colget": ["Colgate Toothpaste"], "papdi": ["Haldiram Soan Papdi"],
            "britania": ["Britannia Bread", "Britannia Good Day"]}
    for said, names in near.items():
        r = matcher.match_item(said)
        assert r["status"] == "unsure" and [o["name"] for o in r["options"]] == names, (said, r["options"])
