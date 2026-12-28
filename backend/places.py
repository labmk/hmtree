# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""Where people are from, chosen from a list rather than typed as coordinates.

WHY THIS REPLACED WHAT WAS HERE. The person page asked for a free-text address
and two numbers, `lat` and `lon`, with an optional lookup button that appeared
only when an external geocoder was configured. It never was: `HMTREE_GEOCODER`
is unset in the deployed manifest, so the button did not exist and the only way
to put anybody on the map was to find their coordinates yourself and type them
in. Measured on the live database before this change: **2 people of 207 had a
place at all, and ZERO had coordinates.** The map had been empty for the whole
life of the feature. That is not a feature people failed to use; it is one that
asked for something nobody has.

So: a bundled list, and you pick from it. `data/places.sqlite` holds 250
countries and 34,107 cities with their coordinates and their names in each
interface language — see tools/build_places.py for how it is made and what the
sources are.

TWO PROPERTIES THAT ARE THE POINT:

  * **Nothing leaves this machine.** The old suggest endpoint forwarded what
    you typed to a third-party geocoder, one request per pause in typing,
    while you typed a living relative's address. This one reads a local file.
    An app for a family's private history should not tell anyone else where
    the family lives.

  * **It works offline and it cannot 404.** A bundled file has no rate limit,
    no outage and no terms of service. hmtrip's build learned the same lesson
    from the other end when an upstream CSV started answering 429.

WHAT IS DELIBERATELY NOT HERE: street addresses. A house number is not
something this app should hold — it is the one field in a family tree that is
dangerous to leak and useless to the tree itself. The unit is a city, or a
country when that is all anybody remembers.
"""
import os
import sqlite3
import threading
import unicodedata

PLACES_DB = os.environ.get(
    "HMTREE_PLACES_DB",
    os.path.join(os.path.dirname(__file__), "..", "data", "places.sqlite"))

_local = threading.local()


def conn():
    """Read-only, one connection per thread.

    Read-only because the file is part of the image and must never be written:
    a stray write would put a journal beside a file the container may not be
    able to create one in, and would make the image's own data mutable, which
    it is not."""
    c = getattr(_local, "c", None)
    if c is None:
        path = os.path.abspath(PLACES_DB)
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        c.row_factory = sqlite3.Row
        _local.c = c
    return c


def available() -> bool:
    try:
        conn().execute("SELECT 1 FROM place LIMIT 1").fetchone()
        return True
    except sqlite3.Error:
        return False


def fold(s: str) -> str:
    """Must stay byte-identical in behaviour to tools/build_places.py's fold().

    NFKD rather than NFD, and Armenian is why: `Երևան` uses U+0587, the
    ligature ech-yiwn, while `Երեւան` spells it out, and U+0587 has only a
    COMPATIBILITY decomposition — under NFD the two spellings never match, and
    typing the one a phone keyboard produces returned nothing at all.

    If this and the builder ever disagree, search silently returns nothing for
    the affected spellings; there is a test that folds the same strings through
    both.
    """
    s = unicodedata.normalize("NFKD", s.strip().lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() or c.isspace() else " " for c in s).split())


# MATCH IN ANY LANGUAGE, SHOW IN THE READER'S.
#
# The first version also filtered the fold rows by the interface language, on
# the theory that a Russian reader searches in Russian. Measured against the
# live endpoint, that made an English interface unable to find `Ереван` at all
# — and typing Cyrillic is not ambiguous about what you mean, whatever the
# interface is set to. A family that reads the app in English still knows the
# city as Ереван, and somebody handed the phone will type whatever they know.
#
# Matching every spelling costs nothing: it is the same index, and GROUP BY
# already collapses a place matched through several of its names. Only the
# LABEL is language-dependent, and that is resolved separately below.
_SUGGEST = """
SELECT p.key, p.kind, p.cc, p.lat, p.lon, p.population,
       COALESCE((SELECT n.name FROM place_name n
                 WHERE n.key = p.key AND n.lang = :lang), p.name) AS label
FROM place_fold f JOIN place p ON p.key = f.key
WHERE f.fold LIKE :pfx
GROUP BY p.key
ORDER BY (p.kind = 'country') DESC, p.population DESC
LIMIT :limit
"""


def suggest(q: str, lang: str = "en", limit: int = 8):
    """Prefix search, countries first, then cities by population.

    Countries first because they are few and are what somebody means when they
    type `Арм` and stop; population next because with 34k cities the tail is
    full of villages that share a prefix with a capital, and nobody typing
    `Моск` wants Московский in Tajikistan.

    A prefix, not a substring: `LIKE 'ере%'` is an index range scan, while
    `LIKE '%ере%'` is a full table scan of 54k rows on every keystroke. If
    infix matching is ever wanted it needs FTS, not a slower LIKE.
    """
    q = (q or "").strip()
    if len(q) < 2 or not available():
        return []
    lang = lang if lang in ("en", "ru", "hy") else "en"
    pfx = fold(q)
    if not pfx:
        return []
    rows = conn().execute(_SUGGEST, {"lang": lang, "pfx": pfx + "%",
                                     "limit": max(1, min(int(limit), 25))}).fetchall()
    # A city is shown with its country, because `Москва` exists in Russia and
    # in Idaho and the list has to be choosable without a second thought.
    ccs = {r["cc"] for r in rows if r["kind"] == "city"}
    cname = country_names(ccs, lang)
    out = []
    for r in rows:
        out.append({
            "key": r["key"], "kind": r["kind"], "cc": r["cc"],
            "name": r["label"],
            "country": cname.get(r["cc"]) if r["kind"] == "city" else None,
            "label": (f'{r["label"]}, {cname[r["cc"]]}'
                      if r["kind"] == "city" and r["cc"] in cname else r["label"]),
            "lat": r["lat"], "lon": r["lon"],
        })
    return out


def country_names(ccs, lang: str = "en"):
    if not ccs:
        return {}
    keys = [f"c:{c}" for c in ccs]
    q = ",".join("?" * len(keys))
    rows = conn().execute(
        f"""SELECT p.cc, COALESCE((SELECT n.name FROM place_name n
                                   WHERE n.key = p.key AND n.lang = ?), p.name) AS label
            FROM place p WHERE p.key IN ({q})""", [lang, *keys]).fetchall()
    return {r["cc"]: r["label"] for r in rows}


def get(key: str, lang: str = "en"):
    """Resolve a key the client sent back.

    THE CLIENT SENDS A KEY, NEVER A LABEL AND COORDINATES. Those are derived
    here from the bundled file, so a person's stored place is always something
    that exists in the list and always agrees with its own pin — the browser
    cannot put `Yerevan` at the coordinates of Reykjavik, by accident or
    otherwise.
    """
    if not key or not available():
        return None
    lang = lang if lang in ("en", "ru", "hy") else "en"
    r = conn().execute(
        """SELECT p.key, p.kind, p.cc, p.lat, p.lon,
                  COALESCE((SELECT n.name FROM place_name n
                            WHERE n.key = p.key AND n.lang = ?), p.name) AS label
           FROM place p WHERE p.key = ?""", (lang, key)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["name"] = d["label"]               # before the country is appended
    if d["kind"] == "city":
        cn = country_names({d["cc"]}, lang).get(d["cc"])
        d["country"] = cn
        d["label"] = f'{d["label"]}, {cn}' if cn else d["label"]
    else:
        d["country"] = None
    return d


def label_for(key: str, lang: str) -> str:
    """What to print for a stored key, in the reader's language.

    A place is stored as a KEY, so the same person reads `Ереван` in Russian
    and `Երևան` in Armenian without anything being re-entered. That is the
    whole reason the label is not stored.
    """
    p = get(key, lang)
    return p["label"] if p else ""


# A key is `c:AM` or `g:616052`, and a uri's id may not hold a colon (contract
# spec §11: [A-Za-z0-9._-]), so the place entity's id (contract 1.30) is the
# key with a dot for the colon. Both directions here, nowhere else.
def item_id(key: str) -> str:
    return key.replace(":", ".", 1)


def key_of(item: str):
    """The list's key for an entity id, None when it is not the shape of one."""
    if isinstance(item, str) and len(item) > 2 and item[0] in "cg" and item[1] == ".":
        return item[0] + ":" + item[2:]
    return None


def page(q: str = "", lang: str = "en", offset: int = 0, limit: int = 50):
    """(rows, more) of the place entity's list: countries first, then cities by
    population, `offset` rows in; a search is one page of prefix hits."""
    limit = max(1, min(int(limit), 200))
    if (q or "").strip():
        return suggest(q, lang, min(limit, 25)), False
    if not available():
        return [], False
    lang = lang if lang in ("en", "ru", "hy") else "en"
    rows = conn().execute(
        """SELECT p.key, p.kind, p.cc, p.lat, p.lon,
                  COALESCE((SELECT n.name FROM place_name n
                            WHERE n.key = p.key AND n.lang = ?), p.name) AS name
           FROM place p ORDER BY (p.kind = 'country') DESC, p.population DESC, p.key
           LIMIT ? OFFSET ?""", (lang, limit + 1, offset)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    cname = country_names({r["cc"] for r in rows if r["kind"] == "city"}, lang)
    return [{"key": r["key"], "name": r["name"], "lat": r["lat"], "lon": r["lon"],
             "country": cname.get(r["cc"]) if r["kind"] == "city" else None} for r in rows], more
