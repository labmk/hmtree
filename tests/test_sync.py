"""The carried copy, contract 1.29 (hmkit contract/spec.md §16, backend/sync.py,
docs/architecture.md, "Interfaces"): the walk, its resources, tombstones, the 410s, and
the write headers of every §13 action. Invented people only."""
from __future__ import annotations

import hashlib
import io
import sys
import uuid
from pathlib import Path

from conftest import add_person, db, new_tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402

from backend import access, sync   # noqa: E402


def _entities(client):
    return {e["kind"]: e for e in client.get("/api/hm/views").json()["entities"]}


def _walk(client, since=None, limit=2):
    """Every page of one walk, checked against the vendored validator."""
    doc = client.get("/.well-known/hm-app.json").json()
    ents = _entities(client)
    q = {"limit": limit, **({"since": since} if since is not None else {})}
    changes, as_of, seen = [], None, set()
    while True:
        r = client.get("/api/hm/sync", params=q)
        assert r.status_code == 200, r.text
        b = r.json()
        assert hc.sync_page_errors(b, "hmtree", set(doc["sync"]["kinds"]), ents) == [], b
        as_of = b["as_of"] if as_of is None else as_of
        assert b["as_of"] == as_of
        changes += b["changes"]
        if b["next"] is None:
            return as_of, b["scope"], changes
        assert b["next"] not in seen
        seen.add(b["next"])
        q = {"limit": limit, "after": b["next"]}


def _family(client, name="Synciants"):
    tid = new_tree(client, name)
    ids = [add_person(client, f"Syncyan{i}", "Walker", tree_id=tid, birth=f"{1900 + i}") for i in range(5)]
    return tid, ids


def test_declared_and_valid(anon, editor):
    doc = anon.get("/.well-known/hm-app.json").json()
    assert doc["sync"] == {"url": "api/hm/sync", "kinds": ["person", "tree", "union"], "stage": "api/hm/stage"}
    assert hc.validate(doc) == []
    assert hc.sync_doc_errors(doc, editor.get("/api/hm/views").json()) == []
    assert anon.get("/api/hm/sync").status_code == 401


def test_snapshot_carries_everything_the_reader_may_see(editor, other):
    tid, ids = _family(editor)
    theirs = new_tree(other, "Not shared")
    stranger = add_person(other, "Hidden", "Elsewhere", tree_id=theirs)
    as_of, _, changes = _walk(editor)
    uris = {c["uri"] for c in changes}
    assert {f"hm://hmtree/person/{i}" for i in ids} <= uris
    assert f"hm://hmtree/tree/{tid}" in uris
    assert f"hm://hmtree/person/{stranger}" not in uris and f"hm://hmtree/tree/{theirs}" not in uris
    assert all(c["rev"] <= as_of for c in changes)
    # The item is what the detail path answers.
    one = next(c for c in changes if c["uri"] == f"hm://hmtree/person/{ids[0]}")
    assert one["item"] == editor.get(f"/api/hm/people/{ids[0]}").json()


def test_resources_are_the_module_reads_byte_for_byte(editor):
    tid, ids = _family(editor)
    png = b"\x89PNG\r\n\x1a\n" + b"\x01" * 64
    for name in ("a.png", "b.png"):
        r = editor.post(f"/api/person/{ids[0]}/media", files={"file": (name, io.BytesIO(png), "image/png")})
        assert r.status_code == 200, r.text
    _, _, changes = _walk(editor)
    by = {c["uri"]: c for c in changes}
    tree_paths = {r["path"] for r in by[f"hm://hmtree/tree/{tid}"]["resources"]}
    assert {f"api/graph?tree={tid}", f"api/map?tree={tid}", f"api/timeline?tree={tid}",
            "api/graph", "api/map", "api/timeline", "api/trees",
            f"api/trees/{tid}/export.ged", f"api/trees/{tid}/export.ged7"} == tree_paths
    person = by[f"hm://hmtree/person/{ids[0]}"]
    media = [r for r in person["resources"] if r["path"].startswith("api/media/")]
    assert [r["optional"] for r in media] == [False, True], "the portrait is required, originals optional"
    assert person["item"]["photo"] == media[0]["path"]
    for c in changes:
        for res in c["resources"]:
            r = editor.get("/" + res["path"])
            assert r.status_code == 200, res["path"]
            assert hashlib.sha256(r.content).hexdigest() == res["sha256"], res["path"]
            assert len(r.content) == res["bytes"] and r.headers["content-type"].startswith(res["mime"])


def test_since_brings_only_changes_and_tombstones(editor):
    tid, ids = _family(editor)
    as_of, _, _ = _walk(editor)
    _, _, none = _walk(editor, since=as_of)
    assert none == []
    editor.patch(f"/api/hm/people/{ids[1]}", json={"note": "changed"})
    assert editor.delete(f"/api/hm/people/{ids[2]}").status_code == 204
    later, _, changes = _walk(editor, since=as_of)
    by = {c["uri"]: c for c in changes}
    assert by[f"hm://hmtree/person/{ids[1]}"]["item"]["note"] == "changed"
    assert by[f"hm://hmtree/person/{ids[2]}"] == {"uri": f"hm://hmtree/person/{ids[2]}",
                                                   "rev": by[f"hm://hmtree/person/{ids[2]}"]["rev"],
                                                   "deleted": True}
    # The tree's graph changed with them, so the tree item moved too.
    assert f"hm://hmtree/tree/{tid}" in by
    assert f"hm://hmtree/person/{ids[3]}" not in by
    _, _, snap = _walk(editor)
    assert f"hm://hmtree/person/{ids[2]}" not in {c["uri"] for c in snap}, "a snapshot carries no tombstones"
    assert later > as_of


def test_revoked_when_a_tree_is_taken_away(editor, other):
    tid, ids = _family(editor)
    access.grant(tid, "vartan", "viewer")
    as_of, _, changes = _walk(other)
    assert f"hm://hmtree/person/{ids[0]}" in {c["uri"] for c in changes}
    access.revoke(tid, "vartan")
    _, _, changes = _walk(other, since=as_of)
    gone = {c["uri"]: c for c in changes}
    assert gone[f"hm://hmtree/person/{ids[0]}"]["reason"] == "revoked"
    assert gone[f"hm://hmtree/tree/{tid}"]["deleted"] is True


def test_410_400_and_a_walk_that_does_not_move(editor):
    _family(editor)
    as_of, _, _ = _walk(editor)
    assert editor.get("/api/hm/sync", params={"since": as_of + 10**9}).status_code == 410
    for q in ({"since": "abc"}, {"limit": "0"}, {"limit": "501"}, {"after": "garbage"}):
        assert editor.get("/api/hm/sync", params=q).status_code == 400, q
    # A change during a walk stays out of its later pages.
    r = editor.get("/api/hm/sync", params={"limit": 1}).json()
    pid = add_person(editor, "During", "Walk", tree_id=_family(editor, "Second")[0])
    rest = editor.get("/api/hm/sync", params={"limit": 500, "after": r["next"]}).json()
    assert rest["as_of"] == r["as_of"]
    assert f"hm://hmtree/person/{pid}" not in {c["uri"] for c in rest["changes"]}


def test_old_tombstones_are_pruned_and_lift_the_floor(editor):
    tid, ids = _family(editor)
    as_of, _, _ = _walk(editor)
    editor.delete(f"/api/hm/people/{ids[0]}")
    _walk(editor, since=as_of)
    c = db.conn()
    c.execute("UPDATE sync_items SET at = at - ? WHERE deleted=1", (91 * 86400,))
    c.commit()
    _walk(editor)
    assert editor.get("/api/hm/sync", params={"since": as_of}).status_code == 410


def test_a_walk_begun_before_a_prune_still_resumes(editor):
    _family(editor)
    page = editor.get("/api/hm/sync", params={"limit": 1}).json()
    c = db.conn()
    sync._set_meta(c, "sync_floor", page["as_of"] + 1)
    c.commit()
    assert editor.get("/api/hm/sync", params={"after": page["next"]}).status_code == 200


def test_erasing_an_account_forgets_its_copy(editor):
    _family(editor)
    _walk(editor)
    assert db.conn().execute("SELECT COUNT(*) FROM sync_items WHERE username='ani'").fetchone()[0] > 0
    c = db.conn()
    sync.forget(c, "ani")
    c.commit()
    assert db.conn().execute("SELECT COUNT(*) FROM sync_items WHERE username='ani'").fetchone()[0] == 0


# --- writes ------------------------------------------------------------------

def _rev(client, uri):
    _, _, changes = _walk(client, limit=500)
    return next(c["rev"] for c in changes if c["uri"] == uri)


def test_etag_and_location_on_every_action(editor):
    tid, ids = _family(editor)
    _walk(editor)
    r = editor.patch(f"/api/hm/people/{ids[0]}", json={"note": "x"})
    assert r.status_code == 200 and r.headers["etag"] == f'"{_rev(editor, f"hm://hmtree/person/{ids[0]}")}"'
    r = editor.post(f"/api/hm/people/{ids[0]}/child", json={"given": "Newchild"})
    assert r.status_code == 201
    assert r.headers["location"] == f"hm://hmtree/person/{r.json()['id']}"
    assert r.headers["etag"] == f'"{_rev(editor, r.headers["location"])}"'
    r = editor.post("/api/hm/people", params={"tree": str(tid)}, json={"given": "Alone"})
    assert r.status_code == 201 and r.headers["location"] == f"hm://hmtree/person/{r.json()['id']}"
    r = editor.post("/api/hm/manage/trees", json={"name": "Made here"})
    assert r.status_code == 201 and r.headers["location"] == f"hm://hmtree/tree/{r.json()['id']}"
    r = editor.post("/api/hm/trees", json={"name": "Made in the filter"})
    assert r.status_code == 201 and r.headers["location"] == f"hm://hmtree/tree/{r.json()['id']}"
    r = editor.post(f"/api/hm/manage/trees/{tid}/archive", json={})
    assert r.status_code == 200 and "etag" in r.headers and "location" not in r.headers
    r = editor.delete(f"/api/hm/people/{ids[1]}")
    assert r.status_code == 204 and "etag" in r.headers


def test_if_match_412_410_and_400(editor):
    _, ids = _family(editor)
    uri = f"hm://hmtree/person/{ids[0]}"
    rev = _rev(editor, uri)
    r = editor.patch(f"/api/hm/people/{ids[0]}", json={"note": "first"}, headers={"If-Match": f'"{rev}"'})
    assert r.status_code == 200, r.text
    stale = editor.patch(f"/api/hm/people/{ids[0]}", json={"note": "second"}, headers={"If-Match": f'"{rev}"'})
    assert stale.status_code == 412
    assert stale.json()["current"]["note"] == "first" and stale.json()["rev"] == int(r.headers["etag"].strip('"'))
    assert editor.get(f"/api/hm/people/{ids[0]}").json()["note"] == "first", "a 412 writes nothing"
    assert editor.patch(f"/api/hm/people/{ids[0]}", json={"note": "x"},
                        headers={"If-Match": "7"}).status_code == 400
    rev2 = _rev(editor, f"hm://hmtree/person/{ids[1]}")
    assert editor.delete(f"/api/hm/people/{ids[1]}").status_code == 204
    r = editor.patch(f"/api/hm/people/{ids[1]}", json={"note": "late"}, headers={"If-Match": f'"{rev2}"'})
    assert r.status_code == 410 and r.json()["tombstone"]["deleted"] is True


def test_idempotency_key_runs_an_operation_once(editor):
    tid, ids = _family(editor)
    key = str(uuid.uuid4())
    body = {"given": "Onlyonce"}
    a = editor.post(f"/api/hm/people/{ids[0]}/child", json=body, headers={"Idempotency-Key": key})
    b = editor.post(f"/api/hm/people/{ids[0]}/child", json=body, headers={"Idempotency-Key": key})
    assert a.status_code == b.status_code == 201
    assert a.json() == b.json() and a.headers["location"] == b.headers["location"]
    n = db.conn().execute("SELECT COUNT(*) FROM name WHERE given='Onlyonce'").fetchone()[0]
    assert n == 1
    c = editor.post(f"/api/hm/people/{ids[0]}/child", json={"given": "Other"}, headers={"Idempotency-Key": key})
    assert c.status_code == 409
    assert editor.post(f"/api/hm/people/{ids[0]}/child", json=body,
                       headers={"Idempotency-Key": ""}).status_code == 400


def test_a_non_json_body_is_415(editor):
    _, ids = _family(editor)
    r = editor.patch(f"/api/hm/people/{ids[0]}", content=b"note=x",
                     headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415
    assert editor.get(f"/api/hm/people/{ids[0]}").json()["note"] in (None, "")


def test_api_reads_are_not_for_the_browser_cache(editor):
    """The carried copy is the only offline answer (hmtree#139): with no
    Cache-Control, Chromium's HTTP cache kept every read and served it offline."""
    tid, _ = _family(editor)
    for path in ("/api/me", "/api/trees", f"/api/graph?tree={tid}", f"/api/timeline?tree={tid}"):
        assert editor.get(path).headers.get("cache-control") == "no-store", path

