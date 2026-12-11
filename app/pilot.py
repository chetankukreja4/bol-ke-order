"""Pilot numbers: what each order cost the shop in time, questions and corrections."""
from datetime import datetime, timedelta

from .parser import IST, today

SOURCES = ("mic", "upload", "transcript", "typed", "repeat")


MAX_ELAPSED = 1800  # 30 min: anything longer is a tab left open, not order time


def new_stats(source, draft, test=False, elapsed=None, carry=None):
    """Stats that travel inside the draft until the order is saved.
    `elapsed` = seconds the browser says passed since staff started the order
    (pressed the mic, picked a recording, opened paste/type), so the clock
    covers speaking and transcription too, not only the checking."""
    try:
        back = min(max(float(elapsed or 0), 0), MAX_ELAPSED)
    except (TypeError, ValueError):
        back = 0
    uncertain = sum(1 for ln in draft["lines"] if ln.get("uncertain"))
    if draft["party"]["status"] != "ok":
        uncertain += 1
    if isinstance(carry, dict) and carry.get("started_at"):
        # "Back" and Samjho again: still the same order, so keep its clock and counts
        try:
            started = datetime.fromisoformat(str(carry["started_at"]))
            if 0 <= (datetime.now(IST) - started).total_seconds() <= MAX_ELAPSED:
                fresh = new_stats(source, draft, test)
                fresh.update(started_at=str(carry["started_at"]), questions=int(carry.get("questions") or 0),
                             corrections=int(carry.get("corrections") or 0))
                if carry.get("source") in SOURCES:
                    fresh["source"] = carry["source"]
                return fresh
        except (TypeError, ValueError):
            pass
    return {
        "started_at": (datetime.now(IST) - timedelta(seconds=back)).isoformat(timespec="seconds"),
        "source": source if source in SOURCES else "typed",
        "questions": 0,
        "corrections": 0,
        "uncertain_start": uncertain,
        "lines": len(draft["lines"]),
        "test": bool(test),
    }


def clean_stats(stats, draft):
    """The stats as the browser sent them back on save, checked (security report P-02): counts
    are whole numbers 0-500, the start is a real time in the last 2 hours, the source is known.
    Anything else is replaced, so the pilot numbers cannot be pushed around by a hand-made draft."""
    if not isinstance(stats, dict):
        return None  # an old draft without stats: saved without time, as before
    s = stats
    fresh = new_stats("typed", draft, bool(s.get("test")))
    out = dict(fresh)
    out.pop("started_at")  # no believable start: no time for this order, rather than a made-up one
    try:
        started = datetime.fromisoformat(str(s.get("started_at")))
        if started.tzinfo and 0 <= (datetime.now(IST) - started).total_seconds() <= 4 * MAX_ELAPSED:
            out["started_at"] = started.isoformat(timespec="seconds")
    except (TypeError, ValueError):
        pass
    if s.get("source") in SOURCES:
        out["source"] = s["source"]
    for k in ("questions", "corrections", "uncertain_start"):
        try:
            v = s.get(k, fresh[k])
            out[k] = min(max(int(v), 0), 500) if not isinstance(v, bool) else fresh[k]
        except (TypeError, ValueError):
            pass
    for k, v in s.items():  # anything else the app itself adds (right, wrong_reason...) as it was
        if k not in fresh and (isinstance(v, (bool, int, float)) or (isinstance(v, str) and len(v) <= 40)):
            out[k] = v
    return out


WRONG_REASONS = ("item", "qty", "party", "missing", "other")
CSV_HEADER = ["id", "created_at", "party", "lines", "source", "test", "seconds_to_confirm",
              "questions", "corrections", "uncertain_start", "wrong_reason"]


def _median(vals):
    vals = sorted(vals)
    if not vals:
        return None
    mid = len(vals) // 2
    return round(vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2, 1)


def _pct(part, whole):
    return round(100 * part / whole) if whole else None


def _is_test(o):
    return bool((o.get("stats") or {}).get("test"))


def summary(orders, baseline):
    """The numbers for the deck. Practice orders are left out of everything."""
    real = [o for o in orders if not _is_test(o) and o.get("status") != "cancelled"]
    with_stats = [o for o in real if o.get("stats")]
    times = [o["seconds_to_confirm"] for o in real if o.get("seconds_to_confirm") is not None]
    by_source, wrong = {}, {}
    for o in with_stats:
        src = o["stats"].get("source", "typed")
        by_source[src] = by_source.get(src, 0) + 1
    for o in real:
        if o.get("wrong_reason"):
            wrong[o["wrong_reason"]] = wrong.get(o["wrong_reason"], 0) + 1
    day = today().isoformat()
    corrections = sum(o["stats"].get("corrections", 0) for o in with_stats)
    return {
        "orders": len(real),
        "today": sum(1 for o in real if str(o.get("created_at", "")).startswith(day)),
        "median_seconds": _median(times),
        "avg_seconds": round(sum(times) / len(times), 1) if times else None,
        "pct_no_questions": _pct(sum(1 for o in with_stats if not o["stats"].get("questions")), len(with_stats)),
        "pct_right_after_save": _pct(sum(1 for o in real if not o.get("wrong_reason")), len(real)),
        # the counts behind each % (a % alone hides how few orders it is)
        "n_no_questions": sum(1 for o in with_stats if not o["stats"].get("questions")),
        "n_with_stats": len(with_stats),
        "n_not_reported_wrong": sum(1 for o in real if not o.get("wrong_reason")),
        "n_timed": len(times),
        "corrections_per_order": round(corrections / len(with_stats), 2) if with_stats else None,
        "by_source": by_source,
        "wrong_by_reason": wrong,
        "baseline_median": _median(baseline),
        "baseline_count": len(baseline),
    }


def csv_rows(orders):
    rows = [CSV_HEADER]
    for o in orders:
        if o.get("status") == "cancelled":
            continue
        st = o.get("stats") or {}
        rows.append([o["id"], o["created_at"], o["party"], len(o["lines"]), st.get("source", ""),
                     bool(st.get("test")), o.get("seconds_to_confirm"), st.get("questions", ""),
                     st.get("corrections", ""), st.get("uncertain_start", ""), o.get("wrong_reason") or ""])
    return rows
