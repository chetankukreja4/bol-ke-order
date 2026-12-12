"""Bol-ke-Order API + static frontend."""
import asyncio
import copy
import csv
from datetime import date
import hashlib
import hmac
import secrets
import ipaddress
import time
import io
import json
import math
import os
import re
import tempfile
import uuid


def _load_dotenv(path=os.path.join(os.path.dirname(__file__), "..", ".env")):
    """Read KEY=value lines from .env for local runs (real env vars win)."""
    if os.getenv("BKO_NO_DOTENV"):
        return
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    if v.strip():
                        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


_load_dotenv()

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile  # noqa: E402
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

from . import ask, db, stt
from . import catalog
from .catalog import CATALOG, GROUP_LABEL, GROUP_WORDS, PARTIES, UNITS
from .dialog import answer, build_draft, draft_from_order, finish, link_line, remove_line, validate_for_save
from .parser import dispatch_parts, is_cancel, is_confirm, parse_date, parse_dispatch, split_joined_number, without_price_talk
from .transcript import clean_transcript, looks_like_transcript
from .samples import TEST_PHRASES
from . import busy, importer, pilot, reports, tally, tts

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
MAX_UPLOAD = 30 * 1024 * 1024
ALLOWED = (".m4a", ".ogg", ".oga", ".opus", ".mp3", ".wav", ".webm", ".aac", ".mp4")

# no public API docs: they map every route for anyone (security report M-03)
app = FastAPI(title="Bol-ke-Order", docs_url=None, redoc_url=None, openapi_url=None)
PIN_COOKIE = "bko_pin"


LOGIN_TRIES = 5          # wrong PINs allowed per address...
LOGIN_WINDOW = 10 * 60   # ...in this many seconds; then wait for the window to pass
_login_fails = {}


def reset_login_limits():
    _login_fails.clear()


def _pin_hash(pin):
    return hashlib.sha256(f"bko:{pin}".encode()).hexdigest()


SESSION_DAYS = 30
_secret_cache = []


def _secret():
    """A random server secret kept in the database: the login cookie is signed with it, so the
    cookie never gives away the PIN (security report H-01). A new secret signs every phone out."""
    if not _secret_cache:
        s = db.get_meta("session_secret")
        if not s:
            s = secrets.token_hex(32)
            db.set_meta("session_secret", s)
        _secret_cache.append(s)
    return _secret_cache[0]


def new_secret():
    _secret_cache.clear()
    db.set_meta("session_secret", secrets.token_hex(32))


def _session(pin, issued=None):
    issued = int(time.time()) if issued is None else int(issued)
    mac = hmac.new(_secret().encode(), f"{pin}|{issued}".encode(), hashlib.sha256).hexdigest()
    return f"{issued}.{mac}"


def _session_ok(cookie, pin):
    try:
        issued = int(str(cookie).split(".", 1)[0])
    except ValueError:
        return False
    if not 0 <= time.time() - issued <= SESSION_DAYS * 86400:
        return False
    return _same(cookie, _session(pin, issued))


def _same(a, b):
    """Constant-time compare that never raises on non-ASCII text."""
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


@app.middleware("http")
async def shop_pin(request, call_next):
    """Optional lock for a deployed app: set BKO_PIN and every /api call needs it.
    Without BKO_PIN the app stays open (it must start with no keys)."""
    pin = os.getenv("BKO_PIN", "").strip()
    path = request.url.path
    if pin and path.startswith("/api/") and path not in ("/api/login", "/api/session"):
        if not _session_ok(request.cookies.get(PIN_COOKIE, ""), pin):
            return JSONResponse({"detail": "PIN chahiye", "error": "pin"}, status_code=401)
    resp = await call_next(request)
    # browser safety headers (security report M-02); a content policy needs the inline script moved first
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
    if request.url.scheme == "https":
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return resp


@app.exception_handler(RequestValidationError)
async def _bad_request(request, exc):
    """A short answer, never the request echoed back (security report I-02)."""
    return JSONResponse({"detail": "Request theek nahi hai", "error": "invalid"}, status_code=422)


@app.exception_handler(OverflowError)
async def _too_big(request, exc):
    """A number too big for the database (/api/orders/99999999999999999999): not a 500."""
    return JSONResponse({"detail": "Number bahut bada hai", "error": "invalid"}, status_code=400)


_paid_calls = {}
PAID_LIMITS = {"speak": 60, "transcribe": 15}  # per phone per minute (security report M-06)


def _paid_ok(request, kind):
    """Sarvam costs money per call: one phone (or a copied cookie) cannot loop it."""
    now = time.monotonic()
    key = (kind, _client(request))
    recent = [t for t in _paid_calls.get(key, []) if now - t < 60]
    if len(_paid_calls) > 5000:
        _paid_calls.clear()
    if len(recent) >= PAID_LIMITS[kind]:
        _paid_calls[key] = recent
        return False
    _paid_calls[key] = recent + [now]
    return True


def _client(request):
    """The phone's own address. Behind a host's proxy (Render) every phone comes from
    the proxy's address, so 5 wrong PINs on one phone would lock out the whole shop;
    the proxy puts the real address first in X-Forwarded-For."""
    peer = request.client.host if request.client else "?"
    try:
        behind_proxy = ipaddress.ip_address(peer).is_private  # the host's own proxy, not a phone
    except ValueError:
        behind_proxy = False
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip() if behind_proxy else ""
    return fwd or peer


class PinIn(BaseModel):
    pin: str = Field(max_length=64)


@app.get("/api/session")
def session(request: Request):
    """Open to all: does this shop use a PIN, and is this phone already in? The page asks this
    first, so a locked app shows the PIN screen without a 401 in the browser console (12 Dec)."""
    pin = os.getenv("BKO_PIN", "").strip()
    return {"pin": bool(pin), "ok": not pin or _session_ok(request.cookies.get(PIN_COOKIE, ""), pin)}


@app.post("/api/login")
def login(body: PinIn, request: Request):
    pin = os.getenv("BKO_PIN", "").strip()
    who = _client(request)
    now = time.monotonic()
    for k in [k for k, ts in _login_fails.items() if not ts or now - ts[-1] >= LOGIN_WINDOW]:
        _login_fails.pop(k, None)  # old entries go, so the table never grows without end
    recent = [t for t in _login_fails.get(who, []) if now - t < LOGIN_WINDOW]
    _login_fails[who] = recent
    if pin and len(recent) >= LOGIN_TRIES:  # the phone shows the time left (QA report 3, BUG-09)
        wait = max(1, math.ceil(LOGIN_WINDOW - (now - recent[-LOGIN_TRIES])))
        raise HTTPException(429, f"Bahut galat PIN. {math.ceil(wait / 60)} minute baad try karein",
                            headers={"Retry-After": str(wait)})
    if pin and not _same(body.pin.strip(), pin):
        recent.append(now)
        raise HTTPException(401, "PIN galat hai")
    resp = JSONResponse({"ok": True})
    if pin:
        resp.set_cookie(PIN_COOKIE, _session(pin), httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", max_age=SESSION_DAYS * 86400)
    return resp


class LogoutIn(BaseModel):
    all: bool = False


@app.post("/api/logout")
def logout(body: LogoutIn | None = None):
    """Sign this phone out; all=true signs every phone out (a lost phone, staff left)."""
    if body and body.all:
        new_secret()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(PIN_COOKIE)
    return resp
catalog.replace_items(db.list_items())  # the shop's own item list from SQLite
catalog.replace_parties(db.list_parties())  # and its parties


class DispatchTextIn(BaseModel):
    text: str
    order_ids: list[int] = Field(default=[], max_length=20)  # the orders being discussed, from the previous turn
    mode: str | None = None
    qtys: list[float | int | None] | None = None  # part of one order, from the previous turn


class TextIn(BaseModel):
    text: str
    kind: str | None = None  # "transcript" = pasted call transcript
    source: str | None = None  # mic | upload | transcript | typed (pilot numbers)
    test: bool = False  # practice order: left out of the pilot numbers
    elapsed: float | None = None  # seconds since staff started this order (mic / upload / paste)
    carry: dict | None = None  # stats of the same order before "Back" (keeps its clock and counts)


class AnswerIn(BaseModel):
    draft: dict
    text: str


class DraftIn(BaseModel):
    draft: dict


class DispatchIn(BaseModel):
    mode: str
    qtys: list[float | int | None] | None = None  # part of the order: how much of each line goes now


class ItemIn(BaseModel):
    code: str
    name: str
    unit: str
    group: str | None = None
    aliases: list[str] = []


@app.get("/api/config")
def config():
    return {
        "server_stt": stt.stt_available(),
        "server_tts": tts.available(),  # Sarvam "ritu" (key set) or local Piper; otherwise the browser speaks
        "demo": os.getenv("BKO_DEMO") == "1",
        "pin": bool(os.getenv("BKO_PIN", "").strip()),  # the 🔒 lock button shows only then
        "today": __import__("app.parser", fromlist=["today"]).today().isoformat(),
        "stt_message": None if stt.stt_available() else "Speech key not set (SARVAM_API_KEY). Live mic uses the browser; uploads are off.",
        "catalog": CATALOG, "parties": PARTIES, "test_phrases": TEST_PHRASES,
        "units": list(UNITS), "groups": [{"key": g, "label": GROUP_LABEL.get(g, g), "words": w}
                                          for g, w in GROUP_WORDS.items()],
    }


@app.post("/api/transcribe")
async def transcribe(request: Request, file: UploadFile = File(...)):
    if not _paid_ok(request, "transcribe"):
        raise HTTPException(429, "Bahut zyada recording ek saath. Ek minute baad try karein.")
    name = (file.filename or "audio").lower()
    if not name.endswith(ALLOWED):
        raise HTTPException(400, "Use m4a, ogg, mp3, wav or webm audio")
    data = await file.read(MAX_UPLOAD + 1)  # never more than the limit in memory
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large")
    if not data:
        raise HTTPException(400, "Empty file")
    suffix = os.path.splitext(name)[1] or ".audio"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        result = await stt.transcribe_file(path)
    except stt.KeyNotSet as e:
        return JSONResponse({"error": "key_not_set", "message": str(e)}, status_code=503)
    except stt.NoCredits as e:  # the phone switches to its own recogniser and says so
        print("WARNING: Sarvam speech-to-text: no credits (402)", flush=True)
        return JSONResponse({"error": "no_credits", "message": str(e)}, status_code=503)
    except stt.BadAudio as e:  # not audio, or too short: sending it again will not help
        return JSONResponse({"error": "bad_audio", "message": str(e)}, status_code=422)
    except stt.AudioError as e:
        return JSONResponse({"error": "audio", "message": str(e)}, status_code=502)
    finally:
        os.unlink(path)
    result["unclear"] = len(result["transcript"].split()) < 2
    return result


# ------------------------------------------------------------------- items
def _clean_item(body: ItemIn):
    code = re.sub(r"\s+", "", body.code).upper()
    name = re.sub(r"\s+", " ", body.name).strip()
    if not re.fullmatch(r"[A-Z0-9_-]{1,12}", code):
        raise HTTPException(400, "Item code: 1-12 letters or numbers, e.g. SP04")
    if not name or len(name) > 80:
        raise HTTPException(400, "Item name chahiye (80 letters tak)")
    if name[0] in "=+-@":  # would be a formula in a spreadsheet (security report P-08)
        raise HTTPException(400, "Item name = + - @ se shuru nahi ho sakta")
    if body.unit not in UNITS:
        raise HTTPException(400, f"Unit must be one of: {', '.join(UNITS)}")
    group = body.group or None
    if group is not None and group not in GROUP_WORDS:
        raise HTTPException(400, f"Group must be one of: {', '.join(GROUP_WORDS)}")
    aliases, seen = [], set()
    for a in body.aliases:
        a = re.sub(r"\s+", " ", a).strip().lower()
        if a and a not in seen and len(a) <= 60:
            seen.add(a); aliases.append(a)
    return {"code": code, "name": name, "unit": body.unit, "group": group, "aliases": aliases[:30]}


@app.get("/api/items")
def items_list():
    return db.list_items()


def _spoken_clash(item, own_code=None):
    """A spoken name already used by another item makes every order for it
    "Pakka nahi hoon". Refuse it with the other item's name."""
    mine = {a for a in item["aliases"]} | {item["name"].lower()}
    for other in catalog.CATALOG:
        if other["code"] in (own_code, item["code"]):
            continue
        theirs = {a.lower() for a in other["aliases"]} | {other["name"].lower()}
        both = sorted(mine & theirs)
        if both:
            raise HTTPException(409, f"Spoken name '{both[0]}' pehle se {other['name']} ({other['code']}) mein hai")


@app.post("/api/items", status_code=201)
def items_create(body: ItemIn):
    item = _clean_item(body)
    if db.get_item(item["code"]):
        raise HTTPException(409, f"Code {item['code']} pehle se hai")
    _spoken_clash(item)
    saved = db.save_item(item)
    catalog.replace_items(db.list_items())
    return saved


@app.put("/api/items/{code}")
def items_update(code: str, body: ItemIn):
    if not db.get_item(code):
        raise HTTPException(404, "Item not found")
    item = _clean_item(body)
    if item["code"] != code and db.get_item(item["code"]):
        raise HTTPException(409, f"Code {item['code']} pehle se hai")
    _spoken_clash(item, own_code=code)
    saved = db.save_item(item, old_code=code)
    catalog.replace_items(db.list_items())
    return saved


MAX_IMPORT = 8 * 1024 * 1024  # Busy masters XML of 1,800 items is about 4 MB


async def _read_import(file: UploadFile, convert, kind="items"):
    data = await file.read(MAX_IMPORT + 1)
    if len(data) > MAX_IMPORT:
        raise HTTPException(400, "File 8 MB se badi hai")
    try:
        rows = importer.read_table(file.filename or "", data, kind)
    except importer.ImportProblem as e:
        raise HTTPException(400, str(e))
    found, skipped = convert(rows)
    if tally.looks_like_tally(data):
        return rows, found, skipped, ("tally", None)
    if busy.looks_like_xml(file.filename or "", data):
        return rows, found, skipped, ("busy", busy.company_blocks(data) or "")
    return rows, found, skipped, (None, None)


def _remember_names(kind, names, source, add, units=None, rates=None):
    """After an import: which names are in the shop's Busy or Tally, for its bill file.
    Only that software's own XML tells that; a CSV list (or the built-in one) is not checked.
    source: ("busy", company settings or ""), ("tally", None) or (None, None) for a CSV."""
    system, company = source
    if system == "busy" and company:
        db.set_meta("busy_company", company)
    for name in ("busy", "tally"):
        key = f"{name}_{kind}"
        if system == name:
            old = set(json.loads(db.get_meta(key) or "[]")) if add else set()
            db.set_meta(key, json.dumps(sorted(old | {n.lower() for n in names})))
            for what, new in (("units", units), ("rates", rates)):
                if new is not None:
                    old_m = json.loads(db.get_meta(f"{name}_{what}") or "{}") if add else {}
                    db.set_meta(f"{name}_{what}", json.dumps({**old_m, **new}))
        elif not add:
            db.set_meta(key, "")


def _remember_busy_names(kind, names, company, add, units=None):
    """Busy only (scripts/demo.py): company is Busy's settings, None for a CSV."""
    _remember_names(kind, names, ("busy", company) if company is not None else (None, None), add, units)


def _import_reply(rows, found, skipped, committed):
    return {"total_rows": len(rows), "count": len(found), "sample": found[:10],
            "skipped": skipped, "committed": committed}


@app.post("/api/items/import")
async def items_import(file: UploadFile = File(...), commit: int = 0, add: int = 0):
    """Busy item list. Without commit=1 it only shows what would be loaded.
    add=1 keeps the current list and adds the file's new items (one Busy export per
    brand: Prakash, Vectus, Plasto); a name already on the list is left as it is."""
    rows, items, skipped, source = await _read_import(file, lambda r: importer.to_items(r, catalog.CATALOG))
    if add:
        have = {i["name"].strip().lower() for i in catalog.CATALOG}
        skipped += [{"row": None, "name": i["name"], "reason": "pehle se list mein hai"}
                    for i in items if i["name"].strip().lower() in have]
        items = [i for i in items if i["name"].strip().lower() not in have]
    notes = [f"{i['name']}: {i.pop('note')}" for i in items if i.get("note")]
    done = bool(commit) and bool(items)
    if done:
        db.replace_items(([dict(i, aliases=list(i["aliases"])) for i in catalog.CATALOG] if add else []) + items)
        catalog.replace_items(db.list_items())
        units = {"busy": busy.busy_units, "tally": tally.tally_units}.get(source[0])
        _remember_names("items", [r.get("name", "") for r in rows], source, add, units(rows) if units else None,
                        tally.tally_rates(rows) if source[0] == "tally" else None)
    reply = _import_reply(rows, items, skipped, done)
    reply["unknown_units"] = importer.unknown_units(rows)  # loaded as "piece"; shown in the preview
    reply["code_notes"] = notes  # a code in the file that another item already has
    return reply


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@app.get("/api/items/template.xlsx")
def items_template():
    """Empty Excel sheet for shops that do not use Busy."""
    return Response(importer.template("items", list(UNITS)), media_type=XLSX_TYPE,
                    headers={"Content-Disposition": 'attachment; filename="bol-ke-order-items.xlsx"'})


@app.get("/api/parties/template.xlsx")
def parties_template():
    return Response(importer.template("parties"), media_type=XLSX_TYPE,
                    headers={"Content-Disposition": 'attachment; filename="bol-ke-order-parties.xlsx"'})


@app.get("/api/parties")
def parties_list():
    return db.list_parties()


@app.post("/api/parties/import")
async def parties_import(file: UploadFile = File(...), commit: int = 0, add: int = 0):
    """Busy account list (customers). Without commit=1 it only shows what would be loaded.
    add=1 keeps the current parties and adds the file's new ones (a second Busy file,
    say another customer group); a name already on the list is left as it is."""
    rows, parties, skipped, source = await _read_import(file, lambda r: importer.to_parties(r, catalog.PARTIES),
                                                           "parties")
    if add:
        have = {p["name"].strip().lower() for p in catalog.PARTIES}
        skipped += [{"row": None, "name": p["name"], "reason": "pehle se list mein hai"}
                    for p in parties if p["name"].strip().lower() in have]
        parties = [p for p in parties if p["name"].strip().lower() not in have]
    done = bool(commit) and bool(parties)
    if done:
        db.replace_parties(([dict(p, aliases=list(p["aliases"])) for p in catalog.PARTIES] if add else []) + parties)
        catalog.replace_parties(db.list_parties())
        _remember_names("parties", [r.get("name", "") for r in rows], source, add)
    return _import_reply(rows, parties, skipped, done)


@app.delete("/api/items/{code}")
def items_delete(code: str):
    if not db.delete_item(code):
        raise HTTPException(404, "Item not found")
    catalog.replace_items(db.list_items())
    return {"deleted": code}


@app.post("/api/parse")
def parse(body: TextIn):
    text = body.text.strip()
    if body.kind == "transcript" or looks_like_transcript(text):
        cleaned = clean_transcript(text)
        draft = build_draft(cleaned["text"], call=True)
        draft["source"] = "transcript"
        draft["turns"] = cleaned["turns"]
        draft["stats"] = pilot.new_stats("transcript", draft, body.test, body.elapsed, body.carry)
        draft["draft_id"] = uuid.uuid4().hex
        _note_missed(draft, body.test)
        return draft
    if body.source != "upload":
        got = ask.answer(text)  # "aaj kitne order baaki hain?": answered, not made into an order
        if got:
            return {"answer": got}
    draft = build_draft(text, call=body.source == "upload")  # a call recording
    again = _asks_repeat(text, draft)
    if again:  # "ABC ka pichla order dobara, parso"
        return _repeat_draft(again, body.source, body.test, body.elapsed, parse_date(text))
    if body.source != "upload" and not draft["lines"] and ask.is_question(text):
        # "Sabse zyada kya bik raha hai?"-like questions it has no answer for: say what it can answer,
        # not "Awaaz saaf nahi aayi" (Round 4 QA, 13 Dec, GAP-04)
        return {"answer": {"kind": "help", "text": ask.HELP}}
    draft["stats"] = pilot.new_stats(body.source, draft, body.test, body.elapsed, body.carry)
    draft["draft_id"] = uuid.uuid4().hex
    _note_missed(draft, body.test)
    return _with_dup_note(draft, say=True)


_REPEAT_RE = re.compile(r"\b(pichl[ae]|pichhl[ae]|pichle|pichhle|last|purana|purane)\b.*\b(order|wala|wale|wali|jaisa|jaise|vala)\b"
                        r"|\b(wahi|vahi|same)\s+(order|maal)\b")


def _asks_repeat(text, draft):
    """The party's last order, when the words ask for it again and name no item."""
    from .textnorm import norm as _n
    if not _REPEAT_RE.search(_n(text)) or draft["party"]["status"] != "ok":
        return None
    if any(ln.get("match") == "ok" for ln in draft["lines"]):
        return None
    return db.last_order(draft["party"]["party"]["code"])


def _repeat_draft(o, source, test, elapsed=None, when=None):
    """A party's earlier order as a NEW draft: same lines, a new delivery day,
    checked and confirmed again. The old order is not touched."""
    d = draft_from_order(o)
    d["edit_of"] = None
    d["repeat_of"] = o["id"]
    d["delivery"] = when
    d["heard"] = f"Order #{o['id']} ({o['party']}) dobara"
    finish(d)
    d["say"] = f"Pichla order #{o['id']}. {d['say']}"
    d["stats"] = pilot.new_stats("repeat" if source != "upload" else source, d, test, elapsed)
    d["draft_id"] = uuid.uuid4().hex
    return _with_dup_note(d)


class RepeatIn(BaseModel):
    test: bool = False
    elapsed: float | None = None


@app.post("/api/orders/{order_id}/repeat")
def order_repeat(order_id: int, body: RepeatIn):
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    return _repeat_draft(o, "repeat", body.test, body.elapsed)


def _with_dup_note(draft, say=False):
    """Same party, an order saved in the last 6 hours with the same items: maybe
    the same order came twice (a call and a WhatsApp note). Staff decide; the
    order can still be saved."""
    draft["dup_note"] = None
    draft["dup_of"] = None
    _with_usual(draft)
    p = draft.get("party") or {}
    codes = {ln["item"]["code"] for ln in draft.get("lines", []) if ln.get("item")}
    if p.get("status") != "ok" or not codes:
        return draft
    from datetime import datetime as _dt, timedelta as _td
    from .parser import IST
    since = (_dt.now(IST) - _td(hours=6)).isoformat(timespec="seconds")
    for o in db.recent_orders_for(p["party"]["code"], since):
        if o["id"] in (draft.get("edit_of"), draft.get("repeat_of")) or o["status"] == "cancelled":
            continue
        same = [ln["name"] for ln in o["lines"] if ln["code"] in codes]
        if same:
            at = str(o["created_at"])[11:16]
            draft["dup_note"] = (f"Dhyaan dein: {o['party']} ka order #{o['id']} ({at} baje) mein bhi "
                                 f"{', '.join(same[:3])} hai. Wahi order dobara to nahi?")
            draft["dup_of"] = {"id": o["id"], "party": o["party"], "created_at": o["created_at"],
                               "status": o["status"], "lines": o["lines"]}  # shown next to the new one
            if say:
                draft["say"] = f"{draft['dup_note']} {draft['say']}"
            break
    return draft


USUAL_DAYS = 90


def _with_usual(draft):
    """Items this party orders again and again (last 90 days) that are not in the
    new order: shown so staff can ask "aur ye bhi?". Never added on their own."""
    draft["usual"] = None
    p = draft.get("party") or {}
    if p.get("status") != "ok":
        return draft
    from datetime import datetime as _dt, timedelta as _td
    from .parser import IST
    since = (_dt.now(IST) - _td(days=USUAL_DAYS)).isoformat(timespec="seconds")
    codes = {ln["item"]["code"] for ln in draft.get("lines", []) if ln.get("item")}
    mine = [o for o in db.recent_orders_for(p["party"]["code"], since)
            if o["id"] not in (draft.get("edit_of"), draft.get("repeat_of"))]
    u = reports.usual_items(mine, codes, practice=bool((draft.get("stats") or {}).get("test")))
    draft["usual"] = u["items"] or None
    return draft


def _note_missed(draft, test):
    """Item names the app could not match for sure, for the 'not on the list' report.
    Practice orders are not counted."""
    if test:
        return
    words = [ln["item_text"] for ln in draft.get("lines", [])
             if ln.get("match") in ("unknown", "unsure") and ln.get("item_text")]
    if words:
        db.note_missed(words)


@app.post("/api/answer")
def post_answer(body: AnswerIn):
    draft, action = answer(body.draft, body.text)
    return {"draft": _with_dup_note(draft), "action": action}


@app.post("/api/orders")
def create_order(body: DraftIn):
    err = validate_for_save(body.draft)
    if err:
        raise HTTPException(400, err)
    # names come from the shop's own lists, never from the browser's copy of the draft
    d = copy.deepcopy(body.draft)
    d["stats"] = pilot.clean_stats(d.get("stats"), d)  # the browser's numbers are checked, never taken as sent
    d["party"]["party"]["name"] = catalog.PARTIES_BY_CODE[d["party"]["party"]["code"]]["name"]
    for ln in d["lines"]:
        ln["item"]["name"] = catalog.ITEMS_BY_CODE[ln["item"]["code"]]["name"]
        q = float(ln["qty"])  # checked above: a real number, never "10" as text
        ln["qty"] = int(q) if q.is_integer() else q
    d["heard"] = without_price_talk(str(d.get("heard") or "")[:5000])  # prices and discounts are never stored
    if d.get("edit_of") is not None:  # an edited order keeps its number
        o = db.get_order(int(d["edit_of"]))
        if not o:
            raise HTTPException(404, "Order not found")
        if o["status"] != "confirmed":
            raise HTTPException(409, f"Order {o['id']} ab badal nahi sakta ({o['status']})")
        if o["part_sent"]:
            raise HTTPException(409, f"Order {o['id']} ka kuch maal ja chuka hai, ab badal ya cancel nahi ho sakta")
        saved = db.update_order(o["id"], d)
        if saved is None:  # cancelled or dispatched from another phone a moment ago
            raise HTTPException(409, f"Order {o['id']} ab badal nahi sakta (abhi kisi aur ne badla)")
        saved = dict(saved, billing_note=_billing_note(o, "edit"))
    else:
        saved = db.save_order(d)
    # Staff picked the item for a line the app was not sure about, then said "haan pakka":
    # the words heard for it become a spoken name, so next time it matches by itself.
    for ln in d["lines"]:
        if ln.get("learn"):
            _learn(ln["item"]["code"], str(ln["learn"])[:60], "answer", saved["id"])
    return saved


@app.get("/api/orders/{order_id}/draft")
def order_as_draft(order_id: int):
    """Edit a saved order: it comes back as a draft for the Check-the-order screen."""
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    if o["status"] != "confirmed":
        raise HTTPException(409, f"Order {order_id} ab badal nahi sakta ({o['status']})")
    if o["part_sent"]:
        raise HTTPException(409, f"Order {o['id']} ka kuch maal ja chuka hai, ab badal ya cancel nahi ho sakta")
    return draft_from_order(o)


@app.post("/api/orders/{order_id}/cancel")
def order_cancel(order_id: int):
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    if o["status"] != "confirmed":
        raise HTTPException(409, f"Order {order_id} cancel nahi ho sakta ({o['status']})")
    if o["part_sent"]:
        raise HTTPException(409, f"Order {o['id']} ka kuch maal ja chuka hai, ab badal ya cancel nahi ho sakta")
    done = db.cancel_order(order_id)
    if done is None:
        raise HTTPException(409, f"Order {order_id} cancel nahi ho sakta (abhi kisi aur ne badla)")
    return dict(done, billing_note=_billing_note(o, "cancel"))


def _billing_note(o, what):
    """An order already in a Busy/Tally bill file: the bill there does not change by itself."""
    if not (o.get("busy_exported_at") or o.get("tally_billed_at")):
        return None
    did = "cancel hua" if what == "cancel" else "badla"
    return (f"Order #{o['id']} pehle hi Busy/Tally file mein ja chuka tha. Yahan {did}; "
            f"Busy/Tally mein uska bill bhi khud {'cancel' if what == 'cancel' else 'badal'} karein.")


@app.get("/api/orders")
def orders():
    return db.list_orders_for_ui()


BOM = "\ufeff"  # Excel on Windows reads the CSV as UTF-8 only with this mark (QA report 3, BUG-21)


def safe_cell(v):
    """A name like '=HYPERLINK(...)' would run as a formula when the CSV opens in Excel."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _csv(rows):
    buf = io.StringIO()
    buf.write(BOM)
    w = csv.writer(buf)
    w.writerow(["order_id", "party", "item_code", "item_name", "quantity", "unit", "delivery_date", "status"])
    for o in rows:
        for ln in o["lines"]:
            status = o["status"] + (" (practice)" if (o.get("stats") or {}).get("test") else "")
            w.writerow([safe_cell(v) for v in (o["id"], o["party"], ln["code"], ln["name"], ln["qty"], ln["unit"],
                                               o["delivery_date"], status)])
    buf.seek(0)
    return buf


class TeachIn(BaseModel):
    draft: dict
    line_id: str
    code: str
    learn: bool = True


def _learnable(words):
    """Heard words worth keeping as a spoken name: real words, not a generic
    group word like "sabun" (that one must keep asking which brand)."""
    from .textnorm import norm
    w = norm(words or "").strip()
    generic = {norm(x) for ws in catalog.GROUP_WORDS.values() for x in ws}
    if all(t in _HELPER_WORDS for t in w.split()):  # "laga", "bhej do": a verb, not an item's name
        return ""
    return w if len(w) >= 3 and any(ch.isalpha() for ch in w) and w not in generic else ""


_HELPER_WORDS = {"laga", "lagao", "lagado", "lagana", "lagaye", "de", "do", "dena", "dedo", "dijiye", "kar", "karo",
                 "kardo", "karna", "bhej", "bhejo", "bhejdo", "bhejna", "bhejiye", "daal", "dal", "dalo", "daaldo",
                 "rakh", "rakho", "likh", "likho", "chahiye", "aur", "bhi", "wala", "wali", "wale"}


def _forget_bad_learned():
    for row in db.list_learned():
        if not _learnable(row.get("words")):
            db.delete_learned(row["id"])
    catalog.replace_items(db.list_items())


def _learn(code, heard, source, order_id=None):
    """Keep what was heard as a spoken name of the item staff chose. Returns (learned, note).
    Never a generic word ("sabun"), a number, or a name another item already uses."""
    words = _learnable(heard)
    item = db.get_item(code)
    if not words or not item or not any(ch.isalpha() for ch in words.replace(" ", "")):
        return False, None
    other = next((o for o in catalog.CATALOG if o["code"] != code and
                  words in {a.lower() for a in o["aliases"]} | {o["name"].lower()}), None)
    if other:
        return False, f"'{words}' pehle se {other['name']} ka naam hai, isliye yaad nahi kiya"
    if words in item["aliases"] or words == item["name"].lower():
        return False, None
    item["aliases"] = (item["aliases"] + [words])[:30]
    db.save_item(item, old_code=code)
    db.add_learned(code, words, source, order_id)
    catalog.replace_items(db.list_items())
    return True, None


@app.get("/api/learned")
def learned_list():
    return db.list_learned()


@app.delete("/api/learned/{learned_id}")
def learned_delete(learned_id: int):
    if not db.delete_learned(learned_id):
        raise HTTPException(404, "Nahi mila")
    catalog.replace_items(db.list_items())
    return {"deleted": learned_id}


@app.post("/api/teach")
def teach(body: TeachIn):
    """Link a "Pakka nahi hoon" line to an item the staff chose, and learn the
    words that were heard as that item's spoken name, so next time they match."""
    code = body.code.strip().upper()
    if code not in catalog.ITEMS_BY_CODE:
        raise HTTPException(400, "Item nahi mila")
    line = next((ln for ln in body.draft.get("lines", []) if ln.get("id") == body.line_id), None)
    if line is None:
        raise HTTPException(400, "Line nahi mili")
    learned, note = _learn(code, line.get("item_text"), "jodo") if body.learn else (False, None)
    if line.get("item_text"):
        db.missed_taught(line["item_text"], code)
    d = link_line(copy.deepcopy(body.draft), body.line_id, code)
    return {"draft": d, "learned": learned, "note": note}


class LineIn(BaseModel):
    draft: dict
    line_id: str


@app.post("/api/line/remove")
def line_remove(body: LineIn):
    """Drop a line the app got wrong ("Hatao"), e.g. talk from a call."""
    try:
        return remove_line(copy.deepcopy(body.draft), body.line_id)
    except KeyError:
        raise HTTPException(400, "Line nahi mili")


class WrongIn(BaseModel):
    reason: str


class BaselineIn(BaseModel):
    seconds: list[float]


@app.post("/api/orders/{order_id}/wrong")
def order_wrong(order_id: int, body: WrongIn):
    if body.reason not in pilot.WRONG_REASONS:
        raise HTTPException(400, f"Reason must be one of: {', '.join(pilot.WRONG_REASONS)}")
    o = db.mark_wrong(order_id, body.reason)
    if not o:
        raise HTTPException(404, "Order not found")
    return o


@app.post("/api/orders/{order_id}/checked")
def order_checked(order_id: int):
    """'Sahi tha': someone checked this order against what went out and it was right."""
    o = db.mark_checked(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    return o


def _report_day(day):
    from .parser import today as _today
    if not day or day == "today":
        return _today()
    try:
        return date.fromisoformat(day)
    except ValueError:
        raise HTTPException(400, "day must be today or YYYY-MM-DD")


@app.get("/api/reports/loading")
def report_loading(day: str | None = None, practice: int = 0):
    """Loading sheet (pending orders due by that day, late ones included), what went
    out that day per vehicle, and the late list."""
    d = _report_day(day)
    orders = db.list_orders(100000)
    pr = bool(practice)
    return {**reports.loading(orders, d, pr), "dispatched": reports.dispatched_on(db.dispatches_on(d.isoformat()), d, pr),
            "late": reports.late(orders, d, pr), "balance": reports.balance(orders, db.first_dispatch_days(), d, pr)}


@app.get("/api/reports/demand")
def report_demand(days: int = 7, day: str | None = None, practice: int = 0):
    if not 1 <= days <= 366:
        raise HTTPException(400, "days 1 se 366 tak")
    return reports.demand(db.list_orders(100000), _report_day(day), days, bool(practice))


@app.get("/api/reports/missed")
def report_missed():
    """Words the app did not know, with the nearest item on the list when there is
    one (a hint for staff, never used by itself)."""
    from .matcher import match_item
    out = []
    for m in db.list_missed():
        if not m["taught_code"]:
            r = match_item(m["words"])
            # only a real near match: an "unknown" word's options are too far to suggest
            near = r.get("item") or ((r.get("options") or [None])[0] if r["status"] == "unsure" else None)
            m["suggest"] = {"code": near["code"], "name": near["name"]} if near else None
        out.append(m)
    return {"words": out}


@app.get("/api/reports/busy")
def report_busy(days: int = 30, day: str | None = None, practice: int = 0):
    if not 1 <= days <= 366:
        raise HTTPException(400, "days 1 se 366 tak")
    return reports.busy(db.list_orders(100000), _report_day(day), days, bool(practice))


class BusyIn(BaseModel):
    ids: list[int]
    entered: bool = True


@app.post("/api/busy/entered")
def busy_entered(body: BusyIn):
    """Staff tick: these orders are typed into Busy now (or untick a mistake)."""
    if not body.ids or len(body.ids) > 1000:
        raise HTTPException(400, "1 se 1000 order")
    return {"changed": db.mark_busy_entered(body.ids, body.entered)}


@app.post("/api/orders/{order_id}/undispatch")
def order_undispatch(order_id: int):
    """The last dispatch was a mistake: take it back (only one sent today)."""
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    done = db.undo_dispatch(order_id)
    if done is None:
        raise HTTPException(409, f"Order {order_id}: aaj ka koi dispatch wapas lene ko nahi hai")
    return done


@app.post("/api/orders/{order_id}/close")
def order_close(order_id: int):
    """Part of the maal went and the rest will not go: close the order."""
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    if not o["part_sent"]:
        raise HTTPException(409, f"Order {order_id} mein kuch adha nahi gaya: poora bhejein ya cancel karein")
    done = db.close_short(order_id)
    if done is None:
        raise HTTPException(409, f"Order {order_id} abhi kisi aur ne badla")
    return done


@app.get("/api/backup")
def backup():
    """The whole database as one file: keep it on a pen drive or in Drive. Restoring it
    on another computer brings back orders, items, parties and learned words."""
    from .parser import today as _today
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db.backup_to(path)
    return FileResponse(path, media_type="application/octet-stream",
                        filename=f"bol-ke-order-backup-{_today().isoformat()}.db",
                        background=BackgroundTask(os.remove, path))


@app.post("/api/restore")
async def restore(file: UploadFile = File(...), confirm: str = Form("")):
    if confirm.strip() != "RESTORE":
        raise HTTPException(400, "Pakka karne ke liye RESTORE likhein")
    data = await file.read(MAX_RESTORE + 1)
    if len(data) > MAX_RESTORE:
        raise HTTPException(400, "Backup 50 MB se bada hai")
    fd, path = tempfile.mkstemp(suffix=".db")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    try:
        kept = db.restore_from(path)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        os.remove(path)
    _secret_cache.clear()  # the restored database has its own secret: phones log in again
    catalog.replace_items(db.list_items())
    catalog.replace_parties(db.list_parties())
    return {"restored": True, "orders": len(db.list_orders(100000)), "old_copy": os.path.basename(kept)}


MAX_RESTORE = 50 * 1024 * 1024  # a real backup is well under 1 MB


def _csv_reply(header, rows, name):
    buf = io.StringIO()
    buf.write(BOM)
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow([safe_cell(v) for v in r])
    buf.seek(0)
    return StreamingResponse(buf, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/reports/{name}.csv")
def report_csv(name: str, day: str | None = None, days: int = 7, practice: int = 0):
    d = _report_day(day)
    if name == "loading":
        rep = report_loading(day, practice)
        rows = [(r["code"], r["name"], r["total"], r["unit"], p["order_id"], p["party"], p["qty"], p["delivery_date"])
                for r in rep["items"] for p in r["parties"]]
        return _csv_reply(["item_code", "item_name", "total", "unit", "order_id", "party", "qty", "delivery_date"],
                          rows, f"loading-{d.isoformat()}.csv")
    if name == "late":
        rows = [(o["id"], o["party"], o["delivery_date"], o["days_late"],
                 "; ".join(f"{ln['qty']} {ln['unit']} {ln['name']}" for ln in o["lines"]))
                for o in reports.late(db.list_orders(100000), d, bool(practice))]
        return _csv_reply(["order_id", "party", "delivery_date", "days_late", "lines"], rows, f"late-{d.isoformat()}.csv")
    if name == "balance":
        rep = report_loading(day, practice)
        rows = [(o["id"], o["party"], o["first_sent"] or "", o["days_waiting"] if o["days_waiting"] is not None else "",
                 ln["code"], ln["name"], ln["qty"], ln["sent"], ln["left"], ln["unit"])
                for o in rep["balance"] for ln in o["lines"]]
        return _csv_reply(["order_id", "party", "first_sent", "days_waiting", "item_code", "item_name",
                           "ordered", "sent", "left", "unit"], rows, f"balance-{d.isoformat()}.csv")
    if name == "demand":
        rep = report_demand(days, day, practice)
        rows = [(r["code"], r["name"], r["unit"], r["total"], r["orders"]) for r in rep["items"]]
        return _csv_reply(["item_code", "item_name", "unit", "total", "orders"], rows, f"demand-{days}d-{d.isoformat()}.csv")
    if name == "missed":
        rows = [(m["words"], m["times"], m["first_at"], m["last_at"], m["taught_code"] or "") for m in db.list_missed(5000)]
        return _csv_reply(["words", "times", "first_at", "last_at", "taught_code"], rows, "not-on-list.csv")
    raise HTTPException(404, "Report not found")


def _baseline():
    raw = db.get_meta("baseline_seconds")
    return json.loads(raw) if raw else []


@app.get("/api/pilot")
def pilot_numbers():
    base = _baseline()
    orders = db.list_orders(100000)
    out = pilot.summary(orders, base)
    out["baseline"] = base
    out["scorecard"] = reports.scorecard(orders)
    return out


@app.put("/api/pilot/baseline")
def pilot_baseline(body: BaselineIn):
    if len(body.seconds) > 50 or any(not 1 <= s <= 3600 for s in body.seconds):
        raise HTTPException(400, "1 se 3600 second tak, 50 times tak")
    db.set_meta("baseline_seconds", json.dumps(body.seconds))
    return {"baseline": body.seconds}


@app.get("/api/pilot.csv")
def pilot_csv():
    buf = io.StringIO()
    buf.write(BOM)
    csv.writer(buf).writerows([safe_cell(v) for v in r] for r in pilot.csv_rows(db.list_orders(100000)))
    buf.seek(0)
    return StreamingResponse(buf, media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="pilot-numbers.csv"'})


@app.get("/api/orders/{order_id}/csv")
def order_csv(order_id: int):
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    return StreamingResponse(_csv([o]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="order-{order_id}.csv"'})


@app.get("/api/orders.csv")
def all_csv(day: str | None = None, mark: int = 0):
    """Review sheet of the latest orders, or with ?day=today (or YYYY-MM-DD) every
    order saved that day, for entering into Busy in one go. mark=1 (the Orders page
    button) notes that these orders went into a Busy CSV, for the Busy report."""
    if day:
        from .parser import today as _today
        d = _today().isoformat() if day == "today" else day
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            raise HTTPException(400, "day must be today or YYYY-MM-DD")
        rows = db.orders_on_day(d)
        if mark:
            db.mark_busy_exported([o["id"] for o in rows if not o.get("busy_exported_at")])
        return StreamingResponse(_csv(rows), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="busy-orders-{d}.csv"'})
    return StreamingResponse(_csv(db.list_orders(500)), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="orders-review.csv"'})


def _known(system):
    """Names in the shop's Busy or Tally, from its masters XML; None where the list was
    not loaded from that XML (then that part is not checked)."""
    def names(k):
        raw = db.get_meta(k)
        return set(json.loads(raw)) if raw else None
    return {"items": names(f"{system}_items"), "parties": names(f"{system}_parties"),
            "units": json.loads(db.get_meta(f"{system}_units") or "{}"),
            "rates": json.loads(db.get_meta(f"{system}_rates") or "{}")}


def _busy_known():
    """Names in the shop's Busy, from its masters XML; None where the list was not
    loaded from Busy's XML (then that part is not checked)."""
    def names(k):
        raw = db.get_meta(k)
        return set(json.loads(raw)) if raw else None
    return {"items": names("busy_items"), "parties": names("busy_parties"),
            "units": json.loads(db.get_meta("busy_units") or "{}")}


def _to_bill(o, again, system="busy"):
    """How much of each line goes in a bill file now. An order nothing of which has gone
    is billed in full (the pilot shop bills when it takes the order); once goods go, only
    what went is billed, and a balance sent later is billed when it goes (owner, 11 Dec).
    Minus what is already in a bill file, unless again=1 (the full file again)."""
    went = o["status"] == "dispatched" or any(ln["sent"] for ln in o["lines"])
    base = [ln["sent"] if went else ln["qty"] for ln in o["lines"]]
    done = [0] * len(base) if again else o["tally_billed" if system == "tally" else "billed"]
    return [max(b - d, 0) for b, d in zip(base, done)]


def _bill_rows(day, again, system="busy"):
    """(day, orders as they go in the bill file, orders whose goods are all billed already,
    orders billed only in part with a balance still to go, {id: quantities} to mark).
    Importing the same file twice would make every bill twice in Busy or Tally, so what is
    already in a file stays out unless again=1. Busy and Tally files are counted apart."""
    from .parser import today as _today
    d = _today().isoformat() if day in (None, "", "today") else day
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        raise HTTPException(400, "day must be today or YYYY-MM-DD")
    try:
        date.fromisoformat(d)  # 2026-13-45: shaped right, still no such day
    except ValueError:
        raise HTTPException(400, "day must be today or YYYY-MM-DD")
    rows, sent, pending, bills = [], [], [], {}
    for o in db.orders_for_bills(d):
        q = _to_bill(o, again, system)
        billed = o["tally_billed" if system == "tally" else "billed"]
        left = [ln for ln in o["lines"] if ln["left"]] if o["status"] == "confirmed" else []
        if any(q):
            lines = [dict(ln, qty=x) for ln, x in zip(o["lines"], q) if x]
            rows.append(dict(o, lines=lines))
            bills[o["id"]] = q
        elif any(billed):
            sent.append({"id": o["id"], "party": o["party"],
                         "at": o["tally_billed_at" if system == "tally" else "busy_exported_at"]})
        if left and (any(q) or any(billed)) and any(ln["sent"] for ln in o["lines"]):
            pending.append({"id": o["id"], "party": o["party"],
                            "left": [f"{ln['left']:g} {ln['unit']} {ln['name']}" for ln in left]})
    return d, rows, sent, pending, bills


def _busy_sales(day, again=0):
    d, rows, sent, pending, bills = _bill_rows(day, again)
    items_unit = {i["code"]: i["unit"] for i in catalog.CATALOG}
    known = _busy_known()
    data, done, left = busy.sales_xml(rows, _bill_date(d), items_unit, known,
                                      company=db.get_meta("busy_company") or None)
    return d, data, done, left, known, sent, pending, {i: bills[i] for i in done}


def _bill_date(day, env="BKO_BUSY_BILL_DATE"):
    """The date on the Busy (or Tally) bills: the order day, unless BKO_BUSY_BILL_DATE
    (BKO_TALLY_BILL_DATE) fixes one, YYYY-MM-DD. The demo sets them: Busy's Demo Copy
    takes only 1-15 April, Tally's Educational mode only the 1st, 2nd and 31st."""
    fixed = os.getenv(env, "").strip()
    try:
        return date.fromisoformat(fixed) if fixed else date.fromisoformat(day)
    except ValueError:
        return date.fromisoformat(day)


@app.get("/api/busy/sales")
def busy_sales_preview(day: str | None = None, again: int = 0):
    """What the Busy bill file for the day would hold: the orders that go in, the ones
    left out with why (staff enter those by hand) and the ones already in a file."""
    d, _, done, left, known, sent, pending, _ = _busy_sales(day, again)
    return {"day": d, "bill_date": _bill_date(d).isoformat(), "orders": done, "left_out": left, "already": sent,
            "pending": pending,
            "settings": busy.settings(db.get_meta("busy_company") or None),
            "checked": {"items": known["items"] is not None, "parties": known["parties"] is not None},
            "company": bool(db.get_meta("busy_company"))}


@app.get("/api/busy/sales.xml")
def busy_sales_xml(day: str | None = None, mark: int = 0, again: int = 0):
    """The day's orders as Busy Sales bills (Busy: Data Export/Import (XML) -> Import Data).
    Quantities only: staff put rate and discount in Busy before saving each bill.
    Orders already in an earlier file are left out unless again=1."""
    d, data, done, _, _, _, _, bills = _busy_sales(day, again)
    if mark and not again:
        db.mark_billed(bills)
    # .DAT: Busy's Import Data file dialog shows only .dat / .zip files.
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="busy-sales-{d}.DAT"'})


def _tally_sales(day, again=0):
    d, rows, sent, pending, bills = _bill_rows(day, again, "tally")
    items_unit = {i["code"]: i["unit"] for i in catalog.CATALOG}
    known = _known("tally")
    data, done, left = tally.sales_xml(rows, _bill_date(d, "BKO_TALLY_BILL_DATE"), items_unit, known)
    return d, data, done, left, known, sent, pending, {i: bills[i] for i in done}


@app.get("/api/tally/sales")
def tally_sales_preview(day: str | None = None, again: int = 0):
    """What the Tally voucher file for the day would hold, what is left out and why, and
    what already went in an earlier file."""
    d, _, done, left, known, sent, pending, _ = _tally_sales(day, again)
    return {"day": d, "bill_date": _bill_date(d, "BKO_TALLY_BILL_DATE").isoformat(), "orders": done,
            "left_out": left, "already": sent, "pending": pending, "settings": tally.settings(),
            "checked": {"items": known["items"] is not None, "parties": known["parties"] is not None}}


@app.get("/api/tally/sales.xml")
def tally_sales_xml(day: str | None = None, mark: int = 0, again: int = 0):
    """The day's orders as Tally Sales vouchers (Tally: Import -> Transactions, XML),
    at each item's Standard Selling Price from Tally's masters. mark=1 notes them as in a Tally
    file (kept apart from Busy files: a Busy download never empties the Tally one); orders
    already in an earlier Tally file are left out unless again=1."""
    d, data, done, _, _, _, _, bills = _tally_sales(day, again)
    if mark and not again:
        db.mark_billed(bills, "tally")
    return Response(data, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="tally-sales-{d}.xml"'})


class ResetIn(BaseModel):
    confirm: str


@app.post("/api/demo/reset")
def demo_reset(body: ResetIn):
    """Clean data for a demo video. Off unless BKO_DEMO=1, and needs "RESET" typed."""
    if os.getenv("BKO_DEMO") != "1":
        raise HTTPException(403, "Demo reset is off (set BKO_DEMO=1)")
    if body.confirm.strip() != "RESET":
        raise HTTPException(400, "Type RESET to confirm")
    db.reset_demo()
    catalog.replace_items(db.list_items())
    catalog.replace_parties(db.list_parties())
    return {"ok": True}


def _orders_say(orders):
    if len(orders) == 1:
        return f"{orders[0]['party']} order {orders[0]['id']}"
    parties = list(dict.fromkeys(o["party"] for o in orders))
    ids = ", ".join(str(o["id"]) for o in orders[:-1]) + f" aur {orders[-1]['id']}"
    return f"Order {ids} ({', '.join(parties)})"


@app.post("/api/dispatch/parse")
def dispatch_parse(body: DispatchTextIn):
    """One turn of the dispatch talk. The browser sends back the orders and mode
    from the previous turn, so "truck se" or "haan pakka" continue it.
    Several orders can go together: "order 3, 4 aur 5 ek hi truck mein"."""
    text = body.text.strip()
    ctx = [o for o in (db.get_order(i) for i in body.order_ids) if o and o["status"] == "confirmed"]
    ctx_mode = body.mode if ctx else None

    ctx_qtys = body.qtys if len(ctx) == 1 and body.qtys and len(body.qtys) == len(ctx[0]["lines"]) else None
    if ctx and ctx_mode and is_confirm(text):
        return {"ok": True, "action": "confirm", "orders": ctx, "mode": ctx_mode, "qtys": ctx_qtys, "say": ""}
    res = parse_dispatch(text)
    if ctx and is_cancel(text) and not res["mode"]:
        return {"ok": False, "action": "cancel", "say": "Theek hai, cancel."}

    orders, p = [], res["party"]
    if res["order_nos"]:
        open_ids = [o["id"] for o in db.list_orders(500) if o["status"] == "confirmed"]
        nos = res["order_nos"]
        if len(nos) == 1 and not db.get_order(nos[0]):
            # "3, 4, 5" heard as "345": cut it into open orders, then read it back for "pakka"
            ways = split_joined_number(nos[0], open_ids, res["count"])
            if len(ways) == 1:
                nos = ways[0]
            elif ways:
                opts = " ya ".join(", ".join(map(str, w)) for w in ways[:3])
                return {"ok": False, "say": f"Order {nos[0]} nahi mila. Kya matlab {opts}? Order number alag alag bolein."}
        for n in nos:
            o = db.get_order(n)
            if not o:
                return {"ok": False, "say": f"Order {n} nahi mila. Dobara bolein."}
            if o["status"] == "cancelled":
                return {"ok": False, "say": f"Order {o['id']} cancel ho chuka hai."}
            if o["status"] != "confirmed":
                return {"ok": False, "say": f"Order {o['id']} pehle hi {o['dispatch_mode'] or ''} se ja chuka hai."}
            if p["status"] == "ok" and p["party"]["code"] != o["party_code"]:
                return {"ok": False, "say": f"Order {o['id']} {o['party']} ka hai, {p['party']['name']} ka nahi. Dobara bolein."}
            orders.append(o)
        if res["count"] and res["count"] != len(orders):
            return {"ok": False, "say": f"Aapne {res['count']} order kahe, par {len(orders)} number sune. Order number dobara bolein."}
    elif res["all"] and p["status"] != "ok":
        from .parser import today as _today
        upto = _today().isoformat()
        orders = sorted((o for o in db.list_orders_for_ui() if o["status"] == "confirmed" and o["delivery_date"] <= upto),
                        key=lambda o: o["id"])
        if not orders:
            return {"ok": False, "say": "Aaj jaane wala koi order baaki nahi hai."}
    elif p["status"] == "ok":
        open_ = db.open_orders(p["party"]["code"])
        if not open_:
            return {"ok": False, "say": f"{p['party']['name']} ka koi khula order nahi hai."}
        if len(open_) > 1:  # never pick one of them silently
            ids = ", ".join(f"#{o['id']}" for o in open_[:5])
            return {"ok": False, "mode": res["mode"] or ctx_mode,
                    "say": f"{p['party']['name']} ke {len(open_)} order khule hain: {ids}. Order number bolein."}
        orders = open_
    elif p["status"] == "choose":
        names = " ya ".join(o["name"] for o in p["options"])
        return {"ok": False, "say": f"Kaun sa party? {names}? Ya order number bolein.", "options": p["options"],
                "mode": res["mode"] or ctx_mode, "orders": ctx}
    elif ctx:
        orders = ctx  # "truck se" after we asked how it went
    else:
        return {"ok": False, "say": "Kis party ka maal gaya? Party ka naam ya order number bolein."}

    same = ctx and [o["id"] for o in orders] == [o["id"] for o in ctx]
    mode = res["mode"] or (ctx_mode if same else None)
    who = _orders_say(orders)
    parts = dispatch_parts(text, orders[0]["lines"]) if orders else []
    qtys = ctx_qtys if same and not parts else None
    if parts:  # "Order 4 mein se 5 carton Lux": part of one order goes now
        if len(orders) > 1:
            return {"ok": False, "say": "Thoda maal ek hi order ka bolein: order number, phir kitna."}
        o = orders[0]
        bad = [w for k, _, w in parts if k is None]
        if bad:
            return {"ok": False, "say": f"Order {o['id']} mein '{bad[0]}' nahi hai. Item ka naam dobara bolein."}
        qtys = [0] * len(o["lines"])
        for k, q, _ in parts:
            qtys[k] = q
        for ln, q in zip(o["lines"], qtys):
            if q > ln["left"]:
                return {"ok": False, "say": f"{ln['name']} sirf {db._num(ln['left'])} {ln['unit']} baaki hai. Kitna gaya?"}
        if all(q >= ln["left"] for ln, q in zip(o["lines"], qtys)):
            qtys = None  # all of what was left: the whole order goes
    if qtys:
        o = orders[0]
        went = ", ".join(f"{db._num(q)} {ln['unit']} {ln['name']}" for ln, q in zip(o["lines"], qtys) if q)
        rest = ", ".join(f"{db._num(ln['left'] - q)} {ln['unit']} {ln['name']}"
                         for ln, q in zip(o["lines"], qtys) if ln["left"] - q > 0)
        head = f"Order {o['id']} {o['party']} mein se {went}"
        if not mode:
            return {"ok": False, "orders": orders, "qtys": qtys, "say": f"{head}. Kaise bheja? Rickshaw, tempo ya truck?"}
        return {"ok": True, "orders": orders, "mode": mode, "qtys": qtys,
                "items": [f"Ab: {went}", f"Baaki rahega: {rest}"],
                "say": f"{head} {mode} se gaya. Baaki rahega {rest}. Pakka?"}
    if not mode:
        return {"ok": False, "orders": orders, "say": f"{who}. Kaise bheja? Rickshaw, tempo ya truck?"}
    items = [f"#{o['id']} {o['party']}: " + ", ".join([f"{ln['left']} {ln['unit']} {ln['name']}" for ln in o["lines"] if ln["left"]][:3])
             for o in orders]
    return {"ok": True, "orders": orders, "mode": mode, "items": items,
            "say": f"{who}, {mode} se gaya. Pakka?"}


@app.post("/api/orders/{order_id}/dispatch")
def dispatch(order_id: int, body: DispatchIn):
    o = db.get_order(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    if body.mode not in catalog.DISPATCH_MODES:
        raise HTTPException(400, "Mode must be one of: " + ", ".join(catalog.DISPATCH_MODES))
    if o["status"] == "cancelled":
        raise HTTPException(409, f"Order {order_id} cancel ho chuka hai")
    if o["status"] != "confirmed":
        raise HTTPException(409, f"Order {order_id} pehle hi {o['dispatch_mode'] or ''} se ja chuka hai")
    try:
        done = db.mark_dispatched(order_id, body.mode, body.qtys)
    except db.NotSent as e:
        raise HTTPException(400, str(e))
    if done is None:  # another phone dispatched or cancelled it between the check and now
        o = db.get_order(order_id)
        raise HTTPException(409, f"Order {order_id} ab {o['status'] if o else 'nahi'} hai, dispatch nahi hua")
    return done


@app.delete("/api/orders/{order_id}/wrong")
def order_wrong_undo(order_id: int):
    o = db.clear_wrong(order_id)
    if not o:
        raise HTTPException(404, "Order not found")
    return o


class SpeakIn(BaseModel):
    text: str


@app.post("/api/speak")
async def speak(body: SpeakIn, request: Request):
    """One line the app says, in the owner's chosen voice (Sarvam "ritu") or the local
    Piper voice. 503 when neither is there: the browser then uses its own voice."""
    if not _paid_ok(request, "speak"):
        raise HTTPException(429, "Bahut zyada awaaz ek saath")
    if not tts.available():
        return JSONResponse({"error": "voice_not_installed"}, status_code=503)
    if not tts.clean(body.text):
        raise HTTPException(400, "Nothing to say")
    try:
        audio, kind = await asyncio.to_thread(tts.speak, body.text)
    except Exception as e:  # a broken model must never break the order flow
        return JSONResponse({"error": "tts", "message": (tts.last_problem or str(e))[:200]}, status_code=502)
    headers = {"Cache-Control": "private, max-age=86400"}
    if tts.engine() == "sarvam" and tts.last_problem:  # the local voice spoke instead of "ritu": not kept, and said
        headers = {"Cache-Control": "no-store", "X-Voice-Note": tts.last_problem}
    return Response(content=audio, media_type=kind, headers=headers)


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Browsers ask for /favicon.ico on their own; it was a 404 in the console (QA report, 12 Dec)."""
    return FileResponse(os.path.join(STATIC, "favicon.svg"), media_type="image/svg+xml",
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/{path:path}", include_in_schema=False)
def other_page(path: str):
    """A typed or shared link like /orders opens that page of the app (#orders), not a bare JSON
    404 (QA report 3, BUG-14)."""
    tab = path.strip("/")
    if tab not in {"order", "orders", "dispatch", "items", "reports", "pilot"}:
        raise HTTPException(404, "Not Found")  # /docs, /api/..., anything else: still a plain 404
    return RedirectResponse("/#" + tab, status_code=302)


_forget_bad_learned()  # at start: wrong learned words left by older code
