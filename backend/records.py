# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""The records browser: every person and every family, including the broken ones.

The normal interface can only show you what the canvas can draw, and that is
precisely the wrong tool for fixing structural damage — a person who belongs
to no tree is invisible there, and a union whose two partners are the same
person renders as something that merely looks odd. Both existed in the live
database and neither was reachable from the UI.

So this view starts from the tables rather than from the graph. It lists rows,
flags the ones that do not make sense, and lets an administrator repoint,
detach, merge or delete them.

MERGE IS THE IMPORTANT OPERATION. The failure that produced the mess was one
person entered twice, and deleting the duplicate is the wrong fix: the
duplicate is the one holding a marriage and a child. Merging moves every
relation off the duplicate first and deletes it afterwards, so nothing is
orphaned in the process. Delete is kept for genuine debris — a record with no
name, no tree and no relations.

Everything here is admin-only and every call is written to the change log,
because these are the operations that can quietly destroy a family's history.
"""
import os

from . import db

ISSUE_HELP = {
    "no_tree": "belongs to no tree, so nothing in the interface can reach it",
    "no_name": "has no name record at all",
    "self_union": "a family whose two partners are the same person",
    "twin_partners": "both partners have the same name — usually one person entered twice",
    "dangling_partner": "a partner id that no longer exists",
    "empty_union": "a family with no partners left",
    "orphan_partner": "a partner who belongs to no tree",
    "duplicate": "same name and birth year as another record",
}


def _name(c, pid):
    if not pid:
        return None
    r = c.execute("SELECT given,surname FROM name WHERE person_id=? "
                  "ORDER BY is_primary DESC, id LIMIT 1", (pid,)).fetchone()
    if not r:
        return f"#{pid}"
    return (" ".join(x for x in (r["given"], r["surname"]) if x)).strip() or f"#{pid}"


def _trees_of(c, pid):
    return [r["tree_id"] for r in c.execute(
        "SELECT tree_id FROM person_tree WHERE person_id=?", (pid,))]


def people(q="", only_issues=False, limit=500):
    c = db.conn()
    rows = [dict(r) for r in c.execute("SELECT * FROM person ORDER BY id")]
    # name+birth collisions, computed once rather than per row.
    #
    # A COLLISION NEEDS A BIRTH YEAR, and this is not tidiness. Keyed on the
    # name alone the check flagged **46 of the live tree's 207 people and not
    # one of them was a duplicate** (measured 2026-09-12): 8 people recorded as
    # `сын`, 4 as `дочь`, 3 as `реб.` — different children of different
    # families, sharing a placeholder because nobody knew the name, and sharing
    # a NULL birth year because nobody knew that either. NULL is not a value
    # two records can agree on.
    #
    # It costs nothing real: a person entered twice from two imports carries
    # the same birth year in both copies whenever the year is known at all, so
    # the strong case still fires. What it buys is the flag meaning something —
    # the count now sits on the closed Records summary in the warning colour,
    # and a warning that is always lit is one nobody reads.
    seen = {}
    for p in rows:
        if p["birth_y"] is None:
            continue
        k = (_name(c, p["id"]).lower(), p["birth_y"])
        seen.setdefault(k, []).append(p["id"])
    dupes = {i for ids in seen.values() if len(ids) > 1 for i in ids}

    out = []
    for p in rows:
        nm = _name(c, p["id"])
        trees = _trees_of(c, p["id"])
        issues = []
        if not trees:
            issues.append("no_tree")
        if not c.execute("SELECT 1 FROM name WHERE person_id=?", (p["id"],)).fetchone():
            issues.append("no_name")
        if p["id"] in dupes:
            issues.append("duplicate")
        if only_issues and not issues:
            continue
        if q and q.lower() not in nm.lower() and q != str(p["id"]):
            continue
        out.append({
            "id": p["id"], "name": nm, "sex": p["sex"],
            "sex_guessed": p["sex_guessed"],
            "birth": p["birth_text"], "death": p["death_text"],
            "trees": trees, "issues": issues,
            "unions": [r["id"] for r in c.execute(
                "SELECT id FROM union_ WHERE a_id=? OR b_id=?", (p["id"], p["id"]))],
            "children_of": [r["union_id"] for r in c.execute(
                "SELECT union_id FROM child WHERE person_id=?", (p["id"],))],
            "media": c.execute("SELECT COUNT(*) n FROM media WHERE person_id=?",
                               (p["id"],)).fetchone()["n"],
        })
    return out[:limit]


def families(q="", only_issues=False, limit=500):
    c = db.conn()
    alive = {r["id"] for r in c.execute("SELECT id FROM person")}
    out = []
    for u in c.execute("SELECT * FROM union_ ORDER BY id"):
        a, b = u["a_id"], u["b_id"]
        na, nb = _name(c, a), _name(c, b)
        kids = [{"id": r["person_id"], "name": _name(c, r["person_id"])}
                for r in c.execute("SELECT person_id FROM child WHERE union_id=?", (u["id"],))]
        issues = []
        if a and b and a == b:
            issues.append("self_union")
        elif a and b and na and na == nb:
            issues.append("twin_partners")
        if (a and a not in alive) or (b and b not in alive):
            issues.append("dangling_partner")
        if not a and not b:
            issues.append("empty_union")
        for pid in (a, b):
            if pid and pid in alive and not _trees_of(c, pid):
                issues.append("orphan_partner")
                break
        if only_issues and not issues:
            continue
        hay = f"{na or ''} {nb or ''} {u['id']}"
        if q and q.lower() not in hay.lower():
            continue
        out.append({"id": u["id"], "a_id": a, "b_id": b, "a": na, "b": nb,
                    "kind": u["kind"], "date": u["date_text"],
                    "children": kids, "issues": issues})
    return out[:limit]


def counts():
    c = db.conn()
    return {
        "people": c.execute("SELECT COUNT(*) n FROM person").fetchone()["n"],
        "families": c.execute("SELECT COUNT(*) n FROM union_").fetchone()["n"],
        "people_issues": len(people(only_issues=True, limit=100000)),
        "family_issues": len(families(only_issues=True, limit=100000)),
    }


# ------------------------------------------------------------------ writes

def patch_person(actor, pid, body):
    c = db.conn()
    sets, args = [], []
    for col, key in (("sex", "sex"), ("birth_text", "birth"), ("death_text", "death"),
                     ("note", "note"), ("owner_tree", "owner_tree")):
        if key in body:
            sets.append(f"{col}=?")
            args.append(body[key] or None)
    if "sex" in body:
        # An explicit edit is a statement of fact, so it must clear the flag —
        # otherwise the value keeps exporting as a guess.
        sets.append("sex_guessed=0")
    if sets:
        from . import tools
        if "birth" in body:
            t, y, m, d = tools.parse_date(body["birth"] or "")
            sets += ["birth_y=?", "birth_m=?", "birth_d=?"]; args += [y, m, d]
        if "death" in body:
            t, y, m, d = tools.parse_date(body["death"] or "")
            sets += ["death_y=?", "death_m=?", "death_d=?"]; args += [y, m, d]
        sets.append("updated_at=?"); args.append(db.now())
        c.execute(f"UPDATE person SET {','.join(sets)} WHERE id=?", (*args, pid))
    if "given" in body or "surname" in body:
        r = c.execute("SELECT id,given,surname FROM name WHERE person_id=? "
                      "ORDER BY is_primary DESC, id LIMIT 1", (pid,)).fetchone()
        g = body.get("given", r["given"] if r else "")
        s = body.get("surname", r["surname"] if r else "")
        if r:
            c.execute("UPDATE name SET given=?, surname=? WHERE id=?", (g, s, r["id"]))
        else:
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) "
                      "VALUES(?,?,?,'birth',1)", (pid, g, s))
    if "trees" in body and isinstance(body["trees"], list):
        c.execute("DELETE FROM person_tree WHERE person_id=?", (pid,))
        for tid in body["trees"]:
            c.execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)",
                      (pid, int(tid)))
    c.commit()
    db.record_change(actor, "admin.person.patch", pid, body)
    return {"ok": True}


def delete_person(actor, pid, media_dir):
    """Hard delete. Also clears the relations that pointed at it, because a
    dangling partner id is worse than the record it replaced."""
    c = db.conn()
    for m in c.execute("SELECT id FROM media WHERE person_id=?", (pid,)):
        try:
            os.remove(os.path.join(media_dir, str(m["id"])))
        except OSError:
            pass
    c.execute("DELETE FROM media WHERE person_id=?", (pid,))
    c.execute("DELETE FROM child WHERE person_id=?", (pid,))
    c.execute("UPDATE union_ SET a_id=NULL WHERE a_id=?", (pid,))
    c.execute("UPDATE union_ SET b_id=NULL WHERE b_id=?", (pid,))
    # A union with nobody left in it is debris, not a family.
    for u in c.execute("SELECT id FROM union_ WHERE a_id IS NULL AND b_id IS NULL"):
        c.execute("DELETE FROM child WHERE union_id=?", (u["id"],))
        c.execute("DELETE FROM union_ WHERE id=?", (u["id"],))
    # Slide a lone b-partner into the a slot: the rest of the code treats a as
    # the anchor and would otherwise draw the union from nowhere.
    c.execute("UPDATE union_ SET a_id=b_id, b_id=NULL WHERE a_id IS NULL AND b_id IS NOT NULL")
    c.execute("DELETE FROM name WHERE person_id=?", (pid,))
    c.execute("DELETE FROM person_tree WHERE person_id=?", (pid,))
    c.execute("DELETE FROM review_ok WHERE person_id=?", (pid,))
    c.execute("DELETE FROM person WHERE id=?", (pid,))
    c.commit()
    db.record_change(actor, "admin.person.delete", pid, {})
    return {"ok": True}


def merge(actor, source, target):
    """Fold `source` into `target`, then delete `source`.

    Order matters: every relation is moved BEFORE the delete, so nothing is
    ever momentarily orphaned, and the delete at the end has nothing left to
    cascade. Union slots are de-duplicated as they move — a union that ends up
    with the target on both sides would be the very defect this exists to fix.
    """
    if source == target:
        raise ValueError("cannot merge a record into itself")
    c = db.conn()
    if not c.execute("SELECT 1 FROM person WHERE id=?", (target,)).fetchone():
        raise ValueError("no such target record")

    moved = {"unions": 0, "children": 0, "media": 0, "trees": 0, "names": 0}

    for u in c.execute("SELECT * FROM union_ WHERE a_id=? OR b_id=?", (source, source)):
        a = target if u["a_id"] == source else u["a_id"]
        b = target if u["b_id"] == source else u["b_id"]
        if a == b:
            # The duplicate was married to the original. That marriage is an
            # artefact of the duplication, so the slot is emptied rather than
            # kept as a person married to themselves.
            b = None
        c.execute("UPDATE union_ SET a_id=?, b_id=? WHERE id=?", (a, b, u["id"]))
        moved["unions"] += 1

    for r in c.execute("SELECT union_id FROM child WHERE person_id=?", (source,)):
        c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)",
                  (r["union_id"], target))
        moved["children"] += 1
    c.execute("DELETE FROM child WHERE person_id=?", (source,))

    c.execute("UPDATE media SET person_id=? WHERE person_id=?", (target, source))
    moved["media"] = c.execute("SELECT changes() n").fetchone()["n"]

    for r in c.execute("SELECT tree_id FROM person_tree WHERE person_id=?", (source,)):
        c.execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)",
                  (target, r["tree_id"]))
        moved["trees"] += 1
    c.execute("DELETE FROM person_tree WHERE person_id=?", (source,))

    # Keep an alternate spelling rather than discard it, but never a duplicate
    # of what the target already has.
    have = {(r["given"] or "").lower() + "|" + (r["surname"] or "").lower()
            for r in c.execute("SELECT given,surname FROM name WHERE person_id=?", (target,))}
    for r in c.execute("SELECT given,surname FROM name WHERE person_id=?", (source,)):
        k = (r["given"] or "").lower() + "|" + (r["surname"] or "").lower()
        if k not in have:
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) "
                      "VALUES(?,?,?,'aka',0)", (target, r["given"], r["surname"]))
            moved["names"] += 1
    c.execute("DELETE FROM name WHERE person_id=?", (source,))

    # Fill blanks on the target from the source; never overwrite a value that
    # is already there.
    s = c.execute("SELECT * FROM person WHERE id=?", (source,)).fetchone()
    t = c.execute("SELECT * FROM person WHERE id=?", (target,)).fetchone()
    fill = {}
    for col in ("birth_text", "birth_y", "birth_m", "birth_d", "death_text",
                "death_y", "death_m", "death_d", "note", "address", "lat", "lon"):
        if not t[col] and s[col]:
            fill[col] = s[col]
    if t["sex"] in (None, "U") and s["sex"] in ("M", "F"):
        fill["sex"] = s["sex"]
        fill["sex_guessed"] = s["sex_guessed"]
    if fill:
        cols = ",".join(f"{k}=?" for k in fill)
        c.execute(f"UPDATE person SET {cols}, updated_at=? WHERE id=?",
                  (*fill.values(), db.now(), target))

    c.execute("DELETE FROM review_ok WHERE person_id=?", (source,))
    c.execute("DELETE FROM person WHERE id=?", (source,))
    c.commit()
    db.record_change(actor, "admin.person.merge", target,
                     {"source": source, **moved, "filled": list(fill)})
    return {"ok": True, "target": target, **moved, "filled": list(fill)}


def patch_union(actor, uid, body):
    c = db.conn()
    u = c.execute("SELECT * FROM union_ WHERE id=?", (uid,)).fetchone()
    if not u:
        raise ValueError("no such family")
    a = body.get("a_id", u["a_id"])
    b = body.get("b_id", u["b_id"])
    a = int(a) if a else None
    b = int(b) if b else None
    if a and b and a == b:
        raise ValueError("a family cannot have the same person on both sides")
    if a is None and b is not None:
        a, b = b, None
    for pid in (a, b):
        if pid and not c.execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
            raise ValueError(f"no person #{pid}")
    sets = ["a_id=?", "b_id=?"]
    args = [a, b]
    if "date" in body:
        from . import tools
        t, y, _m, _d = tools.parse_date(body["date"] or "")
        sets += ["date_text=?", "date_y=?"]; args += [t, y]
    if "kind" in body:
        sets.append("kind=?"); args.append(body["kind"] or "marriage")
    c.execute(f"UPDATE union_ SET {','.join(sets)} WHERE id=?", (*args, uid))
    c.commit()
    db.record_change(actor, "admin.union.patch", uid, body)
    return {"ok": True}


def detach_child(actor, uid, pid):
    db.conn().execute("DELETE FROM child WHERE union_id=? AND person_id=?", (uid, pid))
    db.conn().commit()
    db.record_change(actor, "admin.union.detach", uid, {"person": pid})
    return {"ok": True}


def delete_union(actor, uid):
    c = db.conn()
    c.execute("DELETE FROM child WHERE union_id=?", (uid,))
    c.execute("DELETE FROM union_ WHERE id=?", (uid,))
    c.commit()
    db.record_change(actor, "admin.union.delete", uid, {})
    return {"ok": True}
