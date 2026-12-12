"""A Busy masters file for a made-up demo firm, so the Busy import can be shown
without any shop's real bills, parties or items.

Use: make an empty company in Busy (Company -> Create Company), export its masters
(Administration -> Data Export Import -> Data Export/Import (XML) -> Export Data ->
Masters), then
    python scripts/busy_demo_masters.py <that export .DAT> <out .DAT>
and import <out .DAT> into that company (Import Data). The same file then goes into
the app (Items page: items and parties), so the app's names are the demo company's.

Items are the app's starting list (catalog.seed_items(): the 20 samples and the kirana list),
parties the sample ones (catalog.SAMPLE_PARTIES), none of them
a real shop's. The company's own settings are copied from its export: Busy refuses
an import whose settings differ from the company's.

The settings of the made-up company used on the owner's laptop ("BKO Demo Traders",
Busy 21 Demo Copy, one store) are kept in scripts/busy_demo_company.xml (no names or
addresses in it): scripts/demo.py uses them, so demo.cmd makes Busy bill files that
this company takes.
"""
import sys
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import busy, catalog  # noqa: E402

# Busy unit names for the app's units; Busy's new company has Pcs. and Kgs. only.
UNIT = {"carton": "Ctn.", "bag": "Bag", "packet": "Pkt.", "piece": "Pcs.", "kg": "Kgs.",
        "litre": "Ltr.", "dozen": "Dozen"}
NEW_UNITS = {"Ctn.": "BOX-BOX", "Bag": "BAG-BAGS", "Pkt.": "PAC-PACKS", "Ltr.": "LTR-LITRE"}
# MasterType codes Busy uses in MastersSummary (seen in its own exports).
ACCOUNT, ITEM, UNIT_MASTER = 2, 6, 8


COMPANY_FILE = Path(__file__).with_name("busy_demo_company.xml")


def company() -> str:
    """The demo company's Busy settings (Config, MasterConfiguration, Version)."""
    return COMPANY_FILE.read_text(encoding="utf-8").strip()


def known():
    """What the demo company's Busy has, in the form the app keeps after a Busy import:
    item names, party names and {item name lower: Busy unit}."""
    return ([i["name"] for i in catalog.seed_items()], [p["name"] for p in catalog.SAMPLE_PARTIES],
            {i["name"].lower(): UNIT[i["unit"]] for i in catalog.seed_items()})


def build(export: bytes) -> bytes:
    company = busy.company_blocks(export)
    if not company:
        raise SystemExit("Ye Busy ka masters export nahi lagta (Config nahi mila)")
    units = "".join(
        f"<Unit><Name>{escape(n)}</Name><PrintName>{escape(n)}</PrintName><UQC>{q}</UQC></Unit>"
        for n, q in NEW_UNITS.items())
    items = "".join(
        f"<Item><Name>{escape(i['name'])}</Name><PrintName>{escape(i['name'])}</PrintName>"
        f"<ParentGroup>General</ParentGroup><MainUnit>{UNIT[i['unit']]}</MainUnit></Item>"
        for i in catalog.seed_items())
    accounts = "".join(
        f"<Account><Name>{escape(p['name'])}</Name><PrintName>{escape(p['name'])}</PrintName>"
        f"<ParentGroup>Sundry Debtors</ParentGroup><Address><OF /><CountryName>India</CountryName>"
        f"<StateName>Delhi</StateName></Address><TypeOfDealerGST>Un-Registered</TypeOfDealerGST></Account>"
        for p in catalog.SAMPLE_PARTIES)
    summary = "".join(
        f"<MastersDet><MasterType>{t}</MasterType><NoOfMasters>{n}</NoOfMasters></MastersDet>"
        for t, n in ((ACCOUNT, len(catalog.SAMPLE_PARTIES)), (ITEM, len(catalog.seed_items())),
                     (UNIT_MASTER, len(NEW_UNITS))))
    xml = (f'<?xml version="1.0" encoding="iso8859-1"?><BusyData FinYear="01-04-2026">'
           f"<Accounts>{accounts}</Accounts><Items>{items}</Items><Units>{units}</Units>"
           f"<MastersSummary>{summary}</MastersSummary>{company}</BusyData>")
    return xml.encode("iso-8859-1", "xmlcharrefreplace")


if __name__ == "__main__":
    src, out = sys.argv[1:3]
    Path(out).write_bytes(build(Path(src).read_bytes()))
    print(f"{out}: {len(catalog.SAMPLE_PARTIES)} parties, {len(catalog.seed_items())} items, {len(NEW_UNITS)} units")
