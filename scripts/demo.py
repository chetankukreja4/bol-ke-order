"""Offline demo for the finale: runs the app on this laptop with its own demo database.

    .venv\\Scripts\\python scripts\\demo.py            # fresh demo data, app on http://localhost:8000
    .venv\\Scripts\\python scripts\\demo.py --keep     # keep the demo data from the last run
    .venv\\Scripts\\python scripts\\demo.py --seed-only  # only build the demo data, do not start the app
    demo.cmd                                         # the same, by double-click (Windows)

Why: the free Render link sleeps and forgets everything on restart, and the hall's
WiFi is unknown. On localhost the browser mic works without HTTPS. The real shop
database (data/orders.db) is never touched: the demo uses data/demo.db.

The demo data is the 20 sample items, the shop's 210 pipe and tank items, the 7
sample parties, and a few orders made by sending typed orders through the app's own
API (parse, then save), exactly as staff would. They are marked as practice orders,
so the Pilot tab shows no made-up numbers.

Busy: the app treats the made-up Busy company on the laptop ("BKO Demo Traders",
made with scripts/busy_demo_masters.py) as the shop's Busy: its 20 sample items and 7
sample parties are "in Busy", and Busy bill files carry its settings, sale type
Local-18%, and the date 1 April of this financial year (Busy's Demo Copy takes only
1-15 April). So on stage: speak an order (not ticked practice), Orders -> "Aaj ke
Busy bills", download, and import the file in that Busy company. --busy-date today
puts the order day on the bills instead (a licensed Busy). The shop's pipe and tank
items are not in that company, so an order with them is left out, with the reason.

Tally the same way: "Aaj ke Tally bills" makes a file for the made-up Tally company
(scripts/tally_demo_masters.py), at its made-up selling prices, dated the same 1 April
(Tally's Educational mode takes only the 1st, 2nd and 31st of a month). In Tally:
Import -> Transactions -> XML -> the file.

Still needs internet: speech-to-text (Sarvam, or the browser's recogniser). Carry a
phone hotspot. With no internet at all, typing or pasting an order still works, and
the Hindi read-back (local Piper voice) still speaks.
"""
import argparse
import os
import shutil
import socket
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEMO_DB = os.path.join(ROOT, "data", "demo.db")

# Typed orders saved before the demo starts, so the Orders, Dispatch and Pilot tabs are
# not empty. Each must come out of the app sure (no question); the script stops if not.
SEED_ORDERS = [
    "Gupta ji ko das peti Lux aur pachees bori cheeni parso",
    "Jain brothers, 4 carton Colgate, 2 carton Parle G, kal",
    "Punjab wale ko aath bori chawal aur dus carton sarson ka tel, parso",
    "Bittu ko pandrah carton Dettol aur 7 carton Wheel, kal",
    "ABC ko 10 Prakash pipe 1 inch aur 2 Vectus tank silk T/L 1000 litre, kal",  # the shop's own list
]
DISPATCHED = {0: "tempo"}  # which seed orders already went out, and how


def seed(client):
    """Send each seed order through /api/parse and /api/orders. Returns the saved orders."""
    saved = []
    for n, text in enumerate(SEED_ORDERS):
        d = client.post("/api/parse", json={"text": text, "source": "typed", "test": True}).json()
        if not d.get("ready"):
            q = (d.get("question") or {}).get("text", "not ready")
            raise SystemExit(f"Demo order {n + 1} needs a question ({q}): {text}")
        r = client.post("/api/orders", json={"draft": d})
        if r.status_code != 200:
            raise SystemExit(f"Demo order {n + 1} was refused ({r.status_code} {r.text}): {text}")
        o = r.json()
        if n in DISPATCHED:
            o = client.post(f"/api/orders/{o['id']}/dispatch", json={"mode": DISPATCHED[n]}).json()
        saved.append(o)
    return saved


def busy_setup():
    """Make the app treat the demo Busy company as the shop's Busy (as after a Busy import)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import busy_demo_masters as demo_busy
    from app.main import _remember_busy_names
    items, parties, units = demo_busy.known()
    company = demo_busy.company()
    _remember_busy_names("items", items, company, False, units)
    _remember_busy_names("parties", parties, company, False)


def tally_setup():
    """Make the app treat the demo Tally company ("BKO Demo Traders" in TallyPrime, made
    with scripts/tally_demo_masters.py) as the shop's Tally too: names, units and the
    made-up selling prices. Set directly, so the Busy names set above stay."""
    import json
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import tally_demo_masters as demo_tally
    from app import catalog, db
    items, parties, units = demo_tally.known()
    rates = {i["name"].lower(): float(demo_tally.price(n)) for n, i in enumerate(catalog.SAMPLE_ITEMS)}
    db.set_meta("tally_items", json.dumps(sorted(n.lower() for n in items)))
    db.set_meta("tally_parties", json.dumps(sorted(n.lower() for n in parties)))
    db.set_meta("tally_units", json.dumps(units))
    db.set_meta("tally_rates", json.dumps(rates))


def april_first(today=None):
    """1 April of the financial year of today: a date Busy's Demo Copy takes."""
    from datetime import date
    t = today or date.today()
    return date(t.year if t.month >= 4 else t.year - 1, 4, 1).isoformat()


def _online(host="api.sarvam.ai", port=443, timeout=3):
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def checks():
    """What will and will not work on this laptop right now."""
    from app import stt, tts
    rows = [
        ("Internet (Sarvam reachable)", _online(), "carry a phone hotspot; typing and pasting work without it"),
        ("Sarvam key (SARVAM_API_KEY in .env)", stt.stt_available(),
         "live mic falls back to the browser recogniser; uploads stop"),
        ("Hindi voice (Piper model)", tts.available(), "run: .venv\\Scripts\\python scripts\\get_voice.py"),
        ("ffmpeg (recording uploads)", bool(shutil.which("ffmpeg")), "uploads of m4a/ogg will not work"),
    ]
    for name, ok, fix in rows:
        print(f"  [{'ok' if ok else '--'}] {name}" + ("" if ok else f"  -> {fix}"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keep", action="store_true", help="keep data/demo.db from the last run")
    ap.add_argument("--seed-only", action="store_true", help="build the demo data and stop")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--lan", action="store_true",
                    help="also open it to other devices on this WiFi/hotspot (typing only: a phone mic needs HTTPS)")
    ap.add_argument("--busy-date", default="april",
                    help="date on Busy bill files: april (1 April, for Busy's Demo Copy; default), today, or YYYY-MM-DD")
    ap.add_argument("--db", default=DEMO_DB, help=argparse.SUPPRESS)  # tests
    args = ap.parse_args(argv)

    fresh = not (args.keep and os.path.exists(args.db))
    if fresh and os.path.exists(args.db):
        os.remove(args.db)
    # before the app is imported: it reads these when it loads
    os.environ["DB_PATH"] = args.db
    os.environ["BKO_DEMO"] = "1"  # "Demo reset" on the Pilot tab, to start clean between runs
    os.environ.pop("BKO_PIN", None)  # no PIN prompt on stage
    # Busy bills for the demo Busy company (see busy_setup)
    os.environ.setdefault("BKO_BUSY_SALE_TYPE", "Local-18%")
    bill = {"april": april_first(), "today": ""}.get(args.busy_date, args.busy_date)
    os.environ["BKO_BUSY_BILL_DATE"] = bill
    os.environ["BKO_TALLY_BILL_DATE"] = bill  # Tally's Educational mode takes the 1st, 2nd and 31st
    sys.path.insert(0, ROOT)

    from fastapi.testclient import TestClient
    from app.main import app

    if fresh:
        orders = seed(TestClient(app))
        busy_setup()
        tally_setup()
        print(f"Demo data ready: {args.db}")
        for o in orders:
            lines = ", ".join(f"{ln['qty']:g} {ln['unit']} {ln['name']}" for ln in o["lines"])
            print(f"  Order {o['id']} {o['party']}: {lines} ({o['status']})")
    else:
        print(f"Using the demo data from last time: {args.db}")
    print(f"Busy bill files: demo Busy company, sale type {os.environ['BKO_BUSY_SALE_TYPE']}, "
          f"bill date {bill or 'the order day'}")
    if args.seed_only:
        return 0

    print("\nChecks:")
    checks()
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    print(f"\nOpen http://localhost:{args.port} in Chrome or Edge on this laptop (the mic works on localhost).")
    if args.lan:
        try:
            ip = socket.gethostbyname(socket.gethostname())
            print(f"Other devices on the same WiFi: http://{ip}:{args.port} (typing only)")
        except OSError:
            pass
    print("Stop with Ctrl+C. The shop's real data (data/orders.db) is not used.\n")

    import uvicorn
    uvicorn.run(app, host=host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
