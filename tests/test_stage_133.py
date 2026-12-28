"""Contract 1.33 (hmtree#139): staged files (spec §16, backend/stage.py), the
person's `add_media` action with its `file` input, and `of` on the tree filter
so a tree created offline replays once. Invented people and bytes only."""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

from conftest import add_person, db, new_tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402

PNG1 = b"\x89PNG\r\n\x1a\n" + b"an invented portrait, one"
PNG2 = b"\x89PNG\r\n\x1a\n" + b"an invented portrait, two"
OGG = b"OggS" + b"an invented recording"


def _put(c, uid, data, name="face.png", ctype="image/png", sha=None):
    return c.put(f"/api/hm/stage/{uid}", files={"file": (name, data, ctype)},
                 data={"sha256": sha or hashlib.sha256(data).hexdigest()})


def _stage(c, data, **kw) -> str:
    uid = str(uuid.uuid4())
    r = _put(c, uid, data, **kw)
    assert r.status_code == 201, r.text
    return uid


def _media(pid):
    return db.conn().execute("SELECT COUNT(*) FROM media WHERE person_id=?", (pid,)).fetchone()[0]


def _person(client):
    tid = new_tree(client, "Stagians")
    return add_person(client, "Stagyan", "Walker", tree_id=tid)


def test_declared_and_valid(anon, editor):
    doc = anon.get("/.well-known/hm-app.json").json()
    views = editor.get("/api/hm/views").json()
    assert doc["sync"]["stage"] == "api/hm/stage"
    assert hc.validate(doc) == [] and hc.views_errors(views, doc) == []
    assert hc.sync_doc_errors(doc, views) == []
    ents = {e["kind"]: e for e in views["entities"]}
    assert all(f["of"] == "tree" for k in ("person", "union") for f in ents[k]["list"]["filters"])
    form = next(a for a in ents["person"]["actions"] if a["id"] == "add_media")["form"]
    assert form[0]["type"] == "file" and form[0]["many"] is True and "image/*" in form[0]["accepts"]
    assert next(f for f in ents["person"]["fields"] if f["key"] == "media")["type"] == "file"


def test_a_stage_is_stored_once_and_other_bytes_under_its_uuid_are_refused(anon, editor, other):
    uid = str(uuid.uuid4())
    r = _put(editor, uid, PNG1)
    assert r.status_code == 201 and hc.stage_errors(r.json()) == []
    first = r.json()
    assert first["id"] == uid and first["bytes"] == len(PNG1) and first["mime"] == "image/png"
    assert first["attached"] is None and first["name"] == "face.png"
    again = _put(editor, uid, PNG1)                  # the resume after a lost reply
    assert again.status_code == 200 and again.json()["sha256"] == first["sha256"]
    clash = _put(editor, uid, PNG2)
    assert clash.status_code == 409 and clash.json()["stage"]["sha256"] == first["sha256"]
    assert _put(editor, str(uuid.uuid4()), PNG1, sha="0" * 64).status_code == 400
    assert _put(editor, "not-a-uuid", PNG1).status_code == 400
    raw = editor.put(f"/api/hm/stage/{uuid.uuid4()}", content=PNG1, headers={"Content-Type": "image/png"})
    assert raw.status_code == 415
    assert _put(anon, str(uuid.uuid4()), PNG1).status_code == 401
    # A part sent as octet-stream is known by its bytes.
    sniffed = _put(editor, str(uuid.uuid4()), OGG, name="voice", ctype="application/octet-stream")
    assert sniffed.json()["mime"] == "audio/ogg"
    # A stage is its maker's: another person neither sees nor removes it.
    assert other.get(f"/api/hm/stage/{uid}").status_code == 404
    assert other.delete(f"/api/hm/stage/{uid}").status_code == 204
    assert editor.get(f"/api/hm/stage/{uid}").status_code == 200
    assert editor.delete(f"/api/hm/stage/{uid}").status_code == 204
    assert editor.get(f"/api/hm/stage/{uid}").status_code == 404
    assert editor.delete(f"/api/hm/stage/{uid}").status_code == 204


def test_add_media_attaches_every_stage_once_and_a_repeat_is_the_same_answer(editor):
    pid = _person(editor)
    s1, s2 = _stage(editor, PNG1), _stage(editor, OGG, name="voice.ogg", ctype="audio/ogg")
    op, path = str(uuid.uuid4()), f"/api/hm/people/{pid}/media"
    r = editor.post(path, json={"files": [s1, s2]}, headers={"Idempotency-Key": op})
    assert r.status_code == 200, r.text
    assert _media(pid) == 2 and r.headers["etag"]
    files = r.json()["media"]
    assert [f["mime"] for f in files] == ["image/png", "audio/ogg"]
    got = editor.get("/" + files[0]["path"])
    assert got.status_code == 200 and got.content == PNG1
    kinds = [k for (k,) in db.conn().execute("SELECT kind FROM media WHERE person_id=? ORDER BY id", (pid,))]
    assert kinds == ["photo", "audio"]
    assert editor.get(f"/api/hm/stage/{s1}").json()["attached"] == f"hm://hmtree/person/{pid}"
    # The lost reply: the same key answers the stored answer, nothing new.
    again = editor.post(path, json={"files": [s1, s2]}, headers={"Idempotency-Key": op})
    assert again.status_code == 200 and again.content == r.content and _media(pid) == 2
    # Another operation naming an attached stage: 409, and the stage is the person's now.
    twice = editor.post(path, json={"files": [s1]}, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert twice.status_code == 409 and twice.json()["stage"] == s1
    assert editor.delete(f"/api/hm/stage/{s1}").status_code == 409
    # The carried copy lists the files as the person's resources.
    page = editor.get("/api/hm/sync", params={"limit": 500}).json()
    mine = next(c for c in page["changes"] if c["uri"] == f"hm://hmtree/person/{pid}")
    assert {f["path"] for f in files} <= {x["path"] for x in mine["resources"]}


def test_one_bad_stage_refuses_the_action_and_leaves_every_stage_unattached(editor, other):
    pid = _person(editor)
    good, old = _stage(editor, PNG1), _stage(editor, PNG2)
    db.conn().execute("UPDATE sync_stages SET expires=1 WHERE id=?", (old,))
    db.conn().commit()
    path = f"/api/hm/people/{pid}/media"
    r = editor.post(path, json={"files": [good, old]})
    assert r.status_code == 410 and r.json()["stage"] == old
    assert editor.get(f"/api/hm/stage/{old}").status_code == 410
    unknown = str(uuid.uuid4())
    r = editor.post(path, json={"files": [good, unknown]})
    assert r.status_code == 400 and r.json()["stage"] == unknown
    # Another person's stage is not this one's to name.
    theirs = _stage(other, PNG2)
    assert editor.post(path, json={"files": [theirs]}).status_code == 400
    # A type outside `accepts`.
    txt = _stage(editor, b"an invented note", name="n.txt", ctype="text/plain")
    r = editor.post(path, json={"files": [txt]})
    assert r.status_code == 400 and r.json()["stage"] == txt
    for bad in ({"files": []}, {"files": [good, good]}, {"files": good}, {"other": 1}):
        assert editor.post(path, json=bad).status_code == 400
    # A person the caller may not see stays 404, with their own stage too.
    mine = _stage(other, PNG1)
    assert other.post(path, json={"files": [mine]}).status_code == 404
    assert _media(pid) == 0
    assert editor.get(f"/api/hm/stage/{good}").json()["attached"] is None


def test_a_tree_created_from_the_filter_replays_once(editor):
    op = str(uuid.uuid4())
    a = editor.post("/api/hm/trees", json={"name": "Made offline"}, headers={"Idempotency-Key": op})
    b = editor.post("/api/hm/trees", json={"name": "Made offline"}, headers={"Idempotency-Key": op})
    assert a.status_code == b.status_code == 201 and a.content == b.content
    assert a.headers["location"] == b.headers["location"] == f"hm://hmtree/tree/{a.json()['id']}"
    assert a.headers["etag"] == b.headers["etag"]
    n = db.conn().execute("SELECT COUNT(*) FROM tree WHERE name='Made offline'").fetchone()[0]
    assert n == 1
    assert any(t["id"] == a.json()["id"] for t in editor.get("/api/hm/trees").json()["items"])
