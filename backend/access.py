# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Authorization — one place, because 17 endpoints had none.

Model
-----
* `person` is a **shared bank of records**. A person exists once, with one id,
  no matter how many trees reference them.
* `person_tree` is the grant. You may see a person iff you can see at least one
  tree that contains them.
* Creating a tree therefore grants **nothing**: a new tree is empty, so there
  is no path from "I made a tree" to "I can read someone else's records". That
  was the vector worth closing.

The consequence, stated plainly because the UI must not hide it: once two trees
share a person, they share edits. There is one record, so a change is visible
to everyone holding it. That is the point of a bank rather than copies.
"""
import contextvars, json, secrets
from . import db, runtime

ROLE_ADMIN = "admin"
DEFAULTS = {"default_open_to_linking": True, "theme": "auto"}

# The household palette (hmtree#98): HMC's Settings page sets it. `auto` follows each
# device's light or dark.
THEMES = ("auto", "light", "dark")

# The instance settings HMC holds (main.py INSTANCE_SETTINGS declares them; a test pins that the
# two lists agree). A declared key is read from the pulled copy, never from the database: a
# secret lives in memory only (spec §4 App state).
INSTANCE_KEYS = ("theme", "default_open_to_linking", "ai_ask", "ai_extract")


def theme():
    v = get_setting("theme")
    return v if v in THEMES else "auto"


# ------------------------------------------------------------ global settings

def get_setting(key):
    """A declared key: HMC's copy, `DEFAULTS` (else None) until the first copy or while unset.
    Any other key is internal state in `app_meta` (the sync counters, nothing else)."""
    if key in INSTANCE_KEYS:
        v = runtime.value(key)
        return DEFAULTS.get(key) if v is None else v
    r = db.conn().execute("SELECT value FROM app_meta WHERE key=?", (key,)).fetchone()
    if not r:
        return None
    try:
        return json.loads(r["value"])
    except Exception:
        return None


def set_setting(key, value):
    """Internal state only. A declared key is HMC's: writing it here would be a second store."""
    if key in INSTANCE_KEYS:
        raise ValueError(f"{key} is held by HMC")
    db.conn().execute(
        "INSERT INTO app_meta(key,value) VALUES(?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value)))
    db.conn().commit()


# -------------------------------------------------------------------- roles
#
# hmtree keeps no account (hmtree#163): who may use it and as what is HMC's, carried in the
# token's `apps` claim and listed in `app/state` people. The door (main.py `current_user`) records
# the level the request's own token carried, so the person making a request is never refused for
# HMC's list being a moment behind, nor before the first copy has arrived. Anyone else (a tree's
# editors, the successor of an erased account) is read from the list.

_door: contextvars.ContextVar = contextvars.ContextVar("hmtree_door", default=None)


def enter(handle, level):
    """The door: `handle` is the person on this request and `level` what their token says."""
    _door.set((handle, level))


def _level(username):
    d = _door.get()
    if d and d[0] == username:
        return d[1]
    return runtime.level(username)


def is_admin(username):
    return _level(username) == ROLE_ADMIN


def is_active(username):
    return _level(username) in ("user", "admin")


def prefs(username):
    """The person's own preferences (language, bloodline): one JSON object per handle."""
    r = db.conn().execute("SELECT settings FROM person_pref WHERE handle=?", (username,)).fetchone()
    try:
        v = json.loads(r["settings"]) if r else {}
    except Exception:
        v = {}
    return v if isinstance(v, dict) else {}


def save_prefs(username, settings):
    db.conn().execute(
        "INSERT INTO person_pref(handle,settings) VALUES(?,?) "
        "ON CONFLICT(handle) DO UPDATE SET settings=excluded.settings",
        (username, json.dumps(settings, ensure_ascii=False)))
    db.conn().commit()


# ------------------------------------------------------------- tree access

def readable_tree_ids(username):
    """Admins see everything; everyone else sees what they were granted."""
    c = db.conn()
    if is_admin(username):
        return [r["id"] for r in c.execute("SELECT id FROM tree")]
    return [r["tree_id"] for r in c.execute(
        "SELECT tree_id FROM tree_access WHERE username=?", (username,))]


def can_read_tree(username, tree_id):
    if is_admin(username):
        return True
    return bool(db.conn().execute(
        "SELECT 1 FROM tree_access WHERE username=? AND tree_id=?",
        (username, tree_id)).fetchone())


def can_write_tree(username, tree_id):
    if is_admin(username):
        return True
    r = db.conn().execute(
        "SELECT role FROM tree_access WHERE username=? AND tree_id=?",
        (username, tree_id)).fetchone()
    return bool(r and r["role"] in ("owner", "editor"))


def owns_tree(username, tree_id):
    if is_admin(username):
        return True
    r = db.conn().execute("SELECT owner FROM tree WHERE id=?", (tree_id,)).fetchone()
    return bool(r and r["owner"] == username)


def can_read_person(username, person_id):
    """Visible through ANY tree the user can read.

    A person in no tree at all is treated as visible to their creator only —
    in practice that happens between creating a person and attaching them, so
    admins and the shared bank both need the fallback to avoid a dead record.
    """
    if is_admin(username):
        return True
    c = db.conn()
    row = c.execute(
        "SELECT 1 FROM person_tree pt JOIN tree_access ta ON ta.tree_id=pt.tree_id "
        "WHERE pt.person_id=? AND ta.username=? LIMIT 1", (person_id, username)).fetchone()
    if row:
        return True
    orphan = not c.execute("SELECT 1 FROM person_tree WHERE person_id=?", (person_id,)).fetchone()
    return orphan


def can_write_person(username, person_id):
    """Write follows the HOME tree only.

    Read comes from any tree holding the person, but write must not: linking a
    record into your tree would otherwise hand you edit rights over data
    somebody else curated, and the owner would never see it happen.
    """
    if is_admin(username):
        return True
    c = db.conn()
    r = c.execute("SELECT owner_tree FROM person WHERE id=?", (person_id,)).fetchone()
    if not r:
        return False
    if r["owner_tree"] is None:
        # Not yet attached to any tree — only its creator is working on it.
        return not c.execute("SELECT 1 FROM person_tree WHERE person_id=?",
                             (person_id,)).fetchone()
    return can_write_tree(username, r["owner_tree"])


def can_delete_person(username, person_id):
    """Delete is stricter still: the OWNER of the home tree, not any editor."""
    if is_admin(username):
        return True
    r = db.conn().execute("SELECT owner_tree FROM person WHERE id=?", (person_id,)).fetchone()
    return bool(r and r["owner_tree"] and owns_tree(username, r["owner_tree"]))


def visible_person_ids(username):
    """Every person the caller may read. Used to filter relations so an id the
    caller cannot open is never emitted in the first place."""
    if is_admin(username):
        return None                      # None == unrestricted
    ids = readable_tree_ids(username)
    if not ids:
        return set()
    q = ",".join("?" * len(ids))
    return {r["person_id"] for r in db.conn().execute(
        f"SELECT DISTINCT person_id FROM person_tree WHERE tree_id IN ({q})", tuple(ids))}


# --------------------------------------------------- linking vs copying

def link_person(username, person_id, tree_id):
    """Share ONE record between two trees. Edits flow both ways; the home tree
    keeps write.

    Only allowed INSIDE a trust boundary — you must already be able to write
    the record's home tree. Linking across an ownership boundary is what
    produced relation leakage and silent write escalation, and it is a model
    no established product uses: Ancestry and MyHeritage both copy instead.
    Across a boundary, use copy_person.
    """
    if not can_write_tree(username, tree_id):
        return False, "you cannot add to that tree"
    if not can_read_person(username, person_id):
        return False, "no such person"
    home = db.conn().execute("SELECT owner_tree FROM person WHERE id=?",
                             (person_id,)).fetchone()
    if home and home["owner_tree"] and not can_write_tree(username, home["owner_tree"]):
        return False, ("this record belongs to a tree you do not maintain — "
                       "take a copy instead of linking")
    db.conn().execute("INSERT OR IGNORE INTO person_tree(person_id,tree_id) VALUES(?,?)",
                      (person_id, tree_id))
    db.conn().commit()
    db.record_change(username, "person.link", person_id, {"tree_id": tree_id})
    return True, None


def copy_person(username, person_id, tree_id):
    """Take an independent copy into your tree: names and dates, NO media, no
    relations, no bond. Nothing you do to it touches the original, and nothing
    the original does touches you. This is the safe default."""
    if not can_write_tree(username, tree_id):
        return None, "you cannot add to that tree"
    if not can_read_person(username, person_id):
        return None, "no such person"
    c = db.conn()
    p = c.execute("SELECT * FROM person WHERE id=?", (person_id,)).fetchone()
    t = db.now()
    cur = c.execute(
        "INSERT INTO person(owner_tree,copied_from,copied_at,sex,sex_guessed,birth_text,"
        "birth_y,birth_m,birth_d,death_text,death_y,death_m,death_d,note,created_at,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (tree_id, person_id, t, p["sex"], p["sex_guessed"], p["birth_text"], p["birth_y"],
         p["birth_m"], p["birth_d"], p["death_text"], p["death_y"], p["death_m"],
         p["death_d"], p["note"], t, t))
    new_id = cur.lastrowid
    for n in c.execute("SELECT given,surname,kind,is_primary FROM name WHERE person_id=?",
                       (person_id,)):
        c.execute("INSERT INTO name(person_id,given,surname,kind,is_primary) VALUES(?,?,?,?,?)",
                  (new_id, n["given"], n["surname"], n["kind"], n["is_primary"]))
    c.execute("INSERT INTO person_tree(person_id,tree_id) VALUES(?,?)", (new_id, tree_id))
    c.commit()
    db.record_change(username, "person.copy", new_id, {"from": person_id, "tree_id": tree_id})
    return new_id, None


def unlink_person(username, person_id, tree_id, keep_copy=False):
    """Detach from one tree. Optionally leave an independent copy behind, so
    unlinking does not silently empty a branch someone had been relying on."""
    if not can_write_tree(username, tree_id):
        return None, "you cannot change that tree"
    c = db.conn()
    home = c.execute("SELECT owner_tree FROM person WHERE id=?", (person_id,)).fetchone()
    if home and home["owner_tree"] == tree_id:
        return None, "this is the record's home tree; delete it instead"
    new_id = None
    if keep_copy:
        new_id, err = copy_person(username, person_id, tree_id)
        if err:
            return None, err
    c.execute("DELETE FROM person_tree WHERE person_id=? AND tree_id=?", (person_id, tree_id))
    c.commit()
    db.record_change(username, "person.unlink", person_id,
                     {"tree_id": tree_id, "kept_copy": new_id})
    return {"copied_as": new_id}, None


# ------------------------------------------------------- divergence

FIELDS = [
    ("given",      "Имя"),
    ("surname",    "Фамилия"),
    ("sex",        "Пол"),
    ("birth_text", "Рождение"),
    ("death_text", "Смерть"),
]


def _snapshot(pid):
    c = db.conn()
    p = c.execute("SELECT sex,birth_text,death_text FROM person WHERE id=?", (pid,)).fetchone()
    if not p:
        return None
    n = c.execute("SELECT given,surname FROM name WHERE person_id=? "
                  "ORDER BY is_primary DESC,id LIMIT 1", (pid,)).fetchone()
    return {"given": (n["given"] if n else "") or "", "surname": (n["surname"] if n else "") or "",
            "sex": p["sex"] or "U", "birth_text": p["birth_text"] or "",
            "death_text": p["death_text"] or ""}


def divergence(username, pid):
    """Compare a copied record against the original it came from.

    Only possible while the source is STILL READABLE. If the other owner has
    since revoked access or closed the tree to linking, there is no indicator
    and no diff — showing one would turn the copy into a permanent read channel
    into a tree you were removed from.
    """
    c = db.conn()
    row = c.execute("SELECT copied_from, copied_at FROM person WHERE id=?", (pid,)).fetchone()
    if not row or not row["copied_from"]:
        return {"copied": False}
    src = row["copied_from"]
    if not c.execute("SELECT 1 FROM person WHERE id=?", (src,)).fetchone():
        return {"copied": True, "source_available": False, "reason": "deleted"}
    if not can_read_person(username, src):
        return {"copied": True, "source_available": False, "reason": "no_access"}
    home = c.execute("SELECT owner_tree FROM person WHERE id=?", (src,)).fetchone()["owner_tree"]
    if home:
        open_ = c.execute("SELECT open_to_linking FROM tree WHERE id=?", (home,)).fetchone()
        if open_ and not open_["open_to_linking"]:
            return {"copied": True, "source_available": False, "reason": "closed"}
    mine, theirs = _snapshot(pid), _snapshot(src)
    fields = [{"key": k, "label": lbl, "mine": mine[k], "theirs": theirs[k],
               "differs": mine[k] != theirs[k]} for k, lbl in FIELDS]
    return {"copied": True, "source_available": True, "source_id": src,
            "copied_at": row["copied_at"], "fields": fields,
            "diverged": sum(1 for f in fields if f["differs"])}


def adopt(username, pid, keys):
    """Take selected fields from the source into this copy. One direction only:
    you may pull into your own record, never push into someone else's."""
    if not can_write_person(username, pid):
        return None, "you cannot edit this record"
    d = divergence(username, pid)
    if not d.get("source_available"):
        return None, "the original is no longer available"
    take = {f["key"]: f["theirs"] for f in d["fields"] if f["key"] in keys}
    if not take:
        return {"applied": 0}, None
    from . import tools
    tools.update_person(username, pid,
                        given=take.get("given"), surname=take.get("surname"),
                        sex=take.get("sex"), birth=take.get("birth_text"),
                        death=take.get("death_text"))
    db.record_change(username, "person.adopt", pid,
                     {"from": d["source_id"], "fields": sorted(take)})
    return {"applied": len(take)}, None


# ------------------------------------------------------------ rate limits

def rate_ok(username, action, limit, window):
    """Generic sliding-window limit, backed by the change log so it survives a
    restart. Link requests need this: a blind approve/reject flow can still be
    hammered to probe for existence."""
    since = db.now() - window
    n = db.conn().execute(
        "SELECT COUNT(*) n FROM change WHERE actor=? AND kind=? AND at>=?",
        (username, action, since)).fetchone()["n"]
    return n < limit


LIMITS = {
    # action           (max, seconds)
    "person.link":     (60, 3600),     # 60 links an hour is generous for a human
    "person.copy":     (60, 3600),
    "link.request":    (20, 3600),     # the probe-able one: 20/h, 100/day
    "link.request.day": (100, 86400),
    "tree.create":     (10, 86400),
}


# ------------------------------------------------------------------- trees

def create_tree(username, name, key=None):
    c = db.conn()
    key = key or ("t" + secrets.token_hex(6))
    nxt = c.execute("SELECT COALESCE(MAX(sort),0)+1 s FROM tree").fetchone()["s"]
    cur = c.execute(
        "INSERT INTO tree(key,name,sort,owner,open_to_linking) VALUES(?,?,?,?,?)",
        (key, name, nxt, username, 1 if get_setting("default_open_to_linking") else 0))
    tid = cur.lastrowid
    c.execute("INSERT INTO tree_access(tree_id,username,role) VALUES(?,?,'owner')", (tid, username))
    c.commit()
    db.record_change(username, "tree.create", tid, {"name": name})
    return tid


def grant(tree_id, username, role="editor"):
    db.conn().execute(
        "INSERT INTO tree_access(tree_id,username,role) VALUES(?,?,?) "
        "ON CONFLICT(tree_id,username) DO UPDATE SET role=excluded.role",
        (tree_id, username, role))
    db.conn().commit()


def revoke(tree_id, username):
    db.conn().execute("DELETE FROM tree_access WHERE tree_id=? AND username=?",
                      (tree_id, username))
    db.conn().commit()


def update_tree(username, tree_id, b):
    """The owner's change to a tree: name, open_to_linking, archived, whichever
    `b` names. The web's PATCH and the views' tree actions (hmtree#137) both
    call this, so the two cannot disagree on what a change may touch. The
    caller has checked owns_tree."""
    c = db.conn()
    if "name" in b and (b["name"] or "").strip():
        c.execute("UPDATE tree SET name=? WHERE id=?", (b["name"].strip(), tree_id))
    if "open_to_linking" in b:
        c.execute("UPDATE tree SET open_to_linking=? WHERE id=?",
                  (1 if b["open_to_linking"] else 0, tree_id))
    if "archived" in b:
        c.execute("UPDATE tree SET archived=? WHERE id=?",
                  (1 if b["archived"] else 0, tree_id))
    c.commit()
    db.record_change(username, "tree.update", tree_id, b)


def trees_for(username):
    c = db.conn()
    ids = readable_tree_ids(username)
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [dict(r) for r in c.execute(
        f"SELECT t.id,t.key,t.name,t.sort,t.owner,t.open_to_linking,t.archived, "
        f" (SELECT COUNT(*) FROM person_tree pt WHERE pt.tree_id=t.id) AS people, "
        f" (SELECT role FROM tree_access ta WHERE ta.tree_id=t.id AND ta.username=?) AS my_role "
        f"FROM tree t WHERE t.id IN ({q}) ORDER BY t.archived,t.sort,t.id", (username, *ids))]


# ----------------------------------------------------------------- invites

def make_invite(tree_id, by, role="editor", ttl=14 * 24 * 3600):
    tok = secrets.token_urlsafe(24)
    db.conn().execute(
        "INSERT INTO invite(token,tree_id,role,created_by,created_at,expires_at) "
        "VALUES(?,?,?,?,?,?)", (tok, tree_id, role, by, db.now(), db.now() + ttl))
    db.conn().commit()
    return tok


def accept_invite(token, username):
    c = db.conn()
    r = c.execute("SELECT * FROM invite WHERE token=?", (token,)).fetchone()
    if not r:
        return None, "invalid invite"
    if r["used_by"]:
        return None, "this invite has already been used"
    if r["expires_at"] < db.now():
        return None, "this invite has expired"
    grant(r["tree_id"], username, r["role"])
    c.execute("UPDATE invite SET used_by=?, used_at=? WHERE token=?",
              (username, db.now(), token))
    c.commit()
    db.record_change(username, "invite.accept", r["tree_id"], {"by": r["created_by"]})
    return r["tree_id"], None
