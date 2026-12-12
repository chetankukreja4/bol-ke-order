"""A Tally masters file for a made-up demo company, so the Tally import can be shown
without any shop's real data (the same idea as busy_demo_masters.py).

Use: in TallyPrime, create an empty company (state Delhi), then
    python scripts/tally_demo_masters.py <out .xml>
and in Tally: Import -> Masters -> that file. It creates the units, the app's starting
sample items (with a made-up standard selling price, which the app's bills use), its 7 sample parties (Sundry Debtors) and a "Sales" ledger under
Sales Accounts, which the app's bills credit. Then Export -> Masters (XML) from
Tally gives the file to load into the app (Items page: items and parties).
"""
import sys
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import catalog  # noqa: E402

# Tally unit names for the app's units (a new Tally company has none).
UNIT = {"carton": "Ctn", "bag": "Bag", "packet": "Pkt", "piece": "Pcs", "kg": "Kg",
        "litre": "Ltr", "dozen": "Doz"}


def price(n):
    """A made-up selling price for the n-th sample item (no shop's real price)."""
    return 100 + 25 * n


def known():
    """What the demo company's Tally has: item names, party names, {item name lower: unit}."""
    return ([i["name"] for i in catalog.seed_items()], [p["name"] for p in catalog.SAMPLE_PARTIES],
            {i["name"].lower(): UNIT[i["unit"]] for i in catalog.seed_items()})


def _msg(body):
    return f'<TALLYMESSAGE xmlns:UDF="TallyUDF">{body}</TALLYMESSAGE>'


def build() -> bytes:
    units = sorted({UNIT[i["unit"]] for i in catalog.seed_items()})
    msgs = [_msg(f'<UNIT NAME={quoteattr(u)} ACTION="Create"><NAME>{escape(u)}</NAME>'
                 f"<ISSIMPLEUNIT>Yes</ISSIMPLEUNIT><DECIMALPLACES>0</DECIMALPLACES></UNIT>") for u in units]
    msgs.append(_msg('<LEDGER NAME="Sales" ACTION="Create"><NAME.LIST><NAME>Sales</NAME></NAME.LIST>'
                     "<PARENT>Sales Accounts</PARENT><AFFECTSSTOCK>Yes</AFFECTSSTOCK></LEDGER>"))
    msgs += [_msg(f'<LEDGER NAME={quoteattr(p["name"])} ACTION="Create"><NAME.LIST><NAME>{escape(p["name"])}</NAME>'
                  f"</NAME.LIST><PARENT>Sundry Debtors</PARENT><ISBILLWISEON>Yes</ISBILLWISEON>"
                  f"<LEDSTATENAME>Delhi</LEDSTATENAME><COUNTRYNAME>India</COUNTRYNAME></LEDGER>")
             for p in catalog.SAMPLE_PARTIES]
    msgs += [_msg(f'<STOCKITEM NAME={quoteattr(i["name"])} ACTION="Create"><NAME.LIST><NAME>{escape(i["name"])}</NAME>'
                  f"</NAME.LIST><PARENT/><BASEUNITS>{escape(UNIT[i['unit']])}</BASEUNITS>"
                  f"<STANDARDPRICELIST.LIST><DATE>20260401</DATE><RATE>{price(n)}.00/{escape(UNIT[i['unit']])}</RATE>"
                  f"</STANDARDPRICELIST.LIST></STOCKITEM>")
             for n, i in enumerate(catalog.seed_items())]
    xml = ('<?xml version="1.0" encoding="UTF-8"?><ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST>'
           "</HEADER><BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>All Masters</REPORTNAME></REQUESTDESC>"
           f"<REQUESTDATA>{''.join(msgs)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")
    return xml.encode("utf-8")


if __name__ == "__main__":
    out = sys.argv[1]
    Path(out).write_bytes(build())
    print(f"{out}: {len(catalog.SAMPLE_PARTIES)} parties, {len(catalog.seed_items())} items")
