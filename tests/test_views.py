"""Contract 1.13 views (hmkit contract/spec.md §13, hmkit#221): what a native
client draws of hmtree, as the person, within the trees they may read."""
from __future__ import annotations

import sys
from pathlib import Path

from conftest import _client_for, add_person, db, memberships, new_tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402


def _person(client):
    return client.get("/api/hm/views").json()["entities"][0]


def test_document_declares_views(anon, editor):
    doc = anon.get("/.well-known/hm-app.json").json()
    assert doc["views"] == "api/hm/views"
    assert hc.validate(doc) == []
    r = editor.get("/api/hm/views")
    assert r.status_code == 200 and hc.views_errors(r.json(), doc) == []
    assert r.json()["entities"][0]["layouts"][0] == "custom:hmtree.canvas"

    person = r.json()["entities"][0]
    creation = person["list"]["filters"][0]["create"]["form"][0]
    assert creation["labels"] == {"en": "Name", "de": "Name", "ru": "Название"}
    forms = {action["id"]: {field["key"]: field for field in action["form"]}
             for action in person["actions"] if "form" in action}
    sex = forms["edit"]["sex"]
    assert sex["choices"] == ["M", "F", "U"]
    assert sex["choices_texts"]["U"] == {"en": "Unknown", "de": "Unbekannt", "ru": "Неизвестен"}
    relation = forms["detach"]["rel"]
    assert relation["choices"] == ["parent", "child", "spouse"]
    assert relation["helps"]["en"] == relation["help"]
    assert set(relation["helps"]) == {"en", "de", "ru"}


def test_a_stranger_is_refused(anon):
    for path in ("/api/hm/views", "/api/hm/people", "/api/hm/people/1", "/api/hm/trees"):
        assert anon.get(path).status_code == 401, path
    assert anon.patch("/api/hm/people/1", json={"note": "x"}).status_code == 401


def test_list_pages_and_scopes_to_the_reader(editor, other):
    tid = new_tree(editor, "Views")
    ids = [add_person(editor, f"Viewsyan{i}", "Pager", tree_id=tid, birth="12.03.1871") for i in range(5)]
    ent = _person(editor)
    seen, after = [], None
    while True:
        r = editor.get("/api/hm/people", params={"limit": 2, **({"after": after} if after else {})})
        assert r.status_code == 200 and hc.page_errors(r.json(), ent) == [], r.json()
        seen += [int(i["id"]) for i in r.json()["items"]]
        after = r.json()["next"]
        if not after:
            break
    assert set(ids) <= set(seen) and len(seen) == len(set(seen))
    assert other.get("/api/hm/people").json() == {"items": [], "next": None}
    assert editor.get("/api/hm/people", params={"after": "x"}).status_code == 400
    r = editor.get("/api/hm/people", params={"q": "viewsyan3"})
    assert [int(i["id"]) for i in r.json()["items"]] == [ids[3]]
    assert r.json()["items"][0]["born"] == "1871-03-12"


def test_list_item_carries_died_as_the_detail_does(editor):
    # hmtree#131: the native Timeline draws lifespans from the list; a list
    # without died drew every dead person as living.
    tid = new_tree(editor, "Lifespan")
    pid = add_person(editor, "Lifespanyan", "Dead", tree_id=tid, birth="21.08.1921", death="09.07.1992")
    it = editor.get("/api/hm/people", params={"q": "lifespanyan"}).json()["items"][0]
    assert (it["born"], it["died"]) == ("1921-08-21", "1992-07-09")
    assert editor.get(f"/api/hm/people/{pid}").json()["died"] == "1992-07-09"


def test_detail_carries_relations_as_uris(editor, other):
    tid = new_tree(editor, "Views two")
    child = add_person(editor, "Aram", "Viewsyan", tree_id=tid, birth="1901")
    r = editor.post(f"/api/person/{child}/parent", json={"given": "Khosrov", "tree_id": tid})
    assert r.status_code == 200, r.text
    ent = _person(editor)
    r = editor.get(f"/api/hm/people/{child}")
    assert r.status_code == 200 and hc.item_errors(r.json(), ent) == [], r.json()
    it = r.json()
    assert (it["given"], it["surname"], it["born"], it["birth"]) == ("Aram", "Viewsyan", "1901", "1901")
    assert len(it["parents"]) == 1 and it["parents"][0].startswith("hm://hmtree/person/")
    parent = it["parents"][0].rsplit("/", 1)[1]
    assert editor.get(f"/api/hm/people/{parent}").json()["children"] == [f"hm://hmtree/person/{child}"]
    for pid in (str(child), "999999", "no-such-item-0"):
        assert other.get(f"/api/hm/people/{pid}").status_code == 404, pid


def test_edit_answers_the_fresh_item(editor, other):
    tid = new_tree(editor, "Views three")
    pid = add_person(editor, "Seda", "Viewsyan", tree_id=tid)
    ent = _person(editor)
    r = editor.patch(f"/api/hm/people/{pid}", json={"given": "Sedda", "birth": "1890", "sex": "F"})
    assert r.status_code == 200 and hc.item_errors(r.json(), ent) == [], r.json()
    assert (r.json()["birth"], r.json()["born"], r.json()["sex"]) == ("1890", "1890", "F")
    assert editor.patch(f"/api/hm/people/{pid}", json={"owner_tree": 1}).status_code == 400
    assert editor.patch(f"/api/hm/people/{pid}", json={"sex": "X"}).status_code == 400
    assert editor.patch(f"/api/hm/people/{pid}", json={"note": 5}).status_code == 400
    assert other.patch(f"/api/hm/people/{pid}", json={"note": "x"}).status_code == 404


def test_tree_filter_narrows_to_one_tree(editor, other):
    """1.15 `list.filters` (hmtree#125): the web's tree tabs on the phone."""
    a = new_tree(editor, "Filter A")
    b = new_tree(editor, "Filter B")
    pa = add_person(editor, "Filteryan", "Alpha", tree_id=a)
    pb = add_person(editor, "Filteryan", "Beta", tree_id=b)
    ent = _person(editor)
    assert ent["list"]["filters"][0]["key"] == "tree"
    assert ent["layouts"] == ["custom:hmtree.canvas", "map", "timeline"]
    r = editor.get("/api/hm/trees")
    assert r.status_code == 200 and hc.filter_errors(r.json()) == []
    assert {str(a), str(b)} <= {t["id"] for t in r.json()["items"]}
    ids = lambda **p: {int(i["id"]) for i in editor.get("/api/hm/people", params={"limit": 200, **p}).json()["items"]}
    assert pa in ids(tree=str(a)) and pb not in ids(tree=str(a))
    assert {pa, pb} <= ids()                                  # All: no parameter
    assert ids(tree=str(a), q="filteryan") == {pa}            # combines with q
    assert editor.get("/api/hm/people", params={"tree": "999999"}).status_code == 404
    assert other.get("/api/hm/people", params={"tree": str(a)}).status_code == 404
    assert str(a) not in {t["id"] for t in other.get("/api/hm/trees").json()["items"]}
    assert other.get("/api/hm/trees").status_code == 200


def test_create_a_tree_from_the_filter_and_help(editor, other, anon):
    """1.16: the tree filter's `create` (hmobile#80) and the web's guide as `help` (hmobile#81)."""
    fl = _person(editor)["list"]["filters"][0]
    assert fl["create"]["form"][0]["key"] == "name"
    r = editor.post("/api/hm/trees", json={"name": "  Created on the phone "})
    assert r.status_code == 201 and hc.filter_errors({"items": [r.json()]}) == [], r.text
    tid = r.json()["id"]
    assert r.json()["title"] == "Created on the phone"
    assert tid in {t["id"] for t in editor.get("/api/hm/trees").json()["items"]}
    assert tid not in {t["id"] for t in other.get("/api/hm/trees").json()["items"]}
    assert editor.get("/api/hm/people", params={"tree": tid}).json()["items"] == []
    for bad in ({"name": ""}, {"name": 3}, {}, {"name": "x", "colour": "red"}, []):
        assert editor.post("/api/hm/trees", json=bad).status_code == 400, bad
    assert anon.post("/api/hm/trees", json={"name": "x"}).status_code == 401
    doc = editor.get("/api/hm/views").json()
    assert hc.views_errors(doc, anon.get("/.well-known/hm-app.json").json()) == []
    assert "Several trees" in doc["help"]["en"] and "\n\n" in doc["help"]["en"]
    assert set(doc["help"]) >= {"en", "ru"}


def test_person_actions_match_the_web(editor):
    """hmtree#130 (hmobile#80): the phone could edit a person but not remove
    one or add anyone. The views declare what the web's card offers."""
    acts = {a["id"]: a for a in _person(editor)["actions"]}
    assert set(acts) == {"edit", "delete", "add_child", "add_parent", "add_spouse", "new",
                        "attach_child", "attach_parent", "attach_spouse", "detach", "place", "links", "add_media"}
    assert acts["delete"]["method"] == "DELETE" and "form" not in acts["delete"]
    assert acts["new"]["path"] == "api/hm/people" and "{id}" in acts["add_child"]["path"]


def test_delete_a_person(editor, other):
    tid = new_tree(editor, "Deleting")
    pid = add_person(editor, "Deletyan", tree_id=tid)
    assert other.delete(f"/api/hm/people/{pid}").status_code == 404
    assert editor.delete("/api/hm/people/x").status_code == 404
    r = editor.delete(f"/api/hm/people/{pid}")
    assert r.status_code == 204 and r.content == b""
    assert editor.get(f"/api/hm/people/{pid}").status_code == 404
    assert editor.delete(f"/api/hm/people/{pid}").status_code == 404


def _people():
    return db.conn().execute("SELECT COUNT(*) n FROM person").fetchone()["n"]


def test_add_relatives_answer_the_new_person_in_the_anchors_tree(editor, other):
    tid = new_tree(editor, "Relatives")
    pid = add_person(editor, "Anchoryan", "Root", tree_id=tid)
    ent = _person(editor)
    made = {}
    for rel, back in (("child", "parents"), ("parent", "children"), ("spouse", "partners")):
        r = editor.post(f"/api/hm/people/{pid}/{rel}",
                        json={"given": f"New{rel}", "surname": "Root", "sex": "F", "birth": "1950"})
        assert r.status_code == 201 and hc.item_errors(r.json(), ent) == [], r.text
        it = r.json()
        assert it["given"] == f"New{rel}" and it["born"] == "1950"
        assert f"hm://hmtree/person/{pid}" in it[back]
        assert memberships(int(it["id"])) == [tid]
        made[rel] = it["id"]
    anchor = editor.get(f"/api/hm/people/{pid}").json()
    for rel, key in (("child", "children"), ("spouse", "partners"), ("parent", "parents")):
        assert f"hm://hmtree/person/{made[rel]}" in anchor[key]
    before = _people()
    for bad in ({}, {"given": ""}, {"given": "x", "owner_tree": 1}, {"given": 3},
                {"given": "x", "sex": "X"}, []):
        assert editor.post(f"/api/hm/people/{pid}/child", json=bad).status_code == 400, bad
    assert editor.post(f"/api/hm/people/{pid}/cousin", json={"given": "x"}).status_code == 404
    assert other.post(f"/api/hm/people/{pid}/child", json={"given": "x"}).status_code == 404
    assert editor.post("/api/hm/people/999999/child", json={"given": "x"}).status_code == 404
    assert _people() == before
    # A third parent is refused, and the person made for it is gone again.
    assert editor.post(f"/api/hm/people/{pid}/parent", json={"given": "Second"}).status_code == 201
    assert editor.post(f"/api/hm/people/{pid}/parent", json={"given": "Third"}).status_code == 400
    assert _people() == before + 1


def test_add_a_person_lands_in_the_selected_or_only_tree(other):
    fresh = _client_for("nairi", "editor")
    assert fresh.post("/api/hm/people", json={"given": "Alone"}).status_code == 403
    only = new_tree(fresh, "Only")
    r = fresh.post("/api/hm/people", json={"given": "Aloneyan", "sex": "M"})
    assert r.status_code == 201 and hc.item_errors(r.json(), _person(fresh)) == [], r.text
    assert memberships(int(r.json()["id"])) == [only]
    second = new_tree(fresh, "Second")
    assert fresh.post("/api/hm/people", json={"given": "Which"}).status_code == 400
    r = fresh.post("/api/hm/people", params={"tree": str(second)}, json={"given": "Secondyan"})
    assert r.status_code == 201 and memberships(int(r.json()["id"])) == [second]
    assert other.post("/api/hm/people", params={"tree": str(second)}, json={"given": "x"}).status_code == 404
    assert fresh.post("/api/hm/people", params={"tree": "999999"}, json={"given": "x"}).status_code == 404
    assert fresh.post("/api/hm/people", json={"surname": "nameless"}).status_code == 400


def _tree_entity(client):
    return client.get("/api/hm/views").json()["entities"][1]


def test_trees_are_an_entity_of_the_web_settings(editor, other, anon):
    """hmtree#137 (hmobile#104): Settings > Trees as the `tree` entity, after
    the home `person`, with the web screen's owner actions and no others."""
    e = _tree_entity(editor)
    assert e["kind"] == "tree" and editor.get("/api/hm/views").json()["entities"][0]["kind"] == "person"
    assert {a["id"] for a in e["actions"]} == {"new", "edit", "archive", "unarchive"}
    assert not any(a["method"] == "DELETE" for a in e["actions"])
    for path in ("/api/hm/manage/trees", "/api/hm/manage/trees/1"):
        assert anon.get(path).status_code == 401, path
    assert anon.post("/api/hm/manage/trees", json={"name": "x"}).status_code == 401

    r = editor.post("/api/hm/manage/trees", json={"name": " Managed "})
    assert r.status_code == 201 and hc.item_errors(r.json(), e) == [], r.text
    tid = r.json()["id"]
    ged = lambda k, path, name: {"path": f"api/trees/{tid}/{path}", "mime": "text/vnd.familysearch.gedcom",
                                 "name": name, "bytes": r.json()[k]["bytes"]}
    assert r.json() == {"id": tid, "name": "Managed", "people": 0, "role": "owner",
                        "archived": False, "open_to_linking": r.json()["open_to_linking"],
                        "gedcom": ged("gedcom", "export.ged", "Managed.ged"),
                        "gedcom7": ged("gedcom7", "export.ged7", "Managed-v7.ged")}
    # hmtree#153: each descriptor names the bytes its route serves
    for k in ("gedcom", "gedcom7"):
        assert len(editor.get("/" + r.json()[k]["path"]).content) == r.json()[k]["bytes"], k
    page = editor.get("/api/hm/manage/trees").json()
    assert hc.page_errors(page, e) == [] and tid in {t["id"] for t in page["items"]}
    assert tid not in {t["id"] for t in other.get("/api/hm/manage/trees").json()["items"]}
    assert other.get(f"/api/hm/manage/trees/{tid}").status_code == 404
    for bad in ({"name": ""}, {}, {"name": "x", "sort": 1}, []):
        assert editor.post("/api/hm/manage/trees", json=bad).status_code == 400, bad


def test_the_owner_renames_and_archives_a_tree(editor, other):
    tid = str(new_tree(editor, "Before"))
    r = editor.patch(f"/api/hm/manage/trees/{tid}", json={"name": "After", "open_to_linking": False})
    assert r.status_code == 200 and r.json()["name"] == "After" and r.json()["open_to_linking"] is False
    assert any(t["name"] == "After" for t in editor.get("/api/trees").json())
    for bad in ({"name": "  "}, {"open_to_linking": "no"}, {"archived": True}, {}, []):
        assert editor.patch(f"/api/hm/manage/trees/{tid}", json=bad).status_code == 400, bad

    r = editor.post(f"/api/hm/manage/trees/{tid}/archive", json={})
    assert r.status_code == 200 and r.json()["archived"] is True
    # Archive is presentation: off the person list's tabs, still in Settings.
    assert tid not in {t["id"] for t in editor.get("/api/hm/trees").json()["items"]}
    assert tid in {t["id"] for t in editor.get("/api/hm/manage/trees").json()["items"]}
    assert editor.post(f"/api/hm/manage/trees/{tid}/unarchive", json={}).json()["archived"] is False
    assert editor.post(f"/api/hm/manage/trees/{tid}/delete", json={}).status_code == 404


def test_a_tree_is_changed_by_its_owner_only(editor, other):
    """A reader with a grant sees the tree and is refused 403; a stranger 404."""
    from backend import access
    tid = new_tree(editor, "Shared")
    access.grant(tid, "vartan", "editor")
    it = other.get(f"/api/hm/manage/trees/{tid}").json()
    assert it["role"] == "editor"
    for call in (lambda c: c.patch(f"/api/hm/manage/trees/{tid}", json={"name": "Mine"}),
                 lambda c: c.post(f"/api/hm/manage/trees/{tid}/archive", json={})):
        assert call(other).status_code == 403
    access.revoke(tid, "vartan")
    assert other.patch(f"/api/hm/manage/trees/{tid}", json={"name": "Mine"}).status_code == 404
    assert editor.get(f"/api/hm/manage/trees/{tid}").json()["name"] == "Shared"
