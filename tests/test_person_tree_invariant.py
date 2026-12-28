"""The invariant that makes a record silently invisible when it breaks.

A person the interface can reach through a relationship must be in at least
one tree. Nothing draws from the `person` table — the canvas, the map, the
timeline, the events and the review queue all scope on `person_tree` — so a
person with no membership is created successfully, returned successfully, and
then visible nowhere.

That shipped. Adding a spouse from a person's card posted to `/api/person`
with no `tree_id`, and the "all trees" tab posted `tree_id=0`, which the route
read as "not given". Both produced a real person, a real marriage and a card
nobody could find; it happened twice in one evening to the same person, who
concluded the app had eaten the entry.

Every test here creates the spouse with NO tree and asserts that it has no
membership BEFORE the relationship is made. Without that line the test would
pass on a build where creation happened to file them, and would be measuring
nothing — a fallback that is the right answer is a check that cannot fail.
"""
from conftest import add_person, graph_ids, memberships, new_tree


def test_a_person_created_into_a_tree_is_a_member(editor):
    tid = new_tree(editor)
    pid = add_person(editor, "Ани", "Акопян", tree_id=tid)
    assert memberships(pid) == [tid]


def test_a_spouse_created_without_a_tree_inherits_it_from_the_marriage(editor):
    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    masha = add_person(editor, "Маша")
    assert memberships(masha) == [], (
        "precondition: the spouse must start in no tree, or the marriage is "
        "not what put them in one and this test proves nothing")

    r = editor.post("/api/union", json={"a_id": linus, "b_id": masha})
    assert r.status_code == 200, r.text
    assert memberships(masha) == [tid]


def test_the_marriage_works_in_either_direction(editor):
    """The new partner is usually `b`, but a union can be built the other way
    round and an invisible spouse is invisible in whichever slot it sits."""
    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    natasha = add_person(editor, "Наташа")
    assert memberships(natasha) == []

    editor.post("/api/union", json={"a_id": natasha, "b_id": linus})
    assert memberships(natasha) == [tid]


def test_tree_id_zero_is_not_a_tree_and_the_relationship_still_saves_it(editor):
    """`tree_id=0` is what the "all trees" tab posts. It is not a tree id, and
    the route is right to drop it — what must not happen again is dropping it
    and stopping there."""
    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    masha = add_person(editor, "Маша", tree_id=0)
    assert memberships(masha) == []

    editor.post("/api/union", json={"a_id": linus, "b_id": masha})
    assert memberships(masha) == [tid]


def test_a_tree_id_the_caller_may_not_write_is_dropped_not_obeyed(editor, other):
    """A person must never land in a stranger's tree because the id was in the
    body. Dropping it is safe; the relationship supplies a tree the caller can
    write a moment later."""
    theirs = new_tree(other, "Чужая семья")
    pid = add_person(editor, "Ани", tree_id=theirs)
    assert memberships(pid) == []


def test_a_new_spouse_appears_on_the_canvas(editor):
    """The invariant stated as its consequence rather than as a table.

    `person_tree` is the mechanism; being drawn is the thing the family
    noticed was missing, and a test of the mechanism alone would go green on
    a build that scoped the canvas on something else.
    """
    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    masha = add_person(editor, "Маша")
    editor.post("/api/union", json={"a_id": linus, "b_id": masha})
    assert masha in graph_ids(editor, tid)


def test_a_child_created_from_a_card_is_drawn(editor):
    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    r = editor.post("/api/child", json={"given": "Гоар", "parent_id": linus})
    assert r.status_code == 200, r.text
    child = r.json()["id"]
    assert memberships(child) == [tid]
    assert child in graph_ids(editor, tid)


def test_a_parent_created_from_a_card_is_drawn(editor):
    tid = new_tree(editor)
    ani = add_person(editor, "Ани", tree_id=tid)
    r = editor.post(f"/api/person/{ani}/parent", json={"given": "Хосров"})
    assert r.status_code == 200, r.text
    parent = r.json()["parent_id"]
    assert memberships(parent) == [tid]
    assert parent in graph_ids(editor, tid)


def test_an_existing_person_attached_as_a_child_joins_the_parents_tree(editor):
    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    loose = add_person(editor, "Сона")
    assert memberships(loose) == []

    r = editor.post("/api/child", json={"child_id": loose, "parent_id": linus})
    assert r.status_code == 200, r.text
    assert memberships(loose) == [tid]


def test_nobody_the_graph_can_reach_is_outside_every_tree(editor):
    """The sweep. Build a family through the routes a person actually uses,
    then look for anyone held by a union or a child row with no membership.

    The sweep asserts it had something to sweep: a scan over an empty table
    walks nothing and reports a clean pass.
    """
    from backend import db

    tid = new_tree(editor)
    linus = add_person(editor, "Артем", tree_id=tid)
    masha = add_person(editor, "Маша")
    natasha = add_person(editor, "Наташа")
    editor.post("/api/union", json={"a_id": linus, "b_id": masha})
    editor.post("/api/union", json={"a_id": linus, "b_id": natasha})
    editor.post("/api/child", json={"given": "Гоар", "parent_id": linus,
                                    "other_parent_id": masha})
    editor.post(f"/api/person/{linus}/parent", json={"given": "Хосров"})

    c = db.conn()
    reachable = set()
    for r in c.execute("SELECT a_id, b_id FROM union_"):
        reachable.update(x for x in (r["a_id"], r["b_id"]) if x)
    for r in c.execute("SELECT person_id FROM child"):
        reachable.add(r["person_id"])
    assert len(reachable) >= 5, (
        f"only {len(reachable)} people are in a relationship — this sweep "
        f"would walk almost nothing and pass")

    stranded = [p for p in sorted(reachable) if not memberships(p)]
    assert stranded == [], (
        f"people {stranded} are held by a relationship and belong to no tree: "
        f"they exist, they are returned by the API and nothing can draw them")
