"""Widgets (contract 2.22, vendor/hmkit/contract/spec.md §11 `widgets`): the family's days for HMC's feed.

One card, `family-days`, a `list` and `room`: the birthdays of living people and the wedding
anniversaries of couples both living, today and the days after, nearest first. Left out when there is
none. Scope is the reader's, as in views.py: a couple needs both partners readable.

A person counts as living without a death date and born at most `LIFESPAN` years ago: an old record
with no death noted is far likelier a gap than a 130th birthday. A day is only taken from a full date;
29 February falls on the 28th in other years. The GET changes nothing.
"""
import datetime as dt

from . import db, i18n, tools, views

AHEAD = 14
ROWS = 5
REFRESH = 3600
LIFESPAN = 110


def _next(month, day, today):
    """The first such day from `today` on, None for a day no calendar has."""
    for year in (today.year, today.year + 1):
        try:
            d = dt.date(year, month, day)
        except ValueError:
            if (month, day) != (2, 29):
                return None
            d = dt.date(year, 2, 28)
        if d >= today:
            return d
    return None


def _living(today):
    return {r["id"]: r for r in db.conn().execute(
        "SELECT id, birth_y, birth_m, birth_d FROM person WHERE death_y IS NULL "
        "AND COALESCE(TRIM(death_text), '') = '' AND (birth_y IS NULL OR birth_y >= ?)",
        (today.year - LIFESPAN,))}


def _days(user, today):
    """[(date, uri, name, years, wedding)] inside the window, nearest first."""
    can, living, out = views._readable(user), _living(today), []

    def add(y, m, d, uri, name, wedding):
        on = _next(m, d, today)
        if on and (on - today).days <= AHEAD and on.year > y:
            out.append((on, uri, name(), on.year - y, wedding))

    for pid, r in living.items():
        if r["birth_y"] and r["birth_m"] and r["birth_d"] and can(pid):
            add(r["birth_y"], r["birth_m"], r["birth_d"], views.uri_("person", pid),
                lambda pid=pid: tools.display_name(pid), False)
    for u in db.conn().execute("SELECT id, a_id, b_id, date_text FROM union_ WHERE kind='marriage' "
                               "AND divorced=0 AND date_text IS NOT NULL"):
        _, y, m, d = tools.parse_date(u["date_text"])
        a, b = u["a_id"], u["b_id"]
        if y and m and d and a in living and b in living and can(a) and can(b):
            add(y, m, d, views.uri_("union", u["id"]),
                lambda a=a, b=b: f"{tools.display_name(a)} & {tools.display_name(b)}", True)
    return sorted(out, key=lambda x: (x[0], x[4], x[2]))


def cards(user, lang, today=None):
    today = today or dt.date.today()
    s = i18n.strings(lang)
    rows = []
    for on, uri, name, years, wedding in _days(user, today)[:ROWS]:
        when = s["widgetToday"] if on == today else f"{on:%d.%m}"
        what = s["widgetWedding"] if wedding else s["widgetBirthday"]
        rows.append({"text": name[:80], "sub": f"{when} · {what} · {years}"[:80], "uri": uri})
    if not rows:
        return {"cards": []}
    title = {c: i18n.strings(c)["widgetDays"] for c in ("en", "de", "ru", "hy")}
    return {"cards": [{"id": "family-days", "title": title, "template": "list", "data": {"rows": rows},
                       "sensitivity": "room", "refresh": REFRESH}]}
