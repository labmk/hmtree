"""Who is on a request (hmtree#163): HMC's `hm-access/1` token, nothing else.

`sub` is the handle, `apps.hmtree` the level (`user` or `admin`). No token or an invalid one is
401; a valid token with no hmtree entry is 403; HMC's own token (`sub: "hmc"`) is the governor,
accepted on the menu and admin.backup only. `X-HM-Actor` is a name for the log, never authority.
Preferences are the one thing the app keeps about a person.
"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

import hmc
from backend import access, db, runtime, sso
from backend.main import app
from conftest import _u, add_person, hmc_people, new_tree


def test_no_token_is_401_a_bad_one_too(anon):
    assert anon.get(_u("/api/me")).status_code == 401
    assert anon.get(_u("/api/trees"), headers={"Authorization": "Bearer nonsense"}).status_code == 401
    tampered = hmc.token("ani", "user")[:-4] + "AAAA"
    assert anon.get(_u("/api/trees"), headers=hmc.bearer(tampered)).status_code == 401
    expired = hmc.token("ani", "user", iat=int(time.time()) - 3000, exp=int(time.time()) - 2000)
    assert anon.get(_u("/api/trees"), headers=hmc.bearer(expired)).status_code == 401


def test_the_header_and_the_cookie_both_sign_in_and_the_header_wins(anon):
    hmc_people("ani", "vartan")
    assert anon.get(_u("/api/me"), headers=hmc.bearer(hmc.token("ani", "user"))).json()["username"] == "ani"
    anon.cookies.set("hm_access", hmc.token("vartan", "user"))
    assert anon.get(_u("/api/me")).json()["username"] == "vartan"
    both = anon.get(_u("/api/me"), headers=hmc.bearer(hmc.token("ani", "user")))
    assert both.json()["username"] == "ani", "the header wins if both are present (spec §3)"


def test_a_valid_token_without_hmtree_is_403(anon):
    hmc.sign_in(anon, "stranger", None)
    assert anon.get(_u("/api/me")).status_code == 403
    assert anon.get(_u("/api/trees")).status_code == 403
    anon.cookies.set("hm_access", hmc.token("stranger", None, apps={"hmtrip": "admin"}))
    assert anon.get(_u("/api/trees")).status_code == 403, "another app's level is not hmtree's"


def test_the_governor_is_not_a_person_on_the_working_routes(governor):
    assert governor.get(_u("/api/trees")).status_code == 403
    assert governor.get(_u("/api/me")).status_code == 403


def test_x_hm_actor_is_never_authority(editor, anon):
    """A person who sends the header HMC sends still has only their own token."""
    r = editor.get(_u("/api/menu"), headers={"X-HM-Actor": "hmc"})
    assert r.status_code == 403
    gov = TestClient(app)
    gov.headers.update(hmc.bearer(hmc.governor_token()))
    gov.headers["X-HM-Actor"] = "arev"
    assert gov.get(_u("/api/trees")).status_code == 403, "naming a person does not make HMC one"
    assert anon.get(_u("/api/menu"), headers={"X-HM-Actor": "hmc"}).status_code == 401


def test_the_level_is_the_tokens_and_an_admin_reads_every_tree(editor, admin):
    tid = new_tree(editor, "Семья")
    pid = add_person(editor, "Ани", tree_id=tid)
    assert admin.get(_u(f"/api/person/{pid}")).status_code == 200
    other = TestClient(app)
    hmc.sign_in(other, "levon", "user")
    hmc_people("levon")
    assert other.get(_u(f"/api/person/{pid}")).status_code == 404, "an ordinary person sees what they were given"
    assert [t["id"] for t in admin.get(_u("/api/trees")).json()] == [tid]


def test_a_token_is_honoured_before_hmc_has_answered(editor):
    """Until the first copy HMC's list is empty; the person on the request is the token's, so the
    app serves them rather than refusing everyone during start."""
    runtime.STATE.people.clear()
    assert editor.get(_u("/api/me")).status_code == 200
    assert new_tree(editor, "Семья")


# --------------------------------------------------------------------- me

def test_me_names_the_person_from_hmcs_list_and_keeps_preferences(editor):
    me = editor.get(_u("/api/me")).json()
    assert me["username"] == "ani" and me["display_name"] == "Ani" and me["email"] == "ani@example.test"
    assert me["level"] == "user" and me["settings"] == {}
    r = editor.patch(_u("/api/me"), json={"settings": {"language": "de", "bloodline": True}})
    assert r.status_code == 200 and r.json()["settings"] == {"language": "de", "bloodline": True}
    assert editor.patch(_u("/api/me"), json={"settings": {"language": "ru"}}).json()["settings"] == \
        {"language": "ru", "bloodline": True}
    row = db.conn().execute("SELECT settings FROM person_pref WHERE handle='ani'").fetchone()
    assert row and '"ru"' in row["settings"]


def test_me_writes_preferences_only(editor):
    r = editor.patch(_u("/api/me"), json={"username": "mallory", "email": "m@example.test",
                                          "role": "admin", "settings": {"language": "de"}})
    assert r.status_code == 200
    me = editor.get(_u("/api/me")).json()
    assert (me["username"], me["email"], me["level"]) == ("ani", "ani@example.test", "user")
    assert editor.patch(_u("/api/me"), json={"settings": "x"}).status_code == 400


def test_my_data_exports_without_a_passphrase(editor):
    editor.patch(_u("/api/me"), json={"settings": {"language": "de"}})
    r = editor.post(_u("/api/me/export.zip"))
    assert r.status_code == 200 and r.content[:2] == b"PK"
    import io, json, zipfile
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "login_history.json" not in z.namelist()
    acct = json.loads(z.read("account.json"))["account"]
    assert acct["username"] == "ani" and acct["settings"] == {"language": "de"}
    assert "pw_hash" not in acct


def test_deleting_my_data_needs_the_word_and_another_administrator(editor, admin):
    tid = new_tree(editor, "Семья")
    other = TestClient(app)
    hmc_people("levon")
    hmc.sign_in(other, "levon", "user")
    access.grant(tid, "levon", "editor")
    editor.patch(_u("/api/me"), json={"settings": {"language": "de"}})

    assert editor.post(_u("/api/me/delete"), json={"confirm": "no"}).status_code == 400
    r = editor.post(_u("/api/me/delete"), json={"confirm": "delete"})
    assert r.status_code == 200 and r.json()["transferred"] == 1
    assert db.conn().execute("SELECT owner FROM tree WHERE id=?", (tid,)).fetchone()["owner"] == "arev"
    assert db.conn().execute("SELECT 1 FROM person_pref WHERE handle='ani'").fetchone() is None


def test_the_only_administrator_cannot_leave(admin):
    r = admin.post(_u("/api/me/delete"), json={"confirm": "delete"})
    assert r.status_code == 409


# ---------------------------------------------------------- refuse to start

def test_the_app_refuses_to_start_without_hmc(monkeypatch):
    from backend import hmstate
    for v in ("HMTREE_HMC_JWKS", "HMTREE_HMC_AUD", "HMTREE_HMC_URL", "HMTREE_HMC_APP_KEY"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(SystemExit):
        sso.load_config()
    with pytest.raises(SystemExit):
        sso.load_config({"HMTREE_HMC_JWKS": '{"keys": []}'})             # no audience
    with pytest.raises(SystemExit):
        sso.load_config({"HMTREE_HMC_AUD": "x"})                         # no keys
    with pytest.raises(SystemExit):
        sso.load_config({"HMTREE_HMC_JWKS": "{", "HMTREE_HMC_AUD": "x"})
    assert sso.load_config({"HMTREE_HMC_JWKS": '{"keys": []}', "HMTREE_HMC_AUD": "x"}) == ({"keys": []}, "x")
    with pytest.raises(RuntimeError):
        hmstate.from_env("HMTREE", "hmtree")                              # no URL, no app key
    monkeypatch.setattr(runtime, "STATE", None)
    with pytest.raises(RuntimeError):
        runtime.start()


def test_an_admin_token_is_an_admin_before_hmc_has_answered(editor, admin):
    """The door's level is the request's own, in a sync route and an async one, with HMC's list
    still empty: the contextvar must reach the handler (a sync dependency runs in a thread)."""
    tid = new_tree(editor, "Семья")
    pid = add_person(editor, "Ани", tree_id=tid)
    runtime.STATE.people.clear()
    assert admin.get(_u(f"/api/person/{pid}")).status_code == 200      # async route
    assert admin.get(_u("/api/hm/people")).status_code == 200          # a sync-or-async views route
    assert admin.get(_u("/api/me")).json()["level"] == "admin"
    assert [t["id"] for t in admin.get(_u("/api/trees")).json()] == [tid]
