"""Contract 2.22 widgets (hmkit contract/spec.md §11, backend/widgets.py): the family's days, within
the trees the reader may read, checked by hmcontract's own validator."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

from conftest import add_person, db, new_tree

from backend import widgets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402

TODAY = dt.date(2026, 12, 22)


def _rows(user, lang="en", today=TODAY):
    body = widgets.cards(user, lang, today)
    assert hc.widgets_errors(body) == []
    return [(r["text"], r["sub"]) for c in body["cards"] for r in c["data"]["rows"]]


def test_birthdays_and_weddings_nearest_first(editor, other, anon):
    assert anon.get("/api/hm/widgets").status_code == 401
    assert anon.get("/.well-known/hm-app.json").json()["widgets"] == "api/hm/widgets"
    me = editor.get("/api/me").json()["username"]
    tid = new_tree(editor, "Days")
    a = add_person(editor, "Widan", "A", tree_id=tid, birth="22.12.1980")
    b = add_person(editor, "Widbo", "B", tree_id=tid, birth="02.01.1982")
    add_person(editor, "Widold", "C", tree_id=tid, birth="23.12.1871")
    add_person(editor, "Widyear", "D", tree_id=tid, birth="1990")
    add_person(editor, "Widlate", "E", tree_id=tid, birth="22.12.1950", death="1999")
    db.conn().execute("INSERT INTO union_(a_id, b_id, kind, date_text, date_y, created_at) "
                      "VALUES(?, ?, 'marriage', '24.12.2006', 2006, 0)", (a, b))
    db.conn().commit()
    assert _rows(me) == [("Widan A", "Today · birthday · 46"),
                         ("Widan A & Widbo B", "24.12 · wedding anniversary · 20"),
                         ("Widbo B", "02.01 · birthday · 45")]
    assert _rows(me, "ru")[0][1] == "Сегодня · день рождения · 46"
    db.conn().execute("UPDATE union_ SET divorced=1 WHERE a_id=?", (a,))
    db.conn().commit()
    assert len(_rows(me)) == 2
    assert _rows(other.get("/api/me").json()["username"]) == [], "another reader's trees only"


def test_a_leap_day_falls_on_the_28th():
    assert widgets._next(2, 29, dt.date(2026, 2, 1)) == dt.date(2026, 2, 28)
    assert widgets._next(2, 29, dt.date(2028, 2, 1)) == dt.date(2028, 2, 29)
    assert widgets._next(2, 30, dt.date(2026, 2, 1)) is None
