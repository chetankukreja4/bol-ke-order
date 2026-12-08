"""Reports for the shop: what to load today, what is late, what sells, and the
words the app did not know. All are built from saved orders; nothing is guessed.
Practice and cancelled orders are left out unless practice=True (the demo has only practice orders)."""
from datetime import date, timedelta


def _real(o, practice=False):
    """Not cancelled, and not a practice order unless asked (the demo has only practice orders)."""
    return o.get("status") != "cancelled" and (practice or not (o.get("stats") or {}).get("test"))


def _qty_add(a, b):
    s = (a or 0) + (b or 0)
    return int(s) if float(s).is_integer() else round(s, 2)


def _totals(orders, with_parties=True):
    """Lines of many orders added up per item AND unit: 3/4 inch and 1 inch, or
    piece and bundle, are different items or units and never go in one total."""
    rows = {}
    for o in orders:
        for ln in o["lines"]:
            key = (ln["code"], ln["unit"])
            r = rows.setdefault(key, {"code": ln["code"], "name": ln["name"], "unit": ln["unit"],
                                      "total": 0, "orders": 0, "parties": []})
            r["total"] = _qty_add(r["total"], ln["qty"])
            r["orders"] += 1
            if with_parties:
                r["parties"].append({"order_id": o["id"], "party": o["party"], "qty": ln["qty"],
                                     "delivery_date": o["delivery_date"]})
    return sorted(rows.values(), key=lambda r: (r["name"].lower(), r["unit"]))


def loading(orders, day: date, practice=False):
    """Loading sheet: every pending order due on or before `day` (late ones too),
    added up per item, with the party-wise break-up under each total."""
    d = day.isoformat()
    due = [o for o in orders if o["status"] == "confirmed" and _real(o, practice) and o["delivery_date"] <= d]
    due.sort(key=lambda o: (o["delivery_date"], o["id"]))
    return {"day": d, "orders": [_brief(o, day) for o in due], "items": _totals(due)}


def dispatched_on(orders, day: date, practice=False):
    """What went out on `day`, per vehicle (rickshaw / tempo / truck)."""
    d = day.isoformat()
    gone = [o for o in orders if o["status"] == "dispatched" and _real(o, practice) and o["dispatch_date"] == d]
    out = []
    for mode in sorted({o["dispatch_mode"] or "-" for o in gone}):
        mine = [o for o in gone if (o["dispatch_mode"] or "-") == mode]
        out.append({"mode": mode, "orders": [_brief(o, day) for o in mine], "items": _totals(mine, False)})
    return {"day": d, "vehicles": out}


def late(orders, day: date, practice=False):
    """Pending orders whose delivery date has passed, oldest first."""
    d = day.isoformat()
    rows = [_brief(o, day) for o in orders if o["status"] == "confirmed" and _real(o, practice) and o["delivery_date"] < d]
    return sorted(rows, key=lambda r: (-r["days_late"], r["id"]))


def _brief(o, day):
    try:
        days_late = (day - date.fromisoformat(o["delivery_date"])).days
    except ValueError:
        days_late = 0
    return {"id": o["id"], "party": o["party"], "delivery_date": o["delivery_date"],
            "days_late": max(days_late, 0), "lines": o["lines"], "dispatch_mode": o.get("dispatch_mode"),
            "practice": bool((o.get("stats") or {}).get("test"))}


def demand(orders, day: date, days=7, practice=False):
    """How much of each item was ordered in the last `days` days (by order date)."""
    since = (day - timedelta(days=days - 1)).isoformat()
    recent = [o for o in orders if _real(o, practice) and str(o.get("created_at", ""))[:10] >= since]
    rows = _totals(recent, False)
    rows.sort(key=lambda r: (-r["orders"], r["name"].lower()))
    return {"since": since, "days": days, "orders": len(recent), "items": rows}


def scorecard(orders):
    """Pilot accuracy that was checked by a person, with the counts behind every %."""
    real = [o for o in orders if _real(o)]
    right = sum(1 for o in real if o.get("checked") == "right" and not o.get("wrong_reason"))
    wrong = sum(1 for o in real if o.get("wrong_reason"))
    checked = right + wrong
    return {"orders": len(real), "checked": checked, "checked_right": right, "checked_wrong": wrong,
            "unchecked": len(real) - checked,
            "pct_right_of_checked": round(100 * right / checked) if checked else None}
