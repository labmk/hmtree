# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""GEDCOM 7.0, and GEDZIP.

Why this exists next to the 5.5.1 writer rather than replacing it: 5.5.1 is
what Ancestry and MyHeritage actually ingest, and it stays the default. 7.0
buys three things 5.5.1 cannot give us.

1. **GEDZIP** — a zip carrying the GEDCOM *and the media files*. This is the
   only export in the project that takes the photos with it.
2. **UTF-8 is mandatory**, so the `CHAR UTF-8` line the 5.5.1 writer emits
   against a spec that does not list it goes away. Cyrillic and Armenian stop
   being a gamble on the reader.
3. **A sanctioned extension mechanism.** Custom tags are declared in a `SCHMA`
   block that maps each tag to a URI. In 5.5.1 an underscore tag is a private
   hack a strict reader may reject; in 7.0 it is legal, and a conforming
   reader must either understand it or leave it alone.

That third point is what makes full coverage possible. These have no standard
home and are carried as declared extensions:

    _HMTGUESS   the sex was inferred by us, not recorded. 49 of 58 people in
                the live tree are inferred, and exporting a guess as a fact is
                the one thing the exporter must never do.
    _HMTLINK    a social profile, tagged with which network it is. GEDCOM's
                WWW would keep the URL but lose the label, so both are written:
                WWW for readers that understand it, _HMTLINK for round-tripping.
    _HMTROOT    tree-level settings that are ours, not genealogy.

Dates read better here, though 5.5.1 is no longer wrong: both writers go
through `dates.py` and neither dumps what the user typed into DATE any more
(2.4.3). 7.0 does it in one line — `PHRASE` holds the wording beside the
value a machine reads — where 5.5.1 has to spend a NOTE or a parenthesised
DATE_PHRASE on the same job.
"""
import io
import json
import os
import zipfile

from . import dates, db
from .portability import _people_of, _unions_of, _names_of, _esc

NS = "https://github.com/labmk/hmtree/ns"
EXT = {
    "_HMTGUESS": f"{NS}#sex-inferred",
    "_HMTLINK": f"{NS}#social-link",
    "_HMTROOT": f"{NS}#tree-settings",
}


def _date_lines(level, text):
    """A DateValue a machine can read, plus the original wording.

    Returns [] when nothing readable is in the text — a DATE with an
    unparseable payload is worse than no DATE, because a reader will either
    reject the file or silently invent something. The caller writes the
    wording as a NOTE in that case, so it is not lost.

    THE TEXT IS THE SUBJECT, not the stored triple. `union_` keeps `date_y`
    and no month or day, so a marriage on `12.05.1921` used to leave here as
    `1921`; re-parsing the text gives the same answer for a person and a
    better one for a marriage. `dates.to_gedcom()` also recovers `ABT 1890`
    from `ок. 1890`, which has no year in the database at all.
    """
    val, phrase = dates.to_gedcom(text)
    if not val:
        return []
    out = [f"{level} DATE {val}"]
    if phrase:
        out.append(f"{level + 1} PHRASE {_esc(phrase)}")
    return out


def _map_lines(level, lat, lon):
    """GEDCOM 7 wants a hemisphere letter, not a signed number."""
    if lat is None or lon is None:
        return []
    return [f"{level} MAP",
            f"{level + 1} LATI {'N' if lat >= 0 else 'S'}{abs(float(lat)):.6f}",
            f"{level + 1} LONG {'E' if lon >= 0 else 'W'}{abs(float(lon)):.6f}"]


def build(tree_id, tree_name="hmtree", with_media=False):
    """Returns (gedcom_text, [(zip_path, source_path), ...])."""
    c = db.conn()
    people = _people_of(tree_id)
    ids = [p["id"] for p in people]
    inside = set(ids)
    unions = _unions_of(ids)
    tree = c.execute("SELECT * FROM tree WHERE id=?", (tree_id,)).fetchone()

    media_dir = os.environ.get("HMTREE_MEDIA_DIR", "/data/media")
    media_by_person, files = {}, []
    if with_media and ids:
        q = ",".join("?" * len(ids))
        for r in c.execute(f"SELECT * FROM media WHERE person_id IN ({q}) ORDER BY id", ids):
            src = os.path.join(media_dir, str(r["id"]))
            if not os.path.isfile(src):
                continue           # row without bytes: skip rather than emit a dead FILE
            name = (r["filename"] or f"file{r['id']}").replace("/", "_")
            path = f"media/{r['id']}-{name}"
            media_by_person.setdefault(r["person_id"], []).append((r, path))
            files.append((path, src))

    o = []
    w = o.append

    w("0 HEAD")
    w("1 GEDC")
    w("2 VERS 7.0")
    w("1 SCHMA")
    for tag, uri in EXT.items():
        w(f"2 TAG {tag} {uri}")
    w("1 SOUR hmtree")
    w("2 NAME hmtree")
    w("2 CORP hmtree contributors")
    w("3 WWW https://github.com/labmk/hmtree")
    w(f"1 DATE {db.gedcom_date()}")
    # No CHAR: 7.0 removed it and mandates UTF-8. Emitting it is an error.
    w(f"1 NOTE {_esc(tree_name)}")
    if tree is not None:
        w(f"1 _HMTROOT {json.dumps({'name': tree['name'], 'key': tree['key'], 'open_to_linking': tree['open_to_linking']}, ensure_ascii=False)}")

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
            given, surname = _esc(n["given"]), _esc(n["surname"])
            w(f"1 NAME {given} /{surname}/")
            if given:
                w(f"2 GIVN {given}")
            if surname:
                w(f"2 SURN {surname}")
            kind = (n.get("kind") or "birth").lower()
            # TYPE is an enumeration in 7.0, not free text.
            w("2 TYPE " + {"birth": "BIRTH", "aka": "AKA", "married": "MARRIED",
                           "maiden": "MAIDEN"}.get(kind, "OTHER"))
        if p["sex"] in ("M", "F"):
            w(f"1 SEX {p['sex']}")
            if p["sex_guessed"]:
                # The whole point of the extension: a guess leaves here
                # labelled as a guess.
                w("2 _HMTGUESS Y")
        else:
            w("1 SEX U")
            # Unknown-and-inferred is still inferred. Emitting the flag only
            # under M/F lost it for anyone the guesser could not place.
            if p["sex_guessed"]:
                w("2 _HMTGUESS Y")

        for tag, txt in (("BIRT", p["birth_text"]), ("DEAT", p["death_text"])):
            if not txt:
                continue
            w(f"1 {tag}")
            lines = _date_lines(2, txt)
            if lines:
                o.extend(lines)
            elif txt:
                w(f"2 NOTE {_esc(txt)}")
        if p["address"]:
            w("1 RESI")
            w(f"2 PLAC {_esc(p['address'])}")
            o.extend(_map_lines(3, p["lat"], p["lon"]))
        try:
            links = json.loads(p["links"] or "{}")
        except Exception:
            links = {}
        for network, url in (links or {}).items():
            if not url:
                continue
            w(f"1 _HMTLINK {_esc(network)}")
            w(f"2 WWW {_esc(url)}")
        if p["note"]:
            w(f"1 NOTE {_esc(p['note'])}")
        for r, path in media_by_person.get(p["id"], []):
            w(f"1 OBJE @O{r['id']}@")
        for u in famc.get(p["id"], []):
            w(f"1 FAMC @F{u}@")
        for u in fams.get(p["id"], []):
            w(f"1 FAMS @F{u}@")

    for u in unions:
        w(f"0 @F{u['id']}@ FAM")
        if u["a_id"] in inside:
            w(f"1 HUSB @I{u['a_id']}@")
        if u["b_id"] and u["b_id"] in inside:
            w(f"1 WIFE @I{u['b_id']}@")
        for ch in u["children"]:
            if ch in inside:
                w(f"1 CHIL @I{ch}@")
        if u["date_text"] or u["date_y"]:
            w("1 MARR")
            lines = _date_lines(2, u["date_text"])
            if lines:
                o.extend(lines)

    for pid, entries in media_by_person.items():
        for r, path in entries:
            w(f"0 @O{r['id']}@ OBJE")
            w(f"1 FILE {path}")
            w(f"2 FORM {r['mime'] or 'application/octet-stream'}")
            if r["caption"]:
                w(f"3 TITL {_esc(r['caption'])}")

    w("0 TRLR")
    return "\n".join(o) + "\n", files


def to_text(tree_id, tree_name="hmtree"):
    return build(tree_id, tree_name, with_media=False)[0]


def to_gedzip(tree_id, tree_name="hmtree"):
    """GEDZIP: the spec puts the GEDCOM at `gedcom.ged` in the archive root,
    and media at the relative paths its FILE structures name."""
    text, files = build(tree_id, tree_name, with_media=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("gedcom.ged", text)
        for path, src in files:
            z.write(src, path)
    return buf.getvalue(), len(files)
