"""Every route that creates a person, because that is where a rule gets forgotten.

`tree_id` was bolted onto two of the four routes that create people and
missing from the other two. That is how the invisible-spouse bug got in, and
it is why the tree argument now lives on `tools.add_person` rather than in the
routes: a caller that does not know the parameter exists cannot forget it.

The four paths are named here one by one. A source scan used to fail when a
new module learned to insert a person; it was removed (hmtree#156) because it
pinned the list of module file names, not what a person sees. The behaviour it
guarded, a person nobody can reach, is what tests/test_person_tree_invariant.py
and the import tests check on every path that creates one.
"""

import pytest

from conftest import add_person, graph_ids, memberships, new_tree


def _via_person(client, tid):
    return add_person(client, "Ани", "Акопян", tree_id=tid)


def _via_parent(client, tid):
    anchor = add_person(client, "Сона", tree_id=tid)
    r = client.post(f"/api/person/{anchor}/parent", json={"given": "Хосров"})
    assert r.status_code == 200, r.text
    return r.json()["parent_id"]


def _via_child(client, tid):
    anchor = add_person(client, "Артем", tree_id=tid)
    r = client.post("/api/child", json={"given": "Гоар", "parent_id": anchor})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _via_chat_apply(client, tid):
    """The bot's confirmed proposal. The model is never asked for a tree — it
    cannot know which one is on screen and a hallucinated id would file a
    relative under the wrong family — so the caller's current tree is injected
    by the route."""
    r = client.post("/api/chat/apply", json={
        "tree_id": tid,
        "actions": [{"name": "add_person", "args": {"given": "Гаяне",
                                                    "surname": "Варданян"}}]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"], body
    return body["done"][0]["result"]["id"]


PATHS = {
    "POST /api/person": _via_person,
    "POST /api/person/{id}/parent": _via_parent,
    "POST /api/child": _via_child,
    "POST /api/chat/apply": _via_chat_apply,
}


@pytest.mark.parametrize("name", list(PATHS))
def test_the_person_created_here_is_in_the_tree_and_on_the_canvas(name, editor):
    tid = new_tree(editor)
    pid = PATHS[name](editor, tid)
    assert memberships(pid) == [tid], f"{name} created a person outside every tree"
    assert pid in graph_ids(editor, tid), f"{name} created a person nothing can draw"


def test_a_refused_relationship_leaves_no_orphan_behind(editor):
    """`/api/person/{id}/parent` creates the parent before it tries the link,
    so a refused link has to roll the person back. Without that, a loop or a
    third parent leaves a record nothing references and nobody notices."""
    from backend import db

    tid = new_tree(editor)
    child = add_person(editor, "Ани", tree_id=tid)
    editor.post(f"/api/person/{child}/parent", json={"given": "Хосров"})
    editor.post(f"/api/person/{child}/parent", json={"given": "Гаяне"})
    before = db.conn().execute("SELECT COUNT(*) n FROM person").fetchone()["n"]

    r = editor.post(f"/api/person/{child}/parent", json={"given": "Третий"})
    assert r.status_code == 400, (
        "precondition: a third parent must be refused, or the rollback this "
        "test is about never runs")
    after = db.conn().execute("SELECT COUNT(*) n FROM person").fetchone()["n"]
    assert after == before, "the refused parent was left behind as an orphan record"


def test_a_name_is_required_when_no_existing_person_is_named(editor):
    tid = new_tree(editor)
    child = add_person(editor, "Ани", tree_id=tid)
    assert editor.post(f"/api/person/{child}/parent", json={}).status_code == 400
    assert editor.post(f"/api/person/{child}/parent",
                       json={"given": "   "}).status_code == 400
