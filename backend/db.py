# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Schema and data access for hmtree.

Design notes that matter later:

* A **union** is the edge, not a property of a person. That is what makes E-3
  (multiple spouses) and E-4 (one known parent) fall out for free instead of
  needing special cases: a union may have one partner or two, and a person may
  belong to any number of unions.
* Names are a separate table (C-3). `Хосров Акопян (Константин)` is one person
  with two names, and the trial showed that collapsing that into a string is
  where fidelity dies.
* Dates are stored as the **original text plus a parsed triple**. Never
  normalise a partial date into a full one: `1910` is a year, not
  1 January 1910.
"""
import sqlite3, json, time, os, threading

DB_PATH = os.environ.get("HMTREE_DB", "/data/hmtree.sqlite")
_local = threading.local()

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS person (
  -- AUTOINCREMENT, because the id is a uri (hm://hmtree/person/<id>, hmkit
  -- contract spec §11): a plain INTEGER PRIMARY KEY hands a deleted newest
  -- person's id to the next one, and the uri then names two people over time.
  -- Databases created before this are rebuilt by `_autoincrement()`.
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  -- The tree that owns this record. Read comes from ANY tree holding the
  -- person; write and delete come only from here. Without this split, linking
  -- a person into your tree silently granted you edit rights over a record
  -- someone else curated.
  owner_tree  INTEGER REFERENCES tree(id) ON DELETE SET NULL,
  -- Provenance for a copied record. Keeps copy-first honest: without it a copy
  -- silently rots as the original is corrected, and nobody can tell.
  copied_from INTEGER,
  copied_at   INTEGER,
  sex         TEXT NOT NULL DEFAULT 'U',      -- M | F | U  (C-2)
  sex_guessed INTEGER NOT NULL DEFAULT 0,     -- imported sexes are inferred
  birth_text  TEXT, birth_y INTEGER, birth_m INTEGER, birth_d INTEGER,
  death_text  TEXT, death_y INTEGER, death_m INTEGER, death_d INTEGER,
  note        TEXT,
  -- Social handles as {network: value}. A column rather than a table because
  -- the set of networks is presentation, not structure — adding TikTok should
  -- not be a migration.
  links       TEXT NOT NULL DEFAULT '{}',
  -- Where this person lives / lived. Coordinates are separate from the text so
  -- a place can be pinned by hand without ever sending the address anywhere.
  address     TEXT,
  lat         REAL,
  lon         REAL,
  geocoded_at INTEGER,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
);

-- C-3: several names per person, one primary.
CREATE TABLE IF NOT EXISTS name (
  id        INTEGER PRIMARY KEY,
  person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  given     TEXT NOT NULL DEFAULT '',
  surname   TEXT NOT NULL DEFAULT '',
  kind      TEXT NOT NULL DEFAULT 'birth',   -- birth | aka | married
  is_primary INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS name_person ON name(person_id);
CREATE INDEX IF NOT EXISTS name_given  ON name(given);

-- The edge. One or two partners; zero or more children.
CREATE TABLE IF NOT EXISTS union_ (
  -- AUTOINCREMENT, because the id is a uri since contract 1.30
  -- (hm://hmtree/union/<id>): a plain INTEGER PRIMARY KEY hands a deleted
  -- newest row's id to the next one, and the uri then names two families over
  -- time. Databases created before this are rebuilt by `_autoincrement()`.
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  a_id      INTEGER REFERENCES person(id) ON DELETE SET NULL,
  b_id      INTEGER REFERENCES person(id) ON DELETE SET NULL,
  kind      TEXT NOT NULL DEFAULT 'marriage',
  date_text TEXT, date_y INTEGER,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS union_a ON union_(a_id);
CREATE INDEX IF NOT EXISTS union_b ON union_(b_id);

CREATE TABLE IF NOT EXISTS child (
  union_id  INTEGER NOT NULL REFERENCES union_(id) ON DELETE CASCADE,
  person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  PRIMARY KEY (union_id, person_id)
);
CREATE INDEX IF NOT EXISTS child_person ON child(person_id);

-- Three sheets = three trees. person_tree is many-to-many on purpose: the
-- binding concept is undecided, and both proposed options ("separate tabs" and
-- "several trees on one canvas") need the SAME person to be able to appear in
-- more than one tree under one id. A tree_id column on person could not do that.
CREATE TABLE IF NOT EXISTS tree (
  -- AUTOINCREMENT for the same reason as person: a tree is an item too,
  -- hm://hmtree/tree/<id> (hmtree#137), and an import that fails deletes the
  -- newest tree, whose id the next one would otherwise take.
  id    INTEGER PRIMARY KEY AUTOINCREMENT,
  key   TEXT UNIQUE NOT NULL,
  name  TEXT NOT NULL,
  sort  INTEGER NOT NULL DEFAULT 0,
  owner TEXT,
  -- Tree-level, default true. Governs whether this tree may take part in
  -- cross-tree link proposals at all.
  open_to_linking INTEGER NOT NULL DEFAULT 1,
  -- Archive is PRESENTATION ONLY: an archived tree drops out of the tab strip
  -- and out of the "all" aggregate, and nothing else. It is deliberately not
  -- an access rule — readable_tree_ids() must keep returning it, or the owner
  -- could neither read it nor bring it back. Archive is not delete.
  archived INTEGER NOT NULL DEFAULT 0
);

-- Messages to the administrator. The point is that a family member can reach
-- the admin WITHOUT the admin's email address being published in the app —
-- an address on a page is an address that gets scraped, and this one belongs
-- to a private person, not a support desk.
-- "Not known" is an answer. Without somewhere to record it, the review queue
-- would ask about the same unrecoverable birthday forever, and a list that
-- keeps asking is a list nobody opens.
CREATE TABLE IF NOT EXISTS review_ok (
  person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  field     TEXT NOT NULL,
  at        INTEGER NOT NULL,
  by        TEXT,
  PRIMARY KEY (person_id, field)
);

CREATE TABLE IF NOT EXISTS message (
  id         INTEGER PRIMARY KEY,
  from_user  TEXT NOT NULL,
  reply_to   TEXT,                     -- how to answer, in the sender's words
  body       TEXT NOT NULL,
  kind       TEXT NOT NULL DEFAULT 'contact',   -- contact | translation
  created_at INTEGER NOT NULL,
  read_at    INTEGER
);
CREATE INDEX IF NOT EXISTS msg_unread ON message(read_at, created_at);

CREATE TABLE IF NOT EXISTS message_file (
  id         INTEGER PRIMARY KEY,
  message_id INTEGER NOT NULL REFERENCES message(id) ON DELETE CASCADE,
  filename   TEXT,
  mime       TEXT,
  size       INTEGER,
  path       TEXT
);
CREATE INDEX IF NOT EXISTS mf_msg ON message_file(message_id);

CREATE TABLE IF NOT EXISTS tree_access (
  tree_id  INTEGER NOT NULL REFERENCES tree(id) ON DELETE CASCADE,
  username TEXT NOT NULL,
  role     TEXT NOT NULL DEFAULT 'editor',   -- owner | editor | viewer
  PRIMARY KEY (tree_id, username)
);
CREATE INDEX IF NOT EXISTS ta_user ON tree_access(username);

CREATE TABLE IF NOT EXISTS invite (
  token      TEXT PRIMARY KEY,
  tree_id    INTEGER NOT NULL REFERENCES tree(id) ON DELETE CASCADE,
  role       TEXT NOT NULL DEFAULT 'editor',
  created_by TEXT, created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  used_by    TEXT, used_at INTEGER
);

-- Internal state only: the sync counters (sync.py). Every setting an administrator chooses is
-- HMC's (runtime.py), never a row here. It was `app_setting` until hmtree 3.00.0.
CREATE TABLE IF NOT EXISTS app_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS person_tree (
  person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  tree_id   INTEGER NOT NULL REFERENCES tree(id) ON DELETE CASCADE,
  PRIMARY KEY (person_id, tree_id)
);
CREATE INDEX IF NOT EXISTS pt_tree ON person_tree(tree_id);

-- Photos, audio and video attached to a person. Blobs live on disk under
-- MEDIA_DIR keyed by row id; only metadata is in SQLite, so the database stays
-- small enough to copy and the files stay streamable.
CREATE TABLE IF NOT EXISTS media (
  id         INTEGER PRIMARY KEY,
  person_id  INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  kind       TEXT NOT NULL,          -- photo | audio | video
  mime       TEXT NOT NULL,
  filename   TEXT,
  size       INTEGER NOT NULL DEFAULT 0,
  is_primary INTEGER NOT NULL DEFAULT 0,   -- the photo shown on the card
  caption    TEXT,
  created_at INTEGER NOT NULL,
  created_by TEXT
);
CREATE INDEX IF NOT EXISTS media_person ON media(person_id, kind);

-- Per-person UI preferences as JSON (language, bloodline), keyed by the HMC handle.
-- hmtree keeps no account (hmtree#163): who someone is, their name, email and level are HMC's.
-- One column so adding a preference needs no migration.
CREATE TABLE IF NOT EXISTS person_pref (
  handle   TEXT PRIMARY KEY,
  settings TEXT NOT NULL DEFAULT '{}'
);

-- E-6 + I-1: one row per change; the webhook queue reads from it.
CREATE TABLE IF NOT EXISTS change (
  id        INTEGER PRIMARY KEY,
  at        INTEGER NOT NULL,
  actor     TEXT,
  kind      TEXT NOT NULL,
  subject   INTEGER,
  detail    TEXT,
  delivered INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS change_undelivered ON change(delivered, id);

-- The carried copy (hmkit contract/spec.md §16, backend/sync.py): one row per
-- (person, item) with the revision it took; a tombstone keeps its row with
-- `deleted`. `sync_ops` is the outbox's memory: one answer per operation id.
CREATE TABLE IF NOT EXISTS sync_items (
  username TEXT NOT NULL,
  uri      TEXT NOT NULL,
  rev      INTEGER NOT NULL,
  digest   TEXT,
  body     TEXT,
  deleted  INTEGER NOT NULL DEFAULT 0,
  reason   TEXT,
  at       INTEGER NOT NULL,
  PRIMARY KEY (username, uri)
);
CREATE INDEX IF NOT EXISTS sync_items_rev ON sync_items(username, rev, uri);
CREATE TABLE IF NOT EXISTS sync_ops (
  username    TEXT NOT NULL,
  op_id       TEXT NOT NULL,
  request_sha TEXT NOT NULL,
  status      INTEGER NOT NULL,
  headers     TEXT NOT NULL,
  body        BLOB,
  at          INTEGER NOT NULL,
  PRIMARY KEY (username, op_id)
);
-- Contract 1.33 §16 "Staged files" (stage.py): a file a phone put under its
-- own UUID before an action names it. Per person; `attached` is the uri of the
-- person it went into, null while it waits; `expires` epoch seconds.
CREATE TABLE IF NOT EXISTS sync_stages (
  username  TEXT NOT NULL,
  id        TEXT NOT NULL,
  sha256    TEXT NOT NULL,
  bytes     INTEGER NOT NULL,
  mime      TEXT NOT NULL,
  name      TEXT NOT NULL,
  path      TEXT,
  expires   INTEGER NOT NULL,
  attached  TEXT,
  at        INTEGER NOT NULL,
  PRIMARY KEY (username, id)
);
"""


def conn():
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        # SQLite's built-in lower() is ASCII-only: lower('Хосров') is a no-op,
        # so every Cyrillic name search silently returned nothing. Python's
        # str.lower() is Unicode-aware, so register it and use plower() in
        # queries instead. Deterministic, so it is safe in an index expression.
        c.create_function("plower", 1, lambda s: s.lower() if isinstance(s, str) else s,
                          deterministic=True)
        # A Latin skeleton of any name, so `Stell` can find `Стелла` and the
        # reverse. Deterministic, so SQLite may use it inside a WHERE.
        from .translit import skeleton
        c.create_function("tlit", 1, skeleton, deterministic=True)
        _local.c = c
    return c


# ---------------------------------------------------------------- managed only (hmtree#163)
#
# hmtree keeps no account, session, credential or setting of its own: HMC holds who may use it
# (the token's `apps` claim, `app/state` people) and every value an administrator chooses.
# What the app held before 3.00.0 is carried over once, here, and then dropped.

ACCOUNT_TABLES = ("app_user", "session", "passkey", "webauthn_challenge",
                  "login_attempt", "lockout", "login_throttle")
# Two preferences that chose between card shapes; there is one shape (2026-08-24).
RETIRED_PREFS = ("stacked_cards", "hide_photos")


def _has_table(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                     (name,)).fetchone() is not None


def retire_accounts(c):
    """Per-person preferences to `person_pref`, then the account tables go.

    Keyed by the HMC handle (`hmc_sub`, which equalled `username` on every keyed account of the
    live copy), else by the username: the data (`tree_access`, `tree.owner`, `media.created_by`)
    is keyed by that name already, so nothing else is rewritten. Runs at every start and is a
    no-op once the tables are gone; it needs nothing from HMC, so it does not wait for the first
    copy. The password hashes, TOTP secrets, passkeys and sessions go with their tables."""
    if _has_table(c, "app_user"):
        have = {r["name"] for r in c.execute("PRAGMA table_info(app_user)")}
        if "settings" in have:
            key = "COALESCE(NULLIF(hmc_sub, ''), username)" if "hmc_sub" in have else "username"
            for r in c.execute(f"SELECT {key} AS handle, settings FROM app_user").fetchall():
                try:
                    st = json.loads(r["settings"] or "{}")
                except ValueError:
                    st = {}
                st = {k: v for k, v in st.items() if k not in RETIRED_PREFS} \
                    if isinstance(st, dict) else {}
                if st:
                    c.execute("INSERT OR IGNORE INTO person_pref(handle, settings) VALUES(?,?)",
                              (r["handle"], json.dumps(st, ensure_ascii=False)))
    for t in ACCOUNT_TABLES:
        c.execute(f"DROP TABLE IF EXISTS {t}")
    c.commit()


def adopt_meta(c):
    """The sync counters move from `app_setting` to `app_meta` at once: they are internal state,
    not a setting HMC could hold, and the sync routes need them before HMC has answered. The
    rest of `app_setting` is not read any more: the hand-over to HMC (`app/import`) went with
    contract 2.0."""
    if _has_table(c, "app_setting"):
        c.execute("INSERT OR IGNORE INTO app_meta(key, value) "
                  "SELECT key, value FROM app_setting WHERE key LIKE 'sync\\_%' ESCAPE '\\'")
        c.commit()


def init():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = conn()
    c.executescript(SCHEMA)
    retire_accounts(c)
    adopt_meta(c)
    # Additive migrations for databases created before these columns existed.
    have = {r["name"] for r in c.execute("PRAGMA table_info(person)")}
    for col in ("copied_from", "copied_at"):
        if col not in have:
            c.execute(f"ALTER TABLE person ADD COLUMN {col} INTEGER")
    if "links" not in have:
        c.execute("ALTER TABLE person ADD COLUMN links TEXT NOT NULL DEFAULT '{}'")
    for col, decl in (("address", "TEXT"), ("lat", "REAL"), ("lon", "REAL"),
                      ("geocoded_at", "INTEGER")):
        if col not in have:
            c.execute(f"ALTER TABLE person ADD COLUMN {col} {decl}")
    # WHERE SOMEBODY IS FROM, as a key into the bundled place list rather than
    # as text. `place_key` is 'c:AM' or 'g:616052'; the NAME is not stored,
    # because the name depends on who is reading — the same person shows as
    # `Ереван` in Russian and `Երևան` in Armenian with nothing re-entered — and
    # because a stored label can disagree with its own coordinates.
    #
    # `address` stays, and keeps its two existing values. It is the fallback
    # for a place that is not in the list (a village, a house that no longer
    # exists) and it is shown when place_key is null. Dropping it would throw
    # away the only place data anybody had managed to enter.
    if "place_key" not in have:
        c.execute("ALTER TABLE person ADD COLUMN place_key TEXT")
    if "owner_tree" not in have:
        c.execute("ALTER TABLE person ADD COLUMN owner_tree INTEGER")
        # Existing records belong to the tree they are already in.
        c.execute("UPDATE person SET owner_tree = ("
                  "SELECT MIN(tree_id) FROM person_tree WHERE person_id = person.id) "
                  "WHERE owner_tree IS NULL")
    # A divorce is a fact about the MARRIAGE, not about either person: it has
    # to hang off union_ or it would have to be recorded twice and could then
    # disagree with itself.
    have = {r["name"] for r in c.execute("PRAGMA table_info(union_)")}
    if "divorced" not in have:
        c.execute("ALTER TABLE union_ ADD COLUMN divorced INTEGER NOT NULL DEFAULT 0")

    have = {r["name"] for r in c.execute("PRAGMA table_info(tree)")}
    for col, decl in (("owner", "TEXT"), ("open_to_linking", "INTEGER NOT NULL DEFAULT 1"),
                      ("archived", "INTEGER NOT NULL DEFAULT 0")):
        if col not in have:
            c.execute(f"ALTER TABLE tree ADD COLUMN {col} {decl}")
    c.commit()
    _autoincrement(c, "person")
    _autoincrement(c, "tree")
    _autoincrement(c, "union_")


def _autoincrement(c, table):
    """Rebuild `table` (person, tree, union_) with AUTOINCREMENT on a database created before it.

    SQLite cannot add AUTOINCREMENT to an existing table, so the table is
    rebuilt from its OWN stored definition (columns added by the migrations
    above sit in a different order than in SCHEMA) and every row copied with
    its id. Seven tables reference person(id), and person_tree, tree_access and
    person.owner_tree reference tree(id), with ON DELETE CASCADE / SET NULL, so
    foreign keys are OFF for the swap: with them on, DROP TABLE person would
    delete every name, child, membership and photo. legacy_alter_table keeps
    the final RENAME from rewriting the other tables' references, which
    already say the table's name, and checks nothing else's validity mid-swap. The copy sets sqlite_sequence to the highest id, so
    the next person gets a number nobody has had.
    """
    sql = c.execute("SELECT sql FROM sqlite_master "
                    "WHERE type='table' AND name=?", (table,)).fetchone()[0]
    if "AUTOINCREMENT" in sql.upper():
        return
    import re
    new_sql, n = re.subn(rf"^(\s*CREATE TABLE\s+)(?:IF NOT EXISTS\s+)?\"?{table}\"?(\s*\()",
                         rf"\1{table}_new\2", sql, count=1, flags=re.I)
    new_sql, m = re.subn(r"(\bid\s+INTEGER\s+PRIMARY\s+KEY)\b", r"\1 AUTOINCREMENT",
                         new_sql, count=1, flags=re.I)
    if n != 1 or m != 1:
        raise RuntimeError(f"{table}: cannot rebuild with AUTOINCREMENT, "
                           "unexpected definition")
    # Compared, not required to be zero: a dangling reference that predates
    # this rebuild must not stop the app from starting.
    before = len(c.execute("PRAGMA foreign_key_check").fetchall())
    c.execute("PRAGMA foreign_keys=OFF")     # a no-op inside a transaction
    c.execute("PRAGMA legacy_alter_table=ON")
    try:
        c.execute("BEGIN")
        c.execute(f"DROP TABLE IF EXISTS {table}_new")
        c.execute(new_sql)
        c.execute(f"INSERT INTO {table}_new SELECT * FROM {table}")
        c.execute(f"DROP TABLE {table}")
        c.execute(f"ALTER TABLE {table}_new RENAME TO {table}")
        after = len(c.execute("PRAGMA foreign_key_check").fetchall())
        if after > before:
            raise RuntimeError(f"{table} rebuild breaks {after - before} references")
        c.execute("COMMIT")
    except Exception:
        c.execute("ROLLBACK")
        raise
    finally:
        c.execute("PRAGMA legacy_alter_table=OFF")
        c.execute("PRAGMA foreign_keys=ON")


def now():
    return int(time.time())


def gedcom_date():
    """GEDCOM wants DD MMM YYYY with an English three-letter month, always —
    it is a fixed vocabulary in the spec, not a localised date."""
    t = time.gmtime()
    mon = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
           "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")[t.tm_mon - 1]
    return f"{t.tm_mday:02d} {mon} {t.tm_year}"


def record_change(actor, kind, subject=None, detail=None):
    c = conn()
    c.execute(
        "INSERT INTO change(at,actor,kind,subject,detail) VALUES(?,?,?,?,?)",
        (now(), actor, kind, subject, json.dumps(detail, ensure_ascii=False) if detail else None),
    )
    c.commit()


# ---------------------------------------------------------------- reads

def person_full(pid, visible=None):
    """`visible` is the set of person ids the caller may see. Relations to
    anyone outside it are replaced by a count, never an id — otherwise sharing
    one person exposes the shape of the family around them."""
    c = conn()
    p = c.execute("SELECT * FROM person WHERE id=?", (pid,)).fetchone()
    if not p:
        return None
    d = dict(p)
    d["names"] = [dict(r) for r in c.execute(
        "SELECT id,given,surname,kind,is_primary FROM name WHERE person_id=? ORDER BY is_primary DESC,id", (pid,))]
    ok = (lambda x: True) if visible is None else (lambda x: x is None or x in visible)
    unions = []
    hidden = 0
    for r in c.execute("SELECT * FROM union_ WHERE a_id=? OR b_id=? "
                       "ORDER BY COALESCE(date_y,9999),id", (pid, pid)):
        u = dict(r)
        kids = [x["person_id"] for x in c.execute(
            "SELECT person_id FROM child WHERE union_id=?", (u["id"],))]
        u["children"] = [k for k in kids if ok(k)]
        u["hidden_children"] = len(kids) - len(u["children"])
        for k in ("a_id", "b_id"):
            if not ok(u[k]):
                u[k] = None
                u["hidden_partner"] = True
        hidden += u["hidden_children"] + (1 if u.get("hidden_partner") else 0)
        unions.append(u)
    d["unions"] = unions
    d["hidden_relations"] = hidden
    pu = []
    for r in c.execute("SELECT union_id FROM child WHERE person_id=?", (pid,)):
        row = c.execute("SELECT a_id,b_id FROM union_ WHERE id=?", (r["union_id"],)).fetchone()
        if row and (ok(row["a_id"]) or ok(row["b_id"])):
            pu.append(r["union_id"])
        else:
            d["hidden_relations"] = d.get("hidden_relations", 0) + 1
    d["parent_unions"] = pu
    try:
        d["links"] = json.loads(d.get("links") or "{}")
    except Exception:
        d["links"] = {}
    d["media"] = [dict(r) for r in c.execute(
        "SELECT id,kind,mime,filename,size,is_primary,caption,created_at,created_by "
        "FROM media WHERE person_id=? ORDER BY kind, id", (pid,))]
    return d


def map_points(tree_ids):
    """Everyone with coordinates, scoped to the caller's trees."""
    if not tree_ids:
        return []
    c = conn()
    q = ",".join("?" * len(tree_ids))
    rows = c.execute(
        f"SELECT DISTINCT p.id,p.lat,p.lon,p.address,p.place_key,p.sex,"
        f"p.birth_text,p.death_text "
        f"FROM person p JOIN person_tree pt ON pt.person_id=p.id "
        f"WHERE pt.tree_id IN ({q}) AND p.lat IS NOT NULL AND p.lon IS NOT NULL",
        tuple(tree_ids)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        n = c.execute("SELECT given,surname FROM name WHERE person_id=? "
                      "ORDER BY is_primary DESC,id LIMIT 1", (r["id"],)).fetchone()
        d["name"] = (f"{n['given']} {n['surname']}".strip() if n else f"#{r['id']}")
        out.append(d)
    return out


def timeline_points(tree_ids):
    """Everyone with at least one date, plus a count of those without — the
    view must say who it is leaving out rather than silently dropping them."""
    if not tree_ids:
        return {"people": [], "undated": 0}
    c = conn()
    q = ",".join("?" * len(tree_ids))
    rows = c.execute(
        f"SELECT DISTINCT p.id,p.sex,p.birth_text,p.birth_y,p.birth_m,p.birth_d,"
        f"p.death_text,p.death_y,p.death_m,p.death_d "
        f"FROM person p JOIN person_tree pt ON pt.person_id=p.id "
        f"WHERE pt.tree_id IN ({q})", tuple(tree_ids)).fetchall()
    people, undated = [], 0
    for r in rows:
        if not r["birth_y"] and not r["death_y"]:
            undated += 1
            continue
        d = dict(r)
        n = c.execute("SELECT given,surname FROM name WHERE person_id=? "
                      "ORDER BY is_primary DESC,id LIMIT 1", (r["id"],)).fetchone()
        d["name"] = (f"{n['given']} {n['surname']}".strip() if n else f"#{r['id']}")
        people.append(d)
    people.sort(key=lambda x: (x["birth_y"] or x["death_y"] or 9999, x["name"]))
    return {"people": people, "undated": undated}


def trees():
    return [dict(r) for r in conn().execute(
        "SELECT t.id,t.key,t.name,t.sort,"
        " (SELECT COUNT(*) FROM person_tree pt WHERE pt.tree_id=t.id) AS people "
        "FROM tree t ORDER BY t.sort,t.id")]


def graph_multi(tree_ids):
    """Union of several trees — what "all" means for a given user. Never the
    whole person bank: an empty list yields an empty graph, not everything."""
    if not tree_ids:
        return {"people": [], "unions": []}
    c = conn()
    q = ",".join("?" * len(tree_ids))
    ids = [r["person_id"] for r in c.execute(
        f"SELECT DISTINCT person_id FROM person_tree WHERE tree_id IN ({q})", tuple(tree_ids))]
    return _graph_for(set(ids))


def graph(tree_id=None):
    """Everything the frontend needs to draw in one call (T-1).

    tree_id=None returns every tree at once, which is the "all trees on one
    canvas" option; a tree_id returns just that one.
    """
    c = conn()
    people = {}
    where, args = "", ()
    if tree_id:
        where = (" WHERE id IN (SELECT person_id FROM person_tree WHERE tree_id=?)")
        args = (tree_id,)
    for r in c.execute("SELECT id,sex,sex_guessed,birth_text,birth_y,death_text,death_y "
                       "FROM person" + where, args):
        people[r["id"]] = {**dict(r), "names": []}
    return _finish_graph(people, restrict=bool(tree_id))


def _graph_for(person_ids):
    c = conn()
    people = {}
    for r in c.execute("SELECT id,sex,sex_guessed,birth_text,birth_y,death_text,death_y FROM person"):
        if r["id"] in person_ids:
            people[r["id"]] = {**dict(r), "names": []}
    return _finish_graph(people, restrict=True)


def _finish_graph(people, restrict):
    c = conn()
    for r in c.execute("SELECT person_id,given,surname,kind,is_primary FROM name "
                       "ORDER BY is_primary DESC,id"):
        p = people.get(r["person_id"])
        if p is not None:
            p["names"].append({"given": r["given"], "surname": r["surname"],
                               "kind": r["kind"], "primary": bool(r["is_primary"])})
    # Only the primary photo id travels with the graph — the card needs one
    # image, and shipping every media row for 57 people would bloat the payload
    # the whole tree depends on.
    for r in c.execute("SELECT person_id, MIN(id) AS mid FROM media "
                       "WHERE kind='photo' GROUP BY person_id"):
        p = people.get(r["person_id"])
        if p is not None:
            p["photo"] = r["mid"]
    for r in c.execute("SELECT person_id,tree_id FROM person_tree"):
        p = people.get(r["person_id"])
        if p is not None:
            p.setdefault("trees", []).append(r["tree_id"])
    unions = {}
    for r in c.execute("SELECT id,a_id,b_id,kind,date_text,date_y,divorced FROM union_"):
        unions[r["id"]] = {**dict(r), "children": []}
    for r in c.execute("SELECT union_id,person_id FROM child"):
        u = unions.get(r["union_id"])
        if u is not None and (not restrict or r["person_id"] in people):
            u["children"].append(r["person_id"])
    if restrict:
        # Drop unions with no visible member, and blank out any partner the
        # caller cannot see rather than shipping their id.
        kept = {}
        for k, v in unions.items():
            if not (v["a_id"] in people or v["b_id"] in people or v["children"]):
                continue
            for side in ("a_id", "b_id"):
                if v[side] is not None and v[side] not in people:
                    v[side] = None
                    v["hidden_partner"] = True
            kept[k] = v
        unions = kept
    return {"people": list(people.values()), "unions": list(unions.values())}
