# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""GEDCOM 5.5.1 importer — seeds the tree from a trial GEDCOM file.

Deliberately minimal: this reads the file the trial produced, which we control.
It is not a general-purpose GEDCOM parser and does not pretend to be — I-2
(full import/export) is explicitly deferred.
"""
import re, sys, os
from . import dates, db, tools


def parse(path):
    with open(path, encoding="utf-8") as f:
        return parse_records(f)


def parse_records(lines):
    """Same parser, over any iterable of lines — a file on disk when seeding,
    an uploaded string when a user imports."""
    recs, cur, stack = [], None, {}
    for raw in lines:
        line = raw.rstrip("\n").rstrip("\r")
        if not line.strip():
            continue
        m = re.match(r"^(\d+)\s+(?:@(\w+)@\s+)?(\w+)(?:\s(.*))?$", line)
        if not m:
            continue
        lvl, xref, tag, val = int(m.group(1)), m.group(2), m.group(3), m.group(4) or ""
        node = {"tag": tag, "val": val, "xref": xref, "children": []}
        if lvl == 0:
            cur = node
            recs.append(node)
            stack = {0: node}
        else:
            parent = stack.get(lvl - 1)
            if parent is None:
                continue
            if tag == "CONT":
                parent["val"] += "\n" + val
                continue
            if tag == "CONC":
                parent["val"] += val
                continue
            parent["children"].append(node)
            stack[lvl] = node
    return recs


def sub(node, tag):
    for c in node["children"]:
        if c["tag"] == tag:
            return c
    return None


def date_text_of(ev):
    """The wording a file kept for an event's date — the app's display text.

    Three places a file can hold it, in the order they are trusted:

    1. **`PHRASE` under `DATE`** — GEDCOM 7.0's own slot for the wording a
       person wrote, next to the value a machine reads.
    2. **A `NOTE` beside the `DATE` that converts back to exactly that DATE
       value.** 5.5.1 has no PHRASE, so the 5.5.1 writer keeps the wording
       there; `ок. 1890` is written as `ABT 1890` with the wording in a NOTE.
       The mirror test is what makes reading it safe: a NOTE under BIRT is
       ordinarily somebody's note about the birth, and taking that as the
       date would replace a real date with a sentence.
    3. **The DATE value**, rendered in this app's wording.
    """
    if not ev:
        return None
    d = sub(ev, "DATE")
    if d is None:
        return None
    val = d["val"].strip()
    ph = sub(d, "PHRASE")
    if ph and ph["val"].strip():
        return ph["val"].strip()
    for ch in ev["children"]:
        if ch["tag"] == "NOTE" and ch["val"].strip():
            mirrored, _ = dates.to_gedcom(ch["val"].strip())
            if mirrored and mirrored == val:
                return ch["val"].strip()
    return dates.from_gedcom(val or None)


def run(path, actor="import", tree_key=None, tree_name=None, sort=0):
    db.init()
    c = db.conn()
    if tree_key and c.execute("SELECT 1 FROM tree WHERE key=?", (tree_key,)).fetchone():
        print(f"tree {tree_key} already imported; skipping")
        return
    # A missing seed is the normal state of a fresh clone, not an error: the
    # real tree is deliberately not in the repository (see docs/development.md, "Test data"), so
    # anyone who checks this out and builds has no small.ged. Say so and carry
    # on to an empty app — the alternative is a traceback on every start of a
    # deployment that is working exactly as intended.
    if not os.path.exists(path):
        print(f"no seed at {path}; starting with an empty tree")
        return
    if not tree_key and c.execute("SELECT COUNT(*) n FROM person").fetchone()["n"]:
        print("tree already populated; skipping import")
        return
    tree_id = None
    if tree_key:
        cur = c.execute("INSERT INTO tree(key,name,sort) VALUES(?,?,?)",
                        (tree_key, tree_name or tree_key, sort))
        tree_id = cur.lastrowid
    recs = parse(path)
    idmap = {}
    n_people = n_names = 0
    for r in recs:
        if r["tag"] != "INDI":
            continue
        names = [x for x in r["children"] if x["tag"] == "NAME"]
        prim = names[0]["val"] if names else "//"
        gm = re.match(r"^(.*?)\s*/(.*)/\s*$", prim)
        given, surname = (gm.group(1), gm.group(2)) if gm else (prim, "")
        sexn = sub(r, "SEX")
        sex = (sexn["val"].strip() if sexn else "U") or "U"
        birt, deat = sub(r, "BIRT"), sub(r, "DEAT")
        note = sub(r, "NOTE")
        bt, by, bm, bd = tools.parse_date(date_text_of(birt))
        dt, dy, dm, dd = tools.parse_date(date_text_of(deat))
        t = db.now()
        cur = c.execute(
            "INSERT INTO person(sex,sex_guessed,birth_text,birth_y,birth_m,birth_d,"
            "death_text,death_y,death_m,death_d,note,created_at,updated_at)"
            " VALUES(?,1,?,?,?,?,?,?,?,?,?,?,?)",
            (sex if sex in ("M", "F", "U") else "U", bt, by, bm, bd, dt, dy, dm, dd,
             (note["val"] if note else None), t, t))
        pid = cur.lastrowid
        idmap[r["xref"]] = pid
        n_people += 1
        if tree_id:
            c.execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)",
                      (pid, tree_id))
        for i, nm in enumerate(names):
            g2 = re.match(r"^(.*?)\s*/(.*)/\s*$", nm["val"])
            gg, ss = (g2.group(1), g2.group(2)) if g2 else (nm["val"], "")
            kindn = sub(nm, "TYPE")
            kind = (kindn["val"].strip().lower() if kindn else "birth") or "birth"
            kind = "aka" if kind in ("aka", "also known as") else kind
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) VALUES(?,?,?,?,?)",
                      (pid, gg.strip(), ss.strip(), kind, 1 if i == 0 else 0))
            n_names += 1
    c.commit()

    n_unions = n_children = 0
    for r in recs:
        if r["tag"] != "FAM":
            continue
        h, w = sub(r, "HUSB"), sub(r, "WIFE")
        a = idmap.get((h["val"].strip("@") if h else None))
        b = idmap.get((w["val"].strip("@") if w else None))
        if a is None and b is None:
            continue
        if a is None:
            a, b = b, None
        marr = sub(r, "MARR")
        dtext = date_text_of(marr)
        _, dy, _, _ = tools.parse_date(dtext)
        # A DIVORCE IS A FACT ABOUT THE MARRIAGE and it was being dropped: the
        # `divorced` column has existed since the ex-spouse-on-the-left layout
        # rule was written, but nothing set it on import, so every GEDCOM
        # arrived with none. GEDCOM records it as a DIV subrecord of the FAM —
        # usually `1 DIV Y`, sometimes `1 DIV` with a date underneath, and
        # explicitly `1 DIV N` for "we know they did not". Anything but N counts.
        div = sub(r, "DIV")
        divorced = 1 if div is not None and (div["val"] or "").strip().upper() != "N" else 0
        cur = c.execute("INSERT INTO union_(a_id,b_id,kind,date_text,date_y,divorced,created_at)"
                        " VALUES(?,?,'marriage',?,?,?,?)", (a, b, dtext, dy, divorced, db.now()))
        uid = cur.lastrowid
        n_unions += 1
        for ch in r["children"]:
            if ch["tag"] != "CHIL":
                continue
            cid = idmap.get(ch["val"].strip("@"))
            if cid:
                c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)", (uid, cid))
                n_children += 1
    c.commit()
    print(f"imported: {n_people} people, {n_names} names, {n_unions} unions, {n_children} child links")


# The three sheets are three trees; cross-sheet merging was removed because it
# conflated 50 people who belong to different branches.
# Only the small tree for now. The three sheet-derived trees were dropped on
# 2026-08-08: their structure came from reading connector geometry out of the
# spreadsheet's drawing layer, and on the small subset that left 9 disconnected
# components — Аршалуйс's whole branch never reached Айк. The small tree is
# hand-transcribed from the reference photo and verified to be ONE tree.
# The generated .ged files are kept in trial-data/ for when we come back to them.
# This list, not "every .ged in the directory". Scanning the directory would
# be tidier right up to the moment a sample file ships in the image and a
# live deployment silently gains a tree of invented people on its next
# restart. Only what is named here is ever imported; seed/sample.ged is
# reference material and is deliberately not named.
TREES = [
    ("small", "Малое древо", 0),
]

if __name__ == "__main__":
    base = sys.argv[1] if len(sys.argv) > 1 else "/seed"
    for i, (key, name, sort) in enumerate(TREES):
        run(os.path.join(base, key + ".ged"), tree_key=key, tree_name=name, sort=sort)
