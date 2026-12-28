# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Domain operations — the single mutation layer.

Everything that changes the tree goes through here: the REST API, the chat bot
and the MCP server all call these same functions. That is deliberate. If the
bot had its own write path it would drift from the UI's, and the audit trail
(E-6) and webhooks (I-1) would have two places to forget.

Each function returns a plain dict so it can be JSON-serialised straight into
a tool result.
"""
import re, json
from . import db, places

MONTHS_RU = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "мая": 5, "май": 5, "июн": 6,
    "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
}


def parse_date(text):
    """Return (text, y, m, d). Partial input stays partial — C-4.

    Never invent precision. '1910' is a year, not 1 Jan 1910; the trial found
    tools that quietly do the latter and it is worse than storing nothing.
    """
    if not text:
        return (None, None, None, None)
    s = str(text).strip()
    if not s:
        return (None, None, None, None)
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", s)
    if m:
        return (s, int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return (s, int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(\d{1,2})\s+([А-Яа-яA-Za-z]{3,})\s+(\d{4})", s)
    if m:
        mon = MONTHS_RU.get(m.group(2)[:3].lower())
        if mon:
            return (s, int(m.group(3)), mon, int(m.group(1)))
    m = re.fullmatch(r"(\d{1,2})[./-](\d{4})", s)
    if m:
        return (s, int(m.group(2)), int(m.group(1)), None)
    m = re.fullmatch(r"(1[5-9]\d{2}|20\d{2})", s)
    if m:
        return (s, int(m.group(1)), None, None)
    return (s, None, None, None)          # keep the text, admit we cannot parse


def display_name(pid):
    r = db.conn().execute(
        "SELECT given,surname FROM name WHERE person_id=? ORDER BY is_primary DESC,id LIMIT 1",
        (pid,)).fetchone()
    if not r:
        return f"#{pid}"
    return (f"{r['given']} {r['surname']}").strip() or f"#{pid}"


def put_in_tree(c, pid, tree_id):
    """Make `pid` a member of `tree_id`, and its home tree if it had none.

    Membership is what every view scopes on, so this is the difference between
    a record that exists and a record anyone can see.
    """
    if not tree_id:
        return False
    c.execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)", (pid, tree_id))
    c.execute("UPDATE person SET owner_tree=? WHERE id=? AND owner_tree IS NULL", (tree_id, pid))
    return True


def inherit_trees(c, anchor_id, pid):
    """Put a tree-less person into the trees of the relative they were just
    attached to.

    THE INVARIANT THIS DEFENDS: a person the interface can reach through a
    relationship must be in at least one tree. Nothing draws from the person
    table — the canvas, the map, the timeline, the events and the review queue
    all scope on `person_tree` — so a person with no membership is created
    successfully, is returned successfully, and is then invisible everywhere.

    That is not hypothetical. Adding a spouse from a person's card posted to
    /api/person with no tree_id at all, and the "all trees" tab posted
    tree_id=0, which the route treated as "not given". Both produced a real
    person, a real marriage, and a card nobody could find. It happened twice in
    one evening to the same user, who reasonably concluded the app had eaten
    the entry.

    Asking every route to remember a tree_id is what failed. The relationship
    already knows which tree it belongs to, so the tree is derived here instead
    — it cannot be forgotten by a caller that does not know it exists.
    """
    if not anchor_id or not pid or anchor_id == pid:
        return []
    if c.execute("SELECT 1 FROM person_tree WHERE person_id=?", (pid,)).fetchone():
        return []
    got = [r["tree_id"] for r in c.execute(
        "SELECT tree_id FROM person_tree WHERE person_id=?", (anchor_id,))]
    for tid in got:
        put_in_tree(c, pid, tid)
    return got


def add_person(actor, given, surname="", sex="U", birth=None, death=None, note=None,
               tree_id=None):
    """Create a person. `sex` is 'M' | 'F' | 'U'.

    `tree_id` belongs here rather than in the routes: it was bolted onto two of
    the four routes that create people and missing from the other two, which is
    how the invisible-spouse bug got in. Callers who cannot name a tree (the
    chat bot, a relative being attached) leave it None and the relationship
    supplies one via inherit_trees().
    """
    c = db.conn()
    bt, by, bm, bd = parse_date(birth)
    dt, dy, dm, dd = parse_date(death)
    t = db.now()
    cur = c.execute(
        "INSERT INTO person(sex,sex_guessed,birth_text,birth_y,birth_m,birth_d,"
        "death_text,death_y,death_m,death_d,note,created_at,updated_at) "
        "VALUES(?,0,?,?,?,?,?,?,?,?,?,?,?)",
        (sex if sex in ("M", "F", "U") else "U", bt, by, bm, bd, dt, dy, dm, dd, note, t, t))
    pid = cur.lastrowid
    c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) VALUES(?,?,?,'birth',1)",
              (pid, given.strip(), (surname or "").strip()))
    put_in_tree(c, pid, tree_id)
    c.commit()
    db.record_change(actor, "person.create", pid,
                     {"given": given, "surname": surname, "sex": sex, "tree": tree_id})
    return {"id": pid, "name": display_name(pid)}


# Handles we offer a field for. Order is display order. Extending this list is
# the only change needed to add a network — no migration, no schema change.
SOCIAL = [
    ("telegram",  "Telegram",  "@"),
    ("whatsapp",  "WhatsApp",  "+"),
    ("instagram", "Instagram", "@"),
    ("facebook",  "Facebook",  ""),
    ("threads",   "Threads",   "@"),
    ("tiktok",    "TikTok",    "@"),
    ("vk",        "VK",        ""),
    ("ok",        "Odnoklassniki", ""),
    ("youtube",   "YouTube",   "@"),
    ("x",         "X",         "@"),
    ("linkedin",  "LinkedIn",  ""),
    ("viber",     "Viber",     "+"),
    ("signal",    "Signal",    "+"),
    ("email",     "Email",     ""),
    ("phone",     "Phone",     "+"),
    ("website",   "Website",   ""),
]
SOCIAL_KEYS = {k for k, _, _ in SOCIAL}


def set_links(actor, pid, links):
    """Replace the social handles. Unknown keys are dropped rather than stored,
    so a typo cannot quietly create a field nothing will ever render."""
    clean = {k: str(v).strip() for k, v in (links or {}).items()
             if k in SOCIAL_KEYS and str(v).strip()}
    db.conn().execute("UPDATE person SET links=?, updated_at=? WHERE id=?",
                      (json.dumps(clean, ensure_ascii=False), db.now(), pid))
    db.conn().commit()
    db.record_change(actor, "person.links", pid, {"networks": sorted(clean)})
    return clean


def set_place(actor, pid, place_key=None, address=None):
    """Where somebody is from: a key of the bundled list, else free text.

    THE CALLER SENDS A KEY, NOT A LABEL AND COORDINATES. The key is looked up
    in the bundled list here and the coordinates come from that row, so a
    stored place always exists in the list and always agrees with its own pin;
    the name is never stored, it is resolved per reader (backend/places.py).
    `address` is the free-text fallback for a place the list does not have; it
    gets no coordinates, which puts no pin on the map rather than a wrong one.
    The web's PUT /api/person/{pid}/place and the contract's `place` action
    both call this, so the two cannot disagree on what a place is.
    """
    c = db.conn()
    key = (place_key or "").strip() or None
    if key:
        p = places.get(key)
        if not p:
            return {"error": "no such place"}
        c.execute("UPDATE person SET place_key=?, address=NULL, lat=?, lon=?, "
                  "updated_at=? WHERE id=?", (key, p["lat"], p["lon"], db.now(), pid))
    else:
        # Clearing the picked place clears its coordinates with it. Leaving a
        # pin behind after the place it belonged to was removed is how the map
        # ends up asserting something nobody said.
        c.execute("UPDATE person SET place_key=NULL, address=?, lat=NULL, lon=NULL, "
                  "updated_at=? WHERE id=?",
                  ((address or "").strip() or None, db.now(), pid))
    c.commit()
    db.record_change(actor, "person.place", pid, {"place": key or "free-text"})
    return {"ok": True}


def update_union(actor, uid, changes):
    """Facts about the marriage itself: `divorced` and the date, only. Moving a
    partner is a structural repair and lives in the records browser behind an
    admin check. A divorce belongs to the couple, not to either of them, so it
    is stored once on the union and edited from either partner's card.
    The web's PATCH /api/union/{uid} and the contract's union `edit` call this.
    """
    sets, args = [], []
    if "divorced" in changes:
        sets.append("divorced=?"); args.append(1 if changes["divorced"] else 0)
    if "date" in changes:
        t, y, _m, _d = parse_date(changes["date"] or "")
        sets += ["date_text=?", "date_y=?"]; args += [t, y]
    if not sets:
        return {"error": "nothing to change"}
    c = db.conn()
    c.execute(f"UPDATE union_ SET {','.join(sets)} WHERE id=?", (*args, uid))
    c.commit()
    db.record_change(actor, "union.patch", uid, changes)
    return {"ok": True}


def detach(actor, pid, rel, other):
    """Remove a RELATIONSHIP, and only the relationship.

    Both people stay in the tree. This is the honest counterpart to deleting a
    person: a wrongly attached child is the common mistake, and the fix is to
    unhook them, not to erase somebody who exists. Nothing here can remove a
    person record; that is delete_person, which is owner-only.

    `rel` says which way to look, because the same pair means different rows:
      parent  — `pid` stops being a child of that person's family
      child   — the named person stops being a child of `pid`'s family
      spouse  — the named person leaves the marriage, and the marriage stays
                so that any children keep the parent who remains.
    Returns {"ok", "detached"}, or {"error"} when they are not so related.
    Access is the caller's: write on both people. The web's POST
    /api/person/{pid}/detach and the contract's `detach` action call this.
    """
    c = db.conn()
    if rel in ("parent", "child"):
        kid, adult = (pid, other) if rel == "parent" else (other, pid)
        rows = [dict(r) for r in c.execute(
            "SELECT u.id, u.a_id, u.b_id FROM child ch JOIN union_ u ON u.id=ch.union_id "
            "WHERE ch.person_id=? AND (u.a_id=? OR u.b_id=?)", (kid, adult, adult))]
        if not rows:
            return {"error": "they are not recorded as parent and child"}
        for u in rows:
            # DETACHING ONE PARENT MUST LEAVE THE OTHER ONE ATTACHED.
            #
            # A union is the parental PAIR, so deleting the child's row from it
            # removed both parents at once: unhooking a father orphaned the
            # child from their mother as well, silently, with no error. The
            # child kept existing and simply floated free.
            #
            # So the child is MOVED rather than dropped: out of the couple's
            # union and into one that holds only the parent who remains. Any
            # siblings stay exactly where they are, because only this child's
            # row moves.
            keep = u["b_id"] if u["a_id"] == adult else u["a_id"]
            c.execute("DELETE FROM child WHERE union_id=? AND person_id=?", (u["id"], kid))
            if keep is None:
                continue
            solo = c.execute(
                "SELECT id FROM union_ WHERE (a_id=? AND b_id IS NULL) "
                "OR (a_id IS NULL AND b_id=?)", (keep, keep)).fetchone()
            if solo is None:
                cur = c.execute("INSERT INTO union_(a_id,b_id,kind,created_at) "
                                "VALUES(?,NULL,'parents',?)", (keep, db.now()))
                solo_id = cur.lastrowid
            else:
                solo_id = solo["id"]
            c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)",
                      (solo_id, kid))
    else:
        rows = c.execute("SELECT id,a_id,b_id FROM union_ WHERE "
                         "(a_id=? AND b_id=?) OR (a_id=? AND b_id=?)",
                         (pid, other, other, pid)).fetchall()
        if not rows:
            return {"error": "they are not recorded as married"}
        for r in rows:
            # Empty the leaver's slot rather than the union: children hang off
            # the family, so deleting it would orphan them from the parent who
            # is still there. A lone partner is slid into the a slot because the
            # rest of the code treats a as the anchor.
            keep = r["b_id"] if r["a_id"] == other else r["a_id"]
            c.execute("UPDATE union_ SET a_id=?, b_id=NULL WHERE id=?", (keep, r["id"]))
            if not c.execute("SELECT 1 FROM child WHERE union_id=?", (r["id"],)).fetchone() \
               and keep is None:
                c.execute("DELETE FROM union_ WHERE id=?", (r["id"],))
    c.commit()
    db.record_change(actor, "relation.detach", pid, {"rel": rel, "other": other})
    return {"ok": True, "detached": rel}


def update_person(actor, pid, given=None, surname=None, sex=None, birth=None, death=None, note=None):
    c = db.conn()
    if not c.execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
        return {"error": f"no person {pid}"}
    sets, args = [], []
    if sex in ("M", "F", "U"):
        sets += ["sex=?", "sex_guessed=0"]; args.append(sex)
    if birth is not None:
        bt, by, bm, bd = parse_date(birth)
        sets += ["birth_text=?", "birth_y=?", "birth_m=?", "birth_d=?"]; args += [bt, by, bm, bd]
    if death is not None:
        dt, dy, dm, dd = parse_date(death)
        sets += ["death_text=?", "death_y=?", "death_m=?", "death_d=?"]; args += [dt, dy, dm, dd]
    if note is not None:
        sets.append("note=?"); args.append(note)
    if sets:
        sets.append("updated_at=?"); args.append(db.now())
        c.execute(f"UPDATE person SET {','.join(sets)} WHERE id=?", (*args, pid))
    if given is not None or surname is not None:
        row = c.execute("SELECT id,given,surname FROM name WHERE person_id=? "
                        "ORDER BY is_primary DESC,id LIMIT 1", (pid,)).fetchone()
        g = given if given is not None else (row["given"] if row else "")
        s = surname if surname is not None else (row["surname"] if row else "")
        if row:
            c.execute("UPDATE name SET given=?,surname=? WHERE id=?", (g.strip(), s.strip(), row["id"]))
        else:
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) "
                      "VALUES(?,?,?,'birth',1)", (pid, g.strip(), s.strip()))
    c.commit()
    db.record_change(actor, "person.update", pid,
                     {"given": given, "surname": surname, "sex": sex, "birth": birth, "death": death})
    return {"id": pid, "name": display_name(pid)}


def add_name(actor, pid, given, surname="", kind="aka"):
    c = db.conn()
    c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) VALUES(?,?,?,?,0)",
              (pid, given.strip(), (surname or "").strip(), kind))
    c.commit()
    db.record_change(actor, "name.add", pid, {"given": given, "surname": surname, "kind": kind})
    return {"id": pid, "added": f"{given} {surname}".strip()}


def _drop_if_empty(c, uid):
    """Remove a family of one that has just lost its last child.

    It hung that child from one parent; without the child it says nothing and
    only stands in the lists as a family of one. Its kind does not tell:
    add_child makes it 'marriage', add_parent 'parents'. One with a date or a
    divorce holds something somebody entered and stays."""
    c.execute("DELETE FROM union_ WHERE id=? AND date_text IS NULL AND COALESCE(divorced,0)=0 "
              "AND (a_id IS NULL OR b_id IS NULL) "
              "AND NOT EXISTS (SELECT 1 FROM child WHERE union_id=union_.id)", (uid,))


def _join_shared_children(c, uid, a_id, b_id):
    """Children recorded under each of the two parents alone move to the couple.

    add_parent keeps two parents apart until somebody says they are a couple,
    and once they are, files the child under them. Said in the other order
    (parents first, couple second) the child stayed in two one-person families.
    Only a child of BOTH moves: a child of one is a half-sibling."""
    solo = lambda p: [r["id"] for r in c.execute(
        "SELECT id FROM union_ WHERE (a_id=? AND b_id IS NULL) OR (a_id IS NULL AND b_id=?)", (p, p))]
    ours, theirs = solo(a_id), solo(b_id)
    if not ours or not theirs:
        return
    kids = lambda ids: {r["person_id"] for u in ids for r in c.execute(
        "SELECT person_id FROM child WHERE union_id=?", (u,))}
    left = set()
    for kid in sorted(kids(ours) & kids(theirs)):
        for u in ours + theirs:
            if c.execute("DELETE FROM child WHERE union_id=? AND person_id=?", (u, kid)).rowcount:
                left.add(u)
        c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)", (uid, kid))
    for u in sorted(left):
        _drop_if_empty(c, u)


def add_union(actor, a_id, b_id=None, kind="marriage", date=None):
    """Marry two people (E-3: a person may appear in many unions)."""
    c = db.conn()
    existing = c.execute(
        "SELECT id FROM union_ WHERE (a_id=? AND b_id=?) OR (a_id=? AND b_id=?)",
        (a_id, b_id, b_id, a_id)).fetchone()
    dt, dy, _, _ = parse_date(date)
    if existing:
        if date:
            c.execute("UPDATE union_ SET date_text=?,date_y=? WHERE id=?", (dt, dy, existing["id"]))
            c.commit()
        return {"union_id": existing["id"], "existing": True}
    cur = c.execute("INSERT INTO union_(a_id,b_id,kind,date_text,date_y,created_at) VALUES(?,?,?,?,?,?)",
                    (a_id, b_id, kind, dt, dy, db.now()))
    uid = cur.lastrowid
    # Marrying someone into the tree puts them in it. Either direction: the
    # newly created partner is usually b, but a union can be built the other
    # way round and an invisible spouse is invisible whichever slot it is in.
    inherit_trees(c, a_id, b_id)
    inherit_trees(c, b_id, a_id)
    if a_id and b_id:
        _join_shared_children(c, uid, a_id, b_id)
    c.commit()
    db.record_change(actor, "union.create", uid,
                     {"a": display_name(a_id), "b": display_name(b_id) if b_id else None, "date": date})
    return {"union_id": uid, "existing": False}


def add_child(actor, child_id, union_id=None, parent_id=None, other_parent_id=None):
    """Attach an existing person as a child.

    Either give a union_id, or give one/two parents and the union is found or
    created. A single parent is legitimate (E-4) — half-siblings depend on it.
    """
    c = db.conn()
    if union_id is None:
        if parent_id is None:
            return {"error": "need union_id or parent_id"}
        r = c.execute("SELECT id FROM union_ WHERE (a_id=? AND b_id IS ?) OR (a_id IS ? AND b_id=?)",
                      (parent_id, other_parent_id, other_parent_id, parent_id)).fetchone()
        if not r and other_parent_id is None:
            # "a child of X", no second parent named. If X is in exactly one
            # family, that is obviously the one meant — the old code only
            # matched a union whose other slot was NULL, so adding a child to
            # someone already married silently created a SECOND, single-parent
            # family beside the real one.
            rows = c.execute("SELECT id FROM union_ WHERE a_id=? OR b_id=?",
                             (parent_id, parent_id)).fetchall()
            if len(rows) == 1:
                r = rows[0]
        union_id = r["id"] if r else add_union(actor, parent_id, other_parent_id)["union_id"]
    c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)", (union_id, child_id))
    # A child belongs to its parents' trees. Read the union back rather than
    # trusting parent_id: the union may have been found rather than created,
    # and the parent who has the membership may be the one not named here.
    u = c.execute("SELECT a_id,b_id FROM union_ WHERE id=?", (union_id,)).fetchone()
    for anchor in ((u["a_id"], u["b_id"]) if u else ()):
        if inherit_trees(c, anchor, child_id):
            break
    c.commit()
    db.record_change(actor, "child.add", child_id, {"union_id": union_id, "name": display_name(child_id)})
    return {"union_id": union_id, "child_id": child_id, "name": display_name(child_id)}


def create_child(actor, given, surname="", sex="U", birth=None,
                 union_id=None, parent_id=None, other_parent_id=None, tree_id=None):
    """add_person + add_child — the flow behind the card's 'add child' button."""
    p = add_person(actor, given, surname, sex, birth, tree_id=tree_id)
    r = add_child(actor, p["id"], union_id, parent_id, other_parent_id)
    return {**p, **r}


def add_parent(actor, child_id, parent_id):
    """Attach a parent to an existing person.

    Deliberately NOT set_parents(), which replaces: adding a second parent to a
    child who already has one must complete that family, not drop the first
    parent and start a new one. Half the point of the union model is that a
    single-parent family is a first-class thing waiting to be completed.
    """
    c = db.conn()
    if child_id == parent_id:
        return {"error": "a person cannot be their own parent"}
    # Would this create a cycle? Walk up from the proposed parent.
    seen, stack = set(), [parent_id]
    while stack:
        x = stack.pop()
        if x == child_id:
            return {"error": "that would make the family tree a loop"}
        if x in seen:
            continue
        seen.add(x)
        for r in c.execute(
                "SELECT u.a_id, u.b_id FROM child ch JOIN union_ u ON u.id=ch.union_id "
                "WHERE ch.person_id=?", (x,)):
            stack += [v for v in (r["a_id"], r["b_id"]) if v]

    # ADDING A PARENT NEVER INVENTS A RELATIONSHIP BETWEEN THE TWO PARENTS.
    existing = [dict(r) for r in c.execute(
        "SELECT u.id, u.a_id, u.b_id FROM child ch JOIN union_ u ON u.id=ch.union_id "
        "WHERE ch.person_id=? ORDER BY u.id", (child_id,))]
    have = {p for u in existing for p in (u["a_id"], u["b_id"]) if p}
    if parent_id in have:
        return {"union_id": existing[0]["id"], "existing": True}
    if len(have) >= 2:
        return {"error": "this person already has two parents"}

    # If the new parent and the existing one are ALREADY recorded as a couple,
    # the child belongs in that couple's union — that is what makes a shared
    # child hang from the point between their two cards.
    if have:
        other = next(iter(have))
        couple = c.execute(
            "SELECT id FROM union_ WHERE (a_id=? AND b_id=?) OR (a_id=? AND b_id=?)",
            (parent_id, other, other, parent_id)).fetchone()
        if couple:
            for u in existing:
                c.execute("DELETE FROM child WHERE union_id=? AND person_id=?", (u["id"], child_id))
            c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)",
                      (couple["id"], child_id))
            for u in existing:
                _drop_if_empty(c, u["id"])
            inherit_trees(c, child_id, parent_id)
            c.commit()
            db.record_change(actor, "parent.add", child_id,
                             {"parent": display_name(parent_id), "joined_couple": couple["id"]})
            return {"union_id": couple["id"], "existing": False}

    # Otherwise the new parent gets their own link. It used to fill the empty
    # slot of the existing parent's union, which MARRIED the two of them —
    # naming a second parent silently asserted a marriage nobody had entered,
    # and it then showed up in the first parent's spouse list. Two people can
    # share a child without ever having been a couple, and the app must not
    # decide otherwise on their behalf.
    solo = c.execute("SELECT id FROM union_ WHERE (a_id=? AND b_id IS NULL) "
                     "OR (a_id IS NULL AND b_id=?)", (parent_id, parent_id)).fetchone()
    if solo is None:
        cur = c.execute("INSERT INTO union_(a_id,b_id,kind,created_at) "
                        "VALUES(?,NULL,'parents',?)", (parent_id, db.now()))
        uid2 = cur.lastrowid
    else:
        uid2 = solo["id"]
    c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)", (uid2, child_id))
    inherit_trees(c, child_id, parent_id)
    c.commit()
    db.record_change(actor, "parent.add", child_id,
                     {"parent": display_name(parent_id), "own_union": uid2})
    return {"union_id": uid2, "existing": False}


def set_parents(actor, pid, parent_id=None, other_parent_id=None):
    c = db.conn()
    c.execute("DELETE FROM child WHERE person_id=?", (pid,))
    c.commit()
    if parent_id or other_parent_id:
        a = parent_id or other_parent_id
        b = other_parent_id if parent_id else None
        return add_child(actor, pid, None, a, b)
    db.record_change(actor, "parents.clear", pid, None)
    return {"id": pid, "parents": []}


# Fields a search looks at besides the name, in the order a match is reported.
# Notes are the reason this list exists: everything the sheet said that did not
# fit a column ended up in one — "also written Смбат", the obscured digit on
# Константин's birth, where a date came from. That is the context you go
# looking for, and until now it was the one thing search could not see.
CONTEXT_FIELDS = ("note", "address", "birth_text", "death_text")


def _snippet(text, needle, width=48):
    """The matching phrase with a little either side, so a hit explains itself."""
    s = str(text or "")
    i = s.lower().find(needle)
    if i < 0:
        return s[:width]
    a = max(0, i - width // 3)
    b = min(len(s), i + len(needle) + width // 2)
    return ("…" if a else "") + s[a:b].strip() + ("…" if b < len(s) else "")


def _explain(row, needle, sk=None):
    """Where the query matched, name fields first.

    Recomputed in Python rather than trusted from SQL because the SQL cast a
    wider net than it should have — see the links note in find_people — and
    because the caller wants the text, not a boolean.

    `sk` IS NOT OPTIONAL IN PRACTICE. A row can match on its transliterated
    skeleton, and this function is what decides whether a row survives at all —
    find_people drops anything it cannot explain. Checking only the literal
    needle meant every transliterated hit was found by the SQL and then thrown
    away here: `Stell` matched Стелла in the query and returned nothing.
    """
    found = []
    for nm in db.conn().execute(
            "SELECT given,surname,kind FROM name WHERE person_id=? ORDER BY is_primary DESC,id",
            (row["id"],)):
        whole = f"{nm['given']} {nm['surname']}".strip()
        hit = needle in whole.lower()
        if not hit and sk:
            from .translit import skeleton
            hit = sk in skeleton(whole)
        if hit:
            found.append({"field": "name" if nm["kind"] != "aka" else "aka", "text": whole})
    for f in CONTEXT_FIELDS:
        v = row[f] if f in row.keys() else None
        if v and needle in str(v).lower():
            found.append({"field": f, "text": _snippet(v, needle)})
    try:
        for k, v in (json.loads(row["links"] or "{}") or {}).items():
            if needle in str(v).lower():
                found.append({"field": k, "text": str(v)})
    except (ValueError, TypeError, IndexError):
        pass
    return found


def find_people(query, limit=25, visible_to=None, unrestricted=False):
    """Search names AND context. Returns candidates — resolution is the
    caller's problem.

    B-3 leans on this: with 20+ Annas the bot must be able to see that a name
    is ambiguous and ask, rather than take the first row. Each hit carries a
    `matched` list saying which field matched and what it says there, so
    "Смбат" can find the man recorded as Андрей and show you why.
    """
    needle = query.strip().lower()
    if not needle:
        return []
    q = f"%{needle}%"
    # The same query as a Latin skeleton, matched against the skeleton of each
    # name. One canonical form in both directions — see translit.py.
    from .translit import skeleton
    sk = skeleton(needle)
    qs = f"%{sk}%" if sk else None
    scope, sargs = "", ()
    if not unrestricted:
        ids = list(visible_to or [])
        if not ids:
            return []
        # Search must never reach outside the trees the caller can see, or it
        # becomes an oracle for enumerating the whole bank by guessing names.
        scope = (" AND p.id IN (SELECT person_id FROM person_tree "
                 f"WHERE tree_id IN ({','.join('?' * len(ids))}))")
        sargs = tuple(ids)
    # LEFT JOIN, not JOIN: a note-only match must survive even if the name row
    # is missing, and DISTINCT collapses the duplicate rows a person with
    # several names would otherwise produce.
    rows = db.conn().execute(
        # plower(), not lower() — see db.conn(); the builtin ignores Cyrillic.
        "SELECT DISTINCT p.id, p.sex, p.birth_text, p.death_text, p.note, p.address, p.links "
        "FROM person p LEFT JOIN name n ON n.person_id=p.id "
        "WHERE (plower(COALESCE(n.given,'')) LIKE ? "
        "OR plower(COALESCE(n.surname,'')) LIKE ? "
        "OR plower(COALESCE(n.given,'')||' '||COALESCE(n.surname,'')) LIKE ? "
        # Skeleton matching on NAMES only. Notes and addresses are free text
        # where a transliterated match would be noise more often than a find.
        "OR (? IS NOT NULL AND ("
        "  tlit(COALESCE(n.given,'')) LIKE ? "
        "  OR tlit(COALESCE(n.surname,'')) LIKE ? "
        "  OR tlit(COALESCE(n.given,'')||' '||COALESCE(n.surname,'')) LIKE ?)) "
        "OR plower(COALESCE(p.note,'')) LIKE ? "
        "OR plower(COALESCE(p.address,'')) LIKE ? "
        "OR plower(COALESCE(p.birth_text,'')) LIKE ? "
        "OR plower(COALESCE(p.death_text,'')) LIKE ? "
        "OR plower(COALESCE(p.links,'')) LIKE ?)" + scope + " LIMIT ?",
        (q, q, q, qs, qs, qs, qs, q, q, q, q, q, *sargs, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["name"] = display_name(r["id"])
        d["matched"] = _explain(r, needle, sk)
        # The links column is JSON, so its KEYS are in the text the SQL
        # searched: without this, "phone" matched everyone who has one. A row
        # that only matched a key has nothing to explain and is dropped.
        if not d["matched"]:
            continue
        d.pop("links", None)
        d["parents"] = [display_name(x["person_id"]) for x in db.conn().execute(
            "SELECT u.a_id AS person_id FROM child c JOIN union_ u ON u.id=c.union_id "
            "WHERE c.person_id=? AND u.a_id IS NOT NULL UNION "
            "SELECT u.b_id FROM child c JOIN union_ u ON u.id=c.union_id "
            "WHERE c.person_id=? AND u.b_id IS NOT NULL", (r["id"], r["id"]))]
        out.append(d)
    return out


def stats():
    c = db.conn()
    g = lambda q: c.execute(q).fetchone()[0]
    return {
        "people": g("SELECT COUNT(*) FROM person"),
        "unions": g("SELECT COUNT(*) FROM union_"),
        "children": g("SELECT COUNT(*) FROM child"),
        "male": g("SELECT COUNT(*) FROM person WHERE sex='M'"),
        "female": g("SELECT COUNT(*) FROM person WHERE sex='F'"),
        "unknown_sex": g("SELECT COUNT(*) FROM person WHERE sex='U'"),
        "guessed_sex": g("SELECT COUNT(*) FROM person WHERE sex_guessed=1"),
        "with_birth": g("SELECT COUNT(*) FROM person WHERE birth_y IS NOT NULL"),
        "deceased": g("SELECT COUNT(*) FROM person WHERE death_text IS NOT NULL"),
    }


def births_per_decade():
    return {str(r["dec"]): r["n"] for r in db.conn().execute(
        "SELECT (birth_y/10)*10 AS dec, COUNT(*) n FROM person "
        "WHERE birth_y IS NOT NULL GROUP BY dec ORDER BY dec")}


def delete_person(actor, pid):
    """Remove a person from the bank: the web's Delete this person and the
    views `delete` action, one function so the two cannot drift. None when no
    such person. Who may call it is the route's check (access.can_delete_person)."""
    c = db.conn()
    if not c.execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone():
        return None
    others = c.execute("SELECT COUNT(*) n FROM person_tree WHERE person_id=? "
                       "AND tree_id != (SELECT owner_tree FROM person WHERE id=?)",
                       (pid, pid)).fetchone()["n"]
    c.execute("DELETE FROM person WHERE id=?", (pid,))
    # A union whose partners are both gone is a phantom family: the children
    # keep a parent_union that names nobody. Drop those, and the child links
    # with them.
    orphans = c.execute(
        "SELECT id FROM union_ WHERE a_id IS NULL AND b_id IS NULL").fetchall()
    for o in orphans:
        c.execute("DELETE FROM child WHERE union_id=?", (o["id"],))
        c.execute("DELETE FROM union_ WHERE id=?", (o["id"],))
    c.commit()
    db.record_change(actor, "person.delete", pid,
                     {"also_removed_from_trees": others, "empty_unions_removed": len(orphans)})
    return {"ok": True, "also_removed_from_trees": others,
            "empty_unions_removed": len(orphans)}
