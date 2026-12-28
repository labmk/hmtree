"""The app's menu (contract 2.2 §4 Menu, hmtree#163): administration as `hm-menu/1` nodes.

Every route takes the governor's token only: HMC has decided who may act and names them in
`X-HM-Actor`, which is logged and never authority. A person's token, an administrator's too, is
403, no token is 401. The menu is walked as HMC walks it: `GET api/menu`, then every `read`,
`list` and form a node names.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


import hmc
from fastapi.testclient import TestClient
from backend import access, db
from backend.main import app
from conftest import _u, add_person, hmc_people, new_tree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402


def _walk(nodes):
    for n in nodes:
        yield n
        yield from _walk(n.get("children", []))


def _gets(body):
    """Every GET path the menu names, as HMC reads them."""
    out = []
    for n in _walk(body["children"]):
        for k in ("read", "list", "load"):
            if k in n:
                out.append(n[k])
    return out


def _family(editor):
    tid = new_tree(editor, "Семья")
    a = add_person(editor, "Ани", "Акопян", tree_id=tid)
    b = add_person(editor, "Вартан", "Акопян", tree_id=tid)
    return tid, a, b


def test_the_menu_is_a_valid_app_menu(governor):
    body = governor.get(_u("/api/menu")).json()
    assert hc.app_menu_errors(body) == []
    ids = [n["id"] for n in _walk(body["children"])]
    assert ids == ["status", "people", "families", "access", "inbox", "translations", "log"]
    kinds = {n["id"]: n["kind"] for n in body["children"]}
    assert kinds == {"status": "facts", "people": "resource", "families": "resource",
                     "access": "form", "inbox": "resource", "translations": "form", "log": "log"}
    # `place` (contract 2.2) only on the two nodes that belong in HMC's Status and Observability.
    assert {n["id"]: n["place"] for n in body["children"] if "place" in n} == {
        "status": "status", "log": "observability"}
    # The translations form takes one file, and so goes as multipart (spec §4 Menu, 2.0).
    t = next(n for n in body["children"] if n["id"] == "translations")
    assert [i["type"] for i in t["form"]] == ["file"]


def test_the_walk_every_node_reads_200_for_the_governor(governor, editor):
    _family(editor)
    walked = []
    for path in _gets(governor.get(_u("/api/menu")).json()):
        r = governor.get(_u("/" + path))
        assert r.status_code == 200, (path, r.status_code, r.text[:200])
        walked.append(path)
    assert set(walked) == {"api/menu/status", "api/menu/people", "api/menu/families",
                           "api/menu/access", "api/menu/inbox", "api/menu/log"}


def test_the_walk_is_403_for_a_persons_admin_token_and_401_without(admin, anon, governor):
    paths = ["api/menu"] + _gets(governor.get(_u("/api/menu")).json())
    for path in paths:
        r = admin.get(_u("/" + path))
        assert r.status_code == 403 and set(r.json()) == {"error"}, (path, r.status_code)
        r = anon.get(_u("/" + path))
        assert r.status_code == 401 and set(r.json()) == {"error"}, (path, r.status_code)


def test_every_write_is_403_for_a_person_and_401_without(admin, anon, editor):
    tid, a, b = _family(editor)
    writes = [("post", f"/api/menu/people/{a}/merge", {"target": b, "confirm": "merge"}),
              ("delete", f"/api/menu/people/{a}", {"confirm": "delete"}),
              ("post", "/api/menu/families/1/detach", {"person_id": a}),
              ("delete", "/api/menu/families/1", {"confirm": "delete"}),
              ("put", "/api/menu/access", {}),
              ("post", "/api/menu/inbox/1/read", {}),
              ("delete", "/api/menu/inbox/1", {"confirm": "delete"})]
    for c, want in ((admin, 403), (anon, 401)):
        for method, path, body in writes:
            r = c.request(method.upper(), _u(path), json=body)
            assert r.status_code == want, (method, path, r.status_code)
    r = admin.post(_u("/api/menu/translations"), files={"file": ("x.json", b"{}")})
    assert r.status_code == 403
    assert db.conn().execute("SELECT COUNT(*) FROM person").fetchone()[0] == 2, "nothing was written"


def test_a_persons_token_in_the_bearer_header_is_refused_too(editor):
    c = TestClient(app)
    r = c.get(_u("/api/menu"), headers=hmc.bearer(hmc.token("arev", "admin")))
    assert r.status_code == 403


def test_status_facts_cover_the_fields(governor, editor):
    _family(editor)
    body = governor.get(_u("/api/menu")).json()
    fields = [f["key"] for f in body["children"][0]["fields"]]
    values = governor.get(_u("/api/menu/status")).json()["values"]
    assert set(values) == set(fields)
    assert values["persons"] == "2" and values["trees"] == "1"
    assert values["assistant"].startswith("ollama") and values["reader"].startswith("openai")
    assert all(isinstance(v, str) for v in values.values())


# ---------------------------------------------------------------- records

def test_people_list_searches_and_merge_moves_everything(governor, editor):
    tid, a, b = _family(editor)
    items = governor.get(_u("/api/menu/people")).json()["items"]
    assert {i["id"] for i in items} == {str(a), str(b)}
    assert all(set(i) == {"id", "title", "facts"} for i in items)
    hit = governor.get(_u("/api/menu/people"), params={"q": "Вартан"}).json()["items"]
    assert [i["id"] for i in hit] == [str(b)]

    no_word = governor.post(_u(f"/api/menu/people/{a}/merge"), json={"target": b})
    assert no_word.status_code == 400, "the app checks the confirm word again"
    r = governor.post(_u(f"/api/menu/people/{a}/merge"), json={"target": b, "confirm": "merge"})
    assert r.status_code == 200, r.text
    left = {i["id"] for i in governor.get(_u("/api/menu/people")).json()["items"]}
    assert left == {str(b)}
    who = db.conn().execute("SELECT actor FROM change WHERE kind='admin.person.merge'").fetchone()
    assert who["actor"] == "arev", "X-HM-Actor is the audit name"
    assert governor.post(_u("/api/menu/people/999/merge"),
                         json={"target": b, "confirm": "merge"}).status_code == 404


def test_delete_a_person_and_detach_a_child(governor, editor):
    tid, a, b = _family(editor)
    uid = editor.post("/api/union", json={"a_id": a, "b_id": b}).json()["union_id"]
    kid = add_person(editor, "Нара", "Акопян", tree_id=tid)
    assert editor.post("/api/child", json={"union_id": uid, "child_id": kid}).status_code == 200
    fam = governor.get(_u("/api/menu/families")).json()["items"]
    assert [i["id"] for i in fam] == [str(uid)] and "Нара" in fam[0]["facts"]["children"]

    r = governor.post(_u(f"/api/menu/families/{uid}/detach"), json={"person_id": kid})
    assert r.status_code == 200
    assert governor.get(_u("/api/menu/families")).json()["items"][0]["facts"]["children"] == "none"
    assert governor.request("DELETE", _u(f"/api/menu/families/{uid}"), json={}).status_code == 400
    assert governor.request("DELETE", _u(f"/api/menu/families/{uid}"),
                            json={"confirm": "delete"}).status_code == 200
    assert governor.request("DELETE", _u(f"/api/menu/people/{b}"),
                            json={"confirm": "delete"}).status_code == 200
    assert {i["id"] for i in governor.get(_u("/api/menu/people")).json()["items"]} == {str(a), str(kid)}


# ------------------------------------------------------------- tree access

def test_tree_access_form_carries_one_set_per_tree_among_hmcs_people(governor, editor):
    hmc_people("nara", "levon")
    tid, _, _ = _family(editor)
    form = next(n for n in governor.get(_u("/api/menu")).json()["children"] if n["id"] == "access")
    (inp,) = form["form"]
    assert inp["key"] == f"tree_{tid}" and inp["type"] == "set" and inp["label"] == "Семья"
    # The owner is implicit and not a choice; everyone else HMC lists is.
    assert editor.username not in inp["choices"]
    assert {"nara", "levon"} <= set(inp["choices"])
    assert governor.get(_u("/api/menu/access")).json() == {"values": {f"tree_{tid}": []}}


def test_tree_access_applies_only_the_trees_the_body_carried(governor, editor, other):
    hmc_people("nara", "levon")
    t1 = new_tree(editor, "Первое")
    t2 = new_tree(editor, "Второе")
    access.grant(t2, "levon", "editor")          # a tree the form will not carry

    r = governor.put(_u("/api/menu/access"), json={f"tree_{t1}": ["nara", "vartan"]})
    assert r.status_code == 200, r.text
    got = governor.get(_u("/api/menu/access")).json()["values"]
    assert got[f"tree_{t1}"] == ["nara", "vartan"]
    assert got[f"tree_{t2}"] == ["levon"], "a tree the body did not carry is left alone"
    assert other.get("/api/graph", params={"tree": t1}).status_code == 200

    # What comes back is who works there: an unticked person loses the tree, the owner never.
    r = governor.put(_u("/api/menu/access"), json={f"tree_{t1}": ["nara"]})
    assert r.status_code == 200
    assert governor.get(_u("/api/menu/access")).json()["values"][f"tree_{t1}"] == ["nara"]
    assert other.get("/api/graph", params={"tree": t1}).status_code in (403, 404)
    rows = db.conn().execute("SELECT role FROM tree_access WHERE tree_id=? AND username=?",
                             (t1, editor.username)).fetchone()
    assert rows["role"] == "owner"
    r = governor.put(_u("/api/menu/access"), json={f"tree_{t1}": [editor.username]})
    assert r.status_code == 200
    assert governor.get(_u("/api/menu/access")).json()["values"][f"tree_{t1}"] == [], \
        "the owner is implicit: unlisted, not duplicated as an editor"


def test_tree_access_refuses_what_it_cannot_apply_and_writes_nothing(governor, editor):
    hmc_people("nara")
    tid = new_tree(editor, "Семья")
    for body in ({"tree_999": []},                          # no such tree
                 {f"tree_{tid}": ["stranger"]},             # not one of HMC's people
                 {f"tree_{tid}": "nara"},                   # not a list
                 {"colour": []}):
        r = governor.put(_u("/api/menu/access"), json=body)
        assert r.status_code == 400 and "error" in r.json(), body
    ok_and_bad = {f"tree_{tid}": ["nara"], "tree_999": []}
    assert governor.put(_u("/api/menu/access"), json=ok_and_bad).status_code == 400
    assert db.conn().execute("SELECT COUNT(*) FROM tree_access WHERE username='nara'").fetchone()[0] == 0


def test_a_grant_made_here_is_not_removed_for_someone_hmc_does_not_list(governor, editor):
    hmc_people("nara")
    tid = new_tree(editor, "Семья")
    access.grant(tid, "telegram-only", "editor")      # not one of HMC's people: the form never showed it
    r = governor.put(_u("/api/menu/access"), json={f"tree_{tid}": []})
    assert r.status_code == 200
    assert db.conn().execute("SELECT 1 FROM tree_access WHERE username='telegram-only'").fetchone()


# ------------------------------------------------------------------ inbox

def test_inbox_lists_marks_read_and_deletes(governor, editor):
    r = editor.post("/api/contact", data={"body": "Привет, как добавить фото?"})
    assert r.status_code == 200
    mid = r.json()["id"]
    items = governor.get(_u("/api/menu/inbox")).json()["items"]
    assert [i["id"] for i in items] == [str(mid)]
    assert items[0]["facts"]["read"] == "no" and "добавить фото" in items[0]["facts"]["message"]
    assert governor.get(_u("/api/menu/status")).json()["values"]["inbox"] == "1"

    assert governor.post(_u(f"/api/menu/inbox/{mid}/read")).status_code == 200
    assert governor.get(_u("/api/menu/inbox")).json()["items"][0]["facts"]["read"] == "yes"
    assert governor.get(_u("/api/menu/status")).json()["values"]["inbox"] == "0"
    assert governor.post(_u("/api/menu/inbox/999/read")).status_code == 404

    assert governor.request("DELETE", _u(f"/api/menu/inbox/{mid}"), json={}).status_code == 400
    assert governor.request("DELETE", _u(f"/api/menu/inbox/{mid}"),
                            json={"confirm": "delete"}).status_code == 200
    assert governor.get(_u("/api/menu/inbox")).json()["items"] == []


# ----------------------------------------------------------- translations

LANG = {"_meta": {"code": "xk", "label": "Test tongue"}, "strings": {"people": "folk"}}


def test_translations_install_a_language_file_sent_as_multipart(governor, monkeypatch, tmp_path):
    from backend import i18n
    monkeypatch.setattr(i18n, "CONFIG_DIR", str(tmp_path))
    blob = json.dumps(LANG).encode()
    r = governor.post(_u("/api/menu/translations"), files={"file": ("xk.json", blob, "application/json")},
                      data={"body": json.dumps({})})
    assert r.status_code == 200, r.text
    assert json.loads((tmp_path / "xk.json").read_text())["strings"] == {"people": "folk"}
    for bad in (b"not json", json.dumps({"strings": {}}).encode(),
                json.dumps({"_meta": {"code": "xx", "label": "x"}, "strings": {}}).encode()):
        r = governor.post(_u("/api/menu/translations"), files={"file": ("x.json", bad)})
        assert r.status_code == 400 and "error" in r.json()
    assert governor.post(_u("/api/menu/translations")).status_code == 400


# -------------------------------------------------------------------- log

def test_log_node_answers_lines(governor, monkeypatch, tmp_path):
    from backend import obs
    monkeypatch.setattr(obs, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(obs, "LOG_FILE", str(tmp_path / "hmtree.jsonl"))
    assert governor.get(_u("/api/menu/log")).json() == {"lines": []}
    obs.log("INFO", "a line the log node should show", component="test")
    body = governor.get(_u("/api/menu/log"), params={"lines": 20}).json()
    assert any("a line the log node should show" in ln and "component=test" in ln
               for ln in body["lines"]), body
    assert governor.get(_u("/api/menu/log"), params={"lines": 0}).status_code == 422
