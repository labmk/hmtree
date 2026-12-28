# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Snapshots for HMC (`admin.backup`, contract §8): a WAL-safe zip HMC asks for, kept for a while.

**All durable state lives in exactly two directories**, which is what makes an
external backup a one-line job:

    /config   language files dropped in by the operator or the translations menu node
    /data     hmtree.sqlite (+ -wal, -shm), media/, inbox/, logs/, backups/

Nothing of value lives in the image. Restoring is: put those two directories
back and start the container.

**The one thing you must not do is copy hmtree.sqlite while it is open.** The
database runs in WAL mode, so the file on disk is only half the story — recent
commits are in the -wal sidecar, and a plain `cp` during a write yields a
database that opens fine and is missing or corrupting the last transactions.
That failure is silent, which is the worst kind. So the snapshot goes through
SQLite's own online backup API, which takes a consistent copy of a live
database while writers continue.

Retention is count-based rather than age-based on purpose: "keep the last 14"
has a predictable disk footprint, whereas "keep 14 days" quietly keeps nothing
if the timer stopped a month ago — and the moment you need a restore is
exactly when you find out.

**EVERY BACKUP IS FULL. There is no incremental mode and there will not be
one.** Deduplicating media across snapshots means content-addressed chunking,
a chunk index, garbage collection, and a restore path that fails in ways that
only show up when you need it — that is a backup product, not a feature of a
family tree. Tools that already do it well (restic, borg, kopia) point at
`/data` and `/config` and do it better than this ever would.

The consequence is honest and worth stating: with a lot of media, N snapshots
cost roughly N times the media. That is why the zip HMC asks for leaves the
media out (`snapshot`): HMC's own backup reads `data` directly right after.

**There is no schedule, no restore and no download here** (hmtree#163). HMC owns
the schedule and the history, and restores by putting the two directories back
before the first start; the app's own copies of those were a second owner.
"""
import json
import os
import re
import sqlite3
import threading
import time
import zipfile

from . import db, mount

BACKUP_DIR = os.environ.get("HMTREE_BACKUP_DIR", "/data/backups")
# Snapshots kept. SHORT, because the history is zerobyte's retention (contract §8: the default
# is 3) and two retention policies over one set of files is one too many to reason about.
KEEP = max(1, int(os.environ.get("HMTREE_BACKUP_KEEP", "3")))


def keep():
    return KEEP


# The `-N` suffix is the same-second collision name below. The pattern used to
# stop at the seconds, so a `-2` backup was written, never listed, never
# pruned and never downloadable: a file only `ls` could find.
NAME_RE = re.compile(r"^hmtree-\d{8}-\d{6}(-\d+)?\.zip$")

# Who asked, per contract §8: the contract's list is closed. A backup from before
# 2.12.0 has no trigger and reads as `admin`.
TRIGGERS = ("hmc", "admin", "cli", "migration")

# ONE SNAPSHOT AT A TIME. HMC's nightly call, the button and the CLI can meet;
# the second gets a 409 (contract §8) instead of a zip written beside a zip.
_running = threading.Lock()


class Busy(Exception):
    """Another snapshot is being written."""


def _snapshot_db(dest):
    """A consistent copy of a live WAL database. Never `cp` this file."""
    src = sqlite3.connect(db.DB_PATH)
    try:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
        finally:
            out.close()
    finally:
        src.close()


def _counts(db_file):
    """Row counts, for the manifest and for a person to check a restore against.

    An import that says "done" without saying what arrived is indistinguishable
    from one that silently dropped half the tree.
    """
    out = {}
    try:
        con = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    except sqlite3.Error:
        return out
    try:
        for (name,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"):
            try:
                out[name] = con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            except sqlite3.Error:
                continue
    finally:
        con.close()
    return out


def _fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def create(actor="system", media=True, version="", trigger="admin"):
    if trigger not in TRIGGERS:
        raise ValueError(f"unknown trigger {trigger!r}")
    if not _running.acquire(blocking=False):
        raise Busy("a snapshot is already being written")
    try:
        return _create(actor, media, version, trigger)
    finally:
        _running.release()


def snapshot(trigger, actor, version=""):
    """What `admin.backup` POST and the CLI do (contract §8): the database
    through the online backup API plus the small config tree, **not the
    media**. Under HMC zerobyte reads `data` directly right after this
    returns, so media in the zip is every photograph backed up twice."""
    return create(actor, media=False, version=version, trigger=trigger)


def _create(actor, media, version, trigger):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    # A SECOND BACKUP IN THE SAME SECOND MUST NOT REPLACE THE FIRST.
    #
    # The name was the timestamp alone, so two backups taken inside one second
    # - the nightly job and somebody pressing the button, or an index-only one
    # taken beside a full one - resolved to the same path and the second
    # SILENTLY OVERWROTE the first. A backup that destroys another backup is
    # the worst possible shape for this bug, and nothing said anything: the
    # count in the list simply did not go up.
    #
    # Found by a drill that took two backups in a row and got the second one
    # back both times. Same collision
    # as the ChatOps session name in 2026-08-29, one field narrower.
    # NEVER REUSE A FREED SUFFIX. Retention can delete `-2` while `-3` stays;
    # a new `-2` would then sort as the oldest of its second and be pruned the
    # moment it was written. The next suffix is one past the highest present.
    path = os.path.join(BACKUP_DIR, f"hmtree-{stamp}.zip")
    taken = [int(m.group(1) or 1) for m in
             (re.match(rf"^hmtree-{stamp}(?:-(\d+))?\.zip$", n)
              for n in os.listdir(BACKUP_DIR)) if m]
    if taken:
        path = os.path.join(BACKUP_DIR, f"hmtree-{stamp}-{max(taken) + 1}.zip")
    tmp_db = os.path.join(BACKUP_DIR, f".snapshot-{stamp}.sqlite")
    # WRITTEN UNDER A TEMPORARY NAME, FSYNCED, RENAMED (contract §8). HMC
    # starts zerobyte on our 201, and a listing must never show a zip that is
    # still being written: either one would record a half file as a backup.
    # The dot prefix keeps it out of NAME_RE until the rename.
    tmp_zip = os.path.join(BACKUP_DIR, f".writing-{os.path.basename(path)}")
    started = time.time()
    files = 0

    try:
        _snapshot_db(tmp_db)
        with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(tmp_db, "data/hmtree.sqlite")
            files += 1
            # MEDIA IS IN BY DEFAULT and leaving it out is the deliberate
            # act. A backup without the photographs is not a copy of the
            # tree - it is a copy of the INDEX to a tree whose pictures are
            # gone, and whoever needs it will not find that out until the day
            # they need it. `media=False` is right for moving a deployment to
            # a box that already has its storage, or for testing an upgrade:
            # cases where somebody has decided.
            trees = [("config", os.environ.get("HMTREE_I18N_DIR", "/config/i18n"))]
            if media:
                trees = [("data/media", os.environ.get("HMTREE_MEDIA_DIR", "/data/media")),
                         ("data/inbox", os.environ.get("HMTREE_INBOX_DIR", "/data/inbox"))] + trees
            for label, root in trees:
                if not os.path.isdir(root):
                    continue
                for base, _dirs, names in os.walk(root):
                    for n in names:
                        full = os.path.join(base, n)
                        rel = os.path.relpath(full, root)
                        try:
                            z.write(full, f"{label}/{rel}")
                            files += 1
                        except OSError:
                            pass
            # Backups do not include earlier backups, and logs are noise in a
            # restore — they are excluded rather than forgotten.
            # A MACHINE-READABLE MANIFEST BESIDE THE PROSE ONE. The prose is
            # what a person reads a year later; prose cannot be CHECKED, and
            # an import has to refuse a newer backup or one from another app
            # before it writes anything.
            z.writestr(MANIFEST_JSON, json.dumps({
                "app": mount.NAME,
                "version": version,
                "taken_at": stamp,
                "media": media,
                "trigger": trigger,
                "counts": _counts(tmp_db),
                "excludes": (["previous backups", "log files"]
                             + ([] if media else ["the photographs themselves"])),
            }, indent=2))
            z.writestr("MANIFEST.txt",
                       f"hmtree backup\ncreated: {stamp} UTC\nby: {actor}\n"
                       f"files: {files}\n\n"
                       "Restore: stop the app, replace /data and /config with the\n"
                       "contents of this archive, start it again. The database is a\n"
                       "consistent online snapshot, not a file copy.\n\n"
                       "Not included: previous backups, log files.\n")
        with open(tmp_zip, "rb") as fh:
            os.fsync(fh.fileno())
        os.replace(tmp_zip, path)
        _fsync_dir(BACKUP_DIR)
    finally:
        for leftover in (tmp_db, tmp_zip):
            try:
                os.remove(leftover)
            except OSError:
                pass

    size = os.path.getsize(path)
    removed = prune()
    db.record_change(actor, "backup.create", None,
                     {"file": os.path.basename(path), "bytes": size,
                      "files": files, "pruned": removed, "trigger": trigger})
    return {"name": os.path.basename(path), "size": size, "files": files,
            "created": int(os.path.getmtime(path)), "trigger": trigger,
            "seconds": round(time.time() - started, 2), "pruned": removed}


def _trigger_of(path):
    try:
        with zipfile.ZipFile(path) as z:
            t = manifest_of(z).get("trigger")
    except (OSError, zipfile.BadZipFile):
        return "admin"
    return t if t in TRIGGERS else "admin"


def listing():
    if not os.path.isdir(BACKUP_DIR):
        return []
    out = []
    for n in os.listdir(BACKUP_DIR):
        if not NAME_RE.match(n):
            continue
        p = os.path.join(BACKUP_DIR, n)
        try:
            st = os.stat(p)
            out.append({"name": n, "size": st.st_size,
                        "created": int(st.st_mtime), "_ns": st.st_mtime_ns,
                        "trigger": _trigger_of(p)})
        except OSError:
            pass
    # Newest first by time, then name: `-10` sorts before `-9` as text.
    out.sort(key=lambda x: (x["_ns"], len(x["name"]), x["name"]), reverse=True)
    for b in out:
        del b["_ns"]
    return out


def prune():
    """Keep the newest `keep()`, delete the rest. Returns how many went.

    A `migration` snapshot is outside the count (contract §8): it is the
    rollback for one upgrade, and the next routine snapshot must not be what
    deletes it."""
    got = [b for b in listing() if b["trigger"] != "migration"]
    removed = 0
    for b in got[keep():]:
        try:
            os.remove(os.path.join(BACKUP_DIR, b["name"]))
            removed += 1
        except OSError:
            pass
    return removed


def path_of(name):
    """Resolve a backup by name, refusing anything that is not one.

    The name comes from a URL, so it is attacker-controlled: matching it
    against the generated-name pattern is what stops `../../etc/passwd`.
    """
    if not NAME_RE.match(name or ""):
        return None
    p = os.path.join(BACKUP_DIR, name)
    return p if os.path.isfile(p) else None



# --- the manifest ------------------------------------------------------------
#
# Every zip carries a machine-readable manifest (written by `_create`); `listing()` reads the
# trigger from it. Restoring one is HMC's: it puts the directories back (hmtree#163).

MANIFEST_JSON = "manifest.json"


def manifest_of(zf) -> dict:
    """The machine-readable manifest, or {} for a backup taken before 1.5.0.

    The prose `MANIFEST.txt` stays - it is what a person reads a year later -
    but prose cannot be checked, and an import has to refuse a newer export
    and an export from another app BEFORE it writes anything.
    """
    try:
        with zf.open(MANIFEST_JSON) as fh:
            return json.loads(fh.read().decode())
    except (KeyError, ValueError):
        return {}


# --- the standalone entry (contract §8) --------------------------------------
#
# `python -m backend.backup snapshot` does exactly what `admin.backup` POST
# does, with trigger `cli`. Standalone, a systemd timer or cron line runs it
# BEFORE the operator's own backup (docs/operations.md, "Backup and restore"); the app ships no
# scheduler for it.

def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if argv != ["snapshot"]:
        print("usage: python -m backend.backup snapshot", file=sys.stderr)
        return 2
    # A snapshot of a database the app never created is an empty zip that
    # reads as a backup. Say where it looked instead.
    if not os.path.isfile(db.DB_PATH):
        print(f"no database at {db.DB_PATH}; is HMTREE_DB set?", file=sys.stderr)
        return 1
    from . import obs
    try:
        r = snapshot("cli", "cli", obs.VERSION)
    except Busy as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"id": r["name"], "created": r["created"],
                      "bytes": r["size"], "trigger": r["trigger"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
