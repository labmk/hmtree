"""hmtree#153: the `tree` filter's membership field (hmkit contract 1.54) and the
tree's GEDCOM file fields. A carried copy filtered by each person's and
family's `tree` must answer exactly what `?tree=<id>` answers on the server,
before and after a membership change, a grant, a revoke and an archive. Invented
people only."""
from __future__ import annotations

import hashlib

from conftest import add_person, new_tree
from test_sync import _walk

from backend import access


def _list(client, path, tree):
    ids, after = set(), None
    while True:
        r = client.get(path, params={"tree": tree, "limit": 2, **({"after": after} if after else {})})
        assert r.status_code == 200, r.text
        ids |= {i["id"] for i in r.json()["items"]}
        after = r.json()["next"]
        if after is None:
            return ids


def _copy(client, since=None, held=None):
    """The carried copy after a walk: uri -> item, a delta applied over `held`."""
    as_of, _, changes = _walk(client, since=since)
    out = dict(held or {})
    for c in changes:
        if c.get("deleted"):
            out.pop(c["uri"], None)
        else:
            out[c["uri"]] = c["item"]
    return as_of, out


def _agrees(client, copy):
    """Every choice of the filter, both kinds: the server list == the copy filtered by `tree`."""
    choices = [t["id"] for t in client.get("/api/hm/trees").json()["items"]]
    live = {f"hm://hmtree/tree/{t}" for t in choices}
    for kind, path in (("person", "/api/hm/people"), ("union", "/api/hm/unions")):
        items = {u: it for u, it in copy.items() if u.startswith(f"hm://hmtree/{kind}/")}
        for it in items.values():
            assert set(it["tree"]) <= live, (kind, it["tree"], live)   # only choices the person may see
        for t in choices:
            local = {it["id"] for it in items.values() if f"hm://hmtree/tree/{t}" in it["tree"]}
            assert _list(client, path, t) == local, (kind, t)
    return choices


def test_carried_copy_filters_as_the_server_does(editor, other):
    a, b = new_tree(editor, "Alpha"), new_tree(editor, "Beta")
    a1 = add_person(editor, "Anna", "Alpha", tree_id=a)
    a2 = add_person(editor, "Aram", "Alpha", tree_id=a)
    b1 = add_person(editor, "Bella", "Beta", tree_id=b)
    shared = add_person(editor, "Sona", "Both", tree_id=a)
    assert access.link_person("ani", shared, b)[0]                       # overlapping trees
    for pid in (a1, b1, shared):
        assert editor.post(f"/api/hm/people/{pid}/spouse", json={"given": f"Spouse{pid}"}).status_code in (200, 201)
    c = new_tree(other, "Gamma")
    add_person(other, "Hidden", "Gamma", tree_id=c)

    as_of, copy = _copy(editor)
    assert sorted(_agrees(editor, copy)) == sorted([str(a), str(b)])
    assert set(copy[f"hm://hmtree/person/{shared}"]["tree"]) == {f"hm://hmtree/tree/{a}", f"hm://hmtree/tree/{b}"}
    assert f"hm://hmtree/tree/{c}" not in {t for it in copy.values() for t in it.get("tree", []) if isinstance(t, str)}
    _, again = _copy(editor)
    assert again == copy                                                  # a no-write walk is stable

    # A membership change revises the person and its families; the delta converges.
    assert access.link_person("ani", a2, b)[0]
    later, copy = _copy(editor, since=as_of, held=copy)
    assert f"hm://hmtree/tree/{b}" in copy[f"hm://hmtree/person/{a2}"]["tree"]
    _agrees(editor, copy)
    assert copy == _copy(editor)[1]                                       # delta == full snapshot

    # A grant brings the tree's people with their membership, limited to what `other` sees.
    access.grant(b, "vartan", "viewer")
    o_as_of, o_copy = _copy(other)
    _agrees(other, o_copy)
    assert copy[f"hm://hmtree/person/{shared}"]["tree"] != o_copy[f"hm://hmtree/person/{shared}"]["tree"]
    assert o_copy[f"hm://hmtree/person/{shared}"]["tree"] == [f"hm://hmtree/tree/{b}"]

    # A revoke takes them away again.
    access.revoke(b, "vartan")
    _, o_copy = _copy(other, since=o_as_of, held=o_copy)
    _agrees(other, o_copy)
    assert f"hm://hmtree/person/{b1}" not in o_copy

    # Archiving takes the tree out of the choices, and out of every membership.
    assert editor.post(f"/api/hm/manage/trees/{b}/archive").status_code == 200
    _, copy = _copy(editor, since=later, held=copy)
    assert _agrees(editor, copy) == [str(a)]
    assert copy[f"hm://hmtree/person/{shared}"]["tree"] == [f"hm://hmtree/tree/{a}"]


def test_gedcom_fields_name_the_carried_exports(editor):
    tid = new_tree(editor, "Exported")
    add_person(editor, "Gev", "Export", tree_id=tid, birth="1901")
    uri = f"hm://hmtree/tree/{tid}"
    walks = []
    for _ in range(2):
        _, _, changes = _walk(editor)
        ch = next(c for c in changes if c["uri"] == uri)
        res = {r["path"]: r for r in ch["resources"]}
        got = {}
        for k in ("gedcom", "gedcom7"):
            f = ch["item"][k]
            r = res[f["path"]]
            body = editor.get("/" + f["path"]).content
            assert (f["bytes"], f["mime"]) == (r["bytes"], r["mime"]) == (len(body), "text/vnd.familysearch.gedcom")
            assert hashlib.sha256(body).hexdigest() == r["sha256"]
            got[k] = (f["path"], f["name"], r["sha256"])
        walks.append(got)
    assert walks[0] == walks[1]
    assert walks[0]["gedcom"][1] == "Exported.ged" and walks[0]["gedcom7"][1] == "Exported-v7.ged"
    assert editor.get(f"/api/hm/manage/trees/{tid}").json()["gedcom"] == next(
        c for c in _walk(editor)[2] if c["uri"] == uri)["item"]["gedcom"]
