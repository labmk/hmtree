# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Get a tree out of hmtree, and back in.

TWO FORMATS, because one cannot do both jobs.

**GEDCOM 5.5.1** is the interchange format. It is thirty years old, it is
ugly, and it is the only thing every other program reads — Ancestry,
MyHeritage, FamilySearch, Gramps, webtrees, RootsMagic, Family Tree Maker. If
you export one file to take your family somewhere else, it is this one.
GEDCOM 7.0 exists and is better, but adoption is still thin; 5.5.1 is what a
receiving program will not argue with.

**Native JSON** is the fidelity format. GEDCOM has nowhere to put the things
this app added — social links, a street address with coordinates, bloodline
roots, the distinction between a recorded sex and a guessed one. Exporting
only GEDCOM would silently drop them, so a full-fidelity backup exists
alongside, and a hmtree→hmtree move should use it.

WHAT NEITHER CARRIES: media bytes. Photos, audio and video are files on disk,
sometimes gigabytes of them, and stuffing them base64 into a text file is a
way to produce something no tool can open. The JSON records what media existed
so a restore can tell you what is missing; the files themselves are the
backup system's job.
"""
import json
import os
import re

from . import dates, db, tools
from .import_gedcom import parse_records, sub, date_text_of


# ------------------------------------------------------------------ export

def _people_of(tree_id):
    c = db.conn()
    return [dict(r) for r in c.execute(
        "SELECT p.* FROM person p JOIN person_tree pt ON pt.person_id=p.id "
        "WHERE pt.tree_id=? ORDER BY p.id", (tree_id,))]


def _unions_of(ids):
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    c = db.conn()
    # A union counts as part of the tree when EITHER partner is in it. A
    # marriage into another tree is still this tree's marriage.
    rows = [dict(r) for r in c.execute(
        f"SELECT * FROM union_ WHERE a_id IN ({q}) OR b_id IN ({q})",
        (*ids, *ids))]
    for u in rows:
        u["children"] = [r["person_id"] for r in c.execute(
            "SELECT person_id FROM child WHERE union_id=? ORDER BY person_id", (u["id"],))]
    return rows


def _names_of(pid):
    return [dict(r) for r in db.conn().execute(
        "SELECT given,surname,kind,is_primary FROM name WHERE person_id=? "
        "ORDER BY is_primary DESC, id", (pid,))]


def _esc(v):
    """GEDCOM is line-oriented: a newline inside a value ends the record."""
    return re.sub(r"[\r\n]+", " ", str(v or "")).strip()


def _date_lines(level, text):
    """An event's date in GEDCOM 5.5.1's own vocabulary, with the wording the
    person typed kept wherever the spec has room for it.

    The app stores what was typed. `12.05.1921` is ambiguous to every
    receiving program and `ок. 1890` is not a date to any of them, so neither
    may go out as written — see `dates.py` for the whole of that argument.

    Where the wording differs from the value, 5.5.1 gives two places to keep
    it and this uses both, per case:

    * a date with a year — `ABT 1890` recovered from `ок. 1890` — takes the
      machine-readable value and the wording follows in a `NOTE` beside it,
      because a reader that ignores the NOTE still gets the year;
    * a date with nothing readable in it at all takes `DATE_PHRASE`, the
      spec's own slot: a phrase in parentheses. It stays inside DATE, so a
      reader that shows dates shows this one as what it is rather than
      dropping it, and the round trip back into this app is exact.

    7.0 does this in one line with `PHRASE`; 5.5.1 is thirty years older and
    this is the closest it has.
    """
    val, phrase = dates.to_gedcom(text)
    if val and phrase:
        return [f"{level} DATE {val}", f"{level} NOTE {_esc(phrase)}"]
    if val:
        return [f"{level} DATE {val}"]
    if phrase:
        return [f"{level} DATE ({_phrase(phrase)})"]
    return []


def _phrase(text):
    """Parentheses delimit a DATE_PHRASE, so they cannot appear inside one.
    5.5.1 gives a phrase no escape for them; dropping the two characters keeps
    the sentence, and a reader is never handed a value it cannot terminate."""
    return re.sub(r"\s+", " ", re.sub(r"[()]", " ", _esc(text))).strip()


def to_gedcom(tree_id, tree_name="hmtree"):
    people = _people_of(tree_id)
    ids = [p["id"] for p in people]
    inside = set(ids)
    unions = _unions_of(ids)
    out = []
    w = out.append

    w("0 HEAD")
    w("1 SOUR hmtree")
    w("2 NAME hmtree")
    w("2 CORP https://github.com/labmk/hmtree")
    w(f"1 DATE {db.gedcom_date()}")
    w("1 GEDC")
    w("2 VERS 5.5.1")
    w("2 FORM LINEAGE-LINKED")
    # UTF-8 is technically not in the 5.5.1 charset list, but every program
    # written this century reads it and the alternative mangles Cyrillic and
    # Armenian. ANSEL is not an option for this data.
    w("1 CHAR UTF-8")
    w(f"1 FILE {_esc(tree_name)}.ged")

    # families a person belongs to, so INDI can carry FAMS/FAMC
    fams, famc = {}, {}
    for u in unions:
        for side in ("a_id", "b_id"):
            if u[side]:
                fams.setdefault(u[side], []).append(u["id"])
        for ch in u["children"]:
            famc.setdefault(ch, []).append(u["id"])

    for p in people:
        w(f"0 @I{p['id']}@ INDI")
        for n in _names_of(p["id"]) or [{"given": "", "surname": "", "kind": "birth"}]:
            w(f"1 NAME {_esc(n['given'])} /{_esc(n['surname'])}/")
            if n.get("kind") and n["kind"] != "birth":
                w(f"2 TYPE {_esc(n['kind'])}")
        # sex_guessed is ours; a guess must not leave here as a fact
        if p["sex"] in ("M", "F") and not p["sex_guessed"]:
            w(f"1 SEX {p['sex']}")
        for tag, txt in (("BIRT", p["birth_text"]), ("DEAT", p["death_text"])):
            lines = _date_lines(2, txt)
            if lines:
                w(f"1 {tag}")
                out.extend(lines)
                if tag == "BIRT" and p["address"]:
                    w(f"2 PLAC {_esc(p['address'])}")
        if p["address"] and not p["birth_text"]:
            w("1 RESI")
            w(f"2 PLAC {_esc(p['address'])}")
        if p["note"]:
            w(f"1 NOTE {_esc(p['note'])}")
        for u in famc.get(p["id"], []):
            w(f"1 FAMC @F{u}@")
        for u in fams.get(p["id"], []):
            w(f"1 FAMS @F{u}@")

    for u in unions:
        w(f"0 @F{u['id']}@ FAM")
        # A partner outside this tree cannot be referenced — the xref would
        # dangle and strict readers reject the file. Drop the pointer, keep
        # the family.
        if u["a_id"] in inside:
            w(f"1 HUSB @I{u['a_id']}@")
        if u["b_id"] and u["b_id"] in inside:
            w(f"1 WIFE @I{u['b_id']}@")
        for ch in u["children"]:
            if ch in inside:
                w(f"1 CHIL @I{ch}@")
        # The parsed triple is on `person` and not on `union_`, which keeps
        # `date_y` alone — so a marriage date is re-parsed from its text here
        # rather than read off a column that never held the month or the day.
        lines = _date_lines(2, u["date_text"])
        if lines:
            w("1 MARR")
            out.extend(lines)

    w("0 TRLR")
    return "\n".join(out) + "\n"


def to_json(tree_id):
    c = db.conn()
    tree = dict(c.execute("SELECT * FROM tree WHERE id=?", (tree_id,)).fetchone())
    people = _people_of(tree_id)
    ids = [p["id"] for p in people]
    for p in people:
        p["names"] = _names_of(p["id"])
        p["links"] = json.loads(p["links"]) if p.get("links") else {}
        # Recorded, not embedded: see the module docstring.
        p["media"] = [dict(r) for r in c.execute(
            "SELECT kind,mime,filename,size,is_primary,caption FROM media "
            "WHERE person_id=? ORDER BY id", (p["id"],))]
    return {
        "format": "hmtree/tree",
        "version": 1,
        "exported_at": db.now(),
        "note": "Full-fidelity export. Media metadata only — the files "
                "themselves are not included.",
        "tree": {"name": tree["name"], "key": tree["key"],
                 "open_to_linking": tree["open_to_linking"]},
        "people": people,
        "unions": _unions_of(ids),
    }


# ------------------------------------------------------------------ import

def _new_tree(actor, name):
    from . import access
    return access.create_tree(actor, name)


def _links_of(rec):
    """Social profiles. _HMTLINK carries the network name with the URL under
    it; a plain WWW from another program is kept under a generic key rather
    than thrown away."""
    out = {}
    for ch in rec["children"]:
        if ch["tag"] == "_HMTLINK":
            u = sub(ch, "WWW")
            if u and u["val"].strip():
                out[ch["val"].strip().lower() or "web"] = u["val"].strip()
        elif ch["tag"] == "WWW" and ch["val"].strip():
            out.setdefault("web", ch["val"].strip())
    return out


def _from_gedcom(text, actor, name):
    """Always into a NEW tree. Merging into an existing one needs duplicate
    resolution, which is a different feature and a much harder one; importing
    into a fresh tree is always safe and can be linked afterwards."""
    recs = parse_records(text.splitlines())
    tree_id = _new_tree(actor, name)
    c = db.conn()
    idmap = {}
    n_people = n_unions = n_children = 0

    for r in recs:
        if r["tag"] != "INDI":
            continue
        names = [x for x in r["children"] if x["tag"] == "NAME"]
        sexn = sub(r, "SEX")
        sex = ((sexn["val"].strip() if sexn else "U") or "U").upper()
        # GEDCOM 7 lets us say a sex was inferred rather than recorded, via
        # the _HMTGUESS extension we declare in SCHMA. Anyone else's file has
        # no such tag, and a stated SEX from them is a fact.
        guessed = 1 if (sexn and sub(sexn, "_HMTGUESS")) else 0
        birt, deat = sub(r, "BIRT"), sub(r, "DEAT")
        note = sub(r, "NOTE")
        bt, by, bm, bd = tools.parse_date(date_text_of(birt))
        dt, dy, dm, dd = tools.parse_date(date_text_of(deat))
        t = db.now()
        cur = c.execute(
            "INSERT INTO person(sex,sex_guessed,birth_text,birth_y,birth_m,birth_d,"
            "death_text,death_y,death_m,death_d,note,links,owner_tree,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sex if sex in ("M", "F", "U") else "U", guessed, bt, by, bm, bd,
             dt, dy, dm, dd, (note["val"] if note else None),
             json.dumps(_links_of(r), ensure_ascii=False), tree_id, t, t))
        pid = cur.lastrowid
        idmap[r["xref"]] = pid
        n_people += 1
        c.execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)",
                  (pid, tree_id))
        for i, nm in enumerate(names or [{"val": "//", "children": []}]):
            g = re.match(r"^(.*?)\s*/(.*)/\s*$", nm["val"])
            given, surname = (g.group(1), g.group(2)) if g else (nm["val"], "")
            kindn = sub(nm, "TYPE")
            kind = (kindn["val"].strip().lower() if kindn else "birth") or "birth"
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary)"
                      " VALUES(?,?,?,?,?)",
                      (pid, given.strip(), surname.strip(), kind, 1 if i == 0 else 0))

    for r in recs:
        if r["tag"] != "FAM":
            continue
        h, w_ = sub(r, "HUSB"), sub(r, "WIFE")
        a = idmap.get(h["val"].strip("@")) if h else None
        b = idmap.get(w_["val"].strip("@")) if w_ else None
        if a is None and b is None:
            continue
        if a is None:
            a, b = b, None
        marr = sub(r, "MARR")
        dtext = date_text_of(marr)
        _, dy, _, _ = tools.parse_date(dtext)
        cur = c.execute("INSERT INTO union_(a_id,b_id,kind,date_text,date_y,created_at)"
                        " VALUES(?,?,'marriage',?,?,?)", (a, b, dtext, dy, db.now()))
        uid = cur.lastrowid
        n_unions += 1
        for ch in r["children"]:
            if ch["tag"] == "CHIL" and idmap.get(ch["val"].strip("@")):
                c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)",
                          (uid, idmap[ch["val"].strip("@")]))
                n_children += 1
    c.commit()
    return {"tree_id": tree_id, "people": n_people,
            "unions": n_unions, "children": n_children}


def _from_json(doc, actor, name):
    if not isinstance(doc, dict) or doc.get("format") != "hmtree/tree":
        raise ValueError("not an hmtree export (missing \"format\": \"hmtree/tree\")")
    tree_id = _new_tree(actor, name or (doc.get("tree") or {}).get("name") or "imported")
    c = db.conn()
    idmap = {}
    for p in doc.get("people", []):
        t = db.now()
        cur = c.execute(
            "INSERT INTO person(sex,sex_guessed,birth_text,birth_y,birth_m,birth_d,"
            "death_text,death_y,death_m,death_d,note,links,address,place_key,lat,lon,"
            "owner_tree,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.get("sex", "U"), 1 if p.get("sex_guessed") else 0,
             p.get("birth_text"), p.get("birth_y"), p.get("birth_m"), p.get("birth_d"),
             p.get("death_text"), p.get("death_y"), p.get("death_m"), p.get("death_d"),
             p.get("note"),
             # person.links is NOT NULL with a '{}' default — passing None
             # here fails the constraint rather than falling back to it.
             json.dumps(p.get("links") or {}, ensure_ascii=False),
             # place_key was written by to_json and NOT READ BACK, so the
             # full-fidelity format silently lost every place on a restore —
             # the one export that exists because GEDCOM has nowhere to put
             # this. Found by the round-trip test, which is the whole reason
             # to compare rather than to eyeball.
             p.get("address"), p.get("place_key"), p.get("lat"), p.get("lon"),
             tree_id, t, t))
        pid = cur.lastrowid
        idmap[p["id"]] = pid
        c.execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)",
                  (pid, tree_id))
        for i, n in enumerate(p.get("names") or []):
            c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary)"
                      " VALUES(?,?,?,?,?)",
                      (pid, n.get("given", ""), n.get("surname", ""),
                       n.get("kind", "birth"), 1 if n.get("is_primary") or i == 0 else 0))
    n_unions = n_children = 0
    for u in doc.get("unions", []):
        a, b = idmap.get(u.get("a_id")), idmap.get(u.get("b_id"))
        if a is None and b is None:
            continue
        if a is None:
            a, b = b, None
        cur = c.execute("INSERT INTO union_(a_id,b_id,kind,date_text,date_y,created_at)"
                        " VALUES(?,?,?,?,?,?)",
                        (a, b, u.get("kind", "marriage"), u.get("date_text"),
                         u.get("date_y"), db.now()))
        n_unions += 1
        for ch in u.get("children", []):
            if idmap.get(ch):
                c.execute("INSERT OR IGNORE INTO child(union_id,person_id) VALUES(?,?)",
                          (cur.lastrowid, idmap[ch]))
                n_children += 1
    c.commit()
    return {"tree_id": tree_id, "people": len(idmap),
            "unions": n_unions, "children": n_children}


def _cleanup(tree_id):
    """Remove a half-built tree and everything that got as far as being
    written into it."""
    c = db.conn()
    ids = [r["person_id"] for r in c.execute(
        "SELECT person_id FROM person_tree WHERE tree_id=?", (tree_id,))]
    if ids:
        q = ",".join("?" * len(ids))
        uids = [r["id"] for r in c.execute(
            f"SELECT id FROM union_ WHERE a_id IN ({q}) OR b_id IN ({q})", (*ids, *ids))]
        for uid in uids:
            c.execute("DELETE FROM child WHERE union_id=?", (uid,))
            c.execute("DELETE FROM union_ WHERE id=?", (uid,))
        c.execute(f"DELETE FROM name WHERE person_id IN ({q})", ids)
        c.execute(f"DELETE FROM person_tree WHERE person_id IN ({q})", ids)
        c.execute(f"DELETE FROM person WHERE id IN ({q})", ids)
    c.execute("DELETE FROM tree_access WHERE tree_id=?", (tree_id,))
    c.execute("DELETE FROM tree WHERE id=?", (tree_id,))
    c.commit()


def _guarded(impl):
    """An import either happens or it does not. The tree row is created before
    the file is walked, so a failure halfway through used to leave an empty
    tree in the list next to the error message."""
    def go(payload, actor, name):
        before = {r["id"] for r in db.conn().execute("SELECT id FROM tree")}
        try:
            return impl(payload, actor, name)
        except Exception:
            after = {r["id"] for r in db.conn().execute("SELECT id FROM tree")}
            for tid in after - before:
                _cleanup(tid)
            raise
    return go


from_gedcom = _guarded(_from_gedcom)
from_json = _guarded(_from_json)


def from_gedzip(blob, actor, name, media_dir):
    """A GEDZIP is the GEDCOM plus its media. Import both.

    The media are what make this format worth having — every other export in
    the project deliberately leaves the photos behind.
    """
    import io as _io
    import zipfile as _zip
    with _zip.ZipFile(_io.BytesIO(blob)) as z:
        members = z.namelist()
        ged = next((m for m in members if m.lower() == "gedcom.ged"), None)
        if ged is None:
            ged = next((m for m in members if m.lower().endswith(".ged")), None)
        if ged is None:
            raise ValueError("no .ged inside the archive")
        text = z.read(ged).decode("utf-8-sig")
        r = from_gedcom(text, actor, name)

        # Media are attached by walking the OBJE records again: the importer
        # above maps xrefs to new person ids, so the link has to be rebuilt
        # here rather than guessed from filenames.
        recs = parse_records(text.splitlines())
        objs = {rec["xref"]: rec for rec in recs if rec["tag"] == "OBJE" and rec["xref"]}
        c = db.conn()
        people = [pr["person_id"] for pr in c.execute(
            "SELECT person_id FROM person_tree WHERE tree_id=? ORDER BY person_id",
            (r["tree_id"],))]
        # xref order matches insertion order, which is the order INDI records
        # appear — the same walk the importer used.
        indi = [rec["xref"] for rec in recs if rec["tag"] == "INDI"]
        xref_to_pid = dict(zip(indi, people))

        os.makedirs(media_dir, exist_ok=True)
        n = 0
        for rec in recs:
            if rec["tag"] != "INDI":
                continue
            pid = xref_to_pid.get(rec["xref"])
            if not pid:
                continue
            for ch in rec["children"]:
                if ch["tag"] != "OBJE":
                    continue
                ob = objs.get(ch["val"].strip("@"))
                if not ob:
                    continue
                f = sub(ob, "FILE")
                if not f or f["val"] not in members:
                    continue
                form = sub(f, "FORM")
                titl = sub(form, "TITL") if form else None
                mime = (form["val"] if form else "") or "application/octet-stream"
                kind = ("photo" if mime.startswith("image/")
                        else "audio" if mime.startswith("audio/")
                        else "video" if mime.startswith("video/") else None)
                if kind is None:
                    continue
                data = z.read(f["val"])
                cur = c.execute(
                    "INSERT INTO media(person_id,kind,mime,filename,size,is_primary,"
                    "caption,created_at,created_by) VALUES(?,?,?,?,?,?,?,?,?)",
                    (pid, kind, mime, os.path.basename(f["val"]), len(data),
                     0, (titl["val"] if titl else None), db.now(), actor))
                with open(os.path.join(media_dir, str(cur.lastrowid)), "wb") as out:
                    out.write(data)
                n += 1
        c.commit()
        r["media"] = n
        return r


def to_backup_zip(tree_id, media_dir):
    """The native backup, with the media inside.

    to_json() deliberately records media as metadata only, because a 45 KB
    text file that silently omits 3 MB of photographs is not a backup. Zipping
    the JSON together with the files makes it one: `tree.json` describes
    everything, `media/<id>-<name>` holds the bytes, and the id in the path is
    what ties a file back to its row.
    """
    import io as _io
    import zipfile as _zip
    doc = to_json(tree_id)
    buf = _io.BytesIO()
    n = 0
    with _zip.ZipFile(buf, "w", _zip.ZIP_DEFLATED) as z:
        c = db.conn()
        ids = [p["id"] for p in doc["people"]]
        if ids:
            q = ",".join("?" * len(ids))
            for r in c.execute(f"SELECT * FROM media WHERE person_id IN ({q}) ORDER BY id", ids):
                src = os.path.join(media_dir, str(r["id"]))
                if not os.path.isfile(src):
                    continue
                name = (r["filename"] or f"file{r['id']}").replace("/", "_")
                path = f"media/{r['id']}-{name}"
                z.write(src, path)
                n += 1
                # Record where the bytes went, so a restore is not guesswork.
                for p in doc["people"]:
                    for m in p["media"]:
                        if m.get("filename") == r["filename"] and "path" not in m:
                            m["path"] = path
                            break
        doc["media_files"] = n
        z.writestr("tree.json", json.dumps(doc, ensure_ascii=False, indent=2))
    return buf.getvalue(), n


def from_backup_zip(blob, actor, name, media_dir):
    """Restore a backup zip: the JSON, then the media beside it."""
    import io as _io
    import zipfile as _zip
    with _zip.ZipFile(_io.BytesIO(blob)) as z:
        members = z.namelist()
        jn = next((m for m in members if m.lower() == "tree.json"), None)
        if jn is None:
            jn = next((m for m in members if m.lower().endswith(".json")), None)
        if jn is None:
            raise ValueError("no tree.json inside the archive")
        doc = json.loads(z.read(jn).decode("utf-8-sig"))
        r = from_json(doc, actor, name)

        # from_json renumbers people, so walk the same order to re-attach.
        c = db.conn()
        new_ids = [x["person_id"] for x in c.execute(
            "SELECT person_id FROM person_tree WHERE tree_id=? ORDER BY person_id",
            (r["tree_id"],))]
        old_ids = [p["id"] for p in doc.get("people", [])]
        remap = dict(zip(old_ids, new_ids))
        os.makedirs(media_dir, exist_ok=True)
        n = 0
        for p in doc.get("people", []):
            pid = remap.get(p["id"])
            if not pid:
                continue
            for m in p.get("media", []):
                path = m.get("path")
                if not path or path not in members:
                    continue
                data = z.read(path)
                cur = c.execute(
                    "INSERT INTO media(person_id,kind,mime,filename,size,is_primary,"
                    "caption,created_at,created_by) VALUES(?,?,?,?,?,?,?,?,?)",
                    (pid, m.get("kind", "photo"), m.get("mime"), m.get("filename"),
                     len(data), 1 if m.get("is_primary") else 0, m.get("caption"),
                     db.now(), actor))
                with open(os.path.join(media_dir, str(cur.lastrowid)), "wb") as out:
                    out.write(data)
                n += 1
        c.commit()
        r["media"] = n
        return r
