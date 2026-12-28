#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""What `backend/readfile.py` reads out of a file, checked against a file it
did not write (#39).

**Why this is not a unit test of the parser against itself.** The .xlsx here
is built by hand from the raw OOXML - shared strings, `t="s"` cells, a row
with a GAP in it - so what the reader is measured against is the format rather
than against another function in the same file. The gap is the point: empty
cells are OMITTED in an .xlsx, and a reader that walks cells by position
shifts every value after the first hole, which turns a birth date into a
surname with nothing looking wrong.

    python3 tools/verify_readfile.py

Exits non-zero and says what it measured.
"""
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import readfile  # noqa: E402

problems = []


def bad(m):
    problems.append(m)
    print("  FAIL", m)


def ok(m):
    print("  ok  ", m)


def make_xlsx() -> bytes:
    """A two-sheet workbook with a deliberate hole in it.

    Sheet 1 row 3 has NO surname: cells A3 and C3 exist and B3 does not. A
    reader that takes cells in order puts the birth date in the surname
    column.
    """
    shared = ["Given", "Surname", "Born", "Анна", "Петрова", "1921",
              "Иван", "1918", "Notes", "from the back of a photograph"]
    ss = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/'
          'spreadsheetml/2006/main" count="%d" uniqueCount="%d">%s</sst>'
          % (len(shared), len(shared),
             "".join(f"<si><t>{v}</t></si>" for v in shared)))

    def cell(ref, idx):
        return f'<c r="{ref}" t="s"><v>{idx}</v></c>'

    sheet1 = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.'
              'openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
              f'<row r="1">{cell("A1",0)}{cell("B1",1)}{cell("C1",2)}</row>'
              f'<row r="2">{cell("A2",3)}{cell("B2",4)}{cell("C2",5)}</row>'
              # THE HOLE: no B3.
              f'<row r="3">{cell("A3",6)}{cell("C3",7)}</row>'
              '</sheetData></worksheet>')
    sheet2 = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.'
              'openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
              f'<row r="1">{cell("A1",8)}</row>'
              f'<row r="2">{cell("A2",9)}</row>'
              '</sheetData></worksheet>')
    # The `r:` namespace is DECLARED, as a real file declares it. The first
    # version of this fixture left it out, `ET` raised "unbound prefix", and
    # the whole read failed over the part that only supplies a caption -
    # which is now caught in the reader as well.
    wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.'
          'openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
          'relationships"><sheets>'
          '<sheet name="People" sheetId="1" r:id="rId1"/>'
          '<sheet name="Notes" sheetId="2" r:id="rId2"/></sheets></workbook>')

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/sharedStrings.xml", ss)
        z.writestr("xl/worksheets/sheet1.xml", sheet1)
        z.writestr("xl/worksheets/sheet2.xml", sheet2)
    return buf.getvalue()


def main() -> int:
    print("xlsx")
    got = readfile.read("family.xlsx", make_xlsx())
    if got["kind"] != "spreadsheet":
        bad(f"kind is {got['kind']!r}")
    if got["sheets"] != ["People", "Notes"]:
        bad(f"sheet names not read: {got['sheets']}")
    else:
        ok(f"both sheets named: {got['sheets']}")
    # A SHARED STRING IS TEXT, not the index it is stored as. Read as a number
    # and every name in the file becomes an integer.
    if "Анна" not in got["text"] or "Петрова" not in got["text"]:
        bad("shared strings came back as indices rather than text")
    else:
        ok("shared strings resolved, Cyrillic intact")
    lines = [l for l in got["text"].split("\n") if l and not l.startswith("#")]
    holed = [l for l in lines if l.startswith("Иван")]
    if not holed:
        bad("the row with a gap is missing entirely")
    elif holed[0].split("\t") != ["Иван", "", "1918"]:
        bad(f"the gap shifted the row: {holed[0].split(chr(9))}")
    else:
        ok("a missing cell stays a gap, and does not shift the row")

    print("csv")
    got = readfile.read("list.csv", "Given;Surname\nАнна;Петрова\n".encode())
    if "Петрова" not in got["text"] or "\t" not in got["text"]:
        bad(f"semicolon CSV not read: {got['text']!r}")
    else:
        ok("a semicolon-delimited CSV is sniffed, not assumed")

    got = readfile.read("list.csv", "Given,Surname\nAnna,Petrova\n".encode())
    if "Anna\tPetrova" not in got["text"]:
        bad(f"comma CSV not read: {got['text']!r}")
    else:
        ok("a comma-delimited CSV is read too")

    print("encodings")
    got = readfile.read("cp1251.txt", "Анна Петрова".encode("cp1251"))
    if "Анна" not in got["text"]:
        bad("a cp1251 file came back as mojibake")
    else:
        ok("cp1251 decoded rather than mangled")

    print("refusals, each with something to do instead")
    for name, blob, want in (
            ("old.xls", b"\xd0\xcf\x11\xe0", "xlsx"),
            ("scan.pdf", b"%PDF-1.4", "photograph"),
            ("tree.ged", b"0 HEAD", "Import a tree"),
            ("thing.rar", b"Rar!", ".rar"),
    ):
        try:
            readfile.read(name, blob)
            bad(f"{name} was accepted")
        except readfile.Refused as e:
            if want.lower() not in str(e).lower():
                bad(f"{name} refused without saying what to do: {e}")
            else:
                ok(f"{name}: {e}")

    try:
        readfile.read("empty.csv", b"")
        bad("an empty file was accepted")
    except readfile.Refused:
        ok("an empty file is refused")

    print("caps")
    big = "\n".join(f"Person{i},1900" for i in range(readfile.MAX_ROWS + 200))
    got = readfile.read("big.csv", big.encode())
    if got["rows"] > readfile.MAX_ROWS:
        bad(f"{got['rows']} rows came back, cap is {readfile.MAX_ROWS}")
    elif not got["note"]:
        # SAID, not silently truncated: somebody whose 700-row sheet came back
        # as 500 proposals has to know the other 200 were never read.
        bad("the row cap was applied and nothing said so")
    else:
        ok(f"capped at {got['rows']} rows and said so: {got['note']}")

    print(f"\n--- {len(problems)} problems ---")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
