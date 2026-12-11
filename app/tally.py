"""Tally's own XML: read the shop's masters from it, and write the day's orders as
Sales vouchers (item invoices) it can import. The same idea as busy.py.

Masters: in Tally, Export -> Masters (format XML) gives an ENVELOPE of TALLYMESSAGE
with LEDGER (parent group: customers are Sundry Debtors) and STOCKITEM (base unit)
entries. Tally writes it in UTF-16 by default; UTF-8 and ASCII work too.

Bills: Import -> Transactions takes the file this module writes. Tally finds a
party, item and unit by its exact name, so the names must be the ones in the
shop's Tally: load items and parties from Tally's masters XML.

Unlike Busy, Tally does not take a voucher without values ("No accounting or
inventory entries are available", seen on TallyPrime 10 Dec 2026, for Sales and
Sales Order alike). So each line carries the item's Standard Selling Price from
Tally's own masters (STANDARDPRICELIST, the latest one); staff change a rate or
add a discount in Tally (Alter) where that bill differs. An item with no selling
price in Tally, or any order the app is not sure of, is left out with the reason.
"""
import os
import re
from datetime import date
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

MAX_XML = 8 * 1024 * 1024

# The app's unit words -> usual Tally unit names, used only when the item's own
# Tally unit is not known (the list came from a CSV or the app's built-in one).
TALLY_UNIT = {"piece": "Pcs", "kg": "Kg"}


class TallyFileProblem(Exception):
    """A file that is not Tally's XML. The message is shown to shop staff."""


def _text(data: bytes) -> str:
    """Tally's export is UTF-16 (with a byte order mark) unless chosen otherwise."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if len(data) > 1 and data[1:2] == b"\x00":  # UTF-16 LE without a mark
        return data.decode("utf-16-le")
    return data.decode("utf-8-sig", errors="replace")


def looks_like_tally(data: bytes) -> bool:
    try:
        head = _text(data[:4000] if len(data) % 2 == 0 else data[:3999])
    except UnicodeDecodeError:
        return False
    head = re.sub(r"<\?xml[^>]*\?>", "", head).lstrip().upper()
    return head.startswith("<ENVELOPE")


# Tally writes some control characters as references (&#4; marks a blank alias),
# which an XML parser refuses.
_BAD_REF = re.compile(r"&#(?:x0*(?:[0-8bBcCeEfF]|1[0-9a-fA-F])|0*(?:[0-8]|1[124-9]|2[0-9]|3[01]));")


def _root(data):
    if len(data) > MAX_XML:
        raise TallyFileProblem("File 8 MB se badi hai")
    text = _text(data)
    if "<!DOCTYPE" in text or "<!ENTITY" in text:  # anywhere: a long comment can push it past the start
        raise TallyFileProblem("Ye Tally ki XML file nahi lagti")
    text = re.sub(r"<\?xml[^>]*\?>", "", _BAD_REF.sub("", text), count=1)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise TallyFileProblem("Ye XML file khul nahi rahi. Tally se dobara export karein.") from e
    if root.tag.upper() != "ENVELOPE":
        raise TallyFileProblem("Ye Tally ki XML file nahi lagti (ENVELOPE nahi mila)")
    return root


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _names(e):
    """Name first, then aliases: Tally keeps them in NAME.LIST (also under LANGUAGENAME.LIST)."""
    out = []
    for n in e.findall("LANGUAGENAME.LIST/NAME.LIST/NAME") + e.findall("NAME.LIST/NAME"):
        v = _clean(n.text)
        if v and v not in out:
            out.append(v)
    first = _clean(e.get("NAME"))
    if first:
        out = [first] + [v for v in out if v != first]
    return out


def _rate(item):
    """The item's latest Standard Selling Price per its base unit ("1,250.00/Ctn"), or None."""
    best = None
    for p in item.findall("STANDARDPRICELIST.LIST"):
        m = re.match(r"\s*(-?[\d,]*\.?\d+)", p.findtext("RATE") or "")
        if m:
            when = _clean(p.findtext("DATE"))
            if best is None or when >= best[0]:
                best = (when, float(m.group(1).replace(",", "")))
    return best[1] if best and best[1] > 0 else None


def master_rows(data, kind):
    """Rows in the shape importer.read_table gives, from Tally's masters XML.
    kind 'items': name, unit (Tally's base unit), group, alias, rate (selling price or None).
    kind 'parties': name, group (Tally's parent group: customers are Sundry Debtors)."""
    root = _root(data)
    rows = []
    if kind == "items":
        for s in root.iter("STOCKITEM"):
            names = _names(s)
            if names:
                rows.append({"name": names[0], "unit": _clean(s.findtext("BASEUNITS")),
                             "group": _clean(s.findtext("PARENT")), "alias": ", ".join(names[1:]),
                             "rate": _rate(s)})
    else:
        for led in root.iter("LEDGER"):
            names = _names(led)
            if names and _clean(led.findtext("PARENT")):  # "Profit & Loss A/c" sits under no group
                rows.append({"name": names[0], "group": _clean(led.findtext("PARENT"))})
    if not rows:
        what = "stock items" if kind == "items" else "ledgers (parties)"
        raise TallyFileProblem(f"Is Tally file mein {what} nahi hain. Tally mein Export -> Masters "
                               f"(format XML) se export karein.")
    return rows


def tally_units(rows):
    """{item name lower: Tally base unit} from master_rows(..., 'items')."""
    return {r["name"].lower(): r["unit"] for r in rows if r["name"] and r["unit"]}


def tally_rates(rows):
    """{item name lower: selling price} for the items that have one in Tally."""
    return {r["name"].lower(): r["rate"] for r in rows if r["name"] and r.get("rate")}


def settings():
    """Voucher type and sales ledger. A shop with others sets BKO_TALLY_VOUCHER_TYPE /
    BKO_TALLY_SALES_LEDGER (the ledger under Sales Accounts the items are credited to)."""
    return {"voucher_type": os.getenv("BKO_TALLY_VOUCHER_TYPE", "").strip() or "Sales",
            "sales_ledger": os.getenv("BKO_TALLY_SALES_LEDGER", "").strip() or "Sales"}


def _num(q):
    return str(int(q)) if float(q).is_integer() else f"{float(q):g}"


def _money(v):
    return f"{v:.2f}"


def _price(ln, known):
    return (known.get("rates") or {}).get(ln["name"].lower())


def _unit(ln, known):
    return (known.get("units") or {}).get(ln["name"].lower()) or TALLY_UNIT.get(ln["unit"])


def _why_not(o, items_unit, known):
    """Why this order cannot go into Tally as it is, or None."""
    if o["status"] == "cancelled":
        return "cancel ho chuka"
    if (o.get("stats") or {}).get("test"):
        return "practice order"
    if not o["lines"]:
        return "koi item nahi"
    if known.get("parties") is not None and o["party"].lower() not in known["parties"]:
        return f"party '{o['party']}' Tally list mein nahi"
    for ln in o["lines"]:
        if known.get("items") is not None and ln["name"].lower() not in known["items"]:
            return f"item '{ln['name']}' Tally list mein nahi"
        unit = items_unit.get(ln["code"])
        if unit and ln["unit"] != unit:
            return f"'{ln['name']}' {ln['unit']} mein bola, Tally item {unit} mein hai"
        if not _unit(ln, known):
            return f"'{ln['name']}' ki unit '{ln['unit']}' ka Tally naam nahi pata"
        if not _price(ln, known):
            return f"'{ln['name']}' ka rate Tally mein nahi (item ka Standard Selling Price daalein)"
    return None


def sales_xml(orders, bill_date: date, items_unit, known, cfg=None):
    """(xml bytes, ids put in, [{id, party, reason}] left out). Same inputs as
    busy.sales_xml; known holds the Tally names and prices ({"items", "parties",
    "units", "rates"}). Party debit = sum of lines; sales ledger credit per line."""
    cfg = cfg or settings()
    d = bill_date.strftime("%Y%m%d")
    vt, sales = escape(cfg["voucher_type"]), escape(cfg["sales_ledger"])
    out, done, left = [], [], []
    for o in orders:
        why = _why_not(o, items_unit, known)
        if why:
            left.append({"id": o["id"], "party": o["party"], "reason": why})
            continue
        party = escape(o["party"])
        lines, total = [], 0.0
        for ln in o["lines"]:
            unit, rate = escape(_unit(ln, known)), _price(ln, known)
            amount = round(float(ln["qty"]) * rate, 2)
            total += amount
            lines.append(
                f"<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>{escape(ln['name'])}</STOCKITEMNAME>"
                f"<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><RATE>{_money(rate)}/{unit}</RATE>"
                f"<ACTUALQTY> {_num(ln['qty'])} {unit}</ACTUALQTY><BILLEDQTY> {_num(ln['qty'])} {unit}</BILLEDQTY>"
                f"<AMOUNT>{_money(amount)}</AMOUNT><ACCOUNTINGALLOCATIONS.LIST><LEDGERNAME>{sales}</LEDGERNAME>"
                f"<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{_money(amount)}</AMOUNT></ACCOUNTINGALLOCATIONS.LIST>"
                f"</ALLINVENTORYENTRIES.LIST>")
        out.append(
            f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER VCHTYPE="{vt}" ACTION="Create" '
            f'OBJVIEW="Invoice Voucher View"><DATE>{d}</DATE><EFFECTIVEDATE>{d}</EFFECTIVEDATE>'
            f"<VOUCHERTYPENAME>{vt}</VOUCHERTYPENAME><PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>"
            f"<PARTYNAME>{party}</PARTYNAME><BASICBUYERNAME>{party}</BASICBUYERNAME>"
            f"<NARRATION>Bol-ke-Order #{o['id']}</NARRATION>"
            f"<PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW><ISINVOICE>Yes</ISINVOICE>"
            f"<LEDGERENTRIES.LIST><LEDGERNAME>{party}</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>"
            f"<ISPARTYLEDGER>Yes</ISPARTYLEDGER><AMOUNT>{_money(-total)}</AMOUNT></LEDGERENTRIES.LIST>"
            f"{''.join(lines)}</VOUCHER></TALLYMESSAGE>")
        done.append(o["id"])
    xml = ('<?xml version="1.0" encoding="UTF-8"?><ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST>'
           "</HEADER><BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME></REQUESTDESC>"
           f"<REQUESTDATA>{''.join(out)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")
    return xml.encode("utf-8"), done, left
