"""export → import → identical.

The merge rules and the fidelity of each format had no test. This is where a
format silently dropping a field gets caught, and it caught one: `place_key` was written by `to_json` and not
read back by `from_json`, so the full-fidelity backup lost every place.

THE FIXTURE HAS TO CONTAIN THE CONDITION, or the comparison is decoration. A
tree of five people with one name and one date each round-trips through almost
anything. `_hazards()` asserts the structural hazards are present before any
comparison runs and names the missing one, because a green run on a fixture
that cannot express the bug is worse than no run.

WHAT EACH FORMAT PROMISES, which is what each comparison is allowed to check:

* **JSON** is the fidelity format — everything, including the things GEDCOM
  has nowhere to put: social links, a place, the difference between a recorded
  sex and a guessed one. Media are recorded as metadata only; the bytes are in
  the backup zip.
* **GEDCOM 5.5.1** is the interchange format. It carries the genealogical core
  — names, sexes, dates, notes, families — and nothing this app invented. A
  comparison that demanded links back from a GEDCOM would be asserting against
  the spec, not against the code.
"""
import io
import json
import re

import pytest

from backend import db, portability
from conftest import add_person, new_tree


# ------------------------------------------------------------- the fixture

def build_family(client):
    """Eleven invented people carrying the hazards this app has actually hit.

    No real person appears here or anywhere else in the suite.
    """
    tid = new_tree(client, "Проба")

    xosrov = add_person(client, "Хосров", "Акопян", tree_id=tid,
                        birth="ок. 1890", note="партийная кличка")
    # C-3: one person, two names, two scripts. Collapsing that into a string
    # is where fidelity dies.
    client.post(f"/api/person/{xosrov}/name",
                json={"given": "Константин", "surname": "Акопян", "kind": "aka"})
    client.put(f"/api/person/{xosrov}/links",
               json={"links": {"telegram": "@xosrov"}})
    client.put(f"/api/person/{xosrov}/place", json={"place_key": "c:AM"})

    gayane = add_person(client, "Гаяне", "Варданян", tree_id=tid, birth="1899")
    # The app's own date format. GEDCOM's is English month names and the
    # importer renders those back into this one, which
    # `test_a_gedcom_month_name_is_rendered_in_the_apps_own_format` covers on
    # its own; mixing the two here would make the round trip look lossy when
    # what moved was the wording.
    client.post("/api/union", json={"a_id": xosrov, "b_id": gayane,
                                    "date": "12.05.1921"})

    # A remarriage: the same person in two unions.
    natasha = add_person(client, "Наташа", "Петрова", tree_id=tid, birth="1905")
    client.post("/api/union", json={"a_id": xosrov, "b_id": natasha})

    linus = add_person(client, "Артем", "Акопян", tree_id=tid, birth="1922")
    client.post("/api/child", json={"child_id": linus, "parent_id": xosrov,
                                    "other_parent_id": gayane})

    # Two people with the same name, born decades apart.
    add_person(client, "Артем", "Акопян", tree_id=tid, birth="1975")

    # A date nobody can parse, kept as the text it was written as.
    mariam = add_person(client, "Мариам", "Акопян", tree_id=tid, birth="до войны")
    # E-4: one recorded parent. Seventeen of the live tree's unions are this
    # shape, and a midpoint between two cards would invent a second parent.
    # Mariam is in no union, so naming her alone makes a single-parent family
    # rather than joining one that already exists.
    sona = add_person(client, "Сона", "Акопян", tree_id=tid, birth="1930")
    client.post("/api/child", json={"child_id": sona, "parent_id": mariam})

    # A person with no name at all, but a place in a family.
    nameless = add_person(client, "", "", tree_id=tid)
    client.post("/api/child", json={"child_id": nameless, "parent_id": linus})

    # A sex the app guessed rather than was told.
    guessed = add_person(client, "Тигран", "Акопян", tree_id=tid, sex="M")
    db.conn().execute("UPDATE person SET sex_guessed=1 WHERE id=?", (guessed,))
    db.conn().commit()
    add_person(client, "Ануш", "Варданян", tree_id=tid, birth="1948", sex="F")
    return tid


def _hazards(tree_id):
    """Every property the comparisons below depend on, asserted before they
    run. A missing one is a fault in this fixture, not in the code."""
    people = portability._people_of(tree_id)
    names = {p["id"]: portability._names_of(p["id"]) for p in people}
    unions = portability._unions_of([p["id"] for p in people])

    checks = {
        "a person with two names": any(len(n) > 1 for n in names.values()),
        "a person with no name": any(
            not any((n["given"] or n["surname"]) for n in ns) for ns in names.values()),
        "two people sharing a name": len({
            (n[0]["given"], n[0]["surname"]) for n in names.values() if n}) < len(
                [n for n in names.values() if n]),
        "an unparsable date kept as text": any(
            p["birth_text"] and p["birth_y"] is None for p in people),
        "a remarriage": any(
            sum(1 for u in unions if pid in (u["a_id"], u["b_id"])) > 1
            for pid in (p["id"] for p in people)),
        "a single-parent family": any(u["children"] and not (u["a_id"] and u["b_id"])
                                      for u in unions),
        "a guessed sex": any(p["sex_guessed"] for p in people),
        "a place": any(p["place_key"] for p in people),
        "social links": any(json.loads(p["links"] or "{}") for p in people),
        "a note": any(p["note"] for p in people),
    }
    missing = [k for k, ok in checks.items() if not ok]
    if missing:
        pytest.fail(f"the fixture is missing {missing} — these comparisons "
                    f"would pass without ever expressing the defect")
    return len(people), len(unions)


# ---------------------------------------------------------- the comparison

def _key(names, person):
    """A person's identity across a renumbering: the primary name plus the
    birth text, because the fixture deliberately holds two people with the
    same name born decades apart."""
    n = names[0] if names else {"given": "", "surname": ""}
    return (n["given"], n["surname"], str(_date(person["birth_text"], False)))


def _date(text, full):
    """A date as the comparison should see it.

    `full=True` is the native format, which must give back the exact text.
    `full=False` is GEDCOM, which has its OWN month vocabulary: hmtree writes
    `12 MAY 1921` because the spec says to, and the importer renders it back
    in the app's own format as `12.05.1921`. That is the same date, so the
    interchange comparison is on the parsed value — plus the text whenever
    nothing could be parsed, because then the text is the whole of what was
    recorded and losing it would be a real loss.
    """
    from backend import tools
    t, y, m, d = tools.parse_date(text)
    if full:
        return t or ""
    return (y, m, d) if y else (None, None, None, t or "")


def snapshot(tree_id, full):
    """The tree as values rather than ids. `full=False` keeps to what GEDCOM
    5.5.1 can carry."""
    people = portability._people_of(tree_id)
    names = {p["id"]: portability._names_of(p["id"]) for p in people}
    key = {p["id"]: _key(names[p["id"]], p) for p in people}
    assert len(set(key.values())) == len(people), (
        "two people in this tree share a snapshot key — the comparison below "
        "would collapse them and stop being able to see a loss")

    rows = {}
    for p in people:
        row = {
            "names": [(n["given"], n["surname"], n["kind"], bool(n["is_primary"]))
                      for n in names[p["id"]]],
            "sex": p["sex"] if not (p["sex_guessed"] and not full) else "U",
            "birth": _date(p["birth_text"], full),
            "death": _date(p["death_text"], full),
            "note": p["note"] or "",
        }
        if full:
            row["sex_guessed"] = bool(p["sex_guessed"])
            row["links"] = json.loads(p["links"] or "{}")
            row["place_key"] = p["place_key"]
            row["address"] = p["address"]
        rows[key[p["id"]]] = row

    unions = set()
    for u in portability._unions_of([p["id"] for p in people]):
        partners = frozenset(key[x] for x in (u["a_id"], u["b_id"]) if x in key)
        children = frozenset(key[c] for c in u["children"] if c in key)
        unions.add((partners, str(_date(u["date_text"], full)), children))
    return rows, unions


def _reimport(client, path, filename):
    blob = client.get(path).content
    r = client.post("/api/trees/import",
                    files={"file": (filename, io.BytesIO(blob), "application/octet-stream")},
                    data={"name": "restored"})
    assert r.status_code == 200, r.text
    return r.json()["tree_id"]


def test_the_native_json_export_restores_every_field(editor):
    tid = build_family(editor)
    n_people, n_unions = _hazards(tid)
    before = snapshot(tid, full=True)

    back = _reimport(editor, f"/api/trees/{tid}/export.json", "tree.hmtree.json")
    after = snapshot(back, full=True)

    assert len(after[0]) == n_people
    assert after[0] == before[0]
    assert after[1] == before[1]


def test_the_gedcom_export_restores_the_genealogical_core(editor):
    tid = build_family(editor)
    n_people, _ = _hazards(tid)
    before = snapshot(tid, full=False)

    back = _reimport(editor, f"/api/trees/{tid}/export.ged", "tree.ged")
    after = snapshot(back, full=False)

    assert len(after[0]) == n_people
    assert set(after[0]) == set(before[0]), "a person was lost or renamed by the round trip"
    for k in before[0]:
        assert after[0][k] == before[0][k], f"{k} came back different"
    assert after[1] == before[1]


def test_a_guess_does_not_leave_as_a_fact(editor):
    """`sex_guessed` is ours and GEDCOM has nowhere to put it, so the export
    omits the SEX line rather than asserting one. The import must therefore
    read that person as unknown, not as male."""
    tid = build_family(editor)
    back = _reimport(editor, f"/api/trees/{tid}/export.ged", "tree.ged")
    rows, _ = snapshot(back, full=True)
    tigran = next(v for k, v in rows.items() if k[0] == "Тигран")
    assert tigran["sex"] == "U"


def test_the_backup_zip_brings_the_photographs_back(editor):
    tid = build_family(editor)
    pid = portability._people_of(tid)[0]["id"]
    png = b"\x89PNG\r\n\x1a\n" + b"fixture bytes" + b"\x00" * 32
    r = editor.post(f"/api/person/{pid}/media",
                    files={"file": ("granny.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 200, r.text
    assert db.conn().execute(
        "SELECT COUNT(*) n FROM media WHERE person_id=?", (pid,)).fetchone()["n"] == 1, (
        "precondition: the tree must hold a media file, or this proves only "
        "that zero files came back")

    before = snapshot(tid, full=True)
    back = _reimport(editor, f"/api/trees/{tid}/export.zip", "tree.hmtree.zip")
    after = snapshot(back, full=True)
    assert after == before

    restored = [dict(x) for x in db.conn().execute(
        "SELECT m.id, m.filename, m.size FROM media m JOIN person_tree pt "
        "ON pt.person_id=m.person_id WHERE pt.tree_id=?", (back,))]
    assert len(restored) == 1, f"expected one photograph back, got {restored}"
    assert restored[0]["filename"] == "granny.png"
    from backend.main import MEDIA_DIR
    import os
    with open(os.path.join(MEDIA_DIR, str(restored[0]["id"])), "rb") as fh:
        assert fh.read() == png, "the file came back with different bytes"


def test_an_empty_file_is_refused_and_leaves_no_tree_behind(editor):
    before = db.conn().execute("SELECT COUNT(*) n FROM tree").fetchone()["n"]
    r = editor.post("/api/trees/import",
                    files={"file": ("empty.ged", io.BytesIO(b"0 HEAD\n0 TRLR\n"), "text/plain")})
    assert r.status_code == 400, r.text
    after = db.conn().execute("SELECT COUNT(*) n FROM tree").fetchone()["n"]
    assert after == before, "a refused import left a stray tree in the list"


def test_a_file_that_is_not_utf8_is_refused_with_a_reason(editor):
    r = editor.post("/api/trees/import",
                    files={"file": ("cp1251.ged",
                                    io.BytesIO("0 HEAD\n1 CHAR ANSEL\n0 @I1@ INDI\n"
                                               "1 NAME Хосров //\n0 TRLR\n".encode("cp1251")),
                                    "text/plain")})
    assert r.status_code == 400
    assert "UTF-8" in r.json()["detail"]


def test_a_gedcom_month_name_is_rendered_in_the_apps_own_format(editor):
    """GEDCOM's month vocabulary is fixed and English by spec. A file from any
    other program carries `12 MAY 1921`, and the importer renders it as
    `12.05.1921` — the same date, in the wording this app shows. The parsed
    triple is what must not move.
    """
    ged = ("0 HEAD\n1 GEDC\n2 VERS 5.5.1\n1 CHAR UTF-8\n"
           "0 @I1@ INDI\n1 NAME Хосров /Акопян/\n1 BIRT\n2 DATE 12 MAY 1921\n"
           "1 FAMS @F1@\n"
           "0 @I2@ INDI\n1 NAME Гаяне /Варданян/\n1 FAMS @F1@\n"
           "0 @F1@ FAM\n1 HUSB @I1@\n1 WIFE @I2@\n1 MARR\n2 DATE 3 SEP 1944\n"
           "0 TRLR\n")
    r = editor.post("/api/trees/import",
                    files={"file": ("other-program.ged", io.BytesIO(ged.encode()),
                                    "text/plain")})
    assert r.status_code == 200, r.text
    tid = r.json()["tree_id"]

    born = db.conn().execute(
        "SELECT p.birth_text, p.birth_y, p.birth_m, p.birth_d FROM person p "
        "JOIN person_tree pt ON pt.person_id=p.id WHERE pt.tree_id=? "
        "AND p.birth_text IS NOT NULL", (tid,)).fetchone()
    assert (born["birth_text"], born["birth_y"], born["birth_m"], born["birth_d"]) \
        == ("12.05.1921", 1921, 5, 12)

    married = db.conn().execute(
        "SELECT u.date_text, u.date_y FROM union_ u JOIN person_tree pt "
        "ON pt.person_id=u.a_id WHERE pt.tree_id=?", (tid,)).fetchone()
    assert (married["date_text"], married["date_y"]) == ("03.09.1944", 1944)


# ------------------------------------------------------- the date vocabulary

# GEDCOM 5.5.1's DATE_VALUE, written out here from the spec rather than
# imported from `backend.dates`. A check that imports the grammar it is
# checking proves only that the writer agrees with itself, which is exactly
# what was wrong before: `to_gedcom()` wrote `date_text` verbatim and every
# test it had passed.
_MONTH = "JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC"
_DATE = rf"(?:(?:\d{{1,2}} )?(?:{_MONTH}) )?\d{{3,4}}"
DATE_VALUE = re.compile(
    rf"(?:(?:ABT|CAL|EST) {_DATE}"          # DATE_APPROXIMATED
    rf"|(?:BEF|AFT) {_DATE}"                # DATE_RANGE
    rf"|BET {_DATE} AND {_DATE}"
    rf"|FROM {_DATE}(?: TO {_DATE})?"       # DATE_PERIOD
    rf"|TO {_DATE}"
    rf"|INT {_DATE} \(.*\)"                 # a date read out of a phrase
    rf"|\(.*\)"                             # DATE_PHRASE
    rf"|{_DATE})")                          # DATE


def _dates_in(blob):
    return [ln.split(" ", 2)[2] for ln in blob.splitlines()
            if re.match(r"^[0-9]+ DATE ", ln)]


def test_gedcom_dates_leave_in_the_gedcom_vocabulary(editor):
    """The one job the GEDCOM export has is being read by somebody else's
    program, and `12.05.1921` is DD.MM to half of them and MM.DD to the other
    half. `ок. 1890` is not a date to any of them.

    So every DATE line has to be in the spec's vocabulary — and the wording
    the person typed has to survive the trip anyway, because it is what the
    app shows and losing it is a loss of what was recorded.
    """
    tid = build_family(editor)
    _hazards(tid)
    # A dotted date on a person. The fixture keeps dotted dates on the union
    # alone, and the two take different paths out: `person` stores the parsed
    # triple, `union_` stores the year and nothing else.
    dotted = add_person(editor, "Сурен", "Акопян", tree_id=tid,
                        birth="07.11.1917", death="1980")

    blob = editor.get(f"/api/trees/{tid}/export.ged").text
    values = _dates_in(blob)
    assert values, "the export wrote no dates at all"
    bad = [v for v in values if not DATE_VALUE.fullmatch(v)]
    assert not bad, f"these are not GEDCOM 5.5.1 dates: {bad}"

    # Each of the three shapes, in the form the spec has for it.
    assert "2 DATE 07 NOV 1917" in blob, "a dotted date did not become a month name"
    assert "2 DATE 12 MAY 1921" in blob, "the marriage date is re-parsed from its text"
    assert "2 DATE 1980" in blob and "2 DATE 1899" in blob, "a year-only date moved"
    assert "2 DATE ABT 1890" in blob, "`ок. 1890` lost its recoverable year"
    assert "2 NOTE ок. 1890" in blob, "the wording beside the approximation is gone"
    assert "2 DATE (до войны)" in blob, "an unreadable date is not in DATE_PHRASE"

    # An ordinary date carries no NOTE: the wording is recoverable from the
    # value, and a note on every date in the file is noise a reader shows.
    assert "2 NOTE 07.11.1917" not in blob and "2 NOTE 12.05.1921" not in blob

    # …and every wording survives the round trip, not just the file.
    before = _date_texts(tid)
    back = _reimport(editor, f"/api/trees/{tid}/export.ged", "tree.ged")
    assert _date_texts(back) == before, "a date came back worded differently"
    assert "ок. 1890" in before and "до войны" in before and "07.11.1917" in before, (
        "the fixture stopped holding the dates this is about"
    )
    assert dotted


def _date_texts(tree_id):
    people = portability._people_of(tree_id)
    texts = [p["birth_text"] for p in people] + [p["death_text"] for p in people]
    texts += [u["date_text"] for u in
              portability._unions_of([p["id"] for p in people])]
    return sorted(t for t in texts if t)
