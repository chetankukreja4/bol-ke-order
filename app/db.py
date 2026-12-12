"""SQLite storage for confirmed orders and the shop's item list."""
import json
import os
import re
import sqlite3
from datetime import datetime

from .parser import IST, today

DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(__file__), "..", "data", "orders.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    party TEXT NOT NULL,
    party_code TEXT NOT NULL,
    items TEXT NOT NULL,          -- JSON list of {code, name}
    quantities TEXT NOT NULL,     -- JSON list of numbers, same order as items
    units TEXT NOT NULL,          -- JSON list of units, same order as items
    delivery_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed',   -- confirmed | dispatched
    dispatch_mode TEXT,
    dispatch_date TEXT,
    heard_text TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT NOT NULL,
    grp TEXT,                     -- soap | detergent | dal | NULL
    aliases TEXT NOT NULL,        -- JSON list of spoken names
    pos INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS parties (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    aliases TEXT NOT NULL,        -- JSON list of spoken names
    pos INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS dispatches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    mode TEXT NOT NULL,           -- rickshaw | tempo | truck
    day TEXT NOT NULL,            -- YYYY-MM-DD it went
    at TEXT NOT NULL,
    lines TEXT NOT NULL           -- JSON list of {code, name, unit, qty} that went this time
);
CREATE TABLE IF NOT EXISTS missed (
    words TEXT PRIMARY KEY,       -- an item name said in an order that matched nothing sure on the list
    times INTEGER NOT NULL,
    first_at TEXT NOT NULL,
    last_at TEXT NOT NULL,
    taught_code TEXT              -- the item staff linked it to ("Kisi item se jodo"), if they did
);
CREATE TABLE IF NOT EXISTS learned (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_code TEXT NOT NULL,
    words TEXT NOT NULL,          -- the spoken name the app learned for the item
    source TEXT NOT NULL,         -- jodo (staff linked a line) | answer (staff picked it, then "haan pakka") | stt
    order_id INTEGER,
    created_at TEXT NOT NULL
);
"""


NEW_ORDER_COLUMNS = [("stats", "TEXT"), ("seconds_to_confirm", "REAL"),
                     ("wrong_reason", "TEXT"), ("wrong_at", "TEXT"),
                     ("draft_id", "TEXT"), ("edited_at", "TEXT"), ("cancelled_at", "TEXT"),
                     ("checked", "TEXT"), ("checked_at", "TEXT"),
                     ("sent", "TEXT"),
                     ("busy_exported_at", "TEXT"), ("busy_entered_at", "TEXT"),  # Busy reconciliation
                     ("short_closed_at", "TEXT"),
                     ("billed", "TEXT"),  # JSON list: how much of each line is in a Busy bill file
                     ("tally_billed", "TEXT"), ("tally_billed_at", "TEXT")]  # the same for Tally files (12 Dec)  # JSON list: how much of each line is already in a Busy/Tally bill file  # part went, the rest will not go  # JSON list: how much of each line has gone (partial dispatch)  # one draft = one order, even if Confirm is tapped twice


def _conn():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    have = {r["name"] for r in c.execute("PRAGMA table_info(orders)")}
    for col, typ in NEW_ORDER_COLUMNS:
        if col not in have:  # databases made before the pilot numbers
            c.execute(f"ALTER TABLE orders ADD COLUMN {col} {typ}")
    return c


def _num(v):
    return int(v) if float(v).is_integer() else round(float(v), 3)


def _went(raw):
    """A dispatch's lines as shown: without the line index kept for taking it back."""
    return [{k: v for k, v in g.items() if k != "i"} for g in json.loads(raw)]


def _sent(r, qtys):
    """How much of each line has gone. An order dispatched before partial dispatch
    existed (no `sent`) went whole."""
    if r["status"] == "dispatched" and not r["sent"]:
        return list(qtys)
    sent = json.loads(r["sent"]) if r["sent"] else []
    return [sent[k] if k < len(sent) else 0 for k in range(len(qtys))]


def _row(r):
    items, qtys, units = json.loads(r["items"]), json.loads(r["quantities"]), json.loads(r["units"])
    sent = _sent(r, qtys)
    return {
        "id": r["id"], "party": r["party"], "party_code": r["party_code"],
        "lines": [{"code": i["code"], "name": i["name"], "qty": q, "unit": u, "sent": _num(s), "left": _num(max(q - s, 0))}
                  for i, q, u, s in zip(items, qtys, units, sent)],
        "part_sent": r["status"] == "confirmed" and any(s > 0 for s in sent),
        "delivery_date": r["delivery_date"], "status": r["status"],
        "dispatch_mode": r["dispatch_mode"], "dispatch_date": r["dispatch_date"],
        "heard_text": r["heard_text"], "created_at": r["created_at"],
        "stats": json.loads(r["stats"]) if r["stats"] else None,
        "seconds_to_confirm": r["seconds_to_confirm"],
        "wrong_reason": r["wrong_reason"], "wrong_at": r["wrong_at"],
        "checked": r["checked"], "checked_at": r["checked_at"],
        "edited_at": r["edited_at"], "cancelled_at": r["cancelled_at"],
        "busy_exported_at": r["busy_exported_at"], "busy_entered_at": r["busy_entered_at"],
        "short_closed_at": r["short_closed_at"],
        "billed": _billed(r, qtys),
        "tally_billed": _tally_billed(r, qtys), "tally_billed_at": r["tally_billed_at"],
    }


def _billed(r, qtys):
    """How much of each line is in a bill file already. An order sent to a bill file before
    this was kept (busy_exported_at, no list) counts as billed in full: never twice."""
    if r["billed"]:
        b = json.loads(r["billed"])
        return [_num(b[k]) if k < len(b) else 0 for k in range(len(qtys))]
    return list(qtys) if r["busy_exported_at"] else [0] * len(qtys)


def _tally_billed(r, qtys):
    """How much of each line is in a Tally bill file already. Kept apart from Busy (12 Dec):
    a shop uses one of them, and the demo shows both, so a Busy file never hides the Tally one."""
    if r["tally_billed"]:
        b = json.loads(r["tally_billed"])
        return [_num(b[k]) if k < len(b) else 0 for k in range(len(qtys))]
    return [0] * len(qtys)


def _seconds_since(stats, now):
    """Seconds from the start of the order to its confirm. An order confirmed with
    no network is saved later; the phone sends how long it waited (offline_seconds)."""
    try:
        total = (now - datetime.fromisoformat(stats["started_at"])).total_seconds()
        waited = min(max(float(stats.get("offline_seconds") or 0), 0.0), max(total, 0.0))
        return max(0.0, round(total - waited, 1))
    except (TypeError, KeyError, ValueError, AttributeError):
        return None


def save_order(draft):
    lines = draft["lines"]
    now = datetime.now(IST)
    stats = draft.get("stats") if isinstance(draft.get("stats"), dict) else None
    draft_id = str(draft.get("draft_id") or "")[:40] or None
    with _conn() as c:
        if draft_id:  # a second tap or a network retry: the same order back, not a new one
            r = c.execute("SELECT id FROM orders WHERE draft_id=?", (draft_id,)).fetchone()
            if r:
                return get_order(r["id"], c)
        cur = c.execute(
            "INSERT INTO orders (party, party_code, items, quantities, units, delivery_date, heard_text, created_at,"
            " stats, seconds_to_confirm, draft_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (draft["party"]["party"]["name"], draft["party"]["party"]["code"],
             json.dumps([{"code": l["item"]["code"], "name": l["item"]["name"]} for l in lines]),
             json.dumps([l["qty"] for l in lines]),
             json.dumps([l["unit"] for l in lines]),
             draft["delivery"]["date"], draft.get("heard", ""),
             now.isoformat(timespec="seconds"),
             json.dumps(stats) if stats else None, _seconds_since(stats, now), draft_id))
        return get_order(cur.lastrowid, c)


def get_order(order_id, c=None):
    conn = c or _conn()
    r = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not r:
        return None
    o = _row(r)
    o["dispatches"] = [{"mode": d["mode"], "day": d["day"], "at": d["at"], "lines": _went(d["lines"])}
                       for d in conn.execute("SELECT * FROM dispatches WHERE order_id=? ORDER BY id", (order_id,))]
    return o


def list_orders(limit=50):
    with _conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,))]


def list_orders_for_ui(dispatched_limit=200):
    """Every order still waiting to go, plus the latest dispatched ones."""
    with _conn() as c:
        rows = c.execute("SELECT * FROM orders WHERE status='confirmed' OR id IN "
                         "(SELECT id FROM orders WHERE status!='confirmed' ORDER BY id DESC LIMIT ?) ORDER BY id DESC",
                         (dispatched_limit,))
        return [_row(r) for r in rows]


def open_orders(party_code):
    with _conn() as c:
        return [_row(r) for r in c.execute(
            "SELECT * FROM orders WHERE party_code=? AND status='confirmed' ORDER BY id DESC", (party_code,))]


class NotSent(ValueError):
    """A partial dispatch that cannot go: the message is shown to staff."""


def mark_dispatched(order_id, mode, qtys=None):
    """Send the whole rest of the order (qtys None) or part of it: qtys has, for each
    line, how much goes now. When nothing is left the order is dispatched; until then
    it stays pending with what went recorded. None: another phone dispatched or
    cancelled it first (the update only happens if nothing changed since it was read)."""
    with _conn() as c:
        r = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not r or r["status"] != "confirmed":
            return None
        o = _row(r)
        left = [ln["left"] for ln in o["lines"]]
        if qtys is None:
            now = left
        else:
            if len(qtys) != len(left):
                raise NotSent("Har line ki maatra bhejein")
            now = []
            for ln, q, lft in zip(o["lines"], qtys, left):
                try:
                    q = float(q or 0)
                except (TypeError, ValueError):
                    raise NotSent(f"{ln['name']}: maatra number honi chahiye")
                if q != q or q < 0 or q > lft + 1e-9:  # NaN, minus, or more than is left
                    raise NotSent(f"{ln['name']}: {_num(lft)} {ln['unit']} hi baaki hai")
                now.append(_num(q))
            if not any(now):
                raise NotSent("Kuch to bhejein: sab maatra 0 hai")
        sent = [_num(ln["sent"] + q) for ln, q in zip(o["lines"], now)]
        done = all(s >= ln["qty"] - 1e-9 for s, ln in zip(sent, o["lines"]))
        day = today().isoformat()
        n = c.execute("UPDATE orders SET sent=?, status=?, dispatch_mode=?, dispatch_date=? WHERE id=?"
                      " AND status='confirmed' AND IFNULL(sent, '')=?",
                      (json.dumps(sent), "dispatched" if done else "confirmed", mode, day, order_id,
                       r["sent"] or "")).rowcount
        if not n:
            return None
        c.execute("INSERT INTO dispatches (order_id, mode, day, at, lines) VALUES (?,?,?,?,?)",
                  (order_id, mode, day, datetime.now(IST).isoformat(timespec="seconds"),
                   json.dumps([{"i": k, "code": ln["code"], "name": ln["name"], "unit": ln["unit"], "qty": q}
                               for k, (ln, q) in enumerate(zip(o["lines"], now)) if q])))
        return get_order(order_id, c)


def undo_dispatch(order_id):
    """Take back the last dispatch of an order (sent by mistake, or by the app hearing its own voice:
    QA report 4, bug 5). Only one sent today: an older one may already be in a bill. What went in it
    comes off `sent`, the order is pending again, and a "Baaki maal nahi jaayega" close is undone too.
    None when there is nothing to take back (or it changed meanwhile)."""
    with _conn() as c:
        r = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not r or r["status"] == "cancelled":
            return None
        last = c.execute("SELECT * FROM dispatches WHERE order_id=? ORDER BY id DESC LIMIT 1", (order_id,)).fetchone()
        if not last or last["day"] != today().isoformat():
            return None
        o = _row(r)
        sent = [ln["sent"] for ln in o["lines"]]
        went = json.loads(last["lines"])
        k = 0
        for g in went:
            if "i" in g:  # rows written since 12 Dec say which line
                k = g["i"]
            else:  # older rows: the next line with that code, in order
                while k < len(o["lines"]) and o["lines"][k]["code"] != g["code"]:
                    k += 1
            if k < len(sent):
                sent[k] = _num(max(0, sent[k] - g["qty"]))
            k += 1
        prev = c.execute("SELECT mode, day FROM dispatches WHERE order_id=? AND id<? ORDER BY id DESC LIMIT 1",
                         (order_id, last["id"])).fetchone()
        n = c.execute("UPDATE orders SET sent=?, status='confirmed', short_closed_at=NULL, dispatch_mode=?,"
                      " dispatch_date=? WHERE id=? AND IFNULL(sent, '')=? AND status=?",
                      (json.dumps(sent) if any(sent) else None, prev["mode"] if prev else None,
                       prev["day"] if prev else None, order_id, r["sent"] or "", r["status"])).rowcount
        if not n:
            return None
        c.execute("DELETE FROM dispatches WHERE id=?", (last["id"],))
        return get_order(order_id, c)


def mark_billed(bills, system="busy"):
    """bills: {order id: [quantity of each line put in this bill file]}: added to what each
    line already has in that software's bill files (Busy and Tally counted apart); also the
    order's sent-to-billing tick."""
    now = datetime.now(IST).isoformat(timespec="seconds")
    key = "tally_billed" if system == "tally" else "billed"
    with _conn() as c:
        for oid, qtys in bills.items():
            o = get_order(oid, c)
            if not o:
                continue
            total = [_num(b + (qtys[k] if k < len(qtys) else 0)) for k, b in enumerate(o[key])]
            if system == "tally":
                c.execute("UPDATE orders SET tally_billed=?, tally_billed_at=IFNULL(tally_billed_at, ?) WHERE id=?",
                          (json.dumps(total), now, oid))
            else:
                c.execute("UPDATE orders SET billed=?, busy_exported_at=IFNULL(busy_exported_at, ?) WHERE id=?",
                          (json.dumps(total), now, oid))


def orders_for_bills(day):
    """Orders saved on that day or with goods sent that day (a balance sent later is billed
    on the day it goes), oldest first; not cancelled, not practice."""
    with _conn() as c:
        rows = [_row(r) for r in c.execute(
            "SELECT * FROM orders WHERE (substr(created_at, 1, 10)=? OR id IN (SELECT order_id FROM dispatches WHERE day=?)"
            " OR dispatch_date=?) AND status!='cancelled' ORDER BY id", (day, day, day))]
    return [o for o in rows if not (o.get("stats") or {}).get("test")]


def mark_busy_exported(ids):
    """The day's Busy CSV was downloaded with these orders in it."""
    now = datetime.now(IST).isoformat(timespec="seconds")
    with _conn() as c:
        c.executemany("UPDATE orders SET busy_exported_at=? WHERE id=?", [(now, i) for i in ids])


def mark_busy_entered(ids, entered=True):
    """Staff say these orders are now typed into Busy (or untick by mistake)."""
    now = datetime.now(IST).isoformat(timespec="seconds") if entered else None
    with _conn() as c:
        return sum(c.execute("UPDATE orders SET busy_entered_at=? WHERE id=?", (now, i)).rowcount for i in ids)


def close_short(order_id):
    """Part of the order went and the rest will not go: the order is closed as
    dispatched, and what did not go stays visible as not sent."""
    with _conn() as c:
        n = c.execute("UPDATE orders SET status='dispatched', short_closed_at=? WHERE id=? AND status='confirmed'"
                      " AND IFNULL(sent, '')!=''", (datetime.now(IST).isoformat(timespec="seconds"), order_id)).rowcount
        return get_order(order_id, c) if n else None


def backup_to(path):
    """A consistent copy of the whole database (safe while the app is running)."""
    src = _conn()
    try:
        dst = sqlite3.connect(path)
        with dst:
            src.backup(dst)
        dst.close()
    finally:
        src.close()


def restore_from(path):
    """Replace the database with a backup file. The current one is copied next to it first."""
    test = sqlite3.connect(path)
    try:
        tables = {r[0] for r in test.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"orders", "items", "parties"} <= tables:
            raise ValueError("Ye Bol-ke-Order ka backup nahi lagta")
        test.execute("SELECT id, party, items FROM orders LIMIT 1").fetchall()
        # hidden code (a trigger that wipes new orders) would keep running after the restore
        if test.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger', 'view')").fetchone():
            raise ValueError("Is backup mein trigger ya view hai: ye app ka apna backup nahi lagta")
        if test.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup file kharab hai")
    except sqlite3.DatabaseError as e:
        raise ValueError("File khul nahi rahi: ye backup (.db) file nahi hai") from e
    finally:
        test.close()
    keep = os.path.join(os.path.dirname(os.path.abspath(DB_PATH)),
                        f"before-restore-{datetime.now(IST).strftime('%Y%m%d-%H%M%S')}.db")
    backup_to(keep)
    folder = os.path.dirname(keep)  # keep only the last 3 old copies, so the disk never fills
    old = sorted(f for f in os.listdir(folder) if f.startswith("before-restore-") and f.endswith(".db"))
    for f in old[:-3]:
        try:
            os.remove(os.path.join(folder, f))
        except OSError:
            pass
    src = sqlite3.connect(path)
    try:
        dst = sqlite3.connect(DB_PATH)
        with dst:
            src.backup(dst)
        dst.close()
    finally:
        src.close()
    return keep


def first_dispatch_days():
    with _conn() as c:
        return {r["order_id"]: r["day"] for r in c.execute("SELECT order_id, MIN(day) AS day FROM dispatches GROUP BY order_id")}


def dispatches_on(day):
    """Every dispatch (whole or part) on that day, with its order's party and stats.
    Orders dispatched before the history table existed come from the order itself."""
    with _conn() as c:
        rows = [{"order_id": d["order_id"], "mode": d["mode"], "lines": _went(d["lines"]),
                 "party": d["party"], "stats": json.loads(d["stats"]) if d["stats"] else None,
                 "status": d["status"], "delivery_date": d["delivery_date"]}
                for d in c.execute("SELECT d.*, o.party, o.stats, o.status, o.delivery_date FROM dispatches d "
                                   "JOIN orders o ON o.id=d.order_id WHERE d.day=? ORDER BY d.id", (day,))]
        have = {r["order_id"] for r in rows}
        for r in c.execute("SELECT * FROM orders WHERE status='dispatched' AND dispatch_date=?", (day,)):
            if r["id"] not in have:
                o = _row(r)
                rows.append({"order_id": o["id"], "mode": o["dispatch_mode"] or "-", "party": o["party"],
                             "stats": o["stats"], "status": o["status"], "delivery_date": o["delivery_date"],
                             "lines": [{k: ln[k] for k in ("code", "name", "unit", "qty")} for ln in o["lines"]]})
        return rows


def last_order(party_code):
    """The party's newest order that was not cancelled (for "pichla order dobara")."""
    with _conn() as c:
        r = c.execute("SELECT * FROM orders WHERE party_code=? AND status!='cancelled' ORDER BY id DESC LIMIT 1",
                      (party_code,)).fetchone()
        return _row(r) if r else None


def recent_orders_for(party_code, since):
    with _conn() as c:
        return [_row(r) for r in c.execute(
            "SELECT * FROM orders WHERE party_code=? AND created_at>=? ORDER BY id DESC", (party_code, since))]


def mark_wrong(order_id, reason):
    """'Galat nikla': the saved order turned out wrong (pilot number)."""
    with _conn() as c:
        n = c.execute("UPDATE orders SET wrong_reason=?, wrong_at=? WHERE id=?",
                      (reason, datetime.now(IST).isoformat(timespec="seconds"), order_id)).rowcount
        return get_order(order_id, c) if n else None


def mark_checked(order_id):
    """'Sahi tha': a person checked the saved order against what went out, and it was right."""
    with _conn() as c:
        n = c.execute("UPDATE orders SET checked='right', checked_at=? WHERE id=?",
                      (datetime.now(IST).isoformat(timespec="seconds"), order_id)).rowcount
        return get_order(order_id, c) if n else None


def note_missed(words):
    """Count item names the app could not match for sure (for the 'not on the list' report)."""
    now = datetime.now(IST).isoformat(timespec="seconds")
    with _conn() as c:
        for w in words:
            w = " ".join(str(w).lower().split())[:60]
            if not w:
                continue
            c.execute("INSERT INTO missed (words, times, first_at, last_at) VALUES (?,1,?,?) "
                      "ON CONFLICT(words) DO UPDATE SET times=times+1, last_at=excluded.last_at", (w, now, now))


def missed_taught(words, code):
    with _conn() as c:
        c.execute("UPDATE missed SET taught_code=? WHERE words=?", (code, " ".join(str(words).lower().split())[:60]))


def list_missed(limit=200):
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM missed ORDER BY taught_code IS NOT NULL, times DESC, "
                                           "last_at DESC LIMIT ?", (limit,))]


def update_order(order_id, draft):
    """Edit: the order keeps its number, time and pilot numbers; party, lines and
    delivery are replaced. Only for an order that has not gone out."""
    lines = draft["lines"]
    with _conn() as c:
        n = c.execute(
            "UPDATE orders SET party=?, party_code=?, items=?, quantities=?, units=?, delivery_date=?, edited_at=?,"
            # already in a bill file: staff change that bill by hand (they are told), so the
            # new quantities count as billed and never go in a second bill
            " billed=CASE WHEN billed IS NOT NULL OR busy_exported_at IS NOT NULL THEN ? ELSE billed END,"
            " tally_billed=CASE WHEN tally_billed IS NOT NULL THEN ? ELSE tally_billed END"
            " WHERE id=? AND status='confirmed' AND IFNULL(sent, '')=''",  # nothing has gone yet
            (draft["party"]["party"]["name"], draft["party"]["party"]["code"],
             json.dumps([{"code": l["item"]["code"], "name": l["item"]["name"]} for l in lines]),
             json.dumps([l["qty"] for l in lines]), json.dumps([l["unit"] for l in lines]),
             draft["delivery"]["date"], datetime.now(IST).isoformat(timespec="seconds"),
             json.dumps([l["qty"] for l in lines]), json.dumps([l["qty"] for l in lines]), order_id)).rowcount
        return get_order(order_id, c) if n else None


def cancel_order(order_id):
    with _conn() as c:
        n = c.execute("UPDATE orders SET status='cancelled', cancelled_at=? WHERE id=? AND status='confirmed'"
                      " AND IFNULL(sent, '')=''",  # part of it went: that part cannot be cancelled
                      (datetime.now(IST).isoformat(timespec="seconds"), order_id)).rowcount
        return get_order(order_id, c) if n else None


def orders_on_day(day):
    """Every order saved on that day (YYYY-MM-DD), oldest first, except cancelled
    and practice ones: this list goes into Busy."""
    with _conn() as c:
        rows = [_row(r) for r in c.execute(
            "SELECT * FROM orders WHERE substr(created_at, 1, 10)=? AND status!='cancelled' ORDER BY id", (day,))]
    return [o for o in rows if not (o.get("stats") or {}).get("test")]


def top_item_codes(limit=30, days=60):
    """Item codes the shop orders most (by number of orders, recent days)."""
    from collections import Counter
    since = (today() - __import__("datetime").timedelta(days=days)).isoformat()
    count = Counter()
    with _conn() as c:
        for r in c.execute("SELECT items FROM orders WHERE created_at>=? AND status!='cancelled'", (since,)):
            for it in {i["code"] for i in json.loads(r["items"])}:
                count[it] += 1
    return [code for code, _ in count.most_common(limit)]


def reset_demo():
    """Demo only: delete every order and the baseline, put the sample items and parties back."""
    from .catalog import SAMPLE_PARTIES, seed_items
    with _conn() as c:
        c.execute("DELETE FROM orders")
        c.execute("DELETE FROM sqlite_sequence WHERE name='orders'")
        c.execute("DELETE FROM meta WHERE k='baseline_seconds'")
        c.execute("DELETE FROM learned")
        c.execute("DELETE FROM missed")
        c.execute("DELETE FROM dispatches")
    replace_items(seed_items() + _shop_items())
    replace_parties([dict(p, aliases=list(p["aliases"])) for p in SAMPLE_PARTIES])


def clear_wrong(order_id):
    """Undo a "Galat nikla" tapped by mistake."""
    with _conn() as c:
        n = c.execute("UPDATE orders SET wrong_reason=NULL, wrong_at=NULL WHERE id=?", (order_id,)).rowcount
        return get_order(order_id, c) if n else None


def get_meta(k):
    with _conn() as c:
        r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r["v"] if r else None


def set_meta(k, v):
    with _conn() as c:
        c.execute("INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


# ------------------------------------------------------------------- items
def _item(r):
    return {"code": r["code"], "name": r["name"], "unit": r["unit"], "group": r["grp"],
            "aliases": json.loads(r["aliases"])}


def list_items():
    """All items. Seeds the sample catalog the first time the database is used."""
    from .catalog import seed_items
    with _conn() as c:
        if not c.execute("SELECT 1 FROM meta WHERE k='items_seeded'").fetchone():
            seed = seed_items()
            for n, it in enumerate(seed):
                c.execute("INSERT OR IGNORE INTO items (code, name, unit, grp, aliases, pos) VALUES (?,?,?,?,?,?)",
                          (it["code"], it["name"], it["unit"], it["group"], json.dumps(it["aliases"]), n))
            for n, it in enumerate(_shop_items(), len(seed)):
                c.execute("INSERT OR IGNORE INTO items (code, name, unit, grp, aliases, pos) VALUES (?,?,?,?,?,?)",
                          (it["code"], it["name"], it["unit"], it["group"], json.dumps(it["aliases"]), n))
            c.execute("INSERT INTO meta (k, v) VALUES ('items_seeded', '1')")
            c.execute("INSERT INTO meta (k, v) VALUES ('kirana_1212', '1')")  # already the big list
        _oil_group_upgrade(c)
        _kirana_upgrade(c)
        return [_item(r) for r in c.execute("SELECT * FROM items ORDER BY pos, code")]


def _oil_group_upgrade(c):
    """Once per database (12 Dec QA report): in the sample list "tel" was a spoken name of Fortune,
    so "tel dena" picked Fortune with mustard oil on the list too. The two sample oils become a
    group, and the app asks "Kaun sa tel?". Only the sample rows, unchanged by name, are touched;
    words the shop taught stay."""
    if c.execute("SELECT 1 FROM meta WHERE k='oil_group_1212'").fetchone():
        return
    for code, name in (("OL01", "Fortune Refined Oil 1L"), ("OL02", "Mustard Oil 1L")):
        r = c.execute("SELECT * FROM items WHERE code=? AND name=? AND grp IS NULL", (code, name)).fetchone()
        if not r:
            continue
        aliases = [a for a in json.loads(r["aliases"]) if a not in ("tel", "oil", "tail")]
        if code == "OL01" and "fortune tel" not in aliases:
            aliases.append("fortune tel")
        c.execute("UPDATE items SET grp='oil', aliases=? WHERE code=?", (json.dumps(aliases), code))
    c.execute("INSERT INTO meta (k, v) VALUES ('oil_group_1212', '1')")


def _kirana_upgrade(c):
    """Once per database (12 Dec, the big kirana list): a database still holding only the 20 samples
    (and items made with "Naya item banao") gets the kirana items, and the sample items join their
    groups ("chai" then asks which tea). A shop that loaded its own list (Busy, Tally, Excel) is left
    alone: its list is its own."""
    from .catalog import SAMPLE_ITEMS, seed_items
    if c.execute("SELECT 1 FROM meta WHERE k='kirana_1212'").fetchone():
        return
    seed = seed_items()
    sample = {i["code"]: i for i in SAMPLE_ITEMS}
    rows = c.execute("SELECT * FROM items").fetchall()
    own = len(seed) > len(SAMPLE_ITEMS) and all(r["code"] in sample or re.fullmatch(r"IT\d+", r["code"]) for r in rows)
    if own:
        have = {r["code"]: r for r in rows}
        pos = (c.execute("SELECT MAX(pos) FROM items").fetchone()[0] or 0) + 1
        for it in seed:
            r = have.get(it["code"])
            if r is None:
                c.execute("INSERT INTO items (code, name, unit, grp, aliases, pos) VALUES (?,?,?,?,?,?)",
                          (it["code"], it["name"], it["unit"], it["group"], json.dumps(it["aliases"]), pos))
                pos += 1
            elif it["code"] in sample and r["name"] == it["name"]:
                # the shop's own added words stay; the generic ones of a group go
                dropped = set(sample[it["code"]]["aliases"]) - set(it["aliases"])
                aliases = [a for a in json.loads(r["aliases"]) if a not in dropped]
                aliases += [a for a in it["aliases"] if a not in aliases]
                c.execute("UPDATE items SET grp=?, aliases=? WHERE code=?", (it["group"], json.dumps(aliases), it["code"]))
    c.execute("INSERT INTO meta (k, v) VALUES ('kirana_1212', '1')")


SHOP_ITEMS = os.path.join(os.path.dirname(__file__), "shop_items.csv")


def _shop_items():
    """The pilot shop's Busy items (Prakash, Vectus, Plasto; names only, no prices). Off by
    default since 11 Dec (the owner's choice for the finale: a fresh database and the demo
    hold only the 20 kirana samples). BKO_SHOP_ITEMS=1 adds them to the samples again."""
    if os.environ.get("BKO_SHOP_ITEMS", "0") != "1" or not os.path.exists(SHOP_ITEMS):
        return []
    from . import importer
    from .catalog import SAMPLE_ITEMS
    with open(SHOP_ITEMS, "rb") as f:
        rows = importer.read_table("shop_items.csv", f.read())
    return importer.to_items(rows, SAMPLE_ITEMS)[0]


def get_item(code):
    with _conn() as c:
        r = c.execute("SELECT * FROM items WHERE code=?", (code,)).fetchone()
        return _item(r) if r else None


def save_item(item, old_code=None):
    """Insert, or update the item that had old_code (the code itself may change)."""
    with _conn() as c:
        row = (item["code"], item["name"], item["unit"], item["group"], json.dumps(item["aliases"]))
        if old_code:
            c.execute("UPDATE items SET code=?, name=?, unit=?, grp=?, aliases=? WHERE code=?", row + (old_code,))
        else:
            pos = c.execute("SELECT COALESCE(MAX(pos), -1) + 1 FROM items").fetchone()[0]
            c.execute("INSERT INTO items (code, name, unit, grp, aliases, pos) VALUES (?,?,?,?,?,?)", row + (pos,))
    return get_item(item["code"])


def replace_items(items):
    """Swap the whole item list (Busy import). Orders keep their own copy of names.
    Words the shop taught the app stay: an item keeps its code across imports, and
    its learned words are put back into its spoken names (a Busy file never has them)."""
    with _conn() as c:
        taught = {}
        for r in c.execute("SELECT item_code, words FROM learned ORDER BY id"):
            taught.setdefault(r["item_code"], []).append(r["words"])
        c.execute("DELETE FROM items")
        for n, it in enumerate(items):
            extra = [w for w in dict.fromkeys(taught.get(it["code"], [])) if w not in it["aliases"]][-30:]
            aliases = list(it["aliases"])[:30 - len(extra)] + extra  # the taught words are never the ones cut
            c.execute("INSERT INTO items (code, name, unit, grp, aliases, pos) VALUES (?,?,?,?,?,?)",
                      (it["code"], it["name"], it["unit"], it["group"], json.dumps(aliases), n))
        c.execute("INSERT OR IGNORE INTO meta (k, v) VALUES ('items_seeded', '1')")


# ----------------------------------------------------------------- parties
def list_parties():
    """All parties. Seeds the sample parties the first time the database is used."""
    from .catalog import SAMPLE_PARTIES
    with _conn() as c:
        if not c.execute("SELECT 1 FROM meta WHERE k='parties_seeded'").fetchone():
            _insert_parties(c, SAMPLE_PARTIES)
        return [{"code": r["code"], "name": r["name"], "aliases": json.loads(r["aliases"])}
                for r in c.execute("SELECT * FROM parties ORDER BY pos, code")]


def _insert_parties(c, parties):
    for n, p in enumerate(parties):
        c.execute("INSERT OR IGNORE INTO parties (code, name, aliases, pos) VALUES (?,?,?,?)",
                  (p["code"], p["name"], json.dumps(p["aliases"]), n))
    c.execute("INSERT OR IGNORE INTO meta (k, v) VALUES ('parties_seeded', '1')")


def replace_parties(parties):
    """Swap the whole party list (Busy import)."""
    with _conn() as c:
        c.execute("DELETE FROM parties")
        _insert_parties(c, parties)


def delete_item(code):
    with _conn() as c:
        return c.execute("DELETE FROM items WHERE code=?", (code,)).rowcount > 0


# ------------------------------------------------------------- learned words
def add_learned(item_code, words, source, order_id=None):
    with _conn() as c:
        c.execute("INSERT INTO learned (item_code, words, source, order_id, created_at) VALUES (?,?,?,?,?)",
                  (item_code, words, source, order_id, datetime.now(IST).isoformat(timespec="seconds")))


def list_learned():
    """Every spoken name the app learned, newest first, with the item it points to now."""
    with _conn() as c:
        rows = c.execute("SELECT l.*, i.name AS item_name FROM learned l LEFT JOIN items i ON i.code = l.item_code "
                         "ORDER BY l.id DESC").fetchall()
        return [{"id": r["id"], "item_code": r["item_code"], "item_name": r["item_name"], "words": r["words"],
                 "source": r["source"], "order_id": r["order_id"], "created_at": r["created_at"]} for r in rows]


def delete_learned(learned_id):
    """Forget a learned name: it leaves the item's spoken names too. Returns the row or None."""
    with _conn() as c:
        r = c.execute("SELECT * FROM learned WHERE id=?", (learned_id,)).fetchone()
        if not r:
            return None
        c.execute("DELETE FROM learned WHERE id=?", (learned_id,))
        it = c.execute("SELECT aliases FROM items WHERE code=?", (r["item_code"],)).fetchone()
        if it:
            aliases = [a for a in json.loads(it["aliases"]) if a != r["words"]]
            c.execute("UPDATE items SET aliases=? WHERE code=?", (json.dumps(aliases), r["item_code"]))
        return dict(r)
