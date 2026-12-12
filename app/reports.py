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
    rest = [_still_to_go(o) for o in due]  # part of an order already went: only the rest is loaded
    return {"day": d, "orders": [_brief(o, day) for o in rest], "items": _totals(rest)}


def _still_to_go(o):
    return {**o, "lines": [{**ln, "qty": ln.get("left", ln["qty"])} for ln in o["lines"] if ln.get("left", ln["qty"])]}


def dispatched_on(sends, day: date, practice=False):
    """What went out on `day`, per vehicle (rickshaw / tempo / truck). `sends` are that
    day's dispatches (db.dispatches_on): a part of an order counts only what went."""
    gone = [{"id": x["order_id"], "party": x["party"], "lines": x["lines"], "stats": x["stats"],
             "status": x["status"], "delivery_date": x["delivery_date"], "dispatch_mode": x["mode"]}
            for x in sends if (practice or not (x.get("stats") or {}).get("test"))]
    out = []
    for mode in sorted({o["dispatch_mode"] or "-" for o in gone}):
        mine = [o for o in gone if (o["dispatch_mode"] or "-") == mode]
        out.append({"mode": mode, "orders": [_brief(o, day) for o in mine], "items": _totals(mine, False)})
    return {"day": day.isoformat(), "vehicles": out}


def balance(orders, first_days, day: date, practice=False):
    """Orders where part of the maal went and the rest is still to go: what each
    party is owed, since when."""
    rows = []
    for o in orders:
        if not (o.get("part_sent") and _real(o, practice)):
            continue
        first = first_days.get(o["id"])
        try:
            waiting = (day - date.fromisoformat(first)).days if first else None
        except ValueError:
            waiting = None
        rows.append({"id": o["id"], "party": o["party"], "delivery_date": o["delivery_date"], "first_sent": first,
                     "days_waiting": waiting, "lines": [ln for ln in o["lines"] if ln.get("left")],
                     "practice": bool((o.get("stats") or {}).get("test"))})
    return sorted(rows, key=lambda r: (-(r["days_waiting"] or 0), r["id"]))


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


def busy(orders, day: date, days=30, practice=False):
    """Busy reconciliation: of the orders saved in the last `days` days, which were
    put in a Busy CSV, which staff marked as entered in Busy, and which changed in
    the app after that (edited, or cancelled) so Busy must be changed too."""
    since = (day - timedelta(days=days - 1)).isoformat()
    recent = sorted((o for o in orders if str(o.get("created_at", ""))[:10] >= since
                     and (practice or not (o.get("stats") or {}).get("test"))), key=lambda o: o["id"])
    live = [o for o in recent if o["status"] != "cancelled"]

    def exported(o):  # in a Busy CSV / Busy file, or a Tally file (kept apart since 12 Dec)
        return o.get("busy_exported_at") or o.get("tally_billed_at")

    def brief(o, why=None):
        return {"id": o["id"], "party": o["party"], "created_at": o["created_at"], "status": o["status"],
                "lines": o["lines"], "exported_at": exported(o),
                "entered_at": o.get("busy_entered_at"), "why": why}

    not_exported = [brief(o) for o in live if not exported(o) and not o.get("busy_entered_at")]
    waiting = [brief(o) for o in live if exported(o) and not o.get("busy_entered_at")]
    fix = []
    for o in recent:
        done_at = o.get("busy_entered_at") or exported(o)
        if not done_at:
            continue
        if o["status"] == "cancelled":
            fix.append(brief(o, "app mein cancel hua: Busy mein bhi cancel karein"))
        elif o.get("edited_at") and o["edited_at"] > done_at:
            fix.append(brief(o, "Busy ke baad app mein badla: Busy mein bhi badlein"))
    return {"since": since, "days": days, "orders": len(live),
            "exported": sum(1 for o in live if exported(o)),
            "entered": sum(1 for o in live if o.get("busy_entered_at")),
            "not_exported": not_exported, "waiting": waiting, "fix": fix}


def usual_items(orders, skip_codes=(), practice=False, top=4, min_orders=2):
    """What this party orders again and again (in at least `min_orders` of its
    orders), most often first, leaving out items already in the new order. Only a
    reminder for staff to ask "aur ye bhi chahiye?": nothing is added on its own."""
    real = [o for o in orders if _real(o, practice)]
    seen = {}
    for o in real:
        for ln in o["lines"]:
            if ln["code"] in skip_codes:
                continue
            r = seen.setdefault(ln["code"], {"code": ln["code"], "name": ln["name"], "unit": ln["unit"],
                                             "orders": set(), "last_qty": ln["qty"], "last_id": o["id"]})
            r["orders"].add(o["id"])
            if o["id"] > r["last_id"]:  # the newest order's qty and unit
                r.update(last_qty=ln["qty"], unit=ln["unit"], last_id=o["id"])
    rows = [{"code": r["code"], "name": r["name"], "unit": r["unit"], "orders": len(r["orders"]),
             "last_qty": r["last_qty"]} for r in seen.values() if len(r["orders"]) >= min_orders]
    rows.sort(key=lambda r: (-r["orders"], r["name"].lower()))
    return {"orders": len(real), "items": rows[:top]}
