"""Staged files, hmkit contract/spec.md §16 "Staged files" (contract 1.33).

A phone's outbox cannot replay the web's multipart upload, and a lost reply on
a plain upload leaves it guessing whether the photo landed (hmtree#139). So a
file reaches a person in two steps, each repeatable on its own: the client puts
the bytes under a UUID it chose (`put`), then the `add_media` action names that
UUID in a `file` input (`take`, then `mark` in the action's own write). A
repeat of the PUT with the same bytes is the same stage; other bytes under that
UUID are 409.

A stage is the person's: (username, id) is the key, so two people staging the
same UUID hold two stages and one never sees the other's. The bytes wait under
`<media>/../.stages/` until the action moves them into the media store; the row
then stays, `attached` naming the person, so a client asking after a lost reply
learns where its file went. An unattached stage is kept `DAYS` from its last
PUT and swept before the next one. hmtrip's app/stage.py is the same shape.
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone

from . import db, reads

DAYS = 7
# The web's own upload has no limit of its own; a stage needs one so a client
# learns it up front (`max_bytes` on the `file` input). A phone's video fits.
MAX_BYTES = 512 * 1024 * 1024
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def folder() -> str:
    # Beside the media store, on the same volume, so attaching is a rename.
    return os.path.join(os.path.dirname(reads.MEDIA_DIR.rstrip("/")) or ".", ".stages")


def _iso(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _object(row) -> dict:
    return {"id": row["id"], "sha256": row["sha256"], "bytes": row["bytes"], "mime": row["mime"],
            "name": row["name"], "expires": _iso(row["expires"]), "attached": row["attached"]}


def _expired(row, now: float | None = None) -> bool:
    return row["attached"] is None and row["expires"] <= (now or time.time())


def _row(user: str, uid: str):
    return db.conn().execute("SELECT * FROM sync_stages WHERE username=? AND id=?",
                             (user, uid)).fetchone()


def _drop(row) -> None:
    db.conn().execute("DELETE FROM sync_stages WHERE username=? AND id=?", (row["username"], row["id"]))
    if row["path"]:
        try:
            os.unlink(row["path"])
        except FileNotFoundError:
            pass


def sweep() -> int:
    """Forget every expired unattached stage and its bytes. Run before a PUT,
    so retention needs no timer of its own."""
    c = db.conn()
    gone = c.execute("SELECT * FROM sync_stages WHERE attached IS NULL AND expires<=?",
                     (int(time.time()),)).fetchall()
    for row in gone:
        _drop(row)
    c.commit()
    return len(gone)


def put(user: str, uid: str, src: str, sha: str | None, mime: str, name: str) -> tuple[int, dict]:
    """PUT <stage>/<uuid>: 201 stored, 200 the same bytes again, 409 other bytes.
    `src` is the received upload on disk; it is moved, never read into memory
    in full (a video)."""
    import hashlib

    uid = uid.lower()
    if not UUID.match(uid):
        return 400, {"error": "not a UUID"}
    h, size = hashlib.sha256(), 0
    with open(src, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
    if sha is None or not HEX64.match(sha) or sha != h.hexdigest():
        return 400, {"error": "sha256: required, lowercase hex of the bytes"}
    sweep()
    c, now = db.conn(), int(time.time())
    have = _row(user, uid)
    if have is not None:
        if have["sha256"] != sha:
            return 409, {"error": "that UUID holds other bytes", "stage": _object(have)}
        if have["attached"] is None:
            # Kept from the last PUT (spec §16 Retention).
            c.execute("UPDATE sync_stages SET expires=? WHERE username=? AND id=?",
                      (now + DAYS * 86400, user, uid))
            c.commit()
            have = _row(user, uid)
        return 200, _object(have)
    os.makedirs(folder(), exist_ok=True)
    path = os.path.join(folder(), f"{hashlib.sha256(user.encode()).hexdigest()[:16]}-{uid}")
    os.replace(src, path)
    c.execute("INSERT INTO sync_stages(username, id, sha256, bytes, mime, name, path, expires, at) "
              "VALUES(?,?,?,?,?,?,?,?,?)",
              (user, uid, sha, size, mime, name, path, now + DAYS * 86400, now))
    c.commit()
    return 201, _object(_row(user, uid))


def get(user: str, uid: str) -> tuple[int, dict]:
    row = _row(user, uid.lower())
    if row is None:
        return 404, {"error": "no such stage"}
    if _expired(row):
        return 410, {"error": "the stage expired"}
    return 200, _object(row)


def delete(user: str, uid: str) -> tuple[int, dict | None]:
    """204 removed or already gone; 409 attached (only an action on the person removes it)."""
    row = _row(user, uid.lower())
    if row is None:
        return 204, None
    if row["attached"] is not None:
        return 409, {"error": "already attached", "stage": _object(row)}
    _drop(row)
    db.conn().commit()
    return 204, None


def _accepts(mime: str, accepts: list[str] | None) -> bool:
    return accepts is None or any(
        a == mime or (a.endswith("/*") and mime.startswith(a[:-1])) for a in accepts)


def take(user: str, ids, accepts: list[str] | None, max_bytes: int | None) -> tuple[int, dict | None, list]:
    """Check every stage a `file` input names (spec §13), before anything is
    written: (200, None, rows), or the refusal for the first bad one. A refusal
    leaves every stage as it was, so the draft and its files stay the client's."""
    rows = []
    for x in ids:
        row = _row(user, x.lower()) if isinstance(x, str) and UUID.match(x.lower()) else None
        if row is None:
            return 400, {"error": "unknown stage", "stage": x}, []
        if not _accepts(row["mime"], accepts):
            return 400, {"error": f"{row['mime']} is not accepted here", "stage": x}, []
        if max_bytes is not None and row["bytes"] > max_bytes:
            return 400, {"error": "over max_bytes", "stage": x}, []
        if _expired(row):
            return 410, {"error": "the stage expired", "stage": x}, []
        if row["attached"] is not None:
            return 409, {"error": "already attached by another operation", "stage": x}, []
        if any(r["id"] == row["id"] for r in rows):
            return 400, {"error": "the same stage twice", "stage": x}, []
        rows.append(row)
    return 200, None, rows


def mark(row, uri: str) -> None:
    """The stage went into `uri`. Caller commits, with the action's own write."""
    db.conn().execute("UPDATE sync_stages SET attached=?, path=NULL WHERE username=? AND id=?",
                      (uri, row["username"], row["id"]))
