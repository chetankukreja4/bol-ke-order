"""Second QA pass (12 Dec 2026): about 120 new orders and answers, not the tester's. Each wrong
result, now right. All of these were wrong before 12 Dec too (not new breakage)."""
import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.pop("SARVAM_API_KEY", None)
os.environ["BKO_NO_DOTENV"] = "1"

import pytest

from app.dialog import answer, build_draft


def _codes(d):
    return [(ln["item"]["code"] if ln["item"] else "?" + (ln["group"] or ln["match"]), ln["qty"]) for ln in d["lines"]]


@pytest.mark.parametrize("said,want", [
    ("ABC ko lux 10 carton lifebuoy 5 carton kal", [("SP01", 10), ("SP02", 5)]),  # was Lifebuoy 10 + "5 carton kya?"
    ("ABC ko 10 carton lux, agar lux nahi hai to dettol, kal", [("SP01", 10)]),   # was silently Dettol
    ("ABC ko 10 carton lux dena par dettol nahi, kal", [("SP01", 10)]),
    ("ABC ko ek ek peti lux dettol lifebuoy kal", [("SP01", 1), ("SP03", 1), ("SP02", 1)]),
    ("ABC ko 5 bori chawal 25 kilo wala kal", [("RC01", 5)]),                      # 25 kilo is the bag's size
    ("ABC ko 5 bag 50 kilo cheeni kal", [("SG01", 5)]),
    ("ABC ko sabun kal", [("?soap", None)]),                                       # was an empty order
    ("ABC ko sabun dena, dettol nahi, 5 carton, kal", [("?soap", 5)]),
    ("ABC ko 3 carton maggi, galti se bola, 4 carton, kal", [("MG01", 4)]),
    ("ABC ko 10 carton Lux kal nahi parso", [("SP01", 10)]),                       # the day is corrected, not Lux
])
def test_orders(said, want):
    assert _codes(build_draft(said)) == want


def test_a_condition_is_kept_as_a_note_for_the_shop():
    d = build_draft("ABC ko 10 carton lux, agar lux nahi hai to dettol, kal")
    assert "detol" in d["lines"][0]["note"]  # the app's own spelling


def test_soap_but_not_dettol_offers_the_other_two():
    d = build_draft("ABC ko sabun dena, dettol nahi, 5 carton, kal")
    assert [o["code"] for o in d["question"]["options"]] == ["SP01", "SP02"]


BASE = "ABC ko 10 carton lux, 5 carton tide kal"


@pytest.mark.parametrize("said,want,say", [
    ("lux 2 carton kam kar do", [("SP01", 8), ("DT02", 5)], "Lux Soap ab 8 carton."),
    ("tide 2 carton badha do", [("SP01", 10), ("DT02", 7)], "Tide ab 7 carton."),  # was an item called "badha"
    ("lux 5 carton aur badha do", [("SP01", 15), ("DT02", 5)], "Lux Soap ab 15 carton."),
    ("tide 5 carton kam kar do", [("SP01", 10)], "Tide hata diya."),
])
def test_more_or_less(said, want, say):
    d, action = answer(build_draft(BASE), said)
    assert action == "updated" and _codes(d) == want
    assert d["say"].startswith(say)


def test_delivery_and_party_changed_by_saying_them():
    d, _ = answer(build_draft(BASE), "delivery aaj kar do")
    assert d["delivery"]["label"] == "aaj" and d["say"].startswith("Delivery aaj.")
    d, _ = answer(d, "parso subah")
    assert d["delivery"]["label"] == "parso"
    d, _ = answer(d, "party Gupta hai")
    assert d["party"]["party"]["code"] == "P04" and d["say"].startswith("Party Gupta Kirana.")
    assert _codes(d) == [("SP01", 10), ("DT02", 5)]


def test_a_quantity_with_no_item():
    d, action = answer(build_draft("ABC ko 10 carton lux kal"), "2 carton aur")
    assert action == "updated" and _codes(d) == [("SP01", 12)]
    d, action = answer(build_draft(BASE), "das carton")  # which line? asked, nothing added
    assert action == "repeat" and _codes(d) == [("SP01", 10), ("DT02", 5)]
    assert d["say"].startswith("Kis item ki quantity hai?")
