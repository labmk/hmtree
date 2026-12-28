"""The carried copy on the wire (hmkit contract/spec.md §16, contract 1.29, `union` 1.30;
hmkit blocks/sync.md; docs/architecture.md, "Interfaces").

The revision log is OBSERVED, not bumped, as hmtrip's. A walk's first page
renders every item the person may see with the detail functions of views.py
and gives the next revision to each one whose rendering changed, and a
tombstone to each one the person held that is gone (`revoked` when the person
or tree still exists). hmtree writes from the web's private API, the chat's
tool calls, the importers, merges and the views API, and adding a child
changes the parent's item too: a bump in every write path misses one sooner or
later, and a missed bump is an offline copy that is silently wrong. One
rendering point cannot miss one.

A family (`union`, 1.30) is carried as an item of its own, without files. A
person's item names its families, place and links, so its revision moves when
any of them change, by the same rendering comparison: no bump to add.

Rows are per person, `(username, uri)`: a tree granted or taken away arrives
item by item in a `since` walk (new items, `revoked` tombstones), and `scope`
only has to cover the account and its role.

The resources are the module reads at their exact paths (hmtree#139,
hmobile#165): the canvas, map and timeline of each tree and of All, and the
web's person card and the tree list, serialized by `json_bytes`, the function the routes answer
with, so a hash is of the bytes the route serves.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time

from . import access, db, mount, reads, views

APP = mount.NAME
KINDS = ["person", "tree", "union"]
LIMIT, MAX_LIMIT = 200, 500
TOMBSTONE_DAYS = 90
OP_DAYS = 30
JSON = "application/json"


def declaration() -> dict:
    # 1.33 `stage` (stage.py): where a phone puts a photo before `add_media` names it.
    return {"sync": {"url": "api/hm/sync", "kinds": KINDS, "stage": "api/hm/stage"}}


def json_bytes(obj) -> bytes:
    """What a module read answers, byte for byte. FastAPI's own JSONResponse
    rendering, written out so the walk can hash the same bytes."""
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


# --- the counter -------------------------------------------------------------
def _meta(con, key: str) -> int:
    row = con.execute("SELECT value FROM app_meta WHERE key=?", (key,)).fetchone()
    return int(row[0]) if row else 0


def _set_meta(con, key: str, value: int) -> None:
    con.execute("INSERT INTO app_meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def counter(con) -> int:
    return _meta(con, "sync_rev")


def floor(con) -> int:
    return _meta(con, "sync_floor")


def _next(con) -> int:
    n = counter(con) + 1
    _set_meta(con, "sync_rev", n)
    return n


# --- rendering ---------------------------------------------------------------
_hashes: dict[tuple[str, int, int], str] = {}


def _file_sha(path: str) -> str:
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in _hashes:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _hashes[key] = h.hexdigest()
    return _hashes[key]


def _json_res(path: str, obj) -> dict:
    b = json_bytes(obj)
    return {"path": path, "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b),
            "mime": JSON, "optional": False}


def _exports(files) -> list[dict]:
    """The tree's GEDCOM files at the routes the Trees screen saves from
    (views.gedcom_files, the bytes main.py's export routes serve), so an
    export works with no connection (docs/user.md, "Offline"). The only
    clock in them is the header's DATE, a UTC day, so a walk across midnight
    misses them once and the next walk takes them. GEDZIP and the ZIP backup
    hold the media originals, which a device may leave behind (§16), so they
    are not carried. The item's `gedcom`/`gedcom7` fields describe the same
    files (hmtree#153)."""
    return [{"path": path, "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b),
             "mime": views.GEDCOM, "optional": False} for _, path, _, b in files]


def _media(pid: int, primary: str | None) -> list[dict]:
    """The person's files: the card's photo is the portrait and required; the
    rest are originals, which a device may leave behind (§16)."""
    out = []
    for r in db.conn().execute("SELECT id, mime FROM media WHERE person_id=? ORDER BY id", (pid,)):
        f = os.path.join(reads.MEDIA_DIR, str(r["id"]))
        if not os.path.isfile(f):
            continue
        path = f"api/media/{r['id']}"
        out.append({"path": path, "sha256": _file_sha(f), "bytes": os.path.getsize(f),
                    "mime": r["mime"], "optional": path != primary})
    return out


def _person(user: str, pid: int, visible) -> tuple[dict, list] | None:
    it = views.item(user, pid)
    if it is None:
        return None
    card = reads.person(user, pid, visible)
    res = [_json_res(f"api/person/{pid}", card)] if card is not None else []
    return it, res + _media(pid, it.get("photo"))


def _union(user: str, uid: int) -> tuple[dict, list] | None:
    """A family: its item only, no resources (its card is the partners')."""
    it = views.union_item(user, uid)
    return (it, []) if it is not None else None


def _all_reads(user: str) -> list[dict]:
    """The All tab's reads, carried by every live tree."""
    return [_json_res("api/graph", reads.graph(user, 0)), _json_res("api/map", reads.map_points(user, 0)),
            _json_res("api/timeline", reads.timeline(user, 0))]


def _listing(user: str) -> dict:
    """The tree switcher's read, carried by every tree, archived included."""
    return _json_res("api/trees", access.trees_for(user))


def _tree(user: str, tid: int, every: list[dict] | None = None,
          listing: dict | None = None) -> tuple[dict, list] | None:
    files = views.gedcom_files(tid)
    it = views.tree_item(user, tid, files)
    if it is None:
        return None
    res = [_json_res(f"api/graph?tree={tid}", reads.graph(user, tid)),
           _json_res(f"api/map?tree={tid}", reads.map_points(user, tid)),
           _json_res(f"api/timeline?tree={tid}", reads.timeline(user, tid)),
           listing or _listing(user), *_exports(files)]
    if not it["archived"]:
        res += _all_reads(user) if every is None else every
    return it, res


def _person_ids(visible) -> list[int]:
    if visible is None:
        return [r["id"] for r in db.conn().execute("SELECT id FROM person ORDER BY id")]
    return sorted(visible)


def render_all(user: str) -> dict[str, tuple[dict, list]]:
    """Every carried item the person may see: uri -> (item, resources)."""
    out: dict[str, tuple[dict, list]] = {}
    visible = access.visible_person_ids(user)
    for pid in _person_ids(visible):
        seen = _person(user, pid, visible)
        if seen is not None:
            out[f"hm://{APP}/person/{pid}"] = seen
    for uid in views.union_ids(user):
        seen = _union(user, uid)
        if seen is not None:
            out[f"hm://{APP}/union/{uid}"] = seen
    trees = access.trees_for(user)
    every = _all_reads(user) if any(not t["archived"] for t in trees) else []
    listing = _listing(user)
    for t in trees:
        seen = _tree(user, t["id"], every, listing)
        if seen is not None:
            out[f"hm://{APP}/tree/{t['id']}"] = seen
    return out


def _parse(uri: str) -> tuple[str, int | None]:
    kind, _, id_ = uri.removeprefix(f"hm://{APP}/").partition("/")
    return kind, int(id_) if id_.isdigit() else None


def render(user: str, uri: str) -> tuple[dict, list] | None:
    """One item as the walk renders it, or None when the person may not see it."""
    kind, id_ = _parse(uri)
    if id_ is None:
        return None
    if kind == "person":
        return _person(user, id_, access.visible_person_ids(user))
    if kind == "tree":
        return _tree(user, id_)
    if kind == "union":
        return _union(user, id_)
    return None


def _revoked(uri: str) -> bool:
    """Gone for this person but still there: someone else may see it."""
    kind, id_ = _parse(uri)
    table = {"person": "person", "tree": "tree", "union": "union_"}.get(kind)
    return bool(table and id_ is not None and db.conn().execute(
        f"SELECT 1 FROM {table} WHERE id=?", (id_,)).fetchone())


# --- the log -------------------------------------------------------------------
def _digest(item: dict, resources: list) -> tuple[str, str]:
    body = json.dumps({"item": item, "resources": resources}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest(), body


def _observe(con, user: str, uri: str, seen, revoked: bool) -> int | None:
    """Write one item's row if it changed; its rev. Inside the caller's transaction."""
    row = con.execute("SELECT rev, digest, deleted FROM sync_items WHERE username=? AND uri=?",
                      (user, uri)).fetchone()
    if seen is None:
        if row is None:
            return None
        if row["deleted"]:
            return row["rev"]
        rev = _next(con)
        con.execute("UPDATE sync_items SET rev=?, digest=NULL, body=NULL, deleted=1, reason=?, "
                    "at=? WHERE username=? AND uri=?",
                    (rev, "revoked" if revoked else None, int(time.time()), user, uri))
        return rev
    digest, body = _digest(*seen)
    if row is not None and not row["deleted"] and row["digest"] == digest:
        return row["rev"]
    rev = _next(con)
    con.execute("INSERT INTO sync_items(username, uri, rev, digest, body, deleted, reason, at) "
                "VALUES(?, ?, ?, ?, ?, 0, NULL, ?) ON CONFLICT(username, uri) DO UPDATE SET "
                "rev=excluded.rev, digest=excluded.digest, body=excluded.body, deleted=0, "
                "reason=NULL, at=excluded.at", (user, uri, rev, digest, body, int(time.time())))
    return rev


def _prune(con) -> None:
    cut = int(time.time()) - TOMBSTONE_DAYS * 86400
    top = con.execute("SELECT max(rev) FROM sync_items WHERE deleted=1 AND at < ?", (cut,)).fetchone()[0]
    if top is not None:
        con.execute("DELETE FROM sync_items WHERE deleted=1 AND at < ?", (cut,))
        _set_meta(con, "sync_floor", max(floor(con), top))
    con.execute("DELETE FROM sync_ops WHERE at < ?", (int(time.time()) - OP_DAYS * 86400,))


def _immediate(con, fn):
    """Run `fn` in one immediate transaction, so two walkers never take one
    revision twice. The renderers read only; anything they left open is
    committed first, because BEGIN inside a transaction is an error."""
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        out = fn()
        con.commit()
        return out
    except BaseException:
        con.rollback()
        raise


def reconcile(user: str) -> None:
    """Bring the person's rows up to what they may see now."""
    con = db.conn()
    seen = render_all(user)

    def write():
        held = {r[0] for r in con.execute(
            "SELECT uri FROM sync_items WHERE username=? AND deleted=0", (user,))}
        for uri, it in seen.items():
            _observe(con, user, uri, it, False)
        for uri in held - set(seen):
            _observe(con, user, uri, None, _revoked(uri))
        _prune(con)
    _immediate(con, write)


def observe(user: str, uri: str) -> tuple[int | None, tuple | None]:
    """(rev, (item, resources) or None) for one item, its row brought up to date."""
    con = db.conn()
    seen = render(user, uri)
    revoked = seen is None and _revoked(uri)
    return _immediate(con, lambda: _observe(con, user, uri, seen, revoked)), seen


def tombstone(user: str, uri: str) -> dict | None:
    row = db.conn().execute("SELECT rev, deleted, reason FROM sync_items WHERE username=? AND uri=?",
                            (user, uri)).fetchone()
    return _change(uri, row["rev"], None, row["reason"]) if row is not None and row["deleted"] else None


def forget(con, user: str) -> None:
    """An erased account's rows (gdpr.erase): nothing of its copy outlives it."""
    con.execute("DELETE FROM sync_items WHERE username=?", (user,))
    con.execute("DELETE FROM sync_ops WHERE username=?", (user,))


def scope(user: str) -> str:
    """The account and its role: what a person may see changes per tree, and
    that arrives item by item (module docstring)."""
    role = "admin" if access.is_admin(user) else "user"
    return hashlib.sha256(f"hmtree-sync/1:{user}:{role}".encode()).hexdigest()[:24]


def _change(uri: str, rev: int, body: str | None, reason: str | None) -> dict:
    if body is None:
        out = {"uri": uri, "rev": rev, "deleted": True}
        if reason:
            out["reason"] = reason
        return out
    data = json.loads(body)
    return {"uri": uri, "rev": rev, "item": data["item"], "resources": data["resources"]}


def _cursor(**c) -> str:
    return base64.urlsafe_b64encode(json.dumps(c, separators=(",", ":")).encode()).decode().rstrip("=")


def _uncursor(s: str) -> dict | None:
    try:
        c = json.loads(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))
    except (ValueError, TypeError):
        return None
    ok = (isinstance(c, dict) and set(c) == {"p", "a", "s", "r", "u"}
          and all(isinstance(c[k], int) and not isinstance(c[k], bool) for k in ("a", "r"))
          and isinstance(c["p"], str) and isinstance(c["u"], str)
          and (c["s"] is None or isinstance(c["s"], int) and not isinstance(c["s"], bool)))
    return c if ok else None


def walk(user: str, since: str | None, after: str | None, limit: str | None) -> tuple[int, dict]:
    """(status, body) of `GET api/hm/sync` (§16)."""
    con = db.conn()
    if limit is None:
        n = LIMIT
    elif limit.isdigit() and 1 <= int(limit) <= MAX_LIMIT:
        n = int(limit)
    else:
        return 400, {"error": f"malformed limit: 1 to {MAX_LIMIT}"}
    if since is not None and not since.isdigit():
        return 400, {"error": "malformed since"}
    s = int(since) if since is not None else None
    if after is not None:
        c = _uncursor(after)
        if c is None or c["p"] != user or (since is not None and c["s"] != s):
            return 400, {"error": "malformed after"}
        as_of, s, key = c["a"], c["s"], (c["r"], c["u"])
        # `as_of < sync_lifted`: a walk begun in the database a restore replaced.
        if as_of > counter(con) or as_of < _meta(con, "sync_lifted") \
                or (s is not None and s < floor(con)):
            return 410, {"error": "this walk's revisions are no longer kept; walk a snapshot"}
    else:
        if s is not None and (s > counter(con) or s < floor(con)):
            return 410, {"error": "since is not a revision this app keeps; walk a snapshot"}
        reconcile(user)
        as_of, key = counter(con), (-1, "")
    sql = ("SELECT uri, rev, body, reason FROM sync_items WHERE username=? AND rev <= ? "
           "AND (rev > ? OR (rev = ? AND uri > ?)) ")
    args: list = [user, as_of, key[0], key[0], key[1]]
    if s is None:
        sql += "AND deleted=0 "
    else:
        sql += "AND rev > ? "
        args.append(s)
    rows = con.execute(sql + "ORDER BY rev, uri LIMIT ?", (*args, n + 1)).fetchall()
    more = len(rows) > n
    rows = rows[:n]
    nxt = _cursor(p=user, a=as_of, s=s, r=rows[-1]["rev"], u=rows[-1]["uri"]) if more else None
    return 200, {"as_of": as_of, "scope": scope(user), "next": nxt,
                 "changes": [_change(r["uri"], r["rev"], r["body"], r["reason"]) for r in rows]}


# --- the outbox's operations -------------------------------------------------
def op_get(user: str, op_id: str):
    return db.conn().execute("SELECT * FROM sync_ops WHERE username=? AND op_id=?",
                             (user, op_id)).fetchone()


def op_put(user: str, op_id: str, request_sha: str, status: int, headers: dict, body: bytes) -> None:
    c = db.conn()
    c.execute("INSERT OR IGNORE INTO sync_ops(username, op_id, request_sha, status, headers, body, at) "
              "VALUES(?, ?, ?, ?, ?, ?, ?)",
              (user, op_id, request_sha, status, json.dumps(headers), body, int(time.time())))
    c.commit()
