"""Order draft, read-back and one-question-at-a-time dialog.

The server is stateless: the browser keeps the draft JSON and sends it back
with each spoken answer. Every function here is plain code (no LLM).
"""
import math
import re
import uuid

from .catalog import ITEMS_BY_CODE, PARTIES, PARTIES_BY_CODE, UNITS
from .matcher import choose_from, find_party, option_number, group_label, item_option, match_item, party_option
from .parser import date_spans, extract_rules, is_confirm, is_correction, is_leave_it, parse_date, quantities_in, stated_quantities, today
from .textnorm import norm, numbers_in, readable




MAX_LINES = 100  # more is a broken or hand-made draft, not a shop's order
MAX_QTY = 9999  # more than this is almost surely mis-heard ("das hazaar"?): ask again
TWO_PARTIES = "Do party ka naam aaya. Ek order ek party ka hota hai; doosri party ka order alag se karein."


def _fmt_qty(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def _short(name):
    """'Fortune Refined Oil 1L' -> 'Fortune Refined Oil' for speaking. A pack size goes;
    a fitting size stays ('Astral Elbow 3/4"'), or three elbows would sound the same."""
    words = [w for w in name.split()
             if not re.fullmatch(r"\(?\d+(\.\d+)?\s*(l|ml|ltr|litre|g|gm|gms|gram|kg|kgs)\)?", w, re.I)]
    return " ".join(words) or name


def make_line(raw):
    m = match_item(raw["item_text"])
    vals = list(dict.fromkeys(raw["qty_values"]))
    line = {
        "id": uuid.uuid4().hex[:8],
        "heard": raw["heard"],
        "item_text": raw["item_text"],
        "match": m["status"],
        "item": m["item"],
        "options": m["options"],
        "group": m["group"],
        "qty": vals[0] if len(vals) == 1 else None,
        "qty_alts": vals if len(vals) > 1 else [],
        "unit": raw["unit"] or (m["item"]["unit"] if m["item"] else None),
        "heard_unit": bool(raw["unit"]),
        "note": raw.get("note"),  # "agar sasta rate ..." -- shown on the line, never decided for the shop
    }
    left_out = raw.get("not_codes") or []
    if m["status"] == "choose" and left_out:  # "sabun dena, Lux mat dena": Lux is not a choice
        line["options"] = [o for o in m["options"] if o["code"] not in left_out]
        line["from_group"] = True
        if len(line["options"]) == 1:  # "tel chahiye, refined nahi": only mustard is left
            line["item"], line["match"], line["options"] = item_option(line["options"][0]["code"]), "ok", []
            line["unit"] = line["unit"] or line["item"]["unit"]
    elif m["status"] == "choose":
        line["from_group"] = True
    return _refresh_line(line)


def settle_generics(lines):
    """'Do carton sabun, ek Lux aur ek Lifebuoy' / 'powder chahiye, Surf nahi Tide': the generic
    line is the brands said right after it, not a line of its own (QA report, 12 Dec)."""
    out = list(lines)
    for ln in list(out):
        if not ln.get("from_group") or not ln.get("group") or ln not in out:
            continue
        k = out.index(ln)
        follow = []
        for nx in out[k + 1:]:
            if nx.get("from_group") or not nx["item"] or nx["match"] != "ok" or nx["item"].get("code") not in ITEMS_BY_CODE \
                    or ITEMS_BY_CODE[nx["item"]["code"]].get("group") != ln["group"]:
                break
            follow.append(nx)
        if not follow:
            continue
        out.remove(ln)
        if len(follow) == 1 and follow[0]["qty"] is None and not follow[0]["qty_alts"]:
            follow[0]["qty"], follow[0]["qty_alts"] = ln["qty"], list(ln["qty_alts"])
            if ln["heard_unit"] and not follow[0]["heard_unit"]:
                follow[0]["unit"], follow[0]["heard_unit"] = ln["unit"], True
            _refresh_line(follow[0])
        elif ln["heard_unit"]:
            for f in follow:
                if not f["heard_unit"]:
                    f["unit"], f["heard_unit"] = ln["unit"], True
    return out


def _too_big(line):
    return line["qty"] is not None and float(line["qty"]) > MAX_QTY


def _refresh_line(line):
    line["uncertain"] = line["match"] != "ok" or line["qty"] is None or _too_big(line)
    if line["item"] and not line["unit"]:
        line["unit"] = line["item"]["unit"]
    return line


def _merge_repeats(lines, merged=None):
    """On a call the shop repeats the order back ("10 carton Lux, theek hai").
    The same item with the same quantity and unit is one line, not two.
    Lines kept as one are added to `merged`, so a spoken order can say so."""
    out, seen = [], {}
    for ln in lines:
        key = (ln["item"]["code"], ln["qty"]) if ln["item"] and ln["qty"] is not None else None
        if key and key in seen and (ln["unit"] == seen[key] or not ln["heard_unit"]):
            if merged is not None and ln["item"]["name"] not in [m["item"]["name"] for m in merged]:
                merged.append(ln)
            continue  # same item + qty; a repeat without a unit ("6 Parle-G") counts too
        if key:
            seen[key] = ln["unit"]
        out.append(ln)
    return out


def build_draft(transcript: str, call: bool = False):
    data = extract_rules(transcript, call)
    draft = {
        "heard": readable(transcript),
        "party": {"status": data["party"]["status"], "party": data["party"]["party"],
                  "options": data["party"]["options"]},
        "delivery": data["delivery"],
        "lines": _merge_repeats(settle_generics(_drop_pack_sizes([make_line(r) for r in data["lines"]])), merged := []),
        "notice": None,
        "warning": TWO_PARTIES if data.get("two_parties") else None,
        "bad_date": None if data["delivery"] else next(
            (label for _, (day, label, _u) in date_spans(norm(transcript).split()) if day is None), None),
    }
    if not draft["lines"]:
        draft["notice"] = "unclear"
    finish(draft)
    if not draft["lines"] and data.get("left_out"):  # "10 carton Lux mat bhejna" and nothing else
        names = ", ".join(_short(ITEMS_BY_CODE[c]["name"]) for c in data["left_out"] if c in ITEMS_BY_CODE)
        draft["say"] = f"{names} nahi bhejna, samajh gaya. Order mein koi item nahi bacha. Kya bhejna hai, bolein."
        return draft
    if merged and not call:  # a call repeats things back; a spoken order said twice may mean double
        ln = merged[0]
        q = _num_text(ln["qty"])
        note = (f"{_short(ln['item']['name'])} {q} {ln['unit'] or ''} do baar suna, ek line rakhi. "
                f"{_num_text(ln['qty'] * 2)} chahiye to '{_short(ln['item']['name'])} {_num_text(ln['qty'] * 2)} kar do' bolein.")
        draft["repeat_note"] = " ".join(note.split())
        draft["say"] = f"{draft['repeat_note']} {draft['say']}"
    elif not call:  # "2 carton Lux aur 3 carton Lux": two lines kept, and said so (QA report 3, BUG-18)
        twice = [ln for ln in draft["lines"] if ln["item"] and ln["qty"] is not None and sum(
            1 for o in draft["lines"] if o["item"] and o["item"]["code"] == ln["item"]["code"]) > 1]
        if twice:
            name = _short(twice[0]["item"]["name"])
            same = [ln for ln in twice if ln["item"]["code"] == twice[0]["item"]["code"]]
            said = " aur ".join(f"{_num_text(ln['qty'])} {ln['unit'] or ''}".strip() for ln in same)
            total = _num_text(sum(ln["qty"] for ln in same))
            unit = same[0]["unit"] if all(ln["unit"] == same[0]["unit"] for ln in same) else ""
            note = (f"{name} do baar suna: {said}. Dono line rakhi, kul {total} {unit or ''}. "
                    f"Ek hi chahiye to us line par Hatao dabayein.")
            draft["repeat_note"] = " ".join(note.split())
            draft["say"] = f"{draft['repeat_note']} {draft['say']}"
    return draft


def _num_text(v):
    return str(int(v)) if float(v).is_integer() else str(v)


# ------------------------------------------------------------- questions
def next_question(d):
    p = d["party"]
    if p["status"] == "choose":
        names = " ya ".join(o["name"] for o in p["options"][:3])
        return {"type": "party", "line_id": None, "options": p["options"],
                "text": f"Kaun sa party? {names}?"}
    if p["status"] != "ok":
        return {"type": "party", "line_id": None, "options": [party_option(x["code"]) for x in PARTIES],
                "text": "Order kis party ka hai?"}
    for ln in d["lines"]:
        if ln["match"] == "choose":
            return {"type": "item", "line_id": ln["id"], "options": ln["options"],
                    "text": f"Kaun sa {group_label(ln['group'])} brand?"}
        if ln["match"] in ("unsure", "unknown", "missing"):
            names = ", ".join(_short(o["name"]) for o in ln["options"][:3])
            said = ln["item_text"] or "ye item"
            if not names:  # nothing close to suggest (or no item was said): ask for the name
                said = f"{_fmt_qty(ln['qty']) + ' ' if ln['qty'] is not None else ''}{ln['unit'] or ''}".strip()
                text = f"{said} kya? Item ka naam bolein." if said else "Kaun sa item? Item ka naam bolein."
                return {"type": "item", "line_id": ln["id"], "options": [], "text": text}
            if ln["match"] == "unknown" and ln["item_text"]:
                # nothing close: naming three far items ("Clinic Plus matlab Sugar, Lux Soap?") only
                # misleads (live test, 12 Dec); the name again, or the two buttons on the line
                return {"type": "item", "line_id": ln["id"], "options": [],
                        "text": f"'{said}' list mein nahi mila. Naam dobara bolein, "
                                "ya 'Naya item banao' / 'Kisi item se jodo' dabayein."}
            return {"type": "item", "line_id": ln["id"], "options": ln["options"][:3],
                    "text": f"Pakka nahi hoon. '{said}' matlab {names}?"}
    for ln in d["lines"]:
        if ln["qty_alts"]:
            alts = " ya ".join(_fmt_qty(v) for v in ln["qty_alts"])
            return {"type": "qty", "line_id": ln["id"], "options": [],
                    "text": f"{_short(ln['item']['name'])} {alts} {ln['unit'] or ''}? Kitna?".replace("  ", " ")}
        if ln["qty"] is None or ln["qty"] <= 0:
            return {"type": "qty", "line_id": ln["id"], "options": [],
                    "text": f"{_short(ln['item']['name'])} kitna chahiye?"}
        if _too_big(ln):
            return {"type": "qty", "line_id": ln["id"], "options": [],
                    "text": f"{_short(ln['item']['name'])} {_fmt_qty(ln['qty'])}? Ye bahut zyada hai. Sahi quantity bolein."}
        want = _bill_unit(ln)
        if want:  # "2 kilo Lux" when Lux is billed in cartons: Tally/Busy would leave the whole order out
            return {"type": "qty", "line_id": ln["id"], "options": [], "unit_to": want,
                    "text": f"{_short(ln['item']['name'])} {_fmt_qty(ln['qty'])} {ln['unit']} bola, par bill "
                            f"{want} mein banta hai. Kitne {want} likhun?"}
    if not d["delivery"]:
        gone = d.get("bad_date")  # "10 December" on the 12th: say why it is asked (QA report 4, bug 7)
        why = f"{gone.title()} wala din nikal gaya ya sahi nahi. " if gone else ""
        return {"type": "date", "line_id": None, "options": [], "text": f"{why}Delivery kab? Aaj, kal ya parso?"}
    return None


def _bill_unit(ln):
    """The item's own unit when the line was said in another one (QA report 3, BUG-03), else None."""
    want = ITEMS_BY_CODE.get((ln.get("item") or {}).get("code"), {}).get("unit")
    return want if want and ln.get("unit") and ln["unit"] != want else None


def readback(d):
    parts = []
    if d["party"]["status"] == "ok":
        parts.append(d["party"]["party"]["name"])
    for ln in d["lines"]:
        q = _fmt_qty(ln["qty"]) if ln["qty"] is not None else " ya ".join(map(_fmt_qty, ln["qty_alts"])) or "?"
        what = _short(ln["item"]["name"]) if ln["item"] else (group_label(ln["group"]) if ln["group"] else ln["item_text"] or "?")
        parts.append(f"{q} {ln['unit'] or ''} {what}".replace("  ", " ").strip())
    if d["delivery"]:
        parts.append(f"delivery {d['delivery']['label']}")
    return ", ".join(parts) + "." if parts else ""


def finish(d):
    if d.get("notice") == "unclear":
        d["question"] = None
        d["readback"] = ""
        d["say"] = "Awaaz saaf nahi aayi, dobara bolein."
        d["ready"] = False
        return d
    d["question"] = next_question(d)
    d["readback"] = readback(d)
    d["ready"] = d["question"] is None and bool(d["lines"])
    tail = d["question"]["text"] if d["question"] else "Sahi hai? Haan pakka bolein."
    warn = d.get("warning") if d["party"]["status"] != "ok" else None
    d["say"] = f"{warn + ' ' if warn else ''}{d['readback']} {tail}".strip()
    return d


# ---------------------------------------------------------------- answers
_PACK_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|gm|l|ltr|ml)\b", re.I)
_PACK_SAID = {"kg": r"(kg|kilo|kilos|kgs)", "g": r"(g|gm|gram|grams)", "gm": r"(g|gm|gram|grams)",
              "l": r"(l|ltr|litre|liter|litres)", "ltr": r"(l|ltr|litre|liter|litres)", "ml": r"(ml)"}


def _without_name(text, name):
    """An answer minus the item's own name and its pack size: "Fortune Refined Oil 1L" or
    "toor dal 30 kilo wala, 3 bag" keeps only "3 bag"."""
    out = re.sub(re.escape(name), " ", text, flags=re.I)
    for num, unit in _PACK_RE.findall(name):
        out = re.sub(rf"(?<![\d.]){re.escape(num)}\s*{_PACK_SAID[unit.lower()]}\b", " ", out, flags=re.I)
    return out


def _drop_pack_sizes(lines):
    """"2 carton Tide 1kg": the "1kg" right after Tide is its pack size, not a nameless "1 kg ?" line
    (QA report 4, bug 4)."""
    out = []
    for ln in lines:
        prev = out[-1] if out else None
        if prev and prev["item"] and not ln["item_text"] and ln["qty"] is not None and ln["unit"] \
                and not ln.get("qty_alts"):
            packs = _PACK_RE.findall(prev["item"]["name"])
            if any(float(num) == float(ln["qty"]) and re.fullmatch(_PACK_SAID[u.lower()], ln["unit"], re.I)
                   for num, u in packs):
                continue
        out.append(ln)
    return out


def _line(d, line_id):
    return next((l for l in d["lines"] if l["id"] == line_id), None)


def _set_qty(line, values):
    vals = list(dict.fromkeys(values))
    line["qty"], line["qty_alts"] = (vals[0], []) if len(vals) == 1 else (None, vals)
    _refresh_line(line)


def _named_line(d, text):
    """The order line an answer like "Fortune Refined Oil" (a name, no quantity) points at, or None."""
    said = extract_rules(text)["lines"]
    if len(said) != 1 or said[0]["qty_values"] or not said[0]["item_text"]:
        return None
    m = match_item(said[0]["item_text"])
    code = m["item"]["code"] if m["item"] else None
    hit = [l for l in d["lines"] if l["item"] and l["item"]["code"] == code] if code else []
    if not hit and m["group"]:
        hit = [l for l in d["lines"] if l["group"] == m["group"]]
    return hit[0] if len(hit) == 1 else None


def _apply_correction(d, text):
    """'nahi, aath carton' / 'nahi, lux 8 carton' changes only that one line."""
    nums = quantities_in(" ".join(norm(text).split()[1:]))  # "rehne do" is not 2
    rest = extract_rules(text)
    target = None
    named = [r for r in rest["lines"] if r["item_text"]]
    if named:
        m = match_item(named[0]["item_text"])
        code = m["item"]["code"] if m["item"] else None
        target = next((l for l in d["lines"] if l["item"] and l["item"]["code"] == code), None)
        if target is None and m["group"]:
            target = next((l for l in d["lines"] if l["group"] == m["group"]), None)
    if target is None and d.get("question") and d["question"].get("line_id"):
        target = _line(d, d["question"]["line_id"])
    if target is None and d.get("last_line_id"):
        target = _line(d, d["last_line_id"])
    if target is None and len(d["lines"]) == 1:
        target = d["lines"][0]
    if target is None:
        if nums:  # kept for the next answer, which names the item (QA report 4, bug 3)
            d["pending_qty"] = {"qty": nums[-1], "unit": rest["lines"][0]["unit"] if rest["lines"] else None}
        d["say"] = "Kis item ki quantity badalni hai? Item ka naam bolein."
        return d, False
    if nums:
        _set_qty(target, [nums[-1]])
        d["last_line_id"] = target["id"]
        if rest["lines"] and rest["lines"][0]["unit"]:
            target["unit"] = rest["lines"][0]["unit"]
        return d, True
    return d, False


_REMOVE_WORDS = {norm(w) for w in ["hata", "hatao", "hatado", "hatana", "remove", "delete", "cancel", "kainsal",
                                    "hatakar", "hatake", "hataiye"]}
# "X hatao aur Y add karo", "sabun hata kar Dettol laga do": Y takes X's place (QA report, 12 Dec)
_PUT_WORDS = {norm(w) for w in ["add", "laga", "lagao", "lagado", "jod", "jodo", "dalo", "daalo", "rakho", "likho",
                                "karo", "kar", "ke", "karke", "do", "dena", "dijiye", "aur", "uski", "jagah", "phir",
                                "fir", "usko", "use", "unko", "wala", "vala"]}
_REMOVE_PHRASES = [norm(p).split() for p in ["nahi chahiye", "nahin chahiye", "mat bhejo", "mat bhejna", "mat dena",
                                              "nikal do", "nikaal do", "kat do", "kaat do"]]
_SWAP_PHRASES = [(norm(p).split(), False) for p in ["ki jagah", "ke jagah", "ki jageh", "ke badle", "ki badle",
                                                     "ki bajaye", "ke bajaye", "ke bajay", "nahi", "nahin"]] + \
                [(norm("instead of").split(), True)]
_ADD_WORDS = {norm(w) for w in ["aur", "bhi", "add", "extra", "plus", "alag", "naya", "nayi", "ek aur"]}


def _code_of(words):
    from .parser import _clean_item
    words = _clean_item(words)
    m = match_item(" ".join(words)) if words else None
    return m["item"]["code"] if m and m["status"] == "ok" else None


def _find(toks, phrase):
    return next((i for i in range(len(toks) - len(phrase) + 1) if toks[i:i + len(phrase)] == phrase), None)


def _line_said(d, words):
    """The order's line that these words name: by item, or by its kind when only one line
    is of that kind ("jo sabun add kiya tha" = the one soap line)."""
    from .parser import _clean_item
    words = _clean_item(words)
    if not words:
        return None
    m = match_item(" ".join(words))
    if m["status"] == "ok":
        hits = [ln for ln in d["lines"] if ln["item"] and ln["item"]["code"] == m["item"]["code"]]
    elif m["status"] == "choose" and m["group"]:
        hits = [ln for ln in d["lines"] if ln["item"] and ITEMS_BY_CODE.get(ln["item"]["code"], {}).get("group") == m["group"]]
    else:
        return None
    return hits[0] if len(hits) == 1 else None


def _swap_line(ln, code):
    ln["item"], ln["match"], ln["options"] = item_option(code), "ok", []
    ln["group"] = ITEMS_BY_CODE[code].get("group")
    if not ln.get("heard_unit"):
        ln["unit"] = ITEMS_BY_CODE[code]["unit"]
    _refresh_line(ln)


def _replace_said(d, toks, text):
    """'Fortune tel hatao aur sarson ka tel add karo', 'jo sabun add kiya tha usko hata kar Dettol
    laga do': the old line becomes the new item, keeping its quantity unless a new one is said."""
    r = next((n for n, t in enumerate(toks) if t in _REMOVE_WORDS), None)
    if not r:
        return False
    new = [t for t in toks[r + 1:] if t not in _PUT_WORDS]
    if not new:
        return False
    line = _line_said(d, toks[:r])
    code = _code_of(new)
    if not line or not code or code == line["item"]["code"]:
        return False
    _swap_line(line, code)
    said = extract_rules(" ".join(toks[r + 1:]))["lines"]
    if len(said) == 1 and said[0]["qty_values"]:
        _set_qty(line, said[0]["qty_values"])
        if said[0]["unit"]:
            line["unit"] = said[0]["unit"]
    d["last_line_id"] = line["id"]
    return True


def _remove_said(d, toks, text):
    """'Surf hata do', 'Lux nahi chahiye', 'ek carton Parle-G hata do', 'ek litre ghee nahi chahiye,
    cancel kar do'. A quantity less than the line's, in its unit, takes that much off; otherwise
    the line goes."""
    rest, hit = list(toks), False
    for phrase in _REMOVE_PHRASES:
        k = _find(rest, phrase)
        if k is not None:
            del rest[k:k + len(phrase)]
            hit = True
    if any(t in _REMOVE_WORDS for t in rest):
        rest, hit = [t for t in rest if t not in _REMOVE_WORDS], True
    if not hit:
        return False
    said = extract_rules(" ".join(rest))["lines"]
    words = [t for t in rest if t not in ("do", "karo", "kar", "dijiye", "dena", "wala", "vala")]
    line = _line_said(d, said[0]["item_text"].split()) if len(said) == 1 and said[0]["item_text"] else None
    if line is None and not quantities_in(text):
        code = _code_of(words)
        line = next((ln for ln in d["lines"] if ln["item"] and ln["item"]["code"] == code), None) if code else None
    if line is None:
        return False
    q = said[0]["qty_values"] if len(said) == 1 else []
    unit = said[0]["unit"] if len(said) == 1 else None
    if len(q) == 1 and line["qty"] is not None and unit in (None, line["unit"]) and q[0] < float(line["qty"]):
        left = float(line["qty"]) - q[0]
        _set_qty(line, [int(left) if left.is_integer() else left])
        d["last_line_id"] = line["id"]
        return True
    d["lines"] = [ln for ln in d["lines"] if ln is not line]
    return True


_MORE = {norm(w) for w in ["badha", "badhao", "badhado", "badhaa", "badhaiye", "increase", "plus"]}
_LESS = {norm(w) for w in ["kam", "ghata", "ghatao", "ghatado", "ghataiye", "less", "minus"]}


def _more_or_less(d, toks):
    """'Lux 2 carton kam kar do', 'Tide 2 carton badha do', 'Lux 5 carton aur badha do': that line
    goes down or up by that much (a quantity and an item in the order must both be said)."""
    up, down = bool(_MORE & set(toks)), bool(_LESS & set(toks))
    if up == down:
        return False
    said = extract_rules(" ".join(t for t in toks if t not in _MORE | _LESS))["lines"]
    if len(said) != 1 or len(said[0]["qty_values"]) != 1 or not said[0]["item_text"]:
        return False
    line = _line_said(d, said[0]["item_text"].split())
    if line is None or line["qty"] is None or said[0]["unit"] not in (None, line["unit"]):
        return False
    new = float(line["qty"]) + (said[0]["qty_values"][0] if up else -said[0]["qty_values"][0])
    if new <= 0:
        d["lines"] = [ln for ln in d["lines"] if ln is not line]
    else:
        _set_qty(line, [int(new) if new.is_integer() else new])
        d["last_line_id"] = line["id"]
    return True


def _edit_by_name(d, text):
    """Hinglish edits that name the item: "Lux ki jagah Dettol", "Surf hata do",
    "Surf 8 kar do" / "sorry, 12 carton Lux". Returns True if the draft changed."""
    toks = norm(text).split()
    in_draft = {ln["item"]["code"] for ln in d["lines"] if ln["item"] and ln["match"] == "ok"}
    for phrase, reverse in _SWAP_PHRASES:
        k = _find(toks, phrase)
        if k is None or k == 0:
            continue
        old, new = toks[:k], toks[k + len(phrase):]
        if reverse:
            old, new = new, old
        a, b = _code_of(old), _code_of(new)
        # "Do Tide nahi, Surf Excel chahiye": the "do" is the old line's, not a new quantity
        if a in in_draft and b and b != a and not quantities_in(" ".join(new)):
            for ln in d["lines"]:
                if ln["item"] and ln["item"]["code"] == a:
                    _swap_line(ln, b)
                    d["last_line_id"] = ln["id"]
            return True
    if _more_or_less(d, toks) or _replace_said(d, toks, text) or _remove_said(d, toks, text):
        return True
    if _ADD_WORDS & set(toks):
        return False
    said = extract_rules(text)["lines"]
    if len(said) == 1 and said[0]["qty_values"]:
        code = match_item(said[0]["item_text"])["item"] if said[0]["item_text"] else None
        code = code["code"] if code and match_item(said[0]["item_text"])["status"] == "ok" else None
        targets = [ln for ln in d["lines"] if ln["item"] and ln["item"]["code"] == code]
        if code in in_draft and len(targets) == 1:
            _set_qty(targets[0], said[0]["qty_values"])
            if said[0]["unit"]:
                targets[0]["unit"] = said[0]["unit"]
            d["last_line_id"] = targets[0]["id"]
            return True
    return False


def _count(d, key):
    """Pilot numbers; drafts from an old browser tab have no stats."""
    if isinstance(d.get("stats"), dict):
        d["stats"][key] = d["stats"].get(key, 0) + 1


_READBACK_RE = re.compile(r"\b(pura|poora|pure|poore|sara|saara|puri|poori|sabhi)\s+(order|list|maal|saman|samaan)\b"
                         r"|\b(repeat|dohrao|dohraao|sunao|sunaiye|padho|padh ke)\b"
                         r"|\bkya\s+kya\b|\bphir\s+se\s+(batao|bolo)\b|\bdobara\s+(batao|bolo)\b")


def asks_readback(text):
    """'Pura order repeat karke batao', 'kya kya hai', 'order sunao': read the whole order out."""
    return bool(_READBACK_RE.search(norm(text)))


def _tail(d):
    return d["question"]["text"] if d["question"] else "Sahi hai? Haan pakka bolein."


def _qty_words(ln):
    q = _fmt_qty(ln["qty"]) if ln["qty"] is not None else " ya ".join(map(_fmt_qty, ln["qty_alts"]))
    return f"{q} {ln['unit'] or ''}".strip() if q else ""


def _line_name(ln):
    return _short(ln["item"]["name"]) if ln["item"] else (group_label(ln["group"]) if ln["group"] else ln["item_text"] or "item")


def _snapshot(d):
    return {"lines": [dict(ln) for ln in d["lines"]], "party": (d["party"].get("party") or {}).get("code"),
            "delivery": (d.get("delivery") or {}).get("date")}


def change_note(before, d):
    """Only what this answer changed: "Lux Soap ab 3 carton.", "Fortune Refined Oil hata diya.",
    "Jod diya: 5 kg Sugar." The whole order is read out only when asked (QA report, 12 Dec:
    reading every line after every answer was too much)."""
    old = {ln["id"]: ln for ln in before["lines"]}
    now = {ln["id"]: ln for ln in d["lines"]}
    parts, added = [], []
    gone = [_line_name(ln) for i, ln in old.items() if i not in now]
    if gone:
        parts.append(f"{', '.join(gone)} hata diya.")
    for i, ln in now.items():
        was = old.get(i)
        if was is None:
            q = _qty_words(ln)
            added.append(f"{q + ' ' if q else ''}{_line_name(ln)}")
            continue
        same_item = (was["item"] or {}).get("code") == (ln["item"] or {}).get("code")
        if not same_item and was["item"] and ln["item"]:
            parts.append(f"{_line_name(was)} ki jagah {_line_name(ln)}, {_qty_words(ln)}.")
        elif not same_item and ln["item"]:  # a brand picked for "sabun": "Lux Soap, 10 carton."
            q = _qty_words(ln)
            parts.append(f"{_line_name(ln)}{', ' + q if q else ''}.")
        elif not same_item or (was["qty"], was["qty_alts"], was["unit"]) != (ln["qty"], ln["qty_alts"], ln["unit"]):
            q = _qty_words(ln)
            parts.append(f"{_line_name(ln)}{' ab ' + q if q else ''}.")
    if added:
        parts.append(f"Jod diya: {', '.join(added)}.")
    party = (d["party"].get("party") or {})
    if party.get("code") and party.get("code") != before["party"]:
        parts.append(f"Party {party['name']}.")
    if d.get("delivery") and d["delivery"].get("date") != before["delivery"]:
        parts.append(f"Delivery {d['delivery']['label']}.")
    return " ".join(parts)


def answer(d, text: str):
    """Apply one spoken answer to the draft. Returns (draft, action).

    action: "confirm" (save now), "updated", or "repeat" (didn't understand).
    The draft's "say" tells only what changed, then the next question.
    """
    before = _snapshot(d)
    d, action = _answer(d, text)
    if action == "updated" and d.get("notice") != "unclear" and not d["say"].startswith("Saari lines"):
        note = change_note(before, d)
        warn = d.get("warning") if d["party"]["status"] != "ok" else None
        d["say"] = " ".join(x for x in [warn, note or "Theek hai.", _tail(d)] if x)
    return d, action


def _answer(d, text: str):
    text = readable(text or "").strip()
    d["notice"] = None
    pending = d.pop("pending_qty", None)  # a quantity said before "Kis item...?", good for one answer only
    if pending and text:
        target = _named_line(d, text)
        if target is not None:
            _set_qty(target, [pending["qty"]])
            if pending.get("unit"):
                target["unit"] = pending["unit"]
            d["last_line_id"] = target["id"]
            _count(d, "corrections")
            return finish(d), "updated"
    if not text:
        d["say"] = "Awaaz saaf nahi aayi, dobara bolein."
        return d, "repeat"
    if asks_readback(text) and not extract_rules(text)["lines"]:  # "pura order repeat karke batao"
        finish(d)
        return d, "repeat"
    if is_leave_it(text):  # "nahi, rehne do": change nothing
        if _remove_said(d, norm(text).split(), text):  # "ek litre ghee nahi chahiye, cancel kar do"
            _count(d, "corrections")
            if not d["lines"]:
                d["say"] = "Saari lines hat gayi. Order dobara bolein."
            return finish(d), "updated"
        finish(d)
        d["say"] = f"Theek hai, kuch nahi badla. {_tail(d)}"
        return d, "repeat"
    if is_confirm(text) and not is_correction(text):
        finish(d)
        if d["ready"]:
            return d, "confirm"
        d["say"] = f"Pehle ye batayein: {d['question']['text']}"
        return d, "repeat"
    if _edit_by_name(d, text):  # "Surf 8 kar do", "Surf hata do", "Lux ki jagah Dettol"
        _count(d, "corrections")
        if not d["lines"]:
            d["say"] = "Saari lines hat gayi. Order dobara bolein."
        return finish(d), "updated"
    toks = norm(text).split()
    said_lines = extract_rules(text)["lines"]
    when = parse_date(text)
    if when and not said_lines and ("delivery" in toks or len(toks) <= 4) and when != d.get("delivery"):
        d["delivery"] = when  # "delivery aaj kar do", "parso subah"
        _count(d, "corrections")
        return finish(d), "updated"
    if not said_lines and not when and len(toks) <= 6 and not (d.get("question") or {}).get("type") in ("party", "item"):
        res, _ = find_party(text)  # "party Gupta hai", "Gupta ji ka order hai"
        if res["status"] == "ok" and res["party"]["code"] != (d["party"].get("party") or {}).get("code"):
            d["party"] = {"status": "ok", "party": res["party"], "options": []}
            _count(d, "corrections")
            return finish(d), "updated"
    if is_correction(text) and parse_date(text) and not quantities_in(" ".join(norm(text).split()[1:])):
        d["delivery"] = parse_date(text)  # "nahi, parso": only the day changes
        _count(d, "corrections")
        return finish(d), "updated"
    if is_correction(text):
        d, ok = _apply_correction(d, text)
        if ok:
            _count(d, "corrections")
            return finish(d), "updated"
        if d["say"].startswith("Kis item"):
            return d, "repeat"

    q = d.get("question") or next_question(d)
    handled = False
    if q and q["type"] == "item":
        line = _line(d, q["line_id"])
        pick = choose_from(text, q["options"], "item")
        if pick is None:
            m = match_item(text)
            if m["status"] == "ok":
                pick = m["item"]
                if line and line.get("group") and ITEMS_BY_CODE.get(pick["code"], {}).get("group") != line["group"]:
                    pick = None  # "Kaun sa soap?" answered "do kilo moong dal": a new line, the soap stays asked
        if pick and pick["code"] not in ITEMS_BY_CODE:  # the item list changed while this order was open
            pick = None
        if pick and line:
            if line["match"] in ("unsure", "unknown") and line.get("item_text"):
                line["learn"] = line["item_text"]  # learned only if the order is then confirmed and saved
            line["item"], line["match"], line["options"] = item_option(pick["code"]), "ok", []
            line["unit"] = line["unit"] or ITEMS_BY_CODE[pick["code"]]["unit"]
            # "1" = first option; a tapped "Toor Dal 30kg" is the item, never 30 bag (QA report 3, BUG-01)
            nums = [] if option_number(text) is not None else stated_quantities(_without_name(text, pick["name"]))
            if nums:  # "Lux, 12 carton"
                _set_qty(line, nums)
            _refresh_line(line)
            d["last_line_id"] = line["id"]
            handled = True
    elif q and q["type"] == "qty":
        nums = numbers_in(text)
        line = _line(d, q["line_id"])
        other = [r for r in extract_rules(text)["lines"] if r["item_text"]
                 and match_item(r["item_text"])["status"] in ("ok", "choose")
                 and (match_item(r["item_text"]).get("item") or {}).get("code") != ((line or {}).get("item") or {}).get("code")]
        if other:  # "Lux kitna?" answered "do kilo moong dal": a new line, never 2 Lux
            nums = []
        if nums and line:
            if _bill_unit(line) and not line["qty_alts"]:  # "Kitne carton likhun?" "3": 3 carton
                line["unit"] = _bill_unit(line)
            _set_qty(line, nums if len(set(nums)) > 1 else [nums[0]])
            d["last_line_id"] = line["id"]
            handled = True
    elif q and q["type"] == "party":
        pick = choose_from(text, q["options"], "party")
        if pick is None:
            res, _ = find_party(text)
            pick = res["party"] if res["status"] == "ok" else None
            if res["status"] == "choose":
                d["party"] = {"status": "choose", "party": None, "options": res["options"]}
                return finish(d), "updated"
        if pick and pick["code"] in PARTIES_BY_CODE:
            d["party"] = {"status": "ok", "party": pick, "options": []}
            handled = True
    elif q and q["type"] == "date":
        dt = parse_date(text)
        if dt:
            d["delivery"] = dt
            handled = True

    # extra items said in the answer ("aur 5 bori cheeni") are added as new lines
    if not handled:
        extra = extract_rules(text)
        new = settle_generics([make_line(r) for r in extra["lines"]])
        have = {ln["item"]["code"] for ln in d["lines"] if ln["item"]}
        known = [ln for ln in new if ln["item"] and ln["item"]["code"] in have and ln["qty"] is None and not ln["qty_alts"]]
        new = [ln for ln in new if ln not in known]  # "Fortune" again, no quantity: already in the order
        if new and all(not ln["item_text"] for ln in new) and not q and d["lines"]:
            target = _line(d, d.get("last_line_id")) or (d["lines"][0] if len(d["lines"]) == 1 else None)
            if target and len(new) == 1 and new[0]["qty"] is not None and target["qty"] is not None \
                    and (_ADD_WORDS & set(norm(text).split())) and new[0]["unit"] in (None, target["unit"]):
                total = float(target["qty"]) + float(new[0]["qty"])  # "2 carton aur": to the line just changed
                _set_qty(target, [int(total) if total.is_integer() else total])
                _count(d, "corrections")
                return finish(d), "updated"
            if len(new) == 1 and new[0]["qty"] is not None:  # "aath carton": the next answer names the item
                d["pending_qty"] = {"qty": new[0]["qty"], "unit": new[0]["unit"]}
            finish(d)
            d["say"] = f"Kis item ki quantity hai? Item ka naam bolein. {_tail(d)}"
            return d, "repeat"
        if new:
            d["lines"].extend(new)
            handled = True
        elif known and not extra["delivery"]:
            finish(d)
            d["say"] = f"{_line_name(known[0])} pehle se order mein hai. {_tail(d)}"
            return d, "repeat"
        past = bool(d["delivery"]) and str(d["delivery"].get("date", "")) < today().isoformat()
        if extra["delivery"] and (not d["delivery"] or past):  # a passed date (order waited offline) can be said again
            d["delivery"], handled = extra["delivery"], True
    if handled:
        _count(d, "questions")  # every answer that changed the order
    if not handled:
        finish(d)
        d["say"] = f"Samjha nahi. {d['question']['text'] if d['question'] else 'Haan pakka bolein.'}"
        return d, "repeat"
    return finish(d), "updated"


def draft_from_order(o):
    """A saved order back as a draft, to correct by voice ("nahi, aath carton",
    "aur 2 bori cheeni") and save again under the same number."""
    from datetime import date
    lines = []
    for ln in o["lines"]:
        known = ln["code"] in ITEMS_BY_CODE
        m = None if known else match_item(ln["name"])
        lines.append(_refresh_line({
            "id": uuid.uuid4().hex[:8], "heard": "", "item_text": ln["name"],
            "match": "ok" if known else m["status"], "item": item_option(ln["code"]) if known else m["item"],
            "options": [] if known else m["options"], "group": ITEMS_BY_CODE[ln["code"]].get("group") if known else m["group"],
            "qty": ln["qty"], "qty_alts": [], "unit": ln["unit"], "heard_unit": True, "note": None}))
    party_ok = o["party_code"] in PARTIES_BY_CODE
    when = date.fromisoformat(o["delivery_date"])
    label = {0: "aaj", 1: "kal", 2: "parso"}.get((when - today()).days, o["delivery_date"])
    d = {"heard": o.get("heard_text") or "", "lines": lines, "notice": None, "warning": None,
         "party": {"status": "ok", "party": party_option(o["party_code"]), "options": []} if party_ok
         else {"status": "missing", "party": None, "options": []},
         "delivery": {"date": o["delivery_date"], "label": label, "heard": ""},
         "edit_of": o["id"], "draft_id": uuid.uuid4().hex}
    return finish(d)


def link_line(d, line_id, code):
    """Staff tapped "Kisi item se jodo" (or made a new item) for this line.
    Only a person links a line; the app never does it on its own."""
    line = _line(d, line_id)
    if line is None:
        raise KeyError("line")
    if code not in ITEMS_BY_CODE:
        raise KeyError("code")
    line["item"], line["match"], line["options"], line["group"] = item_option(code), "ok", [], ITEMS_BY_CODE[code].get("group")
    line["unit"] = line["unit"] if line.get("heard_unit") and line.get("unit") else ITEMS_BY_CODE[code]["unit"]
    _refresh_line(line)
    d["last_line_id"] = line["id"]
    _count(d, "questions")
    return finish(d)


def remove_line(d, line_id):
    """Staff tapped "Hatao": a line the app got wrong (talk, a repeat) is dropped."""
    if _line(d, line_id) is None:
        raise KeyError("line")
    d["lines"] = [ln for ln in d["lines"] if ln["id"] != line_id]
    if d.get("question") and d["question"].get("line_id") == line_id:
        d["question"] = None
    _count(d, "corrections")
    if not d["lines"]:
        d["say"] = "Saari lines hat gayi. Order dobara bolein."
    return finish(d)


def _qty(v):
    """A real, finite quantity, or None. NaN once saved broke every order list."""
    if isinstance(v, bool):
        return None
    try:
        q = float(v)
    except (TypeError, ValueError):
        return None
    return q if math.isfinite(q) else None


def validate_for_save(d):
    """Server-side check before saving. Returns error text or None.
    The browser holds the draft, so nothing in it is trusted: codes must be on
    the lists, units known, quantities sane, the date real and near."""
    try:
        return _validate(d)
    except (KeyError, TypeError, AttributeError, ValueError):  # a broken draft: refuse it, never a 500
        return "Order theek se nahi aaya. Dobara bolein."


def _validate(d):
    if not isinstance(d, dict) or not isinstance(d.get("lines"), list):
        return "Order theek se nahi aaya. Dobara bolein."
    if d.get("party", {}).get("status") != "ok":
        return "Party not confirmed"
    if (d["party"].get("party") or {}).get("code") not in PARTIES_BY_CODE:
        return "Unknown party"
    if not d.get("lines"):
        return "No items"
    if len(d["lines"]) > MAX_LINES:
        return f"Ek order mein {MAX_LINES} items tak"
    if d.get("edit_of") is not None and (isinstance(d["edit_of"], bool) or not isinstance(d["edit_of"], int)
                                         or not 1 <= d["edit_of"] <= 10 ** 9):
        return "Order theek se nahi aaya. Dobara bolein."
    for ln in d["lines"]:
        if not ln.get("item") or ln.get("match") != "ok":
            return f"Item not confirmed: {ln.get('item_text')}"
        q = _qty(ln.get("qty"))
        if q is None or ln.get("qty_alts") or q < 0.01:
            return f"Quantity not confirmed: {ln['item'].get('name')}"
        if ln["item"].get("code") not in ITEMS_BY_CODE:
            return "Unknown item code"
        if q > MAX_QTY:
            return f"Quantity too large: {ln['item']['name']}"
        if ln.get("unit") not in UNITS:
            return f"Unknown unit: {ln.get('unit')}"
    if not d.get("delivery"):
        return "Delivery date missing"
    try:
        from datetime import date
        when = date.fromisoformat(str(d["delivery"].get("date")))
    except (TypeError, ValueError):
        return "Delivery date not valid"
    days = (when - today()).days
    if days > 60:
        return "Delivery date bahut aage hai (60 din tak)"
    if days < -1 and d.get("edit_of") is None:  # a late order being edited keeps its date
        return "Delivery date pichhli hai. Nayi date bolein (aaj, kal, parso)"
    return None
