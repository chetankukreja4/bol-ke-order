"""Bol-ke-Poochho (12 Dec, for the finale): a question said on the order mic gets a spoken answer
from the saved orders. Rule-based like the rest of the app (no LLM): a few fixed kinds of question,
answered only from what is in the database; anything else is not a question for it.

    "aaj kitne order baaki hain?"         -> how many orders still to go, and whose
    "Sharma Traders ka order gaya kya?"   -> that party's newest order: gone, part gone or waiting
    "aaj kya jaana hai?" / "kal ki loading" -> what to load that day, added up per item
    "aaj kitne order aaye?"               -> orders taken today, gone and left

An order is never taken for a question: a line with a quantity ("Sharma ko 10 carton Lux") is an
order, whatever else is said. Practice orders count (the demo has only those); cancelled ones do not.
"""
import re
from datetime import timedelta

from . import db
from .dialog import _short
from .matcher import find_party
from .parser import extract_rules, today
from .textnorm import norm

_Q = r"\b(kitne|kitna|kitni|kya|kahan|kaha|kidhar|kab|kaun|kaunse|konse|kon|batao|bata|bataiye|status)\b"
_PENDING = r"\b(baki|bakaya|pending|bache|bacha|bachi|reh|rah)\b"
_GONE = r"\b(gaya|gya|gaye|gye|gayi|gai|nikla|nikle|bheja|bheje|dispatch|pahuncha|pohcha|chala)\b"
_WHERE = r"\b(kahan|kaha|kidhar|status|kab)\b"
_LOAD = (r"\b(loading|load|lod|jana|jaana|jayega|jaega|jaenge|jayenge|nikalna|nikalne|bhejna|bhejne|"
         r"dispatch|ladna|ladega)\b")
_CAME = r"\b(aye|aaye|mile|bane|liye|aya|aaya|hue)\b"
_ORDER = r"\b(order|ordar|orders|ardar|maal|mal)\b"
HELP = ("Ye sawaal samajh nahi aaya. Aise poochh sakte hain: aaj kya jaana hai, kitne order baaki hain, "
        "ya Sharma ka order gaya kya.")


def _n(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def _names(parties):
    parties = list(dict.fromkeys(parties))
    if len(parties) <= 1:
        return "".join(parties)
    shown = parties[:4]
    more = f" aur {len(parties) - 4} aur" if len(parties) > 4 else ""
    return (", ".join(shown[:-1]) + f" aur {shown[-1]}") if not more else ", ".join(shown) + more


def _day_word(iso):
    days = (db_date(iso) - today()).days
    return {0: "aaj", 1: "kal", 2: "parso", -1: "kal (beet gaya)"}.get(days, iso)


def db_date(iso):
    from datetime import date
    return date.fromisoformat(iso)


def _orders():
    return [o for o in db.list_orders(100000) if o["status"] != "cancelled"]


def _items_said(lines, limit=4):
    parts = [f"{_n(ln['qty'])} {ln['unit']} {_short(ln['name'])}" for ln in lines[:limit]]
    if len(lines) > limit:
        parts.append(f"aur {len(lines) - limit} item")
    return ", ".join(parts)


def _pending(day_only):
    d = today().isoformat()
    due = [o for o in _orders() if o["status"] == "confirmed" and (not day_only or o["delivery_date"] <= d)]
    due.sort(key=lambda o: (o["delivery_date"], o["id"]))
    one = len(due) == 1
    when = ("Aaj tak ka" if one else "Aaj tak ke") if day_only else "Kul"
    if not due:
        if not day_only:
            return "Koi order baaki nahi. Sab maal chala gaya."
        # "aaj kitne baaki?" right after a parso order (audit, 12 Dec): say the later ones too
        later = sorted((o for o in _orders() if o["status"] == "confirmed"), key=lambda o: (o["delivery_date"], o["id"]))
        if later:
            return (f"Aaj bhejne wala koi order baaki nahi. Aage ke {len(later)} order baaki "
                    f"{'hai' if len(later) == 1 else 'hain'}: {_names(o['party'] for o in later)}.")
        return "Aaj ka koi order baaki nahi. Sab chala gaya."
    late = sum(1 for o in due if o["delivery_date"] < d)
    part = sum(1 for o in due if o["part_sent"])
    extra = []
    if late:
        extra.append(f"{late} late")
    if part:
        extra.append(f"{part} mein thoda maal ja chuka")
    tail = f" ({', '.join(extra)})" if extra else ""
    return f"{when} {len(due)} order baaki {'hai' if one else 'hain'}{tail}: {_names(o['party'] for o in due)}."


def _party_status(party):
    o = db.last_order(party["code"])
    if not o:
        return f"{party['name']} ka koi order nahi mila."
    head = f"{party['name']} ka order number {o['id']}"
    if o["status"] == "dispatched":
        how = f" {o['dispatch_mode']} se" if o["dispatch_mode"] else ""
        when = f" {_day_word(o['dispatch_date'][:10])}" if o.get("dispatch_date") else ""
        short = " Baaki maal band kar diya tha." if o.get("short_closed_at") else ""
        return f"{head} chala gaya,{when}{how}.{short}"
    if o["part_sent"]:
        went = [ln for ln in o["lines"] if ln["sent"]]
        left = [{**ln, "qty": ln["left"]} for ln in o["lines"] if ln["left"]]
        return (f"{head} mein thoda maal gaya: {_items_said([{**ln, 'qty': ln['sent']} for ln in went])}. "
                f"Baaki hai: {_items_said(left)}.")
    return (f"{head} abhi nahi gaya. Delivery {_day_word(o['delivery_date'])}: {_items_said(o['lines'])}.")


def _loading(day):
    d = day.isoformat()
    due = [o for o in _orders() if o["status"] == "confirmed" and o["delivery_date"] <= d]
    word = "Aaj" if day == today() else ("Kal tak" if (day - today()).days == 1 else d)
    if not due:
        return f"{word} ke liye koi maal nahi jaana. Sab order ja chuke."
    rows = {}
    for o in due:
        for ln in o["lines"]:
            q = ln.get("left", ln["qty"])
            if not q:
                continue
            key = (ln["name"], ln["unit"])
            rows[key] = rows.get(key, 0) + q
    lines = [{"name": n, "unit": u, "qty": q} for (n, u), q in sorted(rows.items(), key=lambda kv: -kv[1])]
    return (f"{word} {len(due)} order {'jaana hai' if len(due) == 1 else 'jaane hain'}: {_names(o['party'] for o in due)}. "
            f"Maal: {_items_said(lines, 5)}.")


def _came_today():
    d = today().isoformat()
    mine = [o for o in _orders() if str(o["created_at"])[:10] == d]
    if not mine:
        return "Aaj abhi tak koi order nahi aaya."
    gone = sum(1 for o in mine if o["status"] == "dispatched")
    return f"Aaj {len(mine)} order aaye: {gone} gaye, {len(mine) - gone} baaki."


def answer(text: str):
    """The spoken answer to a question about the orders, or None when the words are not one."""
    t = norm(text)
    if not t:
        return None
    asked = re.search(_Q, t) or text.strip().endswith("?")
    if not asked:
        return None
    rules = extract_rules(text)
    if any(ln.get("qty") is not None for ln in rules["lines"]):
        return None  # a quantity: an order, not a question
    day = today() + timedelta(days=1) if re.search(r"\bkal\b", t) else today()
    party, _ = find_party(text)
    if party["status"] == "choose" and (re.search(_GONE, t) or re.search(_WHERE, t) or re.search(_ORDER, t)):
        names = " ya ".join(o["name"] for o in party["options"][:3])
        return {"kind": "party", "text": f"Kaun si party? {names}?"}
    if party["status"] == "ok" and (re.search(_GONE, t) or re.search(_WHERE, t) or re.search(_PENDING, t)
                                    or re.search(_ORDER, t)):
        return {"kind": "party", "text": _party_status(party["party"])}
    if re.search(_PENDING, t):
        return {"kind": "pending", "text": _pending(day_only=bool(re.search(r"\baj\b", t)))}
    if re.search(_LOAD, t) or re.search(r"\bkya kya\b", t):
        return {"kind": "loading", "text": _loading(day)}
    if re.search(_CAME, t) and re.search(_ORDER, t):
        return {"kind": "today", "text": _came_today()}
    if not any(ln.get("item_text") for ln in rules["lines"]) and re.search(_ORDER, t):
        return {"kind": "help", "text": HELP}
    return None
