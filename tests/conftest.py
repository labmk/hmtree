# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Fixtures for the hmtree suite.

THE SUITE RUNS IN TWO PLACES AND MUST NOT GO BLIND IN EITHER.

The authoritative run is inside the image under test — `Dockerfile.tests`
builds `FROM localhost/hmtree:vNNN` and the tests land at `/app/tests` beside
the `/app/backend` that ships. CI cannot do that (the runner's job containers
have no podman socket and `valid_volumes: []`), so it runs the same files
against the checkout instead, as an early warning.

That is two directory layouts, and a check that *locates* its subject rather
than being handed it can resolve to nothing and report success — hmedia
measured 37 offenders in a checkout and 0 in the image from identical code,
because `if not base.is_dir(): continue` turned a wrong path into a silent
skip. So every path below names the layouts it can live in, takes the first
that exists, and **fails by name when none does**.

The tests directory is adjacent to the code it was copied with, so
`HERE.parent` is always tried first: a checkout run on this host would
otherwise find `/app` and test the deployed image by accident.

WHY THE DATABASE IS ONE FILE FOR THE WHOLE RUN. `db.conn()` caches its
connection in a thread-local and the test client answers each request on its
own thread, so there is no single connection to swap. The file is created once
and every table is emptied between tests instead; `_wipe()` asserts it found
tables, because a sweep that silently matches nothing is the same bug one
level up.

WHY LIFESPAN IS NOT RUN. `TestClient(app)` outside a `with` block does not run
the startup handler, and that is deliberate: it opens the database and tries the move of the
old settings to HMC, which a test that needs it calls itself.

WHO IS SIGNED IN. hmtree has no account: HMC's token says who and `runtime.use` is HMC's copy
of the settings and the people. The suite mints tokens with a throwaway key (`tests/hmc.py`) and
lists the person in `runtime` people, as HMC's `app/state` would.
"""
import os
import pathlib
import sys
import tempfile

import pytest

HERE = pathlib.Path(__file__).resolve().parent


def _first(what, candidates):
    for c in candidates:
        if c.exists():
            return c
    raise AssertionError(
        f"no {what} at any of {[str(c) for c in candidates]} — this suite "
        f"would look at nothing and pass")


#: The directory holding `backend/`: `/app` in the image, the repo root in a
#: checkout. Both are spelled out; the adjacent one wins.
ROOT = _first("app root", [HERE.parent, pathlib.Path("/app")])
VERSION_FILE = _first("VERSION", [ROOT / "VERSION", pathlib.Path("/app/VERSION")])
#: `COPY seed /seed` in the image; `seed/` in a checkout.
SEED_DIR = _first("seed directory", [ROOT / "seed", pathlib.Path("/seed")])
SAMPLE_GED = _first("seed/sample.ged", [SEED_DIR / "sample.ged"])

sys.path.insert(0, str(ROOT))

# ------------------------------------------------------------------ the
# environment the app reads, set BEFORE it is imported. Every one of these is
# read at module scope in `backend.main`, so an assignment after the import
# would be read by nothing and would look like it had worked.
_TMP = pathlib.Path(tempfile.mkdtemp(prefix="hmtree-tests-"))
os.environ["HMTREE_DB"] = str(_TMP / "hmtree.sqlite")
os.environ["HMTREE_MEDIA_DIR"] = str(_TMP / "media")
os.environ["HMTREE_INBOX_DIR"] = str(_TMP / "inbox")
os.environ["HMTREE_I18N_DIR"] = str(_TMP / "i18n")
# Nothing in a test may reach a third party. An empty style disables the map
# and keeps the tile host out of the CSP.
os.environ["HMTREE_MAP_STYLE"] = ""
os.environ["HMTREE_WEBHOOK_URL"] = ""
# The four values HMC injects, a throwaway signing key among them: the app refuses to start
# without them (backend/sso.py, backend/runtime.py).
import hmc                                           # noqa: E402
hmc.install_env()
for _d in ("media", "inbox", "i18n"):
    (_TMP / _d).mkdir(parents=True, exist_ok=True)

# `StaticFiles(directory=…)` raises at import when the directory is absent, so
# the frontend has to exist before `backend.main` is imported. In the image it
# is the real bundle; in a checkout that has never run `npm run build` there is
# none, and a stub keeps the API testable. `FRONTEND_IS_REAL` says which, so a
# test about the shipped bundle can skip rather than assert against the stub.
_frontend = None
for cand in (ROOT / "frontend", ROOT / "web" / "dist"):
    if (cand / "index.html").exists():
        _frontend = cand
        break
FRONTEND_IS_REAL = _frontend is not None
if _frontend is None:
    _frontend = _TMP / "frontend"
    (_frontend / "assets").mkdir(parents=True, exist_ok=True)
    (_frontend / "index.html").write_text('<!doctype html><html lang="en"><title>stub</title>')
os.environ["HMTREE_FRONTEND"] = str(_frontend)

from fastapi.testclient import TestClient            # noqa: E402
from backend import access, db, obs, runtime, tools  # noqa: E402,F401
# HMC's copy, held before the app is imported: `runtime.start()` then does not reach for a
# network that is not there.
runtime.use({}, [])
from backend.main import app                         # noqa: E402

VERSION = VERSION_FILE.read_text().strip()

# THE SUITE RUNS UNDER THE MOUNT TOO (HMTREE_BASE_PATH=/hmtree, the second invocation in
# test_mount_s4b.py). `MountMiddleware` answers 404 to anything outside BASE, so a test written
# with bare paths would otherwise pass standalone and 404 mounted. Every request is sent under
# BASE here instead of each test spelling `_u(...)`; a path already under BASE is left as it is.
from backend import mount as _mount                  # noqa: E402
if _mount.BASE:
    _send = TestClient.request

    def _under_base(self, method, url, *a, **kw):
        if isinstance(url, str) and url.startswith("/") and not url.startswith(_mount.BASE + "/") \
                and url != _mount.BASE:
            url = _mount.BASE + url
        return _send(self, method, url, *a, **kw)
    TestClient.request = _under_base


# ----------------------------------------------------------------- database

def _wipe():
    c = db.conn()
    names = [r["name"] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    assert names, "no tables found — the schema is not where this thinks it is"
    c.execute("PRAGMA foreign_keys=OFF")
    for n in names:
        c.execute(f"DELETE FROM {n}")
    c.execute("PRAGMA foreign_keys=ON")
    c.commit()


@pytest.fixture(scope="session", autouse=True)
def _schema():
    db.init()
    yield


@pytest.fixture(autouse=True)
def _clean(_schema):
    _wipe()
    runtime.use({}, [])          # every test starts with HMC holding nothing and nobody
    yield


# ------------------------------------------------------------------ clients

def _u(path: str) -> str:
    """A bare root-relative path under the mount: `mount.BASE` is "" standalone and "/hmtree" in
    the second invocation (HMTREE_BASE_PATH), so the same file passes under both."""
    from backend import mount
    return mount.BASE + path


def hmc_people(*handles, level="user"):
    """Add people to HMC's list (`app/state` people), the way a test's choices come from HMC."""
    for h in handles:
        runtime.STATE.people.append({"handle": h, "display": h.capitalize(),
                                     "email": f"{h}@example.test", "level": level})


def _client_for(username, role):
    """A signed-in client: HMC lists the person and their token carries the level.

    `role` is the old word: "admin" is level admin, anything else an ordinary person (`user`)."""
    level = "admin" if role == "admin" else "user"
    if username not in runtime.people():
        hmc_people(username, level=level)
    c = TestClient(app)
    hmc.sign_in(c, username, level)
    return c


@pytest.fixture
def account():
    """`account("ani")` → a signed-in person. `account("x", "admin")` → an administrator."""
    return _client_for


@pytest.fixture
def editor():
    return _client_for("ani", "editor")


@pytest.fixture
def other():
    """A second person with no grant on anything the first one owns."""
    return _client_for("vartan", "editor")


@pytest.fixture
def admin():
    return _client_for("arev", "admin")


@pytest.fixture
def anon():
    return TestClient(app)


@pytest.fixture
def governor():
    """HMC acting for itself, by `Authorization: Bearer` as HMC calls an app."""
    c = TestClient(app)
    c.headers.update(hmc.bearer(hmc.governor_token()))
    c.headers["X-HM-Actor"] = "arev"
    return c


# ------------------------------------------------------------------ helpers

def memberships(pid):
    """The tree ids `pid` belongs to. Empty means invisible everywhere."""
    return sorted(r["tree_id"] for r in db.conn().execute(
        "SELECT tree_id FROM person_tree WHERE person_id=?", (pid,)))


def new_tree(client, name="Семья"):
    r = client.post("/api/trees", json={"name": name})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def add_person(client, given, surname="", **kw):
    r = client.post("/api/person", json={"given": given, "surname": surname, **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def graph_ids(client, tree):
    r = client.get("/api/graph", params={"tree": tree})
    assert r.status_code == 200, r.text
    return {p["id"] for p in r.json()["people"]}
