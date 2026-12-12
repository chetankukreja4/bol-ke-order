"""The 12 Dec 2026 QA report (60 voice commands on deltaxtool.online, plus the favicon), each proved."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest
from fastapi.testclient import TestClient

from app.dialog import answer, build_draft
from app.main import app

client = TestClient(app)
ROOT = os.path.join(os.path.dirname(__file__), "..")


def _lines(d):
    return [(ln["item"]["code"] if ln["item"] else "?" + (ln["group"] or ln["match"]), ln["qty"], ln["unit"])
            for ln in d["lines"]]


def _codes(d):
    return [(ln["item"]["code"] if ln["item"] else "?" + (ln["group"] or ln["match"]), ln["qty"]) for ln in d["lines"]]


# ---------------------------------------------------------------- level 1-4: whole orders
@pytest.mark.parametrize("said,want", [
    ("Teen lifeboy sabun chahiye", [("SP02", 3)]),                       # "teen" was lost
    ("Kolgate ke do paste dena", [("TP01", 2)]),                          # "do" was lost
    ("Do Lux, teen Lifebuoy aur chaar Dettol sabun dena", [("SP01", 2), ("SP02", 3), ("SP03", 4)]),
    ("Ek carton Surf Excel, do Tide aur teen Wheel powder", [("DT01", 1), ("DT02", 2), ("DT03", 3)]),
    ("Powder ka ek carton laga do", [("?detergent", 1)]),                 # was an item called "laga"
    ("Biscuit ke do carton laga do", [("BS01", 2)]),
    ("Detol ke chaar sabun laga do", [("SP03", 4)]),                      # was "which soap?"
    ("Ghee aur tel dono ek-ek litre dena", [("GH01", 1), ("?oil", 1)]),  # the ghee had no quantity
])
def test_quantities_said_before_the_item(said, want):
    assert _codes(build_draft(f"ABC ko {said} kal")) == want


@pytest.mark.parametrize("said,want", [
    ("Dal dena lekin moong nahi chahiye", [("DL01", None)]),        # was an empty order
    ("Powder chahiye, Surf Excel nahi Tide dena", [("DT02", None)]),  # was an empty order
    ("Tel chahiye, refined nahi, sarson wala", [("OL02", None)]),     # was Fortune and mustard
    ("Do carton sabun chahiye, ek Lux aur ek Lifebuoy", [("SP01", 1), ("SP02", 1)]),
])
def test_not_this_one_keeps_the_rest_of_the_order(said, want):
    assert _codes(build_draft(f"ABC ko {said} kal")) == want


def test_sabun_but_not_lux_asks_without_lux():
    d = build_draft("ABC ko sabun dena, Lux mat dena kal")  # was an empty order
    assert _codes(d) == [("?soap", None)]
    assert d["question"]["text"] == "Kaun sa soap brand?"
    assert [o["code"] for o in d["question"]["options"]] == ["SP02", "SP03"]


def test_tel_asks_which_oil():
    d = build_draft("ABC ko do kilo tel de dena kal")  # was Fortune, picked by the app
    assert _lines(d) == [("?oil", 2, "kg")]
    assert d["question"]["text"] == "Kaun sa tel brand?"
    assert {o["code"] for o in d["question"]["options"]} == {"OL01", "OL02"}
    assert _codes(build_draft("ABC ko Fortune ka tel dena kal")) == [("OL01", None)]
    assert _codes(build_draft("ABC ko kachi ghani tel dena kal")) == [("OL02", None)]


def test_small_number_words_stay_verbs_where_they_are_verbs():
    assert _codes(build_draft("ABC ko 5 carton Lux bhej do kal")) == [("SP01", 5)]
    assert _codes(build_draft("ABC ko Lux bhej do kal")) == [("SP01", None)]  # "bhej do" is not 2


@pytest.mark.parametrize("said,want", [
    ("Do Lux likho... nahi, teen Lux kar do", [("SP01", 3)]),
    ("Ek kilo dal likho, nahi do kilo kar do", [("?dal", 2)]),
    ("Paanch kilo cheeni add karo aur phir do kilo aur add kar do", [("SG01", 7)]),
    ("Do kilo atta aur teen kilo chawal add karo, phir atta ki quantity paanch kar do", [("AT01", 5), ("RC01", 3)]),
])
def test_a_change_in_the_same_breath(said, want):
    assert _codes(build_draft(f"ABC ko {said} kal")) == want


# ---------------------------------------------------------------- level 5: changing an order
BASE = "ABC ko 2 carton Lux, 1 carton Fortune tel, 2 carton Tide, 1 carton Parle-G, 1 carton ghee kal"


@pytest.mark.parametrize("said,want,say", [
    ("Do Lux likho... nahi, teen Lux kar do",
     [("SP01", 3), ("OL01", 1), ("DT02", 2), ("BS01", 1), ("GH01", 1)], "Lux Soap ab 3 carton."),
    ("Fortune tel hatao aur sarson ka tel add karo",
     [("SP01", 2), ("OL02", 1), ("DT02", 2), ("BS01", 1), ("GH01", 1)], "Fortune Refined Oil ki jagah Mustard Oil, 1 carton."),
    ("Do Tide nahi, Surf Excel chahiye",
     [("SP01", 2), ("OL01", 1), ("DT01", 2), ("BS01", 1), ("GH01", 1)], "Tide ki jagah Surf Excel, 2 carton."),
    ("Paanch kilo cheeni add karo aur phir do kilo aur add kar do",
     [("SP01", 2), ("OL01", 1), ("DT02", 2), ("BS01", 1), ("GH01", 1), ("SG01", 7)],
     # Sugar is billed in bags: kilos would leave the order out of Tally, so it asks (QA report 3, BUG-03)
     "Jod diya: 7 kg Sugar. Sugar 7 kg bola, par bill bag mein banta hai. Kitne bag likhun?"),
    ("Ek carton Parle-G hata do",
     [("SP01", 2), ("OL01", 1), ("DT02", 2), ("GH01", 1)], "Parle-G Biscuit hata diya."),
    ("Jo sabun add kiya tha usko hata kar Dettol laga do",
     [("SP03", 2), ("OL01", 1), ("DT02", 2), ("BS01", 1), ("GH01", 1)], "Lux Soap ki jagah Dettol Soap, 2 carton."),
    ("Ek litre ghee nahi chahiye, cancel kar do",
     [("SP01", 2), ("OL01", 1), ("DT02", 2), ("BS01", 1)], "Amul Ghee hata diya."),
])
def test_level5_changes(said, want, say):
    d, action = answer(build_draft(BASE), said)
    assert action == "updated"
    assert _codes(d) == want
    want_say = say if say.endswith("?") else f"{say} Sahi hai? Haan pakka bolein."
    assert d["say"] == want_say  # only the change, not the whole order


def test_taking_some_off_keeps_the_rest():
    d, _ = answer(build_draft("ABC ko 5 carton Lux kal"), "do carton Lux hata do")
    assert _codes(d) == [("SP01", 3)]
    assert d["say"].startswith("Lux Soap ab 3 carton.")


def test_whole_order_read_out_only_when_asked():
    d = build_draft(BASE)
    d, action = answer(d, "Pura order repeat karke batao kya-kya add hua hai")
    assert action == "repeat" and len(d["lines"]) == 5
    assert d["say"].startswith("ABC Traders, 2 carton Lux Soap, 1 carton Fortune Refined Oil")


def test_answers_say_only_what_changed():
    d = build_draft("ABC wale ko 10 carton sabun, 5 carton tel, kal bhej dena")
    assert d["say"].startswith("ABC Traders, 10 carton soap, 5 carton tel")  # the first time: everything heard
    d, _ = answer(d, "Lux")
    assert d["say"] == "Lux Soap, 10 carton. Kaun sa tel brand?"
    d, _ = answer(d, "Fortune")
    assert d["say"] == "Fortune Refined Oil, 5 carton. Sahi hai? Haan pakka bolein."
    d, _ = answer(d, "nahi, rehne do")
    assert d["say"] == "Theek hai, kuch nahi badla. Sahi hai? Haan pakka bolein."


def test_a_new_item_said_to_a_question_does_not_replace_the_asked_line():
    d = build_draft("ABC ko 5 packet sabun kal")
    d, _ = answer(d, "do kilo mung dal dena")  # was: the soap line became moong dal
    assert _codes(d) == [("?soap", 5), ("DL02", 2)]
    assert d["question"]["text"] == "Kaun sa soap brand?"
    d = build_draft("ABC ko Lux kal")  # "Lux Soap kitna chahiye?"
    d, _ = answer(d, "do kilo mung dal dena")  # was: 2 Lux, the dal lost
    assert _codes(d) == [("SP01", None), ("DL02", 2)]


# ---------------------------------------------------------------- the page
def test_favicon_is_served():
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert client.get("/static/favicon.svg").status_code == 200
    page = client.get("/").text
    assert '<link rel="icon" href="/static/favicon.svg"' in page


def test_the_app_never_talks_behind_the_persons_back():
    js = open(os.path.join(ROOT, "static", "app.js"), encoding="utf-8").read()
    assert "await speak('Boliye, main sun raha hoon.')" not in js  # the silence prompt is on screen only
    assert "if (gen !== speakGen) return false" in js  # a line stopped while it was on its way stays quiet
    assert "visibilitychange" in js and "quietAll" in js  # phone locked / app left: quiet, mic off
    assert "stopSpeaking(); // a line meant for the page being left" in js
    assert "STOP_GUARD_MS" in js  # a slip of the finger right after starting does not stop the mic


def test_an_older_database_gets_the_oil_question_too(tmp_path, monkeypatch):
    import json

    from app import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "old.db"))
    db.list_items()  # a fresh database, seeded
    with db._conn() as c:  # as it was before 12 Dec: "tel" was a name of Fortune
        c.execute("UPDATE items SET grp=NULL, aliases=? WHERE code='OL01'",
                  (json.dumps(["tel", "oil", "refined", "fortune", "tail", "mera tel"]),))
        c.execute("UPDATE items SET grp=NULL WHERE code='OL02'")
        c.execute("DELETE FROM meta WHERE k='oil_group_1212'")
    items = {i["code"]: i for i in db.list_items()}
    assert items["OL01"]["group"] == items["OL02"]["group"] == "oil"
    assert "tel" not in items["OL01"]["aliases"] and "mera tel" in items["OL01"]["aliases"]  # taught words stay
    assert "fortune tel" in items["OL01"]["aliases"]


def test_an_item_already_in_the_order_is_not_added_twice():
    d = build_draft("ABC ko 5 carton Fortune tel kal")
    d, action = answer(d, "Fortune")
    assert action == "repeat" and _codes(d) == [("OL01", 5)]
    assert d["say"] == "Fortune Refined Oil pehle se order mein hai. Sahi hai? Haan pakka bolein."
