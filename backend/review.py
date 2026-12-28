# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""The review list: everything the app is not sure about, in one place.

Marking a value as inferred is only half a feature. It tells you the data is
soft; it gives you no way to firm it up. Without this, the 48 inferred sexes
in the live tree would stay inferred forever, because finding them means
opening 58 cards one at a time and remembering which you had checked.

So: one queue, ordered by how cheap it is to fix.

  sex_guessed    we derived it from the name. A human says yes or corrects it,
                 and the guess becomes a record. Highest value — it is one tap
                 and it retires a flag that otherwise pollutes every export.
  sex_missing    not even a guess.
  birth_missing  no birth information at all.
  birth_partial  a year but no month or day, or wording we could not parse.
  death_missing  born before a plausible living cutoff, nothing recorded.
  surname_missing

A DISMISSAL IS A REAL ANSWER. "Nobody alive knows my great-grandmother's
birthday" is a finding, not an unfinished task, and a list that keeps asking
is a list people stop opening. Dismissals are stored per person and field, so
an item leaves the queue without anything being invented to fill it.

Write access is required — this edits records, so it only ever offers items
the user could edit by hand anyway.
"""
import json

from . import db

# Someone born before this and not recorded as dead is probably dead, and is
# worth asking about. Deliberately conservative: 1930 keeps the question off
# living relatives, where guessing at a death date would be grotesque.
LIKELY_DEAD_BEFORE = 1930

KINDS = ("sex_guessed", "sex_missing", "birth_missing", "birth_partial",
         "death_missing", "surname_missing")


def _name(c, pid):
    r = c.execute("SELECT given,surname FROM name WHERE person_id=? "
                  "ORDER BY is_primary DESC, id LIMIT 1", (pid,)).fetchone()
    if not r:
        return f"#{pid}"
    return " ".join(x for x in (r["given"], r["surname"]) if x) or f"#{pid}"


def items(tree_ids, writable, limit=400):
    """Everything open, newest question first within each kind."""
    if not tree_ids:
        return {"items": [], "counts": {}}
    c = db.conn()
    q = ",".join("?" * len(tree_ids))
    rows = [dict(r) for r in c.execute(
        f"SELECT DISTINCT p.* FROM person p JOIN person_tree pt ON pt.person_id=p.id "
        f"WHERE pt.tree_id IN ({q})", tree_ids)]
    done = {(r["person_id"], r["field"]) for r in c.execute("SELECT person_id,field FROM review_ok")}

    out = []
    for p in rows:
        pid = p["id"]
        if pid not in writable:
            continue

        def add(kind, current=None, extra=None):
            if (pid, kind) in done:
                return
            out.append({"person_id": pid, "name": _name(c, pid), "kind": kind,
                        "current": current, **(extra or {})})

        if p["sex_guessed"] and p["sex"] in ("M", "F"):
            add("sex_guessed", p["sex"])
        elif p["sex"] not in ("M", "F"):
            add("sex_missing", p["sex"] or "U")

        if not p["birth_text"] and not p["birth_y"]:
            add("birth_missing")
        elif p["birth_y"] and not (p["birth_m"] and p["birth_d"]):
            add("birth_partial", p["birth_text"] or str(p["birth_y"]))

        if (p["birth_y"] and p["birth_y"] < LIKELY_DEAD_BEFORE
                and not p["death_text"] and not p["death_y"]):
            add("death_missing", extra={"born": p["birth_y"]})

        nm = c.execute("SELECT surname FROM name WHERE person_id=? "
                       "ORDER BY is_primary DESC, id LIMIT 1", (pid,)).fetchone()
        if not nm or not (nm["surname"] or "").strip():
            add("surname_missing")

    order = {k: i for i, k in enumerate(KINDS)}
    out.sort(key=lambda x: (order.get(x["kind"], 99), x["name"]))
    counts = {}
    for x in out:
        counts[x["kind"]] = counts.get(x["kind"], 0) + 1
    return {"items": out[:limit], "counts": counts, "total": len(out)}


# ------------------------------------------------------------ completeness

# The fields the score counts, in display order. Each entry is
# (key, applicable(person, ctx) -> bool, filled(person, ctx) -> bool).
#
# APPLICABILITY IS THE WHOLE DESIGN. A flat "filled / total" over every column
# cannot reach 100% and therefore says nothing: a great-grandmother will never
# have a death date if she is alive, never a Telegram handle if she is not, and
# a score permanently stuck at 44% is a number people stop looking at. So a
# field counts in the denominator only when it is a question that has an
# answer, and the same conservative cutoff the queue above uses (LIKELY_DEAD_
# BEFORE) decides which side of that line a person falls on.
#
# The consequence worth stating plainly: the denominator is not the same for
# everybody, so this is "how much of what we could know do we know", not a
# count of empty boxes. That is the number that goes up when you do the work.
COMPLETENESS_FIELDS = ("given", "surname", "sex", "birth", "death",
                       "photo", "place", "note", "contact")


def _probably_alive(p):
    if p["death_text"] or p["death_y"]:
        return False
    # No birth year at all: assume dead rather than alive. Undated people are
    # overwhelmingly the older imported ones, and asking for the phone number
    # of someone born in 1880 is how a metric loses its credibility.
    return bool(p["birth_y"]) and p["birth_y"] >= LIKELY_DEAD_BEFORE


def completeness(tree_ids, person_ids=None):
    """How much of what could be known about these people is recorded.

    Returns the overall percentage plus a per-field breakdown, because a single
    number nobody can decompose is a number nobody trusts — the breakdown is
    what turns "61%" into "the photographs are the gap".
    """
    empty = {"percent": 0, "filled": 0, "applicable": 0, "people": 0, "fields": []}
    if not tree_ids:
        return empty
    c = db.conn()
    q = ",".join("?" * len(tree_ids))
    rows = [dict(r) for r in c.execute(
        f"SELECT DISTINCT p.* FROM person p JOIN person_tree pt ON pt.person_id=p.id "
        f"WHERE pt.tree_id IN ({q})", tree_ids)]
    if person_ids is not None:
        rows = [p for p in rows if p["id"] in person_ids]
    if not rows:
        return empty

    ids = [p["id"] for p in rows]
    inq = ",".join("?" * len(ids))
    names, photos = {}, set()
    for r in c.execute(f"SELECT person_id,given,surname FROM name WHERE person_id IN ({inq}) "
                       f"ORDER BY is_primary DESC,id", tuple(ids)):
        names.setdefault(r["person_id"], (r["given"] or "", r["surname"] or ""))
    for r in c.execute(f"SELECT DISTINCT person_id FROM media WHERE kind='photo' "
                       f"AND person_id IN ({inq})", tuple(ids)):
        photos.add(r["person_id"])
    # A dismissal is a real answer here too: "nobody alive knows her birthday"
    # settles the question, so it must not hold the score down forever.
    dismissed = {}
    for r in c.execute("SELECT person_id,field FROM review_ok"):
        dismissed.setdefault(r["person_id"], set()).add(r["field"])

    tally = {k: [0, 0] for k in COMPLETENESS_FIELDS}      # [filled, applicable]
    for p in rows:
        pid = p["id"]
        given, surname = names.get(pid, ("", ""))
        alive = _probably_alive(p)
        told = dismissed.get(pid, ())
        try:
            links = json.loads(p.get("links") or "{}")
        except Exception:
            links = {}

        state = {
            "given":   (True, bool(given.strip())),
            "surname": (True, bool(surname.strip()) or "surname_missing" in told),
            "sex":     (True, p["sex"] in ("M", "F") and not p["sex_guessed"]),
            "birth":   (True, bool(p["birth_text"] or p["birth_y"])
                        or "birth_missing" in told),
            # Only asked of people who are probably no longer alive.
            "death":   (not alive, bool(p["death_text"] or p["death_y"])
                        or "death_missing" in told),
            "photo":   (True, pid in photos),
            "place":   (True, bool(p.get("place_key") or (p.get("address") or "").strip())),
            "note":    (True, bool((p.get("note") or "").strip())),
            # Ways to reach someone only make sense while they can be reached.
            "contact": (alive, bool(links)),
        }
        for k, (applies, filled) in state.items():
            if not applies:
                continue
            tally[k][1] += 1
            if filled:
                tally[k][0] += 1

    filled = sum(v[0] for v in tally.values())
    applicable = sum(v[1] for v in tally.values())
    return {
        "percent": round(100 * filled / applicable) if applicable else 0,
        "filled": filled, "applicable": applicable, "people": len(rows),
        "fields": [{"key": k, "filled": tally[k][0], "applicable": tally[k][1]}
                   for k in COMPLETENESS_FIELDS],
    }


def dismiss(actor, pid, kind):
    """Record 'this is genuinely not known' so the queue stops asking."""
    db.conn().execute(
        "INSERT OR REPLACE INTO review_ok(person_id,field,at,by) VALUES(?,?,?,?)",
        (pid, kind, db.now(), actor))
    db.conn().commit()
    db.record_change(actor, "review.dismiss", pid, {"field": kind})


def undismiss(pid, kind):
    db.conn().execute("DELETE FROM review_ok WHERE person_id=? AND field=?", (pid, kind))
    db.conn().commit()
