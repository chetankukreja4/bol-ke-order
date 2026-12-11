"""Busy's own XML: read the shop's masters from it, and write the day's orders as
Sales bills it can import.

The pilot shop never makes Sales Orders in Busy; staff make the Sales bill
straight from the phone order (checked on its company data, 10 Dec 2026). So an
order goes into Busy as a Sales bill (VchType 9) through Administration ->
Data Export Import -> Data Export/Import (XML) -> Import Data.

Busy finds a party, item and unit by its exact name, so the names must be the
ones in the shop's Busy. The safe way is to load items and parties from Busy's
masters XML (Export Data -> Masters): then the app's names are Busy's names.

The app never knows a rate: the shop's rates and discounts change per bill and
per party. A bill goes in with quantities only; staff put rate and discount in
Busy before saving it. An order the app is not sure of (an item or party not in
Busy's list, a unit Busy's item does not have) is left out with the reason.
"""
import os
import re
from datetime import date
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

MAX_XML = 8 * 1024 * 1024
VCH_SALE = 9

# The app's unit words -> Busy's usual unit names, used only when the item came
# from a file without Busy's own unit (a CSV or the app's built-in list).
BUSY_UNIT = {"piece": "Pcs.", "kg": "Kg"}


class BusyFileProblem(Exception):
    """A file that is not Busy's XML. The message is shown to shop staff."""


def looks_like_xml(filename, data):
    name = (filename or "").lower()
    return name.endswith((".xml", ".dat")) or data[:200].lstrip().startswith(b"<?xml")


def _root(data):
    if len(data) > MAX_XML:
        raise BusyFileProblem("File 8 MB se badi hai")
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:  # anywhere: a long comment can push it past the start
        raise BusyFileProblem("Ye Busy ki XML file nahi lagti")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise BusyFileProblem("Ye XML file khul nahi rahi. Busy se dobara export karein.") from e
    if root.tag != "BusyData":
        raise BusyFileProblem("Ye Busy ki XML file nahi lagti (BusyData nahi mila)")
    return root


def _t(e, path):
    return re.sub(r"\s+", " ", e.findtext(path) or "").strip()


def master_rows(data, kind):
    """Rows in the shape importer.read_table gives, from Busy's masters XML.
    kind 'items': name, unit (Busy's main unit), group, alias.
    kind 'parties': name, group (Busy's parent group: customers are Sundry Debtors)."""
    root = _root(data)
    if kind == "items":
        box = root.find("Items")
        rows = [{"name": _t(i, "Name"), "unit": _t(i, "MainUnit"), "group": _t(i, "ParentGroup"),
                 "alias": _t(i, "Alias")} for i in (box if box is not None else [])]
    else:
        box = root.find("Accounts")
        rows = [{"name": _t(a, "Name"), "group": _t(a, "ParentGroup")} for a in (box if box is not None else [])]
    if not rows:
        what = "items" if kind == "items" else "accounts (parties)"
        raise BusyFileProblem(f"Is Busy file mein {what} nahi hain. Busy mein Export Data -> Masters se "
                              f"{'Item' if kind == 'items' else 'Account'} tick karke export karein.")
    return rows


# Busy refuses an import whose company settings it cannot compare with its own
# ("Please first update configurations in target company"), and counts bills from
# VchsSummary. Both are in its own export; the settings come from the masters file.
COMPANY_BLOCKS = ("Config", "MasterConfiguration", "Version")
DEFAULT_VERSION = "<Version><MajorVer>21</MajorVer><MinorVer>0</MinorVer><RevisionNo>15.0</RevisionNo><SubRevisionNo /></Version>"


def company_blocks(data):
    """The company settings part of Busy's masters XML, as text to put back in the bill
    file; None when the file has no Config (then Busy will not take the bills)."""
    root = _root(data)
    if root.find("Config") is None:
        return None
    return "".join(ET.tostring(root.find(t), encoding="unicode") for t in COMPANY_BLOCKS if root.find(t) is not None)


def busy_units(rows):
    """{item name lower: Busy main unit} from master_rows(..., 'items')."""
    return {r["name"].lower(): r["unit"] for r in rows if r["name"] and r["unit"]}


def settings(company=None):
    """Series, sale type and godown every bill seen at the pilot shop used.
    A shop with others sets BKO_BUSY_SERIES / BKO_BUSY_SALE_TYPE / BKO_BUSY_GODOWN.
    A company with one store (Busy: Multi Godown off) has no godown on the bill."""
    one_store = bool(company) and "<MultiGodown>False</MultiGodown>" in company
    return {"series": os.getenv("BKO_BUSY_SERIES", "").strip() or "Main",
            "sale_type": os.getenv("BKO_BUSY_SALE_TYPE", "").strip() or "L/GST-18%",
            "godown": "" if one_store else (os.getenv("BKO_BUSY_GODOWN", "").strip() or "Main Store")}


def _fin_year(d: date):
    return f"01-04-{d.year if d.month >= 4 else d.year - 1}"


def _num(q):
    return str(int(q)) if float(q).is_integer() else f"{float(q):g}"


def _why_not(o, items_unit, known):
    """Why this order cannot go into Busy as it is, or None."""
    if o["status"] == "cancelled":
        return "cancel ho chuka"
    if (o.get("stats") or {}).get("test"):
        return "practice order"
    if not o["lines"]:
        return "koi item nahi"
    if known.get("parties") is not None and o["party"].lower() not in known["parties"]:
        return f"party '{o['party']}' Busy list mein nahi"
    for ln in o["lines"]:
        if known.get("items") is not None and ln["name"].lower() not in known["items"]:
            return f"item '{ln['name']}' Busy list mein nahi"
        unit = items_unit.get(ln["code"])
        if unit and ln["unit"] != unit:
            return f"'{ln['name']}' {ln['unit']} mein bola, Busy item {unit} mein hai"
        if not _busy_unit(ln, known):
            return f"'{ln['name']}' ki unit '{ln['unit']}' ka Busy naam nahi pata"
    return None


def _busy_unit(ln, known):
    return (known.get("units") or {}).get(ln["name"].lower()) or BUSY_UNIT.get(ln["unit"])


def sales_xml(orders, bill_date: date, items_unit, known, cfg=None, company=None):
    """(xml bytes, ids put in, [{id, party, reason}] left out).
    items_unit: {item code: the app unit of the item}, to catch "2 carton" of an item
    kept in pieces. known: {"items": set of Busy item names lower or None,
    "parties": set or None, "units": {item name lower: Busy unit}}; None = not checked
    (the lists did not come from Busy's XML). company: company_blocks() of the shop's
    masters file; without it Busy stops the import at its configuration check."""
    cfg = cfg or settings(company)
    godown = cfg["godown"]
    d = bill_date.strftime("%d-%m-%Y")
    out, done, left = [], [], []
    for o in orders:
        why = _why_not(o, items_unit, known)
        if why:
            left.append({"id": o["id"], "party": o["party"], "reason": why})
            continue
        lines = "".join(
            f"<ItemDetail><SrNo>{n}</SrNo><ItemName>{escape(ln['name'])}</ItemName>"
            f"<UnitName>{escape(_busy_unit(ln, known))}</UnitName><Qty>{_num(ln['qty'])}</Qty>"
            + (f"<MC>{escape(godown)}</MC>" if godown else "") + "</ItemDetail>"
            for n, ln in enumerate(o["lines"], 1))
        out.append(
            f"<Sale><VchSeriesName>{escape(cfg['series'])}</VchSeriesName><Date>{d}</Date>"
            f"<VchType>{VCH_SALE}</VchType><StockUpdationDate>{d}</StockUpdationDate>"
            f"<STPTName>{escape(cfg['sale_type'])}</STPTName><MasterName1>{escape(o['party'])}</MasterName1>"
            + (f"<MasterName2>{escape(godown)}</MasterName2>" if godown else "")
            + f"<ItemEntries>{lines}</ItemEntries></Sale>")
        done.append(o["id"])
    summary = (f"<VchsSummary><VchDet><VchType>{VCH_SALE}</VchType><NoOfVch>{len(done)}</NoOfVch>"
               f"<Series><SeriesName>{escape(cfg['series'])}</SeriesName></Series></VchDet></VchsSummary>")
    tail = company or ""
    if "<Version>" not in tail:
        tail += DEFAULT_VERSION
    xml = (f'<?xml version="1.0" encoding="iso8859-1"?><BusyData FinYear="{_fin_year(bill_date)}">'
           f"<Sales>{''.join(out)}</Sales>{summary}{tail}</BusyData>")
    # Busy writes and reads Latin-1; anything outside it goes as a character reference.
    return xml.encode("iso-8859-1", "xmlcharrefreplace"), done, left
