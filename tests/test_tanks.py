"""Tank, PVC fitting and pipe lists (Prakash, Vectus, Plasto Busy exports, 29 Nov).
Tanks are named by litres and layers ("1000 litre 6 layer"), fittings by mm and class
("110mm Pn-6", said "6 kilo"), and staff say "tanki" for Tank. Names are cut from
the shop's list, prices removed."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app import catalog, db, tts
from app.dialog import build_draft
from app.main import app
from app.textnorm import norm

client = TestClient(app)
TANKS = os.path.join(os.path.dirname(__file__), "fixtures", "tank_items.csv")
PIPES = os.path.join(os.path.dirname(__file__), "fixtures", "pipe_items.csv")


def _import(path, add=False):
    with open(path, "rb") as f:
        q = "commit=1" + ("&add=1" if add else "")
        return client.post(f"/api/items/import?{q}", files={"file": ("List of Items.csv", f.read(), "text/csv")})


def _reset():
    db.replace_items([dict(i, aliases=list(i["aliases"])) for i in catalog.SAMPLE_ITEMS])
    catalog.replace_items(db.list_items())


@pytest.fixture
def tank_shop():
    r = _import(TANKS)
    assert r.status_code == 200 and r.json()["count"] == 122 and not r.json()["skipped"]
    yield
    _reset()


@pytest.mark.parametrize("text,want", [
    ("Plasto 1000 Ltr Tanki 6 layer", "plasto 1000ltr tank 6layer"),
    ("plasto 500ltr tanki 6 layer", "plasto 500ltr tank 6layer"),
    ("paanch plasto tanki hazaar litre das layer", "panch plasto tank 1000ltr 10layer"),
    ("dedh hazaar litre", "1500ltr"),
    ("Vectus Tank Ten-X 10/L 1000 Ltr", "vectus tank tenx 10layer 1000ltr"),
    ("Vectus Tank T-90 S/L 500 Ltr", "vectus tank t90 s l 500ltr"),
    ("vectus tank t 90 500 litre", "vectus tank t90 500ltr"),
    ("Prakash Elbow 110mm Pn-6", "prakash elbow 110mm 6kg"),
    ("prakash elbow 110mm pn chhe", "prakash elbow 110mm 6kg"),
    ("Prakash Tee 160mm (pn-4)", "prakash ti 160mm 4kg"),
    ("Prakash N Trap 110mmx63mm", "prakash n trap 110x63mm"),
    ("Prakash Tee 160x110mm Pn-6", "prakash ti 160x110mm 6kg"),
    ("Prakash Pipe 4'' ISI Reg 11 kg", "prakash pipe 4inch isi reg 11kg"),
    ("5 litre tel", "5 litre tel"),  # a quantity of oil, not a tank size
    ("das litre sarson", "das litre sarson"),
    ("5kg haldi", "5 kg haldi"),
])
def test_tank_and_fitting_sizes_are_one_token(text, want):
    assert norm(text) == want


def _lines(text):
    d = build_draft(text)
    return [(ln["qty"], ln["item"]["name"] if ln["item"] else None, ln["match"],
             [o["name"] for o in ln.get("options") or []]) for ln in d["lines"]]


@pytest.mark.parametrize("text,qty,name", [
    ("paanch plasto tanki hazaar litre das layer", 5, "Plasto 1000 Ltr Tanki 10 layer"),
    ("ek ganga tank 500 litre", 1, "Ganga Tank Health T/L 500 Ltr"),
    ("paanch prakash elbow 110mm 6 kilo", 5, "Prakash Elbow 110mm Pn-6"),
    ("das prakash socket 90mm pn 4", 10, "Prakash Socket 90mm Pn-4"),
    ("2 vectus tank stand 1000 litre", 2, "Vectus Tank Stand 1000ltr"),
    ("2 vectus tank ten x 1000 litre", 2, "Vectus Tank Ten-X 10/L 1000 Ltr"),
    ("4 vectus tank cool 500 litre", 4, "VectusTank Cool F/L 500 ltr"),
    ("2 vectus tank safe 10000 litre", 2, "Vectus Tank Safe 10000 Ltr"),
    ("5 prakash pipe 4 inch isi 11 kg", 5, "Prakash Pipe 4'' ISI Reg 11 kg"),
    ("5 prakash n trap 110 by 75", 5, "Prakash N Trap 110mmx75mm"),
    ("10 prakash column pipe 1 inch", 10, 'Prakash Colum Pipe 1"'),
    ("3 prakash offset 90mm", 3, "Prakash Off Set 90mm"),
    ("4 prakash door bend 110mm", 4, "Prakash Door Bend 110mm 87.5*"),
    ("2 plasto garden pipe aadha inch", 2, "Plasto Garden Pipe 1/2''"),
    ("2 plasto loaf tank 300 litre", 2, "Plasto Loaf Tank 300 Ltr"),
])
def test_tank_orders_match(tank_shop, text, qty, name):
    assert _lines(text)[:1] == [(qty, name, "ok", [])]


def test_two_lines_with_spoken_numbers(tank_shop):
    got = _lines("do plasto tanki 500 litre 10 layer aur ek plasto dhakan")
    assert [(q, n, m) for q, n, m, _ in got] == [(2, "Plasto 500 Ltr Tanki 10 layer", "ok"), (1, "Plasto Dhakan", "ok")]


@pytest.mark.parametrize("text,first,also", [
    # never guess: the class, the model or the free/sticker variant is asked
    ("4 prakash elbow 110mm", "Prakash Elbow 110mm Pn-4", "Prakash Elbow 110mm Pn-6"),
    ("teen vectus tank silk 1000 litre", "Vectus Tank Silk T/L 1000 Ltr", "Vectus Tank Silk T/L 1000 Ltr Sticker"),
    ("das plasto tanki 1000 litre 6 layer", "Plasto 1000 Ltr Tanki 6 layer", "Plasto 1000 Ltr Tanki 6 layer 38''"),
    ("8 prakash pipe 3 inch", None, None),
])
def test_tank_variants_are_asked(tank_shop, text, first, also):
    (qty, name, match, opts), = _lines(text)
    assert name is None and match == "unsure" and qty
    if first:
        assert opts[0] == first and also in opts
    else:  # every option is a 3" pipe-ish item, never Pipe 1''
        assert all("3''" in o for o in opts)


def test_brand_said_keeps_other_brands_out(tank_shop):
    (qty, name, match, opts), = _lines("2 vectus tank 500 litre")
    assert qty == 2 and match == "unsure" and len(opts) >= 4
    assert all(o.lower().startswith(("vectus", "vectustank")) for o in opts)


def test_add_import_keeps_the_old_list():
    try:
        assert _import(PIPES).json()["count"] == 48
        r = _import(TANKS, add=True).json()
        assert r["committed"] and r["count"] == 122
        assert len(catalog.CATALOG) == 48 + 122
        assert len({i["code"] for i in catalog.CATALOG}) == 170
        again = _import(TANKS, add=True).json()  # the same file twice adds nothing
        assert again["count"] == 0 and not again["committed"] and len(again["skipped"]) == 122
        assert len(catalog.CATALOG) == 170
        assert _lines("10 astral elbow 1 1/2 inch")[0][:3] == (10, 'Astral Elbow 1 1/2"', "ok")
        assert _lines("2 plasto dhakan")[0][:3] == (2, "Plasto Dhakan", "ok")
    finally:
        _reset()


def test_camel_case_name_gets_a_spoken_name(tank_shop):
    it = next(i for i in catalog.CATALOG if i["name"] == "VectusTank Cool F/L 500 ltr")
    assert "vectus tank cool f/l 500 ltr" in it["aliases"]


def test_voice_says_litres_and_mm():
    assert tts.spoken_sizes("Plasto 1000 Ltr Tanki") == "Plasto 1000 लीटर Tanki"
    assert tts.spoken_sizes("Prakash Elbow 110mm Pn-6") == "Prakash Elbow 110 एमएम पीएन 6"
    assert tts.spoken_sizes("Prakash N Trap 110mmx63mm") == "Prakash N Trap 110 बाय 63 एमएम"
    assert tts.spoken_sizes("Vectus Tank Ten-X 10/L") == "Vectus Tank Ten-X 10 लेयर"


@pytest.mark.parametrize("phrase,answer,want", [
    ("prakash elbow 110mm", "6 kilo wala", "Prakash Elbow 110mm Pn-6"),
    ("prakash elbow 110mm", "chaar kilo", "Prakash Elbow 110mm Pn-4"),
    ("prakash elbow 110mm", "pn 6", "Prakash Elbow 110mm Pn-6"),
    ("vectus tank silk 1000 litre", "sticker wala", "Vectus Tank Silk T/L 1000 Ltr Sticker"),
    ("vectus tank silk 1000 litre", "free wala", "Vectus Tank Silk T/L 1000 Ltr Free"),
])
def test_answer_picks_the_variant(tank_shop, phrase, answer, want):
    from app.matcher import choose_from, match_item
    m = match_item(phrase)
    assert m["status"] == "unsure"
    assert choose_from(answer, m["options"])["name"] == want


def test_fresh_database_has_the_shop_items_when_asked(tmp_path, monkeypatch):
    """BKO_SHOP_ITEMS=1 adds the shop's pipe and tank list to a fresh database."""
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "fresh.db"))
    monkeypatch.setenv("BKO_SHOP_ITEMS", "1")
    items = db.list_items()
    names = {i["name"] for i in items}
    assert len(items) == len(catalog.SAMPLE_ITEMS) + 210
    assert {"Lux Soap", "Plasto Dhakan", "Vectus Tank Ten-X 10/L 1000 Ltr", "Prakash Elbow 110mm Pn-6"} <= names
    assert len({i["code"] for i in items}) == len(items)


def test_shop_items_are_off_by_default(tmp_path, monkeypatch):
    """11 Dec: a fresh database (and the demo) has only the 20 kirana samples."""
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "off.db"))
    monkeypatch.delenv("BKO_SHOP_ITEMS", raising=False)
    assert len(db.list_items()) == len(catalog.SAMPLE_ITEMS) == 20


@pytest.mark.parametrize("reply,qty", [
    ("1", 2), ("ek", 2), ("number 2", 2), ("2 wala", 2),  # an option number, not a quantity
    ("doosra", 2), ("Silk wala", 2),
    ("Silk wala, 5 piece", 5),  # a quantity said with the pick still counts
])
def test_option_number_answer_keeps_the_quantity(tank_shop, reply, qty):
    """10 Dec: "2 Vectus tank 1000 litre" asks which model; answering "1" picked the first
    model and also made the quantity 1."""
    from app.dialog import answer
    d = build_draft("Sharma Traders ko 2 Vectus tank 1000 litre kal")
    assert d["question"]["type"] == "item"
    d, _ = answer(d, reply)
    assert d["lines"][0]["match"] == "ok" and d["lines"][0]["qty"] == qty
