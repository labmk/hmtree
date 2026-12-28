# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Access and erasure — GDPR Articles 15, 20 and 17.

A genealogy app makes these awkward in a way most apps do not, and the
awkwardness has to be faced rather than papered over.

**Whose data is it?** A family tree is overwhelmingly personal data about
OTHER people — parents, grandparents, cousins, some living, some not. When a
family member asks to erase their data, they are entitled to erasure of
*theirs*: their preferences, their tree access, their messages. Their HMC
account is HMC's and is not touched here. They are not thereby entitled to delete their
grandmother's birth date, because that record is not their personal data, and
other family members are relying on it. Treating "delete everything about me"
as "drop every row I ever touched" would let one member destroy the family's
shared history.

So erasure here is precise, and the UI states plainly what goes and what
stays. Three cases for the trees a leaving user owns:

  * nobody else has access  -> deleted outright, people and media with it
  * others have access      -> ownership transfers to an administrator, and
                               the content stays, because it is theirs too
  * they were only a member -> the grant is removed, nothing else changes

**Audit entries are anonymised, not deleted.** The change log is what makes it
possible to answer "who changed grandmother's date and when". Erasing the rows
would corrupt the record for everyone else; keeping the name would defeat the
erasure. The actor becomes a tombstone.
"""
import io
import json
import os
import zipfile

from . import db, access, portability, runtime


# ------------------------------------------------------------------ access

def export_bundle(username, media_dir):
    """Everything this account is and everything it owns, in one archive.

    Article 15 asks for the personal data; Article 20 asks for it in a
    portable, machine-readable form. JSON in a zip satisfies both, and the
    trees are written in the same format the normal backup uses so the file is
    not merely readable but re-importable.
    """
    c = db.conn()
    # Name and email are HMC's (runtime.people); the preferences are this app's.
    p = runtime.people().get(username, {})
    account = {"username": username, "display_name": p.get("display"), "email": p.get("email"),
               "level": p.get("level"), "settings": access.prefs(username)}

    grants = [dict(r) for r in c.execute(
        "SELECT t.name, ta.role FROM tree_access ta JOIN tree t ON t.id=ta.tree_id "
        "WHERE ta.username=?", (username,))]
    messages = [dict(r) for r in c.execute(
        "SELECT id,body,reply_to,kind,created_at FROM message WHERE from_user=?",
        (username,))]
    activity = [dict(r) for r in c.execute(
        "SELECT at, kind, subject, detail FROM change WHERE actor=? "
        "ORDER BY at DESC LIMIT 20000", (username,))]

    owned = [dict(r) for r in c.execute(
        "SELECT id,name FROM tree WHERE owner=?", (username,))]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("account.json", json.dumps({
            "format": "hmtree/personal-data", "version": 1,
            "exported_at": db.now(), "account": account,
            "tree_access": grants,
        }, ensure_ascii=False, indent=2))
        z.writestr("messages.json", json.dumps(messages, ensure_ascii=False, indent=2))
        z.writestr("activity.json", json.dumps(activity, ensure_ascii=False, indent=2))
        for t in owned:
            blob, _ = portability.to_backup_zip(t["id"], media_dir)
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in t["name"])[:60]
            z.writestr(f"trees/{safe or t['id']}.hmtree.zip", blob)
        z.writestr("README.txt",
                   "hmtree — personal data export\n"
                   "=============================\n\n"
                   "account.json        this account, its preferences and its tree access\n"
                   "messages.json       messages sent to the administrator\n"
                   "activity.json       what this account changed, and when\n"
                   "trees/              each tree owned by this account, media included;\n"
                   "                    each one re-imports into hmtree as it is\n\n"
                   "Trees you can see but do not own are not included: they are\n"
                   "other people's records, not yours to take.\n")
    return buf.getvalue(), len(owned)


# ----------------------------------------------------------------- erasure

def erasure_preview(username):
    """What deletion would do, counted, before anyone commits to it."""
    c = db.conn()
    owned = [dict(r) for r in c.execute(
        "SELECT id,name FROM tree WHERE owner=?", (username,))]
    solo, shared = [], []
    for t in owned:
        others = c.execute(
            "SELECT COUNT(*) n FROM tree_access WHERE tree_id=? AND username<>?",
            (t["id"], username)).fetchone()["n"]
        people = c.execute("SELECT COUNT(*) n FROM person_tree WHERE tree_id=?",
                           (t["id"],)).fetchone()["n"]
        (shared if others else solo).append({**t, "people": people, "others": others})
    one = lambda sql: c.execute(sql, (username,)).fetchone()["n"]
    return {
        "username": username,
        "trees_deleted": solo,
        "trees_transferred": shared,
        "messages": one("SELECT COUNT(*) n FROM message WHERE from_user=?"),
        "activity": one("SELECT COUNT(*) n FROM change WHERE actor=?"),
        "memberships": one("SELECT COUNT(*) n FROM tree_access WHERE username=?"),
    }


def erase(username, media_dir, successor):
    """Carry it out. `successor` inherits trees other people still use."""
    c = db.conn()
    plan = erasure_preview(username)

    for t in plan["trees_deleted"]:
        ids = [r["person_id"] for r in c.execute(
            "SELECT person_id FROM person_tree WHERE tree_id=?", (t["id"],))]
        if ids:
            q = ",".join("?" * len(ids))
            for m in c.execute(f"SELECT id FROM media WHERE person_id IN ({q})", ids):
                try:
                    os.remove(os.path.join(media_dir, str(m["id"])))
                except OSError:
                    pass
            c.execute(f"DELETE FROM media WHERE person_id IN ({q})", ids)
            for uid in [r["id"] for r in c.execute(
                    f"SELECT id FROM union_ WHERE a_id IN ({q}) OR b_id IN ({q})",
                    (*ids, *ids))]:
                c.execute("DELETE FROM child WHERE union_id=?", (uid,))
                c.execute("DELETE FROM union_ WHERE id=?", (uid,))
            c.execute(f"DELETE FROM name WHERE person_id IN ({q})", ids)
            c.execute(f"DELETE FROM person_tree WHERE person_id IN ({q})", ids)
            c.execute(f"DELETE FROM person WHERE id IN ({q})", ids)
        c.execute("DELETE FROM tree_access WHERE tree_id=?", (t["id"],))
        c.execute("DELETE FROM tree WHERE id=?", (t["id"],))

    for t in plan["trees_transferred"]:
        c.execute("UPDATE tree SET owner=? WHERE id=?", (successor, t["id"]))
        c.execute("INSERT OR IGNORE INTO tree_access(tree_id,username,role) "
                  "VALUES(?,?,'owner')", (t["id"], successor))

    for m in c.execute("SELECT id FROM message WHERE from_user=?", (username,)):
        for f in c.execute("SELECT path FROM message_file WHERE message_id=?", (m["id"],)):
            try:
                os.remove(f["path"])
            except OSError:
                pass
        c.execute("DELETE FROM message_file WHERE message_id=?", (m["id"],))
    c.execute("DELETE FROM message WHERE from_user=?", (username,))

    c.execute("DELETE FROM tree_access WHERE username=?", (username,))
    from . import sync
    sync.forget(c, username)
    # Anonymised, not deleted: see the module docstring.
    c.execute("UPDATE change SET actor='(erased)' WHERE actor=?", (username,))
    c.execute("DELETE FROM person_pref WHERE handle=?", (username,))
    c.commit()

    db.record_change(successor, "gdpr.erase", None, {
        "trees_deleted": len(plan["trees_deleted"]),
        "trees_transferred": len(plan["trees_transferred"]),
    })
    return plan
