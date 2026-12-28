"""One file per real-world quirk, per format.

GEDCOM parses deterministically and is the only importer that writes records.
`readfile` is the other half of the story: the spreadsheet a family actually
keeps, turned into text a person can check before a model ever sees it. It
writes nothing, so its failure mode is silent and wrong rather than loud —
a column read one place to the left turns a birth date into a surname with
nothing looking broken.

TWO GEDCOM FIXTURES, because one cannot do both jobs. `seed/sample.ged` is 46
invented people in four regular generations — the volume fixture, and the one
every render harness runs against. Its regularity is the point there and the
problem here: it carries no `aka` name, no note and nobody without a name, so
an importer test written against it would be green whatever the importer did
with those. `tests/fixtures/probe.ged` is eleven invented people carrying one
structural hazard each; `docs/development.md`, "Test data", says which and why.

Neither holds a real person. The family's own GEDCOM is mounted at runtime
from outside the checkout and is in neither the repository nor the image, so
there is nothing here to read it from even by accident.
"""
import io
import re
import zipfile

import pytest

from backend import db, readfile
from conftest import HERE, SAMPLE_GED


# ------------------------------------------------------------------ GEDCOM

SAMPLE = SAMPLE_GED.read_text(encoding="utf-8")
PROBE = (HERE / "fixtures" / "probe.ged").read_text(encoding="utf-8")


def _indis(text):
    return len(re.findall(r"^0 @I\d+@ INDI", text, re.M))


def _fams(text):
    return len(re.findall(r"^0 @F\d+@ FAM", text, re.M))


def test_the_probe_still_carries_every_hazard():
    """The fixture is this file's haystack. If somebody trims it, every import
    below goes on passing while reading a file that cannot express the bug."""
    fams = [b for b in re.split(r"(?=^0 @F)", PROBE, flags=re.M) if b.startswith("0 @F")]
    checks = {
        "eleven individuals": _indis(PROBE) == 11,
        "a second (aka) name": PROBE.count("2 TYPE aka") >= 2,
        "a year-only date": bool(re.search(r"^2 DATE \d{4}$", PROBE, re.M)),
        "an approximate date": bool(re.search(r"^2 DATE (ABT|BEF|AFT) ", PROBE, re.M)),
        "a date no parser can read": bool(re.search(r"^2 DATE [^\dA-Z]", PROBE, re.M)),
        "an individual with no name": bool(
            re.search(r"^0 @I\d+@ INDI\n(?!1 NAME)", PROBE, re.M)),
        "a note": bool(re.search(r"^1 NOTE \S", PROBE, re.M)),
        "a single-parent family": any(
            b.count("1 HUSB") + b.count("1 WIFE") == 1 for b in fams),
        "a divorce": "1 DIV Y" in PROBE,
        "two people sharing a name": len(re.findall(r"^1 NAME Артем /Акопян/", PROBE, re.M)) == 2,
    }
    missing = [k for k, ok in checks.items() if not ok]
    assert not missing, f"tests/fixtures/probe.ged no longer carries {missing}"


def _import(client, text, filename="probe.ged"):
    r = client.post("/api/trees/import",
                    files={"file": (filename, io.BytesIO(text.encode("utf-8")),
                                    "text/plain")})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_probe_imports_every_individual_and_every_family(editor):
    """And files each of them in the new tree: an import that creates people
    outside `person_tree` creates a tree the canvas draws as empty."""
    r = _import(editor, PROBE)
    assert r["people"] == _indis(PROBE)
    assert r["unions"] == _fams(PROBE)
    n = db.conn().execute("SELECT COUNT(*) n FROM person_tree WHERE tree_id=?",
                          (r["tree_id"],)).fetchone()["n"]
    assert n == r["people"]


def test_the_sample_tree_imports_at_volume(editor):
    """46 people and four generations. Not a hazard test — the count is the
    point, because a parser that drops a record drops it silently."""
    r = _import(editor, SAMPLE, "sample.ged")
    assert r["people"] == _indis(SAMPLE) == 46
    assert r["unions"] == _fams(SAMPLE)


def test_a_second_name_survives_as_a_second_name(editor):
    r = _import(editor, PROBE)
    akas = db.conn().execute(
        "SELECT COUNT(*) n FROM name n JOIN person_tree pt ON pt.person_id=n.person_id "
        "WHERE pt.tree_id=? AND n.kind='aka'", (r["tree_id"],)).fetchone()["n"]
    assert akas == PROBE.count("2 TYPE aka"), (
        "a person with two names came back with fewer — collapsing that into "
        "a string is where fidelity dies")


def test_a_partial_date_keeps_its_text_and_is_not_completed(editor):
    """Never normalise a partial date into a full one. A year-only birth is a
    year, and inventing a January the 1st for it is a statement nobody made."""
    r = _import(editor, PROBE)
    rows = [dict(x) for x in db.conn().execute(
        "SELECT p.birth_text, p.birth_y, p.birth_m, p.birth_d FROM person p "
        "JOIN person_tree pt ON pt.person_id=p.id WHERE pt.tree_id=? "
        "AND p.birth_text IS NOT NULL", (r["tree_id"],))]
    year_only = [x for x in rows if re.fullmatch(r"\d{4}", x["birth_text"] or "")]
    assert year_only, "the fixture has no year-only date — this checks nothing"
    for x in year_only:
        assert x["birth_y"] == int(x["birth_text"])
        assert x["birth_m"] is None and x["birth_d"] is None


def test_a_date_no_parser_can_read_is_kept_as_words(editor):
    r = _import(editor, PROBE)
    texts = {x["birth_text"] for x in db.conn().execute(
        "SELECT p.birth_text FROM person p JOIN person_tree pt ON pt.person_id=p.id "
        "WHERE pt.tree_id=?", (r["tree_id"],))}
    assert "до войны" in texts, (
        f"the unparsable date was dropped or rewritten: {sorted(t for t in texts if t)}")


def test_a_person_with_no_name_is_still_imported(editor):
    """They hold a place in a family. Dropping them would break the family."""
    r = _import(editor, PROBE)
    assert r["people"] == _indis(PROBE)
    named = db.conn().execute(
        "SELECT COUNT(DISTINCT n.person_id) n FROM name n "
        "JOIN person_tree pt ON pt.person_id=n.person_id "
        "WHERE pt.tree_id=? AND (n.given != '' OR n.surname != '')",
        (r["tree_id"],)).fetchone()["n"]
    assert named == r["people"] - 1, (
        "the unnamed individual came back named, or was dropped")


def test_a_single_parent_family_does_not_acquire_a_second_parent(editor):
    """One recorded parent is a first-class thing. Seventeen of the live
    tree's unions are this shape, and inventing the missing partner would
    assert a person nobody entered."""
    r = _import(editor, PROBE)
    solo = db.conn().execute(
        "SELECT COUNT(*) n FROM union_ WHERE (a_id IS NULL) != (b_id IS NULL)").fetchone()["n"]
    assert solo >= 1, "the single-parent family came back with two parents"


def test_an_unrecognised_file_is_refused_rather_than_half_imported(editor):
    before = db.conn().execute("SELECT COUNT(*) n FROM tree").fetchone()["n"]
    r = editor.post("/api/trees/import",
                    files={"file": ("notes.txt", io.BytesIO("just some prose".encode()),
                                    "text/plain")})
    assert r.status_code == 400
    assert db.conn().execute("SELECT COUNT(*) n FROM tree").fetchone()["n"] == before


# ------------------------------------------------------------- spreadsheets

def _xlsx(rows_by_ref, shared):
    """A minimal .xlsx: the zip members `read_xlsx` actually reads.

    `rows_by_ref` is `{"A1": ("s", 0), "C1": ("n", "1975")}` — the cell
    reference matters, because empty cells are OMITTED from the XML and the
    reference is the only thing that says which column a value is in.
    """
    ss = ("<sst xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">"
          + "".join(f"<si><t>{t}</t></si>" for t in shared) + "</sst>")
    by_row = {}
    for ref, (typ, val) in rows_by_ref.items():
        by_row.setdefault(int(re.sub(r"\D", "", ref)), []).append((ref, typ, val))
    body = ""
    for rn in sorted(by_row):
        parts = []
        for ref, typ, val in sorted(by_row[rn]):
            t = ' t="s"' if typ == "s" else ""
            parts.append(f'<c r="{ref}"{t}><v>{val}</v></c>')
        body += '<row r="%d">%s</row>' % (rn, "".join(parts))
    sheet = ("<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">"
             f"<sheetData>{body}</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", ss)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def test_a_shared_string_is_read_as_text_not_as_its_index():
    """`t="s"` is an INDEX into the shared strings. Read as a number, every
    name in the file becomes an integer."""
    blob = _xlsx({"A1": ("s", 0), "B1": ("s", 1)}, ["Хосров", "Акопян"])
    (_name, rows), = readfile.read_xlsx(blob)
    assert rows[0][:2] == ["Хосров", "Акопян"]


def test_a_gap_does_not_shift_the_columns_after_it():
    """Empty cells are omitted, not blank. A row read by position alone turns
    a birth date into a surname with nothing looking wrong."""
    blob = _xlsx({"A1": ("s", 0), "C1": ("n", "1904")}, ["Хосров"])
    (_name, rows), = readfile.read_xlsx(blob)
    assert rows[0][0] == "Хосров"
    assert rows[0][2] == "1904", f"the gap shifted the row: {rows[0]}"


def test_a_semicolon_csv_is_not_read_as_one_enormous_column():
    """A European spreadsheet exports CSV with semicolons, and the wrong
    delimiter looks like a file with no columns rather than a wrong guess."""
    blob = "given;surname;born\nХосров;Акопян;1904\n".encode("utf-8")
    (_name, rows), = readfile.read_delimited(blob, "csv")
    assert rows[1] == ["Хосров", "Акопян", "1904"]


def test_a_cp1251_file_is_decoded_rather_than_mojibaked():
    """A mojibake name is worse than a refusal: it reaches the model looking
    like a name."""
    blob = "имя,фамилия\nХосров,Акопян\n".encode("cp1251")
    (_name, rows), = readfile.read_delimited(blob, "csv")
    assert rows[1] == ["Хосров", "Акопян"]


@pytest.mark.parametrize("ext", sorted(readfile.REFUSED))
def test_a_format_we_will_not_read_is_refused_with_something_to_do(ext, editor):
    r = editor.post("/api/trees/ai-import/read",
                    files={"file": (f"tree.{ext}", io.BytesIO(b"\x00binary"),
                                    "application/octet-stream")})
    assert r.status_code == 400
    assert r.json()["detail"] == readfile.REFUSED[ext]


def test_a_gedcom_sent_to_the_reader_is_pointed_at_the_real_importer(editor):
    r = editor.post("/api/trees/ai-import/read",
                    files={"file": ("tree.ged", io.BytesIO(SAMPLE.encode()), "text/plain")})
    assert r.status_code == 400
    assert "Import a tree" in r.json()["detail"]


def test_a_truncated_read_says_so_instead_of_going_quiet(editor):
    """Somebody whose 800-row sheet came back as 500 proposals has to be told
    the other 300 were never read."""
    rows = "\n".join(f"Имя{i},Фамилия{i},19{i % 100:02d}"
                     for i in range(readfile.MAX_ROWS + 50))
    out = readfile.read("big.csv", rows.encode())
    assert out["rows"] == readfile.MAX_ROWS
    assert str(readfile.MAX_ROWS) in out["note"]
