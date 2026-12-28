"""The move to managed only (hmtree#163): what the old database held is carried over once.

`app_user.settings` becomes `person_pref`, the account tables go, the sync counters move to
`app_meta` at once. The hand-over of the declared `app_setting` keys to HMC (`app/import`) is gone
with contract 2.0: every instance ran it. The suite's own database is the new shape; each test
builds the OLD one by hand in a file of its own.
"""
from __future__ import annotations

import json
import sqlite3

import pytest

from backend import access, db

LEGACY = """
CREATE TABLE app_user (
  username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'editor',
  email TEXT, settings TEXT NOT NULL DEFAULT '{}', created_at INTEGER NOT NULL,
  pw_changed_at INTEGER, totp_secret TEXT, totp_enabled INTEGER NOT NULL DEFAULT 0,
  hmc_sub TEXT, display_name TEXT
);
CREATE TABLE session (sid TEXT PRIMARY KEY, username TEXT NOT NULL);
CREATE TABLE passkey (id INTEGER PRIMARY KEY, username TEXT NOT NULL);
CREATE TABLE webauthn_challenge (id INTEGER PRIMARY KEY);
CREATE TABLE login_attempt (id INTEGER PRIMARY KEY, username TEXT);
CREATE TABLE lockout (key TEXT PRIMARY KEY, until INTEGER);
CREATE TABLE login_throttle (username TEXT PRIMARY KEY);
CREATE TABLE app_setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
SECRET = "sk-legacy-not-a-real-key"


def _legacy(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    c.executescript(LEGACY)
    c.executemany("INSERT INTO app_user(username,pw_hash,role,settings,created_at,hmc_sub) "
                  "VALUES(?,?,?,?,?,?)", [
        ("ani", "scrypt$x$y", "editor", json.dumps({"language": "de", "bloodline": True,
                                                      "stacked_cards": True}), 1, "ani"),
        ("vartan", "scrypt$x$y", "admin", "{}", 1, "vartan"),
        ("local", "scrypt$x$y", "admin", json.dumps({"language": "ru"}), 1, None),
    ])
    c.executemany("INSERT INTO app_setting(key,value) VALUES(?,?)", [
        ("ai_openai_key", json.dumps(SECRET)),
        ("ai_gemini_key", json.dumps("")),                      # empty: nothing to hand over
        ("theme", json.dumps("tron")),
        ("default_open_to_linking", json.dumps(False)),
        ("ai_ask", json.dumps({"backend": "ollama", "model": "qwen3", "endpoint": "http://10.0.0.9:11434"})),
        ("ai_extract", json.dumps({"backend": "gemini"})),     # not a choice: left behind
        ("ai_provider", json.dumps("openai")),                  # retired
        ("backup_daily", json.dumps("1")),                      # retired
        ("hmc_meta", json.dumps({"theme": {"owner": "hmc", "ref": "hm/theme"}})),
        ("bootstrap.access_cutover_done", json.dumps(True)),
        ("sync_rev", "41"), ("sync_floor", "7"), ("sync_lifted", "9"),
    ])
    c.commit()
    return c


@pytest.fixture
def legacy(tmp_path):
    """The open OLD database, with the new schema created beside it the way `init` does."""
    c = _legacy(tmp_path / "old.sqlite")
    c.executescript(db.SCHEMA)
    yield c
    c.close()


def _tables(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_preferences_move_to_person_pref_and_the_account_tables_go(legacy):
    db.retire_accounts(legacy)
    assert not _tables(legacy) & set(db.ACCOUNT_TABLES)
    got = {r["handle"]: json.loads(r["settings"]) for r in legacy.execute("SELECT * FROM person_pref")}
    # The retired card-shape preference is dropped; a person with none gets no row; an unkeyed
    # account is kept by its username, which is the key its tree data already carries.
    assert got == {"ani": {"language": "de", "bloodline": True}, "local": {"language": "ru"}}
    db.retire_accounts(legacy)                                 # idempotent
    assert legacy.execute("SELECT COUNT(*) FROM person_pref").fetchone()[0] == 2


def test_a_hash_or_a_totp_secret_survives_nowhere(legacy):
    db.retire_accounts(legacy)
    db.adopt_meta(legacy)
    dump = "\n".join(legacy.iterdump())
    assert "scrypt$" not in dump


def test_the_sync_counters_move_to_app_meta_at_once(legacy):
    db.adopt_meta(legacy)
    got = {r["key"]: r["value"] for r in legacy.execute("SELECT * FROM app_meta")}
    assert got == {"sync_rev": "41", "sync_floor": "7", "sync_lifted": "9"}
    legacy.execute("UPDATE app_meta SET value='50' WHERE key='sync_rev'")
    db.adopt_meta(legacy)                                       # a later start does not rewind it
    assert legacy.execute("SELECT value FROM app_meta WHERE key='sync_rev'").fetchone()[0] == "50"


def test_the_whole_start_on_a_legacy_file(tmp_path, monkeypatch):
    """`db.init()` on the old file, as the first start of 3.00.0 does it: the account tables and
    the sync counters are done at once."""
    path = tmp_path / "live.sqlite"
    _legacy(path).close()
    old_conn = getattr(db._local, "c", None)
    monkeypatch.setattr(db, "DB_PATH", str(path))
    db._local.c = None
    try:
        db.init()
        c = db.conn()
        assert not _tables(c) & set(db.ACCOUNT_TABLES)
        assert {"app_meta", "person_pref", "app_setting"} <= _tables(c)
        assert access.prefs("ani") == {"language": "de", "bloodline": True}
        assert c.execute("SELECT value FROM app_meta WHERE key='sync_rev'").fetchone()[0] == "41"
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        db.init()                                               # a second start is quiet
        c.close()
    finally:
        db._local.c = old_conn


def test_a_fresh_database_has_the_new_shape_only():
    got = _tables(db.conn())
    assert {"app_meta", "person_pref"} <= got
    assert not got & (set(db.ACCOUNT_TABLES) | {"app_setting"})


def test_a_declared_key_is_never_written_here(editor):
    for k in access.INSTANCE_KEYS:
        with pytest.raises(ValueError):
            access.set_setting(k, "x")
    access.set_setting("sync_rev", 3)
    assert access.get_setting("sync_rev") == 3
