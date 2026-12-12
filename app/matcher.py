"""Fuzzy matching of spoken item and party names against the catalog.

Rules (all in plain code):
* A strong, clear match (score >= 88 and well ahead of the next item) is accepted.
* A generic word like "sabun" maps to a group -> ask which brand.
* Anything weaker is never guessed: we return the top three and ask.
"""
import re

from rapidfuzz import fuzz

from .catalog import (AMBIGUOUS_PARTY_WORDS, CATALOG, GENERIC_PARTY_WORDS, GROUP_LABEL, GROUP_WORDS,
                      ITEMS_BY_CODE, PARTIES, PARTIES_BY_CODE, on_items_change, on_parties_change)
from .textnorm import is_size, norm, parse_number_at

STRONG = 88
WEAK = 55
LEAD = 8
WORD_NEAR = 76  # a suggestion must share a word with what was said ("rooh afza" is not Maaza)
MAX_CHOICES = 8  # a "which brand?" question never lists more than this

_ITEM_INDEX = []
_ITEM_WORDS = set()  # every word in an item name or spoken name
_BRANDS = set()  # first words shared by 3+ items ("prakash", "vectus")
_NO_BRAND = {}  # (name without its brand, code) -> the brand dropped


@on_items_change
def rebuild_item_index():
    _ITEM_INDEX[:] = [(norm(a), it["code"]) for it in CATALOG for a in it["aliases"] + [it["name"]] if norm(a)]
    _ITEM_WORDS.clear()
    _ITEM_WORDS.update(w for a, _ in _ITEM_INDEX for w in a.split())
    # Staff drop the brand on a list full of it: "elbow 1 inch" for "Astral Elbow 1''",
    # "sumercible dedh hp water" for "Crompton Sumercible 1.5hp Water".
    firsts = {}
    for it in CATALOG:
        w = (norm(it["name"]).split() or [""])[0]
        firsts[w] = firsts.get(w, 0) + 1
    _BRANDS.clear()
    _BRANDS.update(w for w, n in firsts.items() if n >= 3 and w.isalpha())
    _NO_BRAND.clear()
    if not _BRANDS:
        return  # a list without brands (the samples): names stay whole
    # Every item gets it, not only the big brand: "elbow 1 inch" with Astral and Prince
    # Elbow 1" on the list is a tie, and the app asks which.
    dropped = [((" ".join(a.split()[1:]), code), a.split()[0]) for a, code in list(_ITEM_INDEX)
               if len(a.split()) >= 3 and a.split()[0].isalpha()]
    _ITEM_INDEX.extend(e for e, _ in dropped)
    _NO_BRAND.update(dropped)
    _ITEM_WORDS.clear()
    _ITEM_WORDS.update(w for a, _ in _ITEM_INDEX for w in a.split())


rebuild_item_index()
_PARTY_INDEX = []
_PARTY_INDEX_SET = {}  # exact phrase -> party, except phrases that could mean two parties


@on_parties_change
def rebuild_party_index():
    _PARTY_INDEX[:] = [(norm(a), p["code"]) for p in PARTIES for a in p["aliases"] + [p["name"]] if norm(a)]
    _PARTY_INDEX_SET.clear()
    for alias, code in _PARTY_INDEX:
        if alias not in AMBIGUOUS_PARTY_WORDS:
            _PARTY_INDEX_SET[alias] = code


rebuild_party_index()
_GROUP_INDEX = {norm(w): g for g, words in GROUP_WORDS.items() for w in words}


def _ngrams(tokens, max_n=3):
    grams = []
    for n in range(1, max_n + 1):
        for i in range(len(tokens) - n + 1):
            grams.append(" ".join(tokens[i:i + n]))
    return grams


_INCH_RE = re.compile(r"(\d)inch\b")


SUBSET = 90  # every word said is in the name, in order ("ganga tank" in "Ganga Tank Health T/L")
SUBSET_EXTRA = 2  # ...less a little for each name word not said, so the plain name comes first


def _subset(said, alias_words):
    if len(said) < 2 or len(alias_words) <= len(said):
        return 0
    k, gaps, first = 0, 0, None
    for w in said:
        start = k
        while k < len(alias_words) and not _same_word(w, alias_words[k]):
            k += 1
        if k == len(alias_words):
            return 0
        if first is not None:
            gaps += k - start  # "prakash pipe" is closer to "Prakash Pipe Asper" than "Prakash Socket Pvc Pipe"
        first = k if first is None else first
        k += 1
    extra = [w for w in alias_words if len(w) > 1]  # "t l" from "T/L" is not a word staff say
    return SUBSET - SUBSET_EXTRA * (max(0, len(extra) - len(said)) + gaps)


def _same_word(w, a):
    return w == a or (len(w) >= 4 and fuzz.ratio(w, a) >= 85)


MISSING_WORD = 10  # a word said that the name does not have ("bend" said, "Door Tee" offered)


def _score(phrase_tokens, alias):
    best = _subset(phrase_tokens, alias.split())
    for g in _ngrams(phrase_tokens, 5):  # long names: "crompton sumercible 1hp oil"
        # avoid tiny fragments matching long aliases ("ka" ~ "kachi ghani")
        if len(g) < 3 and g != alias:
            continue
        s = fuzz.ratio(_INCH_RE.sub(r"\1", g), _INCH_RE.sub(r"\1", alias))  # "4x3" = "4x3inch"
        if s < 100 and " " in g and sorted(g.split()) == sorted(alias.split()):
            s = 100  # the same words in another order: "gold (wala) lux" is "Lux Gold", not "lux" = Lux Soap
        if s == 100:  # an exact longer phrase beats a shorter one ("sarson tel" > "tel")
            s += 10 * (len(g.split()) - 1)
        if s > best:
            best = s
    return best


SIZE_MISS = 20  # a size said that the name does not have
SIZE_CLASH = 20  # ...and the name has another size of that kind ("1inch" said, "2inch" in the name)
SIZE_EXTRA = 5  # a size in the name that was not said ("10stage"): only breaks ties


def _size_core(t):
    """'2x1inch' and '2x1' are the same size (a cross size is often said without 'inch')."""
    return re.sub(r"(inch|mm)$", "", t) if "x" in t else re.sub(r"inch$", "", t)  # "110 by 63" = 110x63mm


def _size_kind(t):
    return "x" if "x" in t else re.sub(r"[\d.]+", "", t)


def _sizes(tokens):
    return {_size_core(t) for t in tokens if is_size(t)}


def _ranked(phrase, index):
    tokens = norm(phrase).split()
    sizes = _sizes(tokens)
    words = [t for t in tokens if not is_size(t)]
    brands = _BRANDS.intersection(tokens)
    best = {}
    for alias, code in index:
        if brands and (alias, code) in _NO_BRAND:
            continue  # the brand was said ("vectus tank"): only whole names count
        if not sizes:
            s = _score(tokens, alias)
        else:
            # letters and sizes apart: "3inch elbow heavy" is Elbow 3", not Elbow 1" with closer letters
            a_tokens = alias.split()
            a_sizes = _sizes(a_tokens)
            a_words = " ".join(t for t in a_tokens if not is_size(t))
            s = _score(words, a_words) if words and a_words else (100 if not words and not a_words else 0)
            aw = a_words.split()
            s -= MISSING_WORD * sum(1 for w in words if len(w) >= 3 and w.isalpha() and not any(_same_word(w, a) for a in aw))
            for z in sizes - a_sizes:
                s -= SIZE_MISS + (SIZE_CLASH if any(_size_kind(a) == _size_kind(z) for a in a_sizes) else 0)
            s -= SIZE_EXTRA * len(a_sizes - sizes)
        if s > best.get(code, 0):
            best[code] = s
    return sorted(best.items(), key=lambda kv: -kv[1])


def item_option(code, score=None):
    it = ITEMS_BY_CODE[code]
    o = {"code": code, "name": it["name"], "unit": it["unit"]}
    if score is not None:
        o["score"] = round(score)
    return o


def match_item(phrase: str):
    """Returns dict(status, item, options, group).

    status: "ok" (sure), "choose" (generic word, pick brand),
            "unsure" (close but not sure), "unknown" (no good match), "missing".
    """
    tokens = norm(phrase).split()
    if not tokens:
        return {"status": "missing", "item": None, "options": [], "group": None}
    ranked = _ranked(phrase, _ITEM_INDEX)
    if not ranked:
        return {"status": "unknown", "item": None, "options": [], "group": None}
    top_code, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0

    group = next((_GROUP_INDEX[t] for t in tokens if t in _GROUP_INDEX), None)
    if group is None:
        group = next((_GROUP_INDEX[g] for g in _ngrams(tokens, 3) if g in _GROUP_INDEX), None)

    if top >= STRONG and (top - second >= LEAD or ranked[1][0] == top_code):
        # An exact spoken name ("toor dal", "haldi powder") is never a guess, even
        # if it contains a generic word and the item sits outside that group.
        if group is None or ITEMS_BY_CODE[top_code]["group"] == group or top >= 100:
            return {"status": "ok", "item": item_option(top_code, top), "options": [], "group": group}
    if group is not None:
        in_group = [i["code"] for i in CATALOG if i["group"] == group]
        if len(in_group) > MAX_CHOICES:  # big real lists: the closest few of the group
            score = dict(ranked)
            in_group = sorted(in_group, key=lambda c: -score.get(c, 0))[:MAX_CHOICES]
        if in_group:
            return {"status": "choose", "item": None, "options": [item_option(c) for c in in_group], "group": group}
        group = None  # nothing in that group: fall back to the closest names
    near = [c for c, s in ranked[3:MAX_CHOICES] if s >= top - 2]  # "vectus tank 500 litre": five models tie
    opts = [item_option(c, s) for c, s in ranked[:3 + len(near)]]
    # Only a name that sounds like what was said is offered: on 208 items "rooh afza" scored
    # 75 on Maaza and Colgate Toothbrush, "fevicol" 55 on Wheel (audit, 12 Dec). "colget" keeps
    # Colgate, "britania" keeps the Britannia items.
    close = [o for o, (c, s) in zip(opts, ranked) if s >= WEAK and _sounds_like(tokens, c)]
    if top >= WEAK and close:
        return {"status": "unsure", "item": None, "options": close, "group": None}
    return {"status": "unknown", "item": None, "options": opts, "group": None}


def _sounds_like(tokens, code):
    """A word said (3+ letters) is near a word of the item's names, or the words run together are."""
    said = [t for t in tokens if len(t) >= 3]
    if not said:
        return True  # nothing to compare: keep the old rule
    it = ITEMS_BY_CODE[code]
    names = [norm(a) for a in it["aliases"] + [it["name"]] if norm(a)]
    words = {w for a in names for w in a.split()} | {a.replace(" ", "") for a in names}
    whole = "".join(tokens)
    return any(fuzz.ratio(t, w) >= WORD_NEAR for t in said + [whole] for w in words)


def group_label(group):
    return GROUP_LABEL.get(group, group or "item")


def party_option(code):
    return {"code": code, "name": PARTIES_BY_CODE[code]["name"]}


_POLITE = {norm(w) for w in ["ji", "jee", "sahab", "saab", "sab", "bhai", "bhaiya", "bhaisahab", "sir", "seth",
                              "lala", "babu", "wale", "wala", "vale", "ka", "ko", "ke", "ki", "haan", "han"]}


def _lead(phrase):
    """First real name word: 'shree ganesh hardware' -> 'ganesh'."""
    words = phrase.split()
    return next((w for w in words if w not in _POLITE and w not in GENERIC_PARTY_WORDS), words[0])


def find_party(text: str):
    """Look for a party anywhere in the text. Returns (result, matched_phrase)."""
    tokens = norm(text).split()
    # a number ("10 carton") or a fragment of it never names a party
    grams = [g for g in _ngrams(tokens, 3) if any(ch.isalpha() for ch in g)]
    # exact ambiguous words first ("sharma" alone)
    for g in sorted(grams, key=lambda g: -len(g.split())):
        if g in _PARTY_INDEX_SET:
            code = _PARTY_INDEX_SET[g]
            return {"status": "ok", "party": party_option(code), "options": []}, g
    for g in grams:
        if g in AMBIGUOUS_PARTY_WORDS:
            opts = [party_option(c) for c in AMBIGUOUS_PARTY_WORDS[g]]
            return {"status": "choose", "party": None, "options": opts}, g
    per_code = {}  # code -> (best score, phrase)
    for g in grams:
        words = [w for w in g.split() if w not in _POLITE]
        if len(g) < 3 or not words:  # "ji sahab" is politeness, not "Jain Sahab"
            continue
        for alias, code in _PARTY_INDEX:
            if fuzz.ratio(_lead(g), _lead(alias)) < 75:  # the name itself must be close
                continue
            s = fuzz.ratio(g, alias)
            if s > per_code.get(code, (0, None))[0]:
                per_code[code] = (s, g)
    ranked = sorted(per_code.items(), key=lambda kv: -kv[1][0])
    if ranked and ranked[0][1][0] >= STRONG:
        best_code, (best, phrase) = ranked[0]
        close = [c for c, (s, _) in ranked[1:] if s >= STRONG and best - s < LEAD]
        if close:  # "Shiv Trader": Shiv Traders or Shiva Traders? ask, never guess
            opts = [party_option(c) for c in [best_code] + close[:2]]
            return {"status": "choose", "party": None, "options": opts}, phrase
        return {"status": "ok", "party": party_option(best_code), "options": []}, phrase
    return {"status": "missing", "party": None, "options": []}, None




_PLAIN = {0: ["1", "ek", "one"], 1: ["2", "do", "two"], 2: ["3", "tin", "three"]}
_FILLER = {"number", "nambar", "wala", "vala", "wali", "vali", "ji", "hai", "bhai"}


def option_number(text: str):
    """0, 1 or 2 when the whole answer is an option number ("1", "do", "number 2"), else None.
    Such a number picks an option; it is not a quantity."""
    short = [w for w in norm(text).split() if w not in _FILLER]
    if len(short) == 1:
        for idx, words in _PLAIN.items():
            if short[0] in {norm(w) for w in words}:
                return idx
    return None


def choose_from(text: str, options, kind="item"):
    """Pick one of the offered options from a spoken answer.

    Accepts the name ("Lux"), an ordinal ("pehla", "doosra", "first", "1"),
    or a fresh name from the full catalog.
    """
    t = norm(text)
    # "pehla", "doosra", "second one": an ordinal. Plain numbers ("ek", "do", "2") count only in a
    # short answer ("do", "number 2"): in "Lux de do" the "do" is the verb, and Lux is the answer.
    ordinals = {0: ["pehla", "pahla", "pehle", "pehli", "first", "pela"],
                1: ["dusra", "dusre", "dusri", "second"],
                2: ["tisra", "tisre", "tisri", "third"]}
    toks = t.split()
    for idx, words in ordinals.items():
        if idx < len(options) and any(norm(w) in toks for w in words):
            return options[idx]
    idx = option_number(text)
    if idx is not None and idx < len(options):
        return options[idx]
    short = [w for w in toks if w not in _FILLER]
    said = _sizes(toks)
    if kind == "item" and not said:  # "6 kilo wala" to "Pn-4 ya Pn-6?": the class
        for k in range(len(toks) - 1):
            v, used = parse_number_at(toks, k)
            if isinstance(v, int) and 1 <= v <= 20 and k + used < len(toks) and toks[k + used] in ("kg", "kilo", "kgs"):
                said = {f"{v}kg"}
    if kind == "item" and said:  # "1 inch wala" to "Astral Elbow 1\" ya Astral Elbow 2\"?"
        fits = [o for o in options if said <= _sizes(norm(o["name"]).split())]
        if len(fits) == 1:
            return fits[0]
    if kind == "item":  # "sticker wala", "free wala": a word only one option has
        names = [set(norm(o["name"]).split()) for o in options]
        for w in short:
            if len(w) >= 3 and w.isalpha():
                hits = [o for o, ws in zip(options, names) if w in ws]
                if len(hits) == 1 and len(options) > 1:
                    return hits[0]
    index = _ITEM_INDEX if kind == "item" else _PARTY_INDEX
    allowed = {o["code"] for o in options}
    ranked = [(c, s) for c, s in _ranked(text, index) if c in allowed]
    if ranked and ranked[0][1] >= 75 and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= 5):
        return next(o for o in options if o["code"] == ranked[0][0])
    return None


def is_brand(word):
    """A brand on a big list ("prakash", "vectus"): "teen vectus tank" is 3 of it."""
    return word in _BRANDS


def is_item_word(word):
    """A word of some item's name ("pas" in "Pass Pass Pulse"): never thrown away as talk."""
    return word in _ITEM_WORDS
