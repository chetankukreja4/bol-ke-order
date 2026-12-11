"""Read the shop's item and party lists from a Busy export (CSV or .xlsx).

Busy's "List of Items" / "List of Accounts" exports often start with a title
block (company name, date). The header row is found by looking for a name
column in the first rows. Nothing here guesses a match for an order: it only
fills the lists the matcher already uses.
"""
import csv
import io
import itertools
import re

from rapidfuzz import fuzz

from .catalog import GENERIC_PARTY_WORDS, GROUP_WORDS, unit_from_word

MAX_ROWS = 20000
HEADER_SCAN = 10

ITEM_COLS = {
    "name": ["name", "item name", "item", "particulars", "naam", "item ka naam", "saamaan", "saman", "maal",
             "नाम", "आइटम", "सामान", "माल"],
    "code": ["code", "item code", "कोड"],
    "unit": ["unit", "main unit", "units", "uom", "ikai", "ikaai", "इकाई", "यूनिट"],
    "group": ["group", "item group", "parent group", "under"],
    "aliases": ["aliases", "spoken names", "alias", "print name"],
}
PARTY_COLS = {
    "name": ["name", "account name", "party name", "particulars", "naam", "party", "party ka naam",
             "नाम", "पार्टी", "पार्टी का नाम"],
    "group": ["group", "parent group", "under"],
    "aliases": ["aliases", "spoken names", "alias", "print name"],
}
CODE_RE =re.compile(r"[A-Z0-9_-]{1,12}")


class ImportProblem(Exception):
    """A file the app cannot read. The message is shown to shop staff."""


def _key(v):
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _grid(filename, data):
    name = (filename or "").lower()
    if name.endswith(".csv"):
        for enc in ("utf-8-sig", "cp1252", "latin-1"):  # latin-1 reads any byte
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:  # Excel in many countries saves CSV with ";" (or a tab) between columns
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;	|")
        except csv.Error:
            dialect = csv.excel
        return [[_cell(c) for c in row] for row in csv.reader(io.StringIO(text), dialect)]
    if name.endswith(".xlsx"):
        import openpyxl
        import zipfile
        try:  # an .xlsx is a zip: a tiny file can unpack to gigabytes (security report L-03)
            unpacked = sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist())
        except (zipfile.BadZipFile, ValueError):
            unpacked = 0
        if unpacked > 60 * 1024 * 1024 or unpacked > 200 * max(len(data), 1):
            raise ImportProblem("Ye Excel file bahut badi hai. CSV mein save karke dobara bhejein.")
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # corrupt file, password, not really xlsx
            raise ImportProblem("Ye Excel file khul nahi rahi. Ise .xlsx ya CSV mein dobara save karein.") from e
        # the sheet with a "Name" header, not just the one that was open when saved
        heads = set(ITEM_COLS["name"]) | set(PARTY_COLS["name"])
        sheet = next((ws for ws in wb.worksheets
                      if any(_key(c) in heads for row in ws.iter_rows(max_row=HEADER_SCAN, values_only=True) for c in row)),
                     wb.active)
        rows = itertools.islice(sheet.iter_rows(values_only=True), HEADER_SCAN + MAX_ROWS + 1)
        return [[_cell(c) for c in row] for row in rows]
    raise ImportProblem("Excel ko .xlsx ya CSV mein save karein")


def read_table(filename, data, kind="items"):
    """Rows as {lower-cased header: text}, starting under the header row.
    Busy's or Tally's masters XML (kind: items or parties) gives the same row shape."""
    from . import busy, tally
    if tally.looks_like_tally(data):
        try:
            return tally.master_rows(data, kind)
        except tally.TallyFileProblem as e:
            raise ImportProblem(str(e)) from e
    if busy.looks_like_xml(filename, data):
        try:
            return busy.master_rows(data, kind)
        except busy.BusyFileProblem as e:
            raise ImportProblem(str(e)) from e
    grid = _grid(filename, data)
    names = set(ITEM_COLS["name"]) | set(PARTY_COLS["name"])
    for i, row in enumerate(grid[:HEADER_SCAN]):
        heads = [_key(c) for c in row]
        if names & set(heads):
            break
    else:
        raise ImportProblem("Header nahi mila. Pehli line mein 'Name' column hona chahiye.")
    rows = []
    for row in grid[i + 1:i + 1 + MAX_ROWS]:
        if not any(row):
            continue
        rec = {}
        for j, h in enumerate(heads):
            if h and h not in rec:  # two columns named "Name": the first one wins
                rec[h] = row[j] if j < len(row) else ""
        rows.append(rec)
    return rows


def _pick(row, names):
    for n in names:
        if row.get(n):
            return row[n]
    return ""


def _unit(text):
    w = _key(text).rstrip(".")  # Busy writes "Pcs.", "Kgs.", "Ctn.", "Ltr."
    return unit_from_word(w) or (w.endswith("s") and unit_from_word(w[:-1])) or "piece"


def unknown_units(rows):
    """Unit words in the file the app does not know, with how many rows have each.
    Those rows are loaded as 'piece': the preview says so, so staff can fix the file."""
    out = {}
    for row in rows:
        raw = _pick(row, ITEM_COLS["unit"])
        w = _key(raw).rstrip(".")
        if w and not (unit_from_word(w) or (w.endswith("s") and unit_from_word(w[:-1]))):
            out[raw] = out.get(raw, 0) + 1
    return out


def _group(text):
    """Only a Busy group named exactly like an app group ("Soap", "Soaps",
    "Detergent"). "Masala Powder" or "Dalda" are not the detergent or dal group."""
    t = _key(text)
    for cand in (t, t[:-1] if t.endswith("s") else t):
        for g, words in GROUP_WORDS.items():
            if cand == g or cand in words:
                return g
    return None


def _spoken(a):
    """A spoken name must have letters and 3+ characters: a Busy alias like
    "10" or "GK" would otherwise match words said in every order."""
    return len(a) >= 3 and any(ch.isalpha() for ch in a)


def _aliases(name, extra):
    out, seen = [], set()
    split = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)  # "VectusTank Cool" is said "vectus tank cool"
    extra = ([split] if split != name else []) + list(extra)
    for n, a in enumerate([name] + [x for e in extra for x in re.split(r"[|,]", e)]):
        a = " ".join(t for t in _key(a).split() if any(ch.isalnum() for ch in t))  # "Ram & Sons" -> "ram", not "ram &"
        if a and a not in seen and len(a) <= 60 and (n == 0 or _spoken(a)):
            seen.add(a)
            out.append(a)
    return out[:30]


def _code(raw, used, prefix):
    code = re.sub(r"\s+", "", raw or "").upper()
    if CODE_RE.fullmatch(code) and code not in used:
        return code
    n = 1
    while f"{prefix}{n:03d}" in used:
        n += 1
    return f"{prefix}{n:03d}"


def _old_codes(existing):
    """Same name as before -> same code, so saved orders keep pointing at it."""
    return {e["name"].strip().lower(): e["code"] for e in existing or []}


def to_items(rows, existing=()):
    """Busy item rows -> (items in the Items page shape, skipped rows with a reason)."""
    items, skipped, names, used = [], [], set(), set()
    old = _old_codes(existing)
    used |= set(old.values())  # codes of earlier items are never handed to a new name
    for n, row in enumerate(rows, 1):
        name = _pick(row, ITEM_COLS["name"])
        if not name or len(name) > 80:
            skipped.append({"row": n, "name": name, "reason": "naam nahi"})
            continue
        if name.lower() in names:
            skipped.append({"row": n, "name": name, "reason": "dobara aaya"})
            continue
        names.add(name.lower())
        raw = _pick(row, ITEM_COLS["code"])
        want = re.sub(r"\s+", "", raw or "").upper()
        mine = old.get(name.lower())
        # the same file again: the item keeps its code (it is "used" only by itself)
        code = mine if mine and (not raw or want == mine) else _code(raw, used - ({mine} if mine else set()), "I")
        used.add(code)
        note = f"code {want} pehle se kisi aur item ka hai, isko {code} diya" if raw and want != code else None
        items.append({
            "code": code, "name": name, **({"note": note} if note else {}),
            "unit": _unit(_pick(row, ITEM_COLS["unit"])),
            "group": _group(_pick(row, ITEM_COLS["group"])),
            "aliases": _aliases(name, [row.get(c, "") for c in ITEM_COLS["aliases"]]),
        })
    return items, skipped


# Busy's own ledger groups that are never customers. Customers sit under
# "Sundry Debtors" or a shop-made sub-group of it ("Delhi Parties").
NOT_CUSTOMER = ("bank", "cash", "expense", "creditor", "dut", "tax", "capital", "loan", "income",
                "purchase", "sale", "stock", "asset", "liabilit", "reserve", "provision", "suspense",
                "deposit", "investment", "branch", "profit", "supplier", "vendor")


BUSY_HEADINGS = {"sundry debtors", "sundry creditors", "bank accounts", "bank od account", "cash-in-hand",
                 "cash in hand", "direct expenses", "indirect expenses", "direct incomes", "indirect incomes",
                 "duties & taxes", "duties and taxes", "capital account", "current assets", "current liabilities",
                 "fixed assets", "investments", "loans (liability)", "loans & advances (asset)", "purchase accounts",
                 "sales accounts", "stock-in-hand", "provisions", "reserves & surplus", "suspense account"}


def _customer_group(group):
    """'Sundry Debtors' and shop-made sub-groups ('Wholesale Parties') are customers;
    Busy's bank / expense / tax / supplier groups are not. Whole words only, so
    'wholesale' is not 'sale'."""
    g = _key(group)
    if not g or "debtor" in g:
        return True
    words = re.findall(r"[a-z]+", g)
    return not any(w.startswith(stem) for w in words for stem in NOT_CUSTOMER)


TEMPLATE_HEADERS = {
    "items": ["Name", "Unit", "Spoken names", "Code"],
    "parties": ["Name", "Spoken names"],
}
TEMPLATE_HELP = {
    "items": [
        "Kaise bharein (pehli sheet mein, ek line = ek item)",
        "Name: item ka poora naam, jaise 'PVC Pipe 1 inch 6kg' ya 'Elbow 1 inch Heavy'. Zaroori.",
        "Unit: {units}. Khaali chhodein to 'piece'.",
        "Spoken names: staff phone par jo bolte hain, comma se alag, jaise 'inchy heavy, heavy elbow'.",
        "Code: optional. Khaali chhodein to app khud banayega (I001, I002...).",
        "Rate ya price mat bharein: app prices save nahi karta.",
        "Bhar kar Items tab mein 'Busy / Excel se items laayein' se file chunein, preview dekh kar Haan dabayein.",
    ],
    "parties": [
        "Kaise bharein (pehli sheet mein, ek line = ek party / customer)",
        "Name: dukaan ya party ka naam, jaise 'Shree Ganesh Hardware'. Zaroori.",
        "Spoken names: staff jo bolte hain, comma se alag, jaise 'ganesh wale, ganesh bhai'.",
        "Bhar kar Items tab mein 'Busy / Excel se parties laayein' se file chunein.",
    ],
}


def template(kind, units=()):
    """An empty .xlsx to fill by hand: header row only (no example rows that
    could be imported by mistake) and a second sheet that says how to fill it."""
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Items" if kind == "items" else "Parties"
    ws.append(TEMPLATE_HEADERS[kind])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCD", (36, 12, 44, 12)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    help_ws = wb.create_sheet("Kaise bharein")
    for line in TEMPLATE_HELP[kind]:
        help_ws.append([line.format(units=", ".join(units))])
    help_ws.column_dimensions["A"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_parties(rows, existing=()):
    """Busy account rows -> (parties, skipped). A Busy account list also has
    banks, expenses and suppliers; rows under those groups are skipped."""
    parties, skipped, names = [], [], set()
    old = _old_codes(existing)
    used = set(old.values())
    heading = ""  # a "grouped" Busy export puts the group name on its own row above its accounts
    has_group = any(_pick(r, PARTY_COLS["group"]) for r in rows)
    multi = any(sum(1 for v in r.values() if v) > 1 for r in rows)  # accounts carry a balance etc.
    for n, row in enumerate(rows, 1):
        name = _pick(row, PARTY_COLS["name"])
        if not name or len(name) > 80:
            skipped.append({"row": n, "name": name, "reason": "naam nahi"})
            continue
        name_only = sum(1 for v in row.values() if v) == 1
        if _key(name) in BUSY_HEADINGS or "sundry" in _key(name) or (multi and not has_group and name_only):
            heading = name
            skipped.append({"row": n, "name": name, "reason": "group heading"})
            continue
        if not _customer_group(_pick(row, PARTY_COLS["group"]) or heading):
            skipped.append({"row": n, "name": name, "reason": "customer nahi"})
            continue
        if name.lower() in names:
            skipped.append({"row": n, "name": name, "reason": "dobara aaya"})
            continue
        names.add(name.lower())
        first_two = " ".join(name.split()[:2])
        code = old.get(name.lower()) or _code("", used, "P")
        used.add(code)
        parties.append({
            "code": code, "name": name,
            "aliases": _aliases(name, [first_two] + [row.get(c, "") for c in PARTY_COLS["aliases"]]),
        })
    # Staff say "Gupta ko" or "Gupta ji ko". When only one party starts with
    # that word, it is a spoken name; when several do, the app asks which one.
    firsts = {}
    for p in parties:
        w = _key(p["name"]).split()[0]
        firsts.setdefault(w, []).append(p)
    for w, ps in firsts.items():
        # "Shiv" next to "Shiva": speech-to-text swaps these, so neither becomes a spoken name
        close = any(o != w and fuzz.ratio(o, w) >= 80 for o in firsts)
        if len(ps) == 1 and _spoken(w) and w not in GENERIC_PARTY_WORDS and not close:
            ps[0]["aliases"] = _aliases(ps[0]["name"], [", ".join(ps[0]["aliases"][1:]), w, f"{w} ji"])
    return parties, skipped
