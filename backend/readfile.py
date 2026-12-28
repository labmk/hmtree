# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Turn a file nobody's parser understands into text a model can read (#39).

**Why this is not a second importer.** `import_gedcom` stays exactly as it is:
GEDCOM parses, deterministically and exactly, and a model has no business in
the middle of a format that does. This is for everything else a family
actually has — the spreadsheet somebody keeps, the printed list, the
photographed chart — which today has no way in except retyping.

**THE FILE BECOMES TEXT ON OUR SIDE, not a blob we forward.** A spreadsheet
handed to a model as a file is a file the model guesses at; handed over as
rows it can read. It is also the only way the *person* can see what was
extracted before the model sees it, which is the step that catches a
misread column before it becomes forty wrong proposals.

**NO NEW DEPENDENCIES, and that is a real constraint rather than a
preference.** This runtime is fastapi, uvicorn and python-multipart, and the
list is deliberately that short - an app the family hosts is an app somebody
has to keep patched. So:

  `.csv` `.tsv` `.txt` `.md`   stdlib, trivially
  `.xlsx`                      a ZIP of XML: `zipfile` + `xml.etree` reads it
  `.xls`                       REFUSED, with a sentence saying to save it as
                               .xlsx or CSV. It is a binary format from 1997
                               that nobody still writes, and a parser for it
                               would be several hundred lines nobody here can
                               maintain against a file they cannot generate.
  images                       not this module's job - they go through the
                               chat's existing image path, which already
                               resizes in the browser and already reads charts

Everything is CAPPED. A person can upload anything, and the caps exist so that
what comes back is bounded whatever arrives: a spreadsheet with a million
empty rows is a real thing that real software produces.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET

# Per file, decoded. An ancestry spreadsheet is tens of kilobytes; this is the
# size at which something else is going on.
MAX_BYTES = 4 * 1024 * 1024
# Rows handed back. Above this the answer is "split the file", because a model
# reading two thousand rows in one pass is a model that will quietly stop
# paying attention half way down and nobody will be able to tell which half.
MAX_ROWS = 500
MAX_COLS = 40
MAX_CELL = 300

SPREADSHEET = {"xlsx"}
DELIMITED = {"csv", "tsv"}
PLAIN = {"txt", "md", "text"}
REFUSED = {
    "xls": "This is the old binary Excel format. Open it and save as .xlsx "
           "or CSV — those are readable here, and this one is not.",
    "doc": "This is the old binary Word format. Save it as .txt or .md.",
    "pdf": "A PDF is not readable here. If it is a scan, photograph the page "
           "instead — the chat reads photographs. If it is text, copy it out.",
}

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class Refused(Exception):
    """Something we will not read, with the reason in words."""


def extension(name: str) -> str:
    return (name or "").rsplit(".", 1)[-1].lower() if "." in (name or "") else ""


def _clean(v) -> str:
    """One cell, flattened. Newlines inside a cell would break the row-per-line
    shape the model is given, and a cell long enough to matter is a cell
    holding something that is not a name or a date."""
    return " ".join(str(v or "").split())[:MAX_CELL]


def _rows_to_text(rows: list, title: str = "") -> str:
    """Rows as tab-separated lines.

    TAB, not comma or JSON: a name with a comma in it is ordinary and a JSON
    wrapper is tokens spent on punctuation. One row per line is also the shape
    a person recognises when they look at the preview, which matters more here
    than compactness.
    """
    out = [f"# {title}"] if title else []
    for r in rows:
        line = "\t".join(_clean(c) for c in r[:MAX_COLS])
        if line.strip():
            out.append(line)
    return "\n".join(out)


def read_xlsx(blob: bytes) -> list:
    """Every sheet of an .xlsx, as `[(sheet_name, rows)]`.

    An .xlsx is a zip: `xl/sharedStrings.xml` holds the text and
    `xl/worksheets/sheetN.xml` holds cells that point into it. Two details
    that are easy to get wrong and produce a silently wrong table:

    * **A cell with `t="s"` is an INDEX into the shared strings**, not a
      number. Read it as a number and every name becomes an integer.
    * **Empty cells are OMITTED, not blank.** The `r` attribute ("C7") is the
      only thing that says which column a value is in, so a row read by
      position alone shifts everything after the first gap - which turns a
      birth date into a surname without anything looking wrong.
    """
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise Refused("That does not open as a spreadsheet. If it was saved "
                      "as .xls, open it and save as .xlsx or CSV.")

    shared: list = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", _NS):
            # A string can be split across several runs (<r><t>) when part of
            # it is formatted differently - joined, or a name in bold loses
            # half of itself.
            shared.append("".join(t.text or "" for t in si.iter(
                "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))

    # SHEET NAMES ARE A NICETY AND THE CELLS ARE THE POINT, so a workbook.xml
    # this cannot parse costs the names and nothing else. Found by a fixture
    # whose hand-written workbook.xml used `r:id` without declaring the
    # namespace - a real file always declares it, and taking the whole read
    # down over the part that only supplies a caption is the wrong trade.
    names = {}
    if "xl/workbook.xml" in z.namelist():
        try:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            for i, sh in enumerate(wb.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet"), 1):
                names[f"sheet{i}.xml"] = sh.get("name") or f"Sheet {i}"
        except ET.ParseError:
            names = {}

    sheets = []
    for entry in sorted(n for n in z.namelist()
                        if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")):
        rows = []
        root = ET.fromstring(z.read(entry))
        for row in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
            cells: dict = {}
            for c in row:
                ref = c.get("r") or ""
                col = re.match(r"([A-Z]+)", ref)
                idx = 0
                for ch in (col.group(1) if col else "A"):
                    idx = idx * 26 + (ord(ch) - 64)
                v = c.find("m:v", _NS)
                text = ""
                if c.get("t") == "s" and v is not None:
                    try:
                        text = shared[int(v.text)]
                    except (ValueError, IndexError):
                        text = ""
                elif c.get("t") == "inlineStr":
                    text = "".join(t.text or "" for t in c.iter(
                        "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
                elif v is not None:
                    text = v.text or ""
                if text:
                    cells[idx - 1] = text
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(min(width, MAX_COLS))])
            if len(rows) >= MAX_ROWS:
                break
        if rows:
            sheets.append((names.get(entry.rsplit("/", 1)[-1],
                                     entry.rsplit("/", 1)[-1]), rows))
    if not sheets:
        raise Refused("That spreadsheet has no cells in it.")
    return sheets


def read_delimited(blob: bytes, ext: str) -> list:
    text = _decode(blob)
    # `csv.Sniffer` rather than assuming a comma: a European spreadsheet
    # exports CSV with semicolons, and read with the wrong delimiter every row
    # is one enormous cell - which looks like a file with no columns rather
    # than like a wrong guess.
    delim = "\t" if ext == "tsv" else None
    if delim is None:
        sample = text[:4096]
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delim = ","
    rows = []
    for r in csv.reader(io.StringIO(text), delimiter=delim):
        if any(str(c).strip() for c in r):
            rows.append(r[:MAX_COLS])
        if len(rows) >= MAX_ROWS:
            break
    if not rows:
        raise Refused("That file has no rows in it.")
    return [("", rows)]


def _decode(blob: bytes) -> str:
    """UTF-8, then the two encodings a Russian-language spreadsheet is
    actually saved in. A mojibake name is worse than a refusal, because it
    reaches the model looking like a name."""
    for enc in ("utf-8-sig", "utf-8", "cp1251", "koi8-r"):
        try:
            return blob.decode(enc)
        except UnicodeDecodeError:
            continue
    raise Refused("That file is not text in any encoding this can read.")


def read(filename: str, blob: bytes) -> dict:
    """`{kind, sheets, text, rows, note}` — or raises `Refused` with a reason.

    The caller shows `text` to the PERSON first. Nothing here talks to a model
    and nothing here writes anything.
    """
    if not blob:
        raise Refused("That file is empty.")
    if len(blob) > MAX_BYTES:
        raise Refused(f"That file is {len(blob) // (1024 * 1024)} MB. "
                      f"The limit is {MAX_BYTES // (1024 * 1024)} MB — "
                      "a family tree in a spreadsheet is kilobytes.")
    ext = extension(filename)
    if ext in REFUSED:
        raise Refused(REFUSED[ext])
    if ext == "ged":
        raise Refused("GEDCOM imports exactly, without a model. Use "
                      "“Import a tree” for this file.")

    if ext in SPREADSHEET:
        sheets, kind = read_xlsx(blob), "spreadsheet"
    elif ext in DELIMITED:
        sheets, kind = read_delimited(blob, ext), "table"
    elif ext in PLAIN or not ext:
        text = _decode(blob)
        lines = [l for l in text.splitlines() if l.strip()][:MAX_ROWS]
        sheets, kind = [("", [[l] for l in lines])], "text"
    else:
        raise Refused(f"Nothing here reads a .{ext} file. A spreadsheet "
                      "(.xlsx, .csv), a text file, or a photograph of the "
                      "page.")

    rows = sum(len(r) for _n, r in sheets)
    text = "\n\n".join(_rows_to_text(r, n) for n, r in sheets)
    note = ""
    if rows >= MAX_ROWS:
        # SAID, not silently truncated. Somebody whose 800-row sheet came back
        # as 500 proposals has to know the other 300 were never read.
        note = (f"Only the first {MAX_ROWS} rows were read. Split the file "
                "and import the rest separately.")
    return {"kind": kind, "sheets": [n for n, _r in sheets],
            "rows": rows, "text": text, "note": note}
