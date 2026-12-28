"""A family of one stands only while it says something (hmobile#523)."""
from conftest import add_person, db, new_tree


def _families(*people):
    marks = ",".join("?" * len(people))
    out = []
    for u in db.conn().execute(
            f"SELECT id,a_id,b_id FROM union_ WHERE a_id IN ({marks}) OR b_id IN ({marks}) ORDER BY id",
            (*people, *people)):
        kids = {r["person_id"] for r in db.conn().execute(
            "SELECT person_id FROM child WHERE union_id=?", (u["id"],))}
        out.append(({x for x in (u["a_id"], u["b_id"]) if x}, kids))
    return out


def _attach(client, pid, rel, other):
    r = client.post(f"/api/hm/people/{pid}/attach/{rel}", json={"person": str(other)})
    assert r.status_code == 200, r.text


def _four(client, name):
    tid = new_tree(client, name)
    return [add_person(client, g, "Soloyan", tree_id=tid) for g in ("Kid", "Mother", "Father", "Half")]


def test_two_parents_then_the_couple(editor):
    kid, mother, father, _ = _four(editor, "Couple last")
    _attach(editor, kid, "parent", mother)
    _attach(editor, kid, "parent", father)
    # Nobody said they were a couple yet: two families of one, on purpose.
    assert _families(mother, father) == [({mother}, {kid}), ({father}, {kid})]
    _attach(editor, mother, "spouse", father)
    assert _families(mother, father) == [({mother, father}, {kid})]


def test_the_couple_then_the_second_parent(editor):
    kid, mother, father, _ = _four(editor, "Couple between")
    _attach(editor, kid, "parent", mother)
    _attach(editor, mother, "spouse", father)
    _attach(editor, kid, "parent", father)
    assert _families(mother, father) == [({mother, father}, {kid})]


def test_a_half_sibling_keeps_their_one_parent(editor):
    kid, mother, father, half = _four(editor, "Half")
    for p in (mother, father):
        _attach(editor, kid, "parent", p)
    _attach(editor, half, "parent", mother)
    _attach(editor, mother, "spouse", father)
    assert _families(mother, father) == [({mother}, {half}), ({mother, father}, {kid})]


def test_a_family_with_a_date_stays(editor):
    kid, mother, father, _ = _four(editor, "Dated")
    _attach(editor, kid, "parent", mother)
    db.conn().execute("UPDATE union_ SET date_text='1901', date_y=1901 WHERE a_id=?", (mother,))
    db.conn().commit()
    _attach(editor, kid, "parent", father)
    _attach(editor, mother, "spouse", father)
    assert _families(mother, father) == [({mother}, set()), ({mother, father}, {kid})]
