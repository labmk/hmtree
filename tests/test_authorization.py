"""`access.py` opens with "one place, because 17 endpoints had none", and
until now nothing checked it.

Two rules are being defended:

* **A signed-in account must not read another's records.** `person` is a
  shared bank — one record, one id, however many trees hold it — and
  `person_tree` is the grant. Creating a tree therefore grants nothing: a new
  tree is empty, so there is no path from "I made a tree" to "I can read
  someone else's people". That was the vector worth closing.
* **Unauthorised is 404, never 403.** Telling somebody a record exists but is
  off-limits is itself a disclosure, and it is exactly the enumeration vector
  a shared bank has to avoid.
"""
import io

import hmc
from conftest import add_person, new_tree


def _their_person(owner):
    tid = new_tree(owner, "Их семья")
    return tid, add_person(owner, "Ани", "Акопян", tree_id=tid)


def test_the_owner_can_read_their_own_person(editor):
    _, pid = _their_person(editor)
    assert editor.get(f"/api/person/{pid}").status_code == 200


def test_a_stranger_reading_someone_elses_person_gets_404(editor, other):
    _, pid = _their_person(editor)
    r = other.get(f"/api/person/{pid}")
    assert r.status_code == 404, (
        f"expected 404 (not 403): a 403 confirms the record exists. Got "
        f"{r.status_code}")


def test_a_stranger_cannot_edit_someone_elses_person(editor, other):
    _, pid = _their_person(editor)
    assert other.patch(f"/api/person/{pid}", json={"given": "Взлом"}).status_code == 404
    assert other.post(f"/api/person/{pid}/name",
                      json={"given": "Взлом"}).status_code == 404
    from backend import tools
    assert tools.display_name(pid) == "Ани Акопян", "the record was changed anyway"


def test_delete_is_refused_and_says_nothing_about_whether_the_record_exists(editor, other):
    """Delete answers 403, not 404, and that is deliberate: it is the one
    refusal an EDITOR of the tree needs explained, because they can change the
    person and still may not remove them from the bank.

    What makes it safe is that the same 403 comes back for an id that does not
    exist, so it is not an oracle. That is the property asserted here — not the
    number, which would only be restating the code.
    """
    _, pid = _their_person(editor)
    refused = other.delete(f"/api/person/{pid}").status_code
    absent = other.delete("/api/person/999999").status_code
    assert refused == absent, (
        f"a stranger gets {refused} for a record that exists and {absent} for "
        f"one that does not — that difference enumerates the bank")
    from backend import db
    assert db.conn().execute("SELECT 1 FROM person WHERE id=?", (pid,)).fetchone(), \
        "the record was deleted anyway"


def test_making_a_tree_grants_nothing(editor, other):
    """The vector: a new tree is empty, so owning one cannot be a way in."""
    _, pid = _their_person(editor)
    own = new_tree(other, "Моя пустая")
    assert other.get(f"/api/person/{pid}").status_code == 404
    assert other.get("/api/graph", params={"tree": own}).json()["people"] == []


def test_a_stranger_cannot_read_or_export_someone_elses_tree(editor, other):
    tid, _ = _their_person(editor)
    assert other.get("/api/graph", params={"tree": tid}).status_code == 404
    for fmt in ("export.ged", "export.json", "export.ged7", "export.gdz", "export.zip"):
        r = other.get(f"/api/trees/{tid}/{fmt}")
        assert r.status_code == 404, f"{fmt} answered {r.status_code} to a stranger"


def test_the_all_trees_view_holds_only_what_the_reader_may_see(editor, other):
    _, theirs = _their_person(editor)
    mine = new_tree(other, "Моя семья")
    ours = add_person(other, "Вардан", tree_id=mine)

    people = {p["id"] for p in other.get("/api/graph").json()["people"]}
    assert ours in people
    assert theirs not in people, "the all-trees canvas leaked another account's records"


def test_search_does_not_leak_another_accounts_names(editor, other):
    _, pid = _their_person(editor)
    hits = other.get("/api/search", params={"q": "Акопян"}).json()
    ids = {h["id"] for h in (hits if isinstance(hits, list) else hits.get("people", []))}
    assert pid not in ids


def test_a_stranger_cannot_fetch_someone_elses_media(editor, other):
    _, pid = _their_person(editor)
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    r = editor.post(f"/api/person/{pid}/media",
                    files={"file": ("photo.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 200, r.text
    mid = r.json()["id"]
    assert editor.get(f"/api/media/{mid}").status_code == 200, (
        "precondition: the owner must be able to fetch it, or the 404 below "
        "proves only that the file is missing")
    assert other.get(f"/api/media/{mid}").status_code == 404
    assert other.delete(f"/api/media/{mid}").status_code == 404


def test_an_admin_reads_everything(editor, admin):
    tid, pid = _their_person(editor)
    assert admin.get(f"/api/person/{pid}").status_code == 200
    assert admin.get("/api/graph", params={"tree": tid}).status_code == 200


def test_there_is_no_administration_in_the_app(editor, admin):
    """An app that declares a menu keeps no Administration page and no admin-only route outside
    it (spec §4 Menu): not even an administrator's token reaches one, and no sign-in, setup or
    account route is left either. Every one of these paths is simply not there."""
    for c in (editor, admin):
        for method, path in (("get", "/api/admin/overview"), ("get", "/api/admin/records"),
                             ("get", "/api/admin/inbox"), ("get", "/api/admin/ops"),
                             ("put", "/api/admin/access"), ("get", "/api/admin/users"),
                             ("get", "/api/admin/schema"), ("get", "/api/admin/config"),
                             ("post", "/api/login"), ("post", "/api/logout"),
                             ("get", "/api/setup"), ("get", "/api/firstrun"),
                             ("post", "/api/me/password"), ("post", "/api/me/totp/start"),
                             ("get", "/api/me/passkeys")):
            r = getattr(c, method)(path)
            assert r.status_code in (404, 405), f"{method} {path} answered {r.status_code}"


def test_signed_out_is_401_everywhere_that_matters(anon, editor):
    _, pid = _their_person(editor)
    for path in ("/api/me", "/api/trees", "/api/graph", f"/api/person/{pid}",
                 "/api/search?q=a", "/api/changes"):
        r = anon.get(path)
        assert r.status_code == 401, f"{path} answered {r.status_code} signed out"


def test_the_version_is_readable_signed_out(anon):
    """A version you can only read while signed in is one you cannot quote
    when the thing that is broken is signing in."""
    from conftest import VERSION
    r = anon.get("/api/version")
    assert r.status_code == 200
    assert r.json()["version"] == VERSION


def test_a_token_without_hmtree_in_apps_is_403_not_401(anon, editor):
    """HMC signed the person in (the token is valid) but has not given them hmtree: 403, "signed
    in, not allowed here" (spec §5), on every route that needs a person."""
    hmc.sign_in(anon, "nobody", None)
    for path in ("/api/me", "/api/trees", "/api/graph", "/api/changes"):
        r = anon.get(path)
        assert r.status_code == 403, f"{path} answered {r.status_code} to a token with no hmtree"
    assert anon.get("/api/trees", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_the_governor_is_nobody_on_the_working_routes(governor):
    """HMC's own token acts on the menu and admin.backup only: it is not a person."""
    for path in ("/api/me", "/api/trees", "/api/graph"):
        assert governor.get(path).status_code == 403


def test_the_level_in_the_token_is_the_level_here(editor, admin):
    assert editor.get("/api/me").json()["level"] == "user"
    assert admin.get("/api/me").json()["level"] == "admin"


def test_a_granted_reader_sees_the_tree_but_cannot_own_it(editor, other):
    from backend import access
    tid, pid = _their_person(editor)
    access.grant(tid, other.username, "editor")
    assert other.get(f"/api/person/{pid}").status_code == 200
    r = other.patch(f"/api/trees/{tid}", json={"name": "Переименовано"})
    assert r.status_code == 403, "only the owner may change a tree"
