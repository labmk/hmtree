"""Contract 1.30 actions (hmkit contract/spec.md §13 `item` input, §16 Writes;
hmtree#139): attach an existing relative, detach, place, links, a union's edit,
and a photo through `ingest` with `into`. Each goes through the function the
web's private route calls; here they are driven as the contract describes, with
invented people only."""
from __future__ import annotations

import io
import sys
import uuid
from pathlib import Path

from conftest import add_person, db, new_tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402

from backend import access   # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x07" * 48
P = "/api/hm/people"


def _family(editor, viewer=None):
    """A tree of four invented people; `viewer` (an account) may only read it."""
    tid = new_tree(editor, "Actionants")
    ids = [add_person(editor, f"Act{i}", "Tester", tree_id=tid) for i in range(4)]
    if viewer is not None:
        access.grant(tid, viewer.username, "viewer")
    return tid, ids


def _changes(kind):
    return db.conn().execute("SELECT COUNT(*) FROM change WHERE kind=?", (kind,)).fetchone()[0]


def _item(c, pid):
    return c.get(f"{P}/{pid}").json()


def test_declared_and_valid(anon, editor):
    doc = anon.get("/.well-known/hm-app.json").json()
    assert doc["ingest"] == {"url": "api/hm/ingest", "accepts": ["image/*", "audio/*", "video/*"],
                             "resumable": False, "into": ["person"], "into_only": True}
    assert doc["entities"] == ["person", "tree", "union", "place"]
    assert hc.validate(doc) == [] and hc.routing_doc_errors(doc) == []
    views = editor.get("/api/hm/views").json()
    assert hc.views_errors(views, doc) == []
    ents = {e["kind"]: e for e in views["entities"]}
    acts = {a["id"]: a for a in ents["person"]["actions"]}
    for rel in ("child", "parent", "spouse"):
        a = acts[f"attach_{rel}"]
        assert a["method"] == "POST" and a["path"] == f"api/hm/people/{{id}}/attach/{rel}"
        assert a["form"] == [{"key": "person", "type": "item", "of": "person", "label": "Person",
                              "labels": {"en": "Person", "de": "Person", "ru": "Человек"}}]
    assert acts["detach"]["path"] == "api/hm/people/{id}/detach"
    assert [f["type"] for f in acts["detach"]["form"]] == ["enum", "item"]
    assert (acts["place"]["method"], acts["place"]["path"]) == ("PUT", "api/hm/people/{id}/place")
    place = acts["place"]["form"][0]
    assert (place["key"], place["type"], place["of"]) == ("place", "item", "place")
    assert place["labels"] == {"en": place["label"], "de": "Ort", "ru": "Место"}
    assert place["help"] == "From the bundled list of countries and cities"
    assert (acts["links"]["method"], acts["links"]["path"]) == ("PUT", "api/hm/people/{id}/links")
    assert {f["key"] for f in acts["links"]["form"]} == {f["key"] for f in ents["person"]["fields"]
                                                          if f["key"] in __import__("backend.tools", fromlist=["x"]).SOCIAL_KEYS}
    assert [a["id"] for a in ents["union"]["actions"]] == ["edit"] and ents["place"]["actions"] == []
    assert "sync" in doc and "place" not in doc["sync"]["kinds"] and "union" in doc["sync"]["kinds"]
    assert anon.post(f"{P}/1/attach/child", json={"person": "2"}).status_code == 401
    assert anon.post("/api/hm/ingest", files={"file": ("a.png", PNG, "image/png")}).status_code == 401


def test_attach_child_parent_spouse(editor):
    _, ids = _family(editor)
    a, b, c, d = ids
    r = editor.post(f"{P}/{a}/attach/child", json={"person": str(b)})
    assert r.status_code == 200, r.text
    assert r.json()["id"] == str(a) and f"hm://hmtree/person/{b}" in r.json()["children"]
    r = editor.post(f"{P}/{a}/attach/parent", json={"person": str(c)})
    assert r.status_code == 200 and f"hm://hmtree/person/{c}" in r.json()["parents"]
    r = editor.post(f"{P}/{a}/attach/spouse", json={"person": str(d)})
    assert r.status_code == 200 and f"hm://hmtree/person/{d}" in r.json()["partners"]
    it = _item(editor, a)
    assert len(it["unions"]) >= 2 and all(u.startswith("hm://hmtree/union/") for u in it["unions"])
    # The families it made are items of their own, checked against the document.
    ents = {e["kind"]: e for e in editor.get("/api/hm/views").json()["entities"]}
    for u in it["unions"]:
        uid = u.rsplit("/", 1)[1]
        got = editor.get(f"/api/hm/unions/{uid}")
        assert got.status_code == 200 and hc.item_errors(got.json(), ents["union"]) == [], got.text
    assert hc.item_errors(it, ents["person"]) == []


def test_attach_refusals(editor, other, account):
    from backend import access as ac
    tid, ids = _family(editor, viewer=other)
    a, b = ids[0], ids[1]
    # A reader without write: seen, so 403. A stranger: 404.
    assert other.post(f"{P}/{a}/attach/child", json={"person": str(b)}).status_code == 403
    stranger = account("sirvard", "editor")
    assert stranger.post(f"{P}/{a}/attach/child", json={"person": str(b)}).status_code == 404
    # The picked person: unknown, not a string, not the reader's, itself, a bad body.
    for bad in ("999999", "x", 7, None, ""):
        assert editor.post(f"{P}/{a}/attach/child", json={"person": bad}).status_code == 400, bad
    assert editor.post(f"{P}/{a}/attach/child", json={"person": str(a)}).status_code == 400
    assert editor.post(f"{P}/{a}/attach/child", json={}).status_code == 400
    assert editor.post(f"{P}/{a}/attach/child", json={"person": str(b), "x": 1}).status_code == 400
    assert editor.post(f"{P}/{a}/attach/cousin", json={"person": str(b)}).status_code == 404
    foreign = add_person(stranger, "Foreign", "Elsewhere", tree_id=new_tree(stranger, "Theirs"))
    assert editor.post(f"{P}/{a}/attach/child", json={"person": str(foreign)}).status_code == 400
    # Readable here but home elsewhere: the web refuses it, so does the action.
    mine = add_person(editor, "Linked", "In", tree_id=tid)
    theirs = new_tree(stranger, "Shared out")
    ac.grant(theirs, editor.username, "viewer")
    seen = add_person(stranger, "Seen", "Only", tree_id=theirs)
    assert editor.post(f"{P}/{mine}/attach/child", json={"person": str(seen)}).status_code == 403
    assert db.conn().execute("SELECT COUNT(*) FROM child").fetchone()[0] == 0
    # A loop is the function's refusal, as on the web.
    assert editor.post(f"{P}/{a}/attach/parent", json={"person": str(b)}).status_code == 200
    assert editor.post(f"{P}/{b}/attach/parent", json={"person": str(a)}).status_code == 400


def test_detach(editor, other):
    _, ids = _family(editor, viewer=other)
    a, b = ids[0], ids[1]
    editor.post(f"{P}/{a}/attach/child", json={"person": str(b)})
    assert other.post(f"{P}/{a}/detach", json={"rel": "child", "person": str(b)}).status_code == 403
    for bad in ({}, {"rel": "child"}, {"person": str(b)}, {"rel": "cousin", "person": str(b)},
                {"rel": "child", "person": "999999"}, {"rel": "spouse", "person": str(b)}):
        assert editor.post(f"{P}/{a}/detach", json=bad).status_code == 400, bad
    r = editor.post(f"{P}/{a}/detach", json={"rel": "child", "person": str(b)})
    assert r.status_code == 200 and r.json()["children"] == []
    assert _item(editor, b)["parents"] == []
    editor.post(f"{P}/{a}/attach/spouse", json={"person": str(b)})
    r = editor.post(f"{P}/{a}/detach", json={"rel": "spouse", "person": str(b)})
    assert r.status_code == 200 and r.json()["partners"] == []
    r = editor.post(f"{P}/{b}/attach/parent", json={"person": str(a)})
    assert editor.post(f"{P}/{b}/detach", json={"rel": "parent", "person": str(a)}).status_code == 200
    # Both are still in the bank.
    assert editor.get(f"{P}/{a}").status_code == editor.get(f"{P}/{b}").status_code == 200


def test_a_place_from_the_list_counts_as_known(editor):
    from backend import review
    tid = new_tree(editor, "Placed")
    a, b = (add_person(editor, g, "Placed", tree_id=tid) for g in ("Listed", "Worded"))
    def place():
        return next(f["filled"] for f in review.completeness([tid])["fields"] if f["key"] == "place")
    assert place() == 0
    pid = editor.get("/api/hm/places", params={"q": "yerevan"}).json()["items"][0]["id"]
    editor.put(f"{P}/{a}/place", json={"place": pid})
    assert place() == 1
    editor.put(f"{P}/{b}/place", json={"address": "the old mill"})
    assert place() == 2


def test_place_from_the_list_and_in_words(editor, other, account):
    _, ids = _family(editor, viewer=other)
    a = ids[0]
    found = editor.get("/api/hm/places", params={"q": "yerevan"}).json()["items"]
    assert found and all(hc.item_errors(p, _place_entity(editor)) == [] for p in found)
    pid = found[0]["id"]
    assert ":" not in pid and editor.get(f"/api/hm/places/{pid}").json()["name"] == found[0]["name"]
    r = editor.put(f"{P}/{a}/place", json={"place": pid})
    assert r.status_code == 200 and r.json()["place"] == f"hm://hmtree/place/{pid}"
    assert r.json()["at"] is not None and r.json()["address"] is None
    row = db.conn().execute("SELECT place_key, lat FROM person WHERE id=?", (a,)).fetchone()
    assert row["place_key"] == pid.replace(".", ":", 1) and row["lat"] is not None
    r = editor.put(f"{P}/{a}/place", json={"address": "  the old mill  "})
    assert r.status_code == 200 and r.json()["address"] == "the old mill"
    assert r.json()["place"] is None and r.json()["at"] is None
    r = editor.put(f"{P}/{a}/place", json={"place": ""})
    assert r.status_code == 200 and r.json()["address"] is None
    # An id that names no place is 400; so is a colon key, a number, a stray key.
    for bad in ({"place": "c.ZZZZ"}, {"place": "c:AM"}, {"place": 5}, {"x": 1}, {}, []):
        assert editor.put(f"{P}/{a}/place", json=bad).status_code == 400, bad
    assert other.put(f"{P}/{a}/place", json={"place": pid}).status_code == 403
    assert account("sirvard", "editor").put(f"{P}/{a}/place", json={"place": pid}).status_code == 404
    # The list pages and the detail 404s on a stranger id; both need a session.
    pg = editor.get("/api/hm/places", params={"limit": 3}).json()
    assert len(pg["items"]) == 3 and pg["next"] == "3"
    assert editor.get("/api/hm/places", params={"limit": 3, "after": pg["next"]}).json()["items"][0]["id"] \
        != pg["items"][0]["id"]
    assert editor.get("/api/hm/places/nope").status_code == 404
    assert account("x", "editor").get("/api/hm/places/c.AM").status_code == 200


def _place_entity(c):
    return next(e for e in c.get("/api/hm/views").json()["entities"] if e["kind"] == "place")


def test_links(editor, other):
    _, ids = _family(editor, viewer=other)
    a = ids[0]
    r = editor.put(f"{P}/{a}/links", json={"telegram": " @acttester ", "phone": "+37400000000"})
    assert r.status_code == 200 and r.json()["telegram"] == "@acttester" and r.json()["phone"] == "+37400000000"
    # Only what is named changes; an empty string clears; the web's card agrees.
    r = editor.put(f"{P}/{a}/links", json={"phone": "", "email": "act@example.invalid"})
    assert r.json()["telegram"] == "@acttester" and r.json()["phone"] is None
    assert editor.get(f"/api/person/{a}").json()["links"] == {"telegram": "@acttester", "email": "act@example.invalid"}
    for bad in ({"myspace": "x"}, {"telegram": 5}, {}, []):
        assert editor.put(f"{P}/{a}/links", json=bad).status_code == 400, bad
    assert other.put(f"{P}/{a}/links", json={"telegram": "@x"}).status_code == 403


def test_union_edit_and_list(editor, other, account):
    tid, ids = _family(editor, viewer=other)
    a, b = ids[0], ids[1]
    it = editor.post(f"{P}/{a}/attach/spouse", json={"person": str(b)}).json()
    uid = it["unions"][0].rsplit("/", 1)[1]
    u = editor.get(f"/api/hm/unions/{uid}").json()
    assert u["partners"] == [f"hm://hmtree/person/{a}", f"hm://hmtree/person/{b}"]
    assert u["divorced"] is False and u["kind"] == "marriage" and " & " in u["name"]
    assert u["children"] == [] or all(c.startswith("hm://hmtree/person/") for c in u["children"])
    child = editor.post(f"{P}/{a}/child", json={"given": "Neu"}).json()["id"]
    held = [editor.get(f"/api/hm/unions/{x.rsplit('/', 1)[1]}").json()["children"]
            for x in editor.get(f"{P}/{a}").json()["unions"]]
    assert f"hm://hmtree/person/{child}" in [c for cs in held for c in cs], "a family lists its children"
    r = editor.patch(f"/api/hm/unions/{uid}", json={"date": "12.03.1871", "divorced": True})
    assert r.status_code == 200 and r.json()["date"] == "12.03.1871" and r.json()["married"] == "1871"
    assert r.json()["divorced"] is True
    # The web's PATCH /api/union/{uid} sees the same row.
    row = db.conn().execute("SELECT date_y, divorced FROM union_ WHERE id=?", (uid,)).fetchone()
    assert (row["date_y"], row["divorced"]) == (1871, 1)
    assert editor.patch(f"/api/union/{uid}", json={"divorced": False}).status_code == 200
    assert editor.get(f"/api/hm/unions/{uid}").json()["divorced"] is False
    assert editor.patch(f"/api/hm/unions/{uid}", json={"date": ""}).json()["date"] is None
    for bad in ({}, {"kind": "x"}, {"date": 5}, {"divorced": "yes"}, []):
        assert editor.patch(f"/api/hm/unions/{uid}", json=bad).status_code == 400, bad
    assert other.patch(f"/api/hm/unions/{uid}", json={"divorced": True}).status_code == 403
    stranger = account("sirvard", "editor")
    assert stranger.patch(f"/api/hm/unions/{uid}", json={"divorced": True}).status_code == 404
    assert stranger.get(f"/api/hm/unions/{uid}").status_code == 404
    assert editor.get("/api/hm/unions/x").status_code == 404
    # The list: the reader's families, filtered by tree, paged.
    assert [x["id"] for x in editor.get("/api/hm/unions").json()["items"]] == [uid]
    assert [x["id"] for x in editor.get("/api/hm/unions", params={"tree": str(tid)}).json()["items"]] == [uid]
    assert stranger.get("/api/hm/unions").json()["items"] == []
    assert editor.get("/api/hm/unions", params={"tree": "999999"}).status_code == 404
    assert editor.get("/api/hm/unions", params={"after": "x"}).status_code == 400


def test_the_web_routes_still_do_the_same(editor):
    """The functions were extracted from the web's routes: they still answer."""
    _, ids = _family(editor)
    a, b = ids[0], ids[1]
    assert editor.post("/api/union", json={"a_id": a, "b_id": b}).status_code == 200
    assert editor.post(f"/api/person/{a}/detach", json={"rel": "spouse", "other": b}).status_code == 200
    assert editor.post(f"/api/person/{a}/detach", json={"rel": "spouse", "other": b}).status_code == 404
    assert editor.put(f"/api/person/{a}/place", json={"place_key": "c:AM"}).status_code == 200
    assert editor.put(f"/api/person/{a}/place", json={"place_key": "c:NOPE"}).status_code == 400
    assert editor.put(f"/api/person/{a}/links", json={"links": {"vk": "act"}}).json() == {"vk": "act"}
    assert editor.patch("/api/union/9999", json={"divorced": True}).status_code == 404


# One row per action: how to call it, which change the shared function records.
def _calls(a, b, uid):
    return [
        ("attach", "post", f"{P}/{a}/attach/child", {"person": str(b)}, "child.add", "person", a),
        ("detach", "post", f"{P}/{a}/detach", {"rel": "child", "person": str(b)}, "relation.detach", "person", a),
        ("place", "put", f"{P}/{a}/place", {"place": "c.AM"}, "person.place", "person", a),
        ("links", "put", f"{P}/{a}/links", {"telegram": "@once"}, "person.links", "person", a),
        ("union", "patch", f"/api/hm/unions/{uid}", {"divorced": True}, "union.patch", "union", uid),
    ]


def _with_union(editor):
    _, ids = _family(editor)
    a, b, c = ids[0], ids[1], ids[2]
    uid = editor.post(f"{P}/{a}/attach/spouse", json={"person": str(c)}).json()["unions"][0].rsplit("/", 1)[1]
    return a, b, uid


def test_idempotency_key_runs_each_action_once(editor):
    a, b, uid = _with_union(editor)
    for name, verb, path, body, kind, *_ in _calls(a, b, uid):
        if name == "detach":
            editor.post(f"{P}/{a}/attach/child", json={"person": str(b)})
        key, before = str(uuid.uuid4()), _changes(kind)
        one = getattr(editor, verb)(path, json=body, headers={"Idempotency-Key": key})
        two = getattr(editor, verb)(path, json=body, headers={"Idempotency-Key": key})
        assert one.status_code == two.status_code == 200, (name, one.text, two.text)
        assert one.json() == two.json() and one.headers["etag"] == two.headers["etag"], name
        assert _changes(kind) == before + 1, f"{name}: one write"
        other_body = {"person": str(b)} if name == "attach" else {"telegram": "@twice"} \
            if name == "links" else body
        if other_body != body or name in ("place", "union"):
            body2 = {**body, "x": 1}
            assert getattr(editor, verb)(path, json=body2, headers={"Idempotency-Key": key}).status_code == 409, name


def test_etag_and_stale_if_match_412_for_each_action(editor):
    a, b, uid = _with_union(editor)
    for name, verb, path, body, kind, ent, ident in _calls(a, b, uid):
        if name == "detach":
            editor.post(f"{P}/{a}/attach/child", json={"person": str(b)})
        from backend import sync
        uri = f"hm://hmtree/{ent}/{ident}"
        rev = sync.observe(editor.username, uri)[0]
        # A current If-Match goes through and answers the new rev as the ETag.
        r = getattr(editor, verb)(path, json=body, headers={"If-Match": f'"{rev}"'})
        assert r.status_code == 200, (name, r.text)
        new = int(r.headers["etag"].strip('"'))
        assert new == sync.observe(editor.username, uri)[0]
        if name in ("attach", "detach", "place", "links"):
            assert new > rev, f"{name}: the person's rev moves"
        # The same stale If-Match now: 412 with the current item, nothing written.
        before = _changes(kind)
        if name == "place":
            body = {"place": "c.AD"}
        if name == "links":
            body = {"telegram": "@late"}
        if name == "union":
            body = {"divorced": False}
        stale = getattr(editor, verb)(path, json=body, headers={"If-Match": f'"{rev}"'})
        if new == rev:      # an edit that changed nothing keeps its rev; it cannot be stale
            continue
        assert stale.status_code == 412, (name, stale.status_code, stale.text)
        assert stale.json()["rev"] == new and stale.json()["current"]["id"] == str(ident)
        assert _changes(kind) == before, f"{name}: a 412 writes nothing"


def test_a_deleted_target_is_410(editor):
    a, b, uid = _with_union(editor)
    from backend import sync
    pr = sync.observe(editor.username, f"hm://hmtree/person/{b}")[0]
    ur = sync.observe(editor.username, f"hm://hmtree/union/{uid}")[0]
    assert editor.delete(f"{P}/{b}").status_code == 204
    for verb, path, body in (("post", f"{P}/{b}/attach/child", {"person": str(a)}),
                             ("post", f"{P}/{b}/detach", {"rel": "child", "person": str(a)}),
                             ("put", f"{P}/{b}/place", {"address": "x"}),
                             ("put", f"{P}/{b}/links", {"telegram": "@x"})):
        r = getattr(editor, verb)(path, json=body, headers={"If-Match": f'"{pr}"'})
        assert r.status_code == 410 and r.json()["tombstone"]["deleted"] is True, path
        assert getattr(editor, verb)(path, json=body).status_code == 404, path
    c = db.conn()
    c.execute("DELETE FROM union_ WHERE id=?", (uid,))
    c.commit()
    r = editor.patch(f"/api/hm/unions/{uid}", json={"divorced": True}, headers={"If-Match": f'"{ur}"'})
    assert r.status_code == 410 and r.json()["tombstone"]["deleted"] is True


def test_a_stranger_with_if_match_stays_at_404(editor, other):
    a, b, uid = _with_union(editor)
    for verb, path, body in (("post", f"{P}/{a}/attach/child", {"person": str(b)}),
                             ("put", f"{P}/{a}/links", {"telegram": "@x"}),
                             ("patch", f"/api/hm/unions/{uid}", {"divorced": True}),
                             ("patch", f"/api/hm/people/{a}", {"note": "x"})):
        assert getattr(other, verb)(path, json=body, headers={"If-Match": '"1"'}).status_code == 404, path


def _upload(c, pid, data=PNG, name="holiday.png", mime="image/png", **form):
    return c.post("/api/hm/ingest", files={"file": (name, io.BytesIO(data), mime)},
                  data={"into": f"hm://hmtree/person/{pid}", **form})


def test_ingest_into_a_person_files_media_like_the_web(editor, other, account):
    _, ids = _family(editor, viewer=other)
    a = ids[0]
    r = _upload(editor, a)
    assert r.status_code == 201, r.text
    assert hc.ingest_errors(r.json(), "hmtree") == [] and r.json()["duplicate"] is False
    assert r.json()["from"]["uri"] == f"hm://hmtree/person/{a}"
    web = editor.post(f"/api/person/{a}/media", files={"file": ("w.png", io.BytesIO(PNG + b"1"), "image/png")})
    rows = db.conn().execute("SELECT * FROM media WHERE person_id=? ORDER BY id", (a,)).fetchall()
    assert len(rows) == 2 and web.status_code == 200
    one, two = rows
    assert (one["kind"], one["mime"], one["filename"], one["size"], one["created_by"]) == \
        ("photo", "image/png", "holiday.png", len(PNG), editor.username)
    assert (one["kind"], one["mime"], one["created_by"]) == (two["kind"], two["mime"], two["created_by"])
    assert editor.get(f"/api/media/{one['id']}").content == PNG
    assert _item(editor, a)["photo"] == f"api/media/{one['id']}"
    # A retry of the same bytes is one file, 200, naming the same person.
    again = _upload(editor, a)
    assert again.status_code == 200 and again.json()["duplicate"] is True and again.json()["from"] == r.json()["from"]
    assert db.conn().execute("SELECT COUNT(*) FROM media WHERE person_id=?", (a,)).fetchone()[0] == 2
    # The bytes decide when the part says octet-stream; the filename override stands.
    o = _upload(editor, a, PNG + b"2", "x", "application/octet-stream", filename="front.png")
    assert o.status_code == 201
    last = db.conn().execute("SELECT mime, filename FROM media ORDER BY id DESC LIMIT 1").fetchone()
    assert (last["mime"], last["filename"]) == ("image/png", "front.png")


def test_ingest_refusals(editor, other, account):
    _, ids = _family(editor, viewer=other)
    a = ids[0]
    n = lambda: db.conn().execute("SELECT COUNT(*) FROM media").fetchone()[0]
    stranger = account("sirvard", "editor")
    assert _upload(other, a).status_code == 403                       # seen, not theirs to change
    assert _upload(stranger, a).status_code == 404                    # not theirs to see
    assert _upload(editor, 999999).status_code == 404
    assert _upload(editor, "x").status_code == 404                      # this app's uri, no such person
    assert n() == 0, "a refused upload stores nothing"
    f = {"file": ("a.png", io.BytesIO(PNG), "image/png")}
    assert editor.post("/api/hm/ingest", files=f).status_code == 400  # no `into`: no inbox here
    for into in ("hm://hmtree/tree/1", "hm://hmbi/document/1", "person/1", "hm://hmtree/person/%20"):
        f = {"file": ("a.png", io.BytesIO(PNG), "image/png")}
        assert editor.post("/api/hm/ingest", files=f, data={"into": into}).status_code == 400, into
    assert _upload(editor, a, b"hello", "n.txt", "text/plain").status_code == 415
    assert _upload(editor, a, b"hello", "n", "application/octet-stream").status_code == 415
    assert _upload(editor, a, sha256="0" * 64).status_code == 400
    assert _upload(editor, a, hint="booking").status_code == 400
    assert editor.post("/api/hm/ingest", json={"into": f"hm://hmtree/person/{a}"}).status_code == 415
    assert editor.post("/api/hm/ingest", data={"into": f"hm://hmtree/person/{a}"},
                       files={"other": ("a", b"x")}).status_code == 400
    assert n() == 0
    import hashlib
    assert _upload(editor, a, sha256=hashlib.sha256(PNG).hexdigest()).status_code == 201


def test_sync_walk_carries_unions_and_the_person_rev_moves(editor):
    tid, ids = _family(editor)
    a, b = ids[0], ids[1]
    from backend import sync
    from test_sync import _walk
    _walk(editor)
    before = sync.observe(editor.username, f"hm://hmtree/person/{a}")[0]
    r = editor.post(f"{P}/{a}/attach/spouse", json={"person": str(b)})
    uid = r.json()["unions"][0].rsplit("/", 1)[1]
    _, _, changes = _walk(editor)
    uris = {c["uri"]: c for c in changes}
    assert f"hm://hmtree/union/{uid}" in uris, "the family is carried"
    assert uris[f"hm://hmtree/union/{uid}"]["item"] == editor.get(f"/api/hm/unions/{uid}").json()
    assert uris[f"hm://hmtree/person/{a}"]["rev"] > before
    # Each change of place, links or the family moves the person's rev, once.
    seen = uris[f"hm://hmtree/person/{a}"]["rev"]
    for verb, path, body in (("put", f"{P}/{a}/place", {"place": "c.AM"}),
                             ("put", f"{P}/{a}/links", {"x": "@act"}),
                             ("post", f"{P}/{a}/detach", {"rel": "spouse", "person": str(b)})):
        assert getattr(editor, verb)(path, json=body).status_code == 200
        now = sync.observe(editor.username, f"hm://hmtree/person/{a}")[0]
        assert now > seen, path
        seen = now
    # Editing the family moves the family, and a `since` walk brings it.
    asof, _, _ = _walk(editor)
    u2 = editor.post(f"{P}/{a}/attach/spouse", json={"person": str(ids[2])}).json()["unions"][-1].rsplit("/", 1)[1]
    asof, _, _ = _walk(editor)
    assert editor.patch(f"/api/hm/unions/{u2}", json={"divorced": True}).status_code == 200
    _, _, delta = _walk(editor, since=asof)
    assert f"hm://hmtree/union/{u2}" in {c["uri"] for c in delta}


def test_a_family_is_revoked_when_the_tree_is_taken_away(editor, other):
    tid, ids = _family(editor)
    access.grant(tid, other.username, "viewer")
    from test_sync import _walk
    editor.post(f"{P}/{ids[0]}/attach/spouse", json={"person": str(ids[1])})
    _, _, first = _walk(other)
    uid = next(c["uri"] for c in first if "/union/" in c["uri"])
    asof, _, _ = _walk(other)
    access.revoke(tid, other.username)
    _, _, delta = _walk(other, since=asof)
    gone = next(c for c in delta if c["uri"] == uid)
    assert gone["deleted"] is True and gone.get("reason") == "revoked"


def test_union_and_place_resolve_and_a_union_id_is_never_reused(editor, other):
    _, ids = _family(editor)
    r = editor.post(f"{P}/{ids[0]}/attach/spouse", json={"person": str(ids[1])})
    uid = r.json()["unions"][0].rsplit("/", 1)[1]
    kinds = ["person", "tree", "union", "place"]
    got = editor.get("/api/hm/resolve", params={"uri": f"hm://hmtree/union/{uid}"})
    assert got.status_code == 200 and hc.resolve_errors(got.json(), "hmtree", kinds) == [], got.text
    assert got.json()["url"].startswith("?tree=") and "person=" in got.json()["url"]
    got = editor.get("/api/hm/resolve", params={"uri": "hm://hmtree/place/c.AM"})
    assert got.status_code == 200 and hc.resolve_errors(got.json(), "hmtree", kinds) == []
    assert other.get("/api/hm/resolve", params={"uri": f"hm://hmtree/union/{uid}"}).status_code == 404
    assert editor.get("/api/hm/resolve", params={"uri": "hm://hmtree/place/c.NOPE"}).status_code == 404
    assert editor.delete("/api/hm/resolve", params={"uri": f"hm://hmtree/union/{uid}"}).status_code == 403
    # The id is a uri now: deleting the newest family must not hand its id on.
    c = db.conn()
    c.execute("DELETE FROM union_ WHERE id=?", (uid,))
    c.commit()
    nxt = editor.post(f"{P}/{ids[2]}/attach/spouse", json={"person": str(ids[3])}).json()["unions"][0].rsplit("/", 1)[1]
    assert int(nxt) > int(uid)
