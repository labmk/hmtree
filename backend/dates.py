# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""GEDCOM's date vocabulary, in both directions.

WHY THIS IS A FILE OF ITS OWN. Three writers and two readers all need the
same table, and until 2.4.3 only the import side had it: `to_gedcom()` wrote
`date_text` — whatever the person typed, in the app's own wording —
straight into `2 DATE`. So a birth entered as `12.05.1921` left as
`2 DATE 12.05.1921`, which is DD.MM to one half of the world and MM.DD to
the other, and `ок. 1890` left as a `2 DATE` that is not a date at all. The
receiving program either drops it or files it a month wrong, and neither says
anything.

That matters more here than it looks. GEDCOM is in this repository for
exactly one reason (`portability.py`): it is the only thing every other
program reads. Being read by somebody else's software is the whole job, and a
date it cannot read is the job not done.

THE APP'S OWN WORDING IS NEVER THROWN AWAY. `parse_date()` exists to keep
what a person actually wrote and never to invent precision (C-4), and this
module holds the same line from the other side: a date that cannot be
rendered in GEDCOM's vocabulary travels as the wording itself, and a date
that can travels as both where the two differ. Which slot the wording goes in
is the writer's business, because 5.5.1 and 7.0 do not agree: 7.0 has
`PHRASE`, 5.5.1 has `DATE_PHRASE` — a phrase in parentheses — and a `NOTE`.
"""
import re

from . import tools

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
MON = {m: i + 1 for i, m in enumerate(MONTHS)}

# Words that mean an approximation, and the GEDCOM keyword each one is. Only
# words whose meaning is not in doubt are here: `ок. 1890` is ABT 1890, and
# the year beside it was written by a person, not inferred by us — which is
# the whole of what C-4 forbids. Anything not on this list keeps its wording
# and gets no keyword, because guessing at one asserts a precision nobody
# entered.
APPROX = {
    "ABT": ("ок", "около", "прибл", "приблизительно", "прим", "примерно",
            "abt", "about", "circa", "ca", "c"),
    "BEF": ("до", "ранее", "bef", "before"),
    "AFT": ("после", "aft", "after"),
}


# GEDCOM 5.5.1's DATE_VALUE, as much of it as a writer here can produce or a
# reader here can be handed. A text that is ALREADY one of these leaves
# untouched: a file from another program puts `FROM 1914 TO 1918` in front of
# a person, the app stores what it cannot parse rather than losing it, and
# wrapping that in a phrase on the way out would demote a date the receiving
# program understands.
_Y = r"\d{3,4}"
_DATE = rf"(?:(?:\d{{1,2}}\s+)?(?:{'|'.join(MONTHS)})\s+)?{_Y}"
VALUE_RE = re.compile(
    rf"(?:(?:ABT|CAL|EST)\s+{_DATE}"
    rf"|(?:BEF|AFT)\s+{_DATE}"
    rf"|BET\s+{_DATE}\s+AND\s+{_DATE}"
    rf"|FROM\s+{_DATE}(?:\s+TO\s+{_DATE})?"
    rf"|TO\s+{_DATE}"
    rf"|INT\s+{_DATE}\s+\(.*\)"
    rf"|\(.*\)"
    rf"|{_DATE})")


def _ymd(y, m, d):
    """The three DATE forms 5.5.1 and 7.0 share. A partial date stays
    partial: `1910` is a year and never 1 Jan 1910."""
    if m and d:
        return f"{int(d):02d} {MONTHS[int(m) - 1]} {int(y)}"
    if m:
        return f"{MONTHS[int(m) - 1]} {int(y)}"
    return str(int(y))


def _marker(text):
    """(keyword, the rest of the text) when the text opens with an
    approximation word from APPROX, else (None, None)."""
    m = re.match(r"^\s*([^\s\d]{1,16}?)\.?\s+(\S.*)$", text)
    if not m:
        return (None, None)
    word = m.group(1).lower().replace("ё", "е").strip(".")
    for kw, words in APPROX.items():
        if word in words:
            return (kw, m.group(2))
    return (None, None)


def to_gedcom(text):
    """Render a stored date as `(DATE value, the wording to keep beside it)`.

    Three outcomes, and each says the most a reader can be told without being
    told something nobody entered:

      `12.05.1921`  ->  (`12 MAY 1921`, None)   the wording is recoverable
                                                from the value, so no phrase
      `ок. 1890`    ->  (`ABT 1890`, `ок. 1890`)  a reader that understands
                                                  neither still gets the year
      `до войны`    ->  (None, `до войны`)      nothing to read; the writer
                                                puts the wording in its own
                                                format's slot for a phrase

    The wording comes back only where it differs from the value, so a date
    that arrived from another program as `ABT 1890` and was stored verbatim
    leaves again as `ABT 1890` and not as a phrase repeating itself.
    """
    t, y, m, d = tools.parse_date(text)
    if not t:
        return (None, None)
    if y:
        return _pair(_ymd(y, m, d), t)
    kw, rest = _marker(t)
    if kw:
        _, ry, rm, rd = tools.parse_date(rest)
        if ry:
            return _pair(f"{kw} {_ymd(ry, rm, rd)}", t)
    if VALUE_RE.fullmatch(t):
        return _pair(t, t)
    return (None, t)


def _pair(val, text):
    """The wording travels only where the value cannot give it back.

    `12 MAY 1921` renders as `12.05.1921` on the way in, so repeating the
    wording beside it is noise in every record — and in 5.5.1 that noise is a
    NOTE on every date in the file. `ABT 1890` gives back `ABT 1890`, which is
    not what the person wrote, so `ок. 1890` travels.
    """
    return (val, None if text in (val, from_gedcom(val)) else text)


def from_gedcom(value):
    """The mirror: a GEDCOM DATE value in the wording this app writes.

    GEDCOM's month vocabulary is fixed and English by spec, so `12 MAY 1921`
    becomes `12.05.1921` — the same date, in the wording the app shows.
    Anything outside the forms below comes back as it was written: the app
    stores text it cannot parse rather than losing it, and a keyword like
    `ABT` is still readable by the person looking at it.
    """
    if not value:
        return None
    s = str(value).strip()
    # 5.5.1 keeps a date read out of a phrase as `INT <date> (<phrase>)`, and
    # a date that is only a phrase as `(<phrase>)`. The phrase is the wording
    # a person wrote, which is the better display text — the same reason 7.0's
    # PHRASE wins over its DATE.
    m = re.fullmatch(r"INT\s+(.+?)\s*\((.*)\)", s)
    if m:
        return m.group(2).strip() or from_gedcom(m.group(1))
    m = re.fullmatch(r"\((.*)\)", s)
    if m:
        return m.group(1).strip() or None
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})", s)
    if m and m.group(2).upper() in MON:
        return f"{int(m.group(1)):02d}.{MON[m.group(2).upper()]:02d}.{m.group(3)}"
    m = re.fullmatch(r"([A-Za-z]{3})\s+(\d{4})", s)
    if m and m.group(1).upper() in MON:
        return f"{MON[m.group(1).upper()]:02d}.{m.group(2)}"
    return s
