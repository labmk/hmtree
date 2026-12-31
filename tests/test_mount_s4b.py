# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""S4b hmtree: mount and the contract document (docs/architecture.md, "Mounting"
4, 7; managed only since hmtree#163, so the sign-in, `admin.*` and governed-mode tests that
lived here went with the code they pinned: `test_identity.py`, `test_menu.py` and
`test_admin_backup.py` carry the managed-only equivalents). Mirrors hmedia's `backend/tests/
test_mount_s4.py` in shape, adapted to hmtree's own conftest (`admin`, `editor`, `other`,
`anon` fixtures, raw-sqlite `db.conn()`).

RUN TWICE, AS TWO PROCESSES (the "Tests and gate" section): once with no
environment set, and once with `HMTREE_BASE_PATH=/hmtree`. Every assertion
here reads `mount.BASE` rather than a hardcoded `/`, so the same file passes
under both invocations — `mount.BASE` is read ONCE at import, like every
other environment constant in this app (`conftest.py`'s own comment on
`HMTREE_DB` etc.), so switching modes mid-process is not attempted here.

The web half (docs/architecture.md, "Mounting": the placeholder in index.html and sw.js, the
`hmtree:` cache names, the built bundle) is covered at the bottom. Those
tests read the real `web/dist` and skip in a checkout that has not built it.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from backend import mount

from conftest import FRONTEND_IS_REAL, VERSION   # noqa: E402

_HERE = Path(__file__).resolve().parent
VENDOR_TOOLS = _HERE.parent / "vendor" / "hmkit" / "tools"
assert (VENDOR_TOOLS / "hmcontract.py").is_file(), f"no vendor/hmkit/tools at {VENDOR_TOOLS}"
sys.path.insert(0, str(VENDOR_TOOLS))
import hmcontract as hc   # noqa: E402

CONTRACT_URL = "/.well-known/hm-app.json"


def _u(path: str) -> str:
    """A bare root-relative path. `client` (the plain `TestClient` fixtures
    from `conftest.py`) has no `base_url` mount prefix baked in — unlike
    hmedia's async client — so every path here is prefixed by hand with
    `mount.BASE`, which is "" standalone and "/hmtree" under the second
    invocation."""
    return mount.BASE + path


# --------------------------------------------------------------- contract

def test_contract_document(anon):
    r = anon.get(_u(CONTRACT_URL))
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] == "application/json"
    doc = r.json()
    errs = hc.validate(doc)
    assert errs == [], errs
    # THE ONE PLACE THE CONTRACT NUMBER IS PINNED. Seven other files used to
    # assert it too, so every contract bump edited eight tests for one fact
    # (1.29 to 1.33 in four days); they check what the document declares,
    # this checks which contract it is.
    assert doc["contract"] == "2.36"
    assert doc["app"] == mount.NAME
    # spec.md §1: base_path must equal the path the document was fetched under;
    # `MountMiddleware` strips BASE before the route runs, so mount.BASE is that path.
    assert doc["base_path"] == (mount.BASE or "/")
    assert doc["health"] == "healthz"
    assert doc["anonymous"] is False
    assert doc["sso"] == {"accepts": "hm-access/1"}
    assert doc["managed_by"] == "hmc" and doc["menu"] == "api/menu"
    assert doc["admin"] == {"backup": "api/admin/hmc/backup"}, "no admin.schema/config/users"
    # Every URL is relative: no leading "/" anywhere the schema calls "rel".
    for key in ("health", "icon"):
        if key in doc:
            assert not doc[key].startswith("/"), f"{key} must be base-relative"


def test_a_second_install_names_itself_by_its_base(tmp_path):
    """Instance-clean (hmkit contract 2.23, spec.md §2 rule 8): mounted at /hmtree2, every name
    hmtree gives itself is hmtree2. A fresh interpreter: the names are read once, at import."""
    code = (
        "from backend import main, mount, obs, routing, sync, views\n"
        "assert (mount.NAME, sync.APP, obs.SERVICE) == ('hmtree2',) * 3\n"
        "assert views.VIEWS['entities'][0]['layouts'][0] == 'custom:hmtree2.canvas'\n"
        "assert routing.parse('hm://hmtree2/person/1') == ('person', 1)\n"
        "assert routing.parse('hm://hmtree/person/1') is None\n"
        "assert main.DISPLAY == 'HMTree · Anna'\n")
    env = {**os.environ, "HMTREE_BASE_PATH": "/hmtree2", "HMTREE_DISPLAY_NAME": "HMTree · Anna",
           "HMTREE_DB": str(tmp_path / "t.sqlite")}
    r = subprocess.run([sys.executable, "-c", code], env=env, cwd=_HERE.parent, capture_output=True,
                       text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]


# ------------------------------------------------------------------ health

def test_healthz_shape(anon):
    r = anon.get(_u("/healthz"))
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_healthz_503_when_db_unreachable(anon, monkeypatch):
    from backend import main as main_mod

    class _Boom:
        def execute(self, *a, **kw):
            raise RuntimeError("db is gone")

    monkeypatch.setattr(main_mod.db, "conn", lambda: _Boom())
    r = anon.get(_u("/healthz"))
    assert r.status_code == 503
    assert r.json() == {"ok": False}


# ---------------------------------------------------------- no placeholder

def test_no_placeholder_reaches_a_served_file(anon):
    for path in ("/", "/sw.js", "/static/manifest.webmanifest"):
        r = anon.get(_u(path))
        if r.status_code != 200:
            continue
        body = r.text
        assert "__HMTREE_BASE__" not in body
        assert "__VERSION__" not in body


# ------------------------------------------------------------ the web half
#
# docs/architecture.md, "Mounting". The placeholder is `/__HMTREE_BASE__` WITH its slash, so
# standalone it collapses to "" and never yields `//static` (a protocol-
# relative URL to a host named "static").

needs_bundle = pytest.mark.skipif(not FRONTEND_IS_REAL, reason="no built web/dist in this tree")
SW_SRC = _HERE.parent / "web" / "public" / "sw.js"
DIST = _HERE.parent / "web" / "dist"


@needs_bundle
def test_index_carries_the_base_in_both_places(anon):
    r = anon.get(_u("/"))
    assert r.status_code == 200
    body = r.text
    assert "__HMTREE_BASE__" not in body
    # `<base href>` is what resolves the build's relative `./assets/...` from a
    # deep link such as BASE/person/1; the meta is what base.ts reads.
    assert f'<base href="{mount.BASE}/">' in body
    assert f'<meta name="hm-base" content="{mount.BASE}">' in body
    assert f'href="{mount.BASE}/static/manifest.webmanifest"' in body
    assert "//static" not in body.replace("https://", "")


@needs_bundle
def test_a_deep_link_serves_the_same_shell(anon):
    r = anon.get(_u("/person/1"))
    assert r.status_code == 200
    assert f'<base href="{mount.BASE}/">' in r.text


@needs_bundle
def test_hm_bar_is_in_the_body_and_nothing_is_inline(anon):
    body = anon.get(_u("/")).text
    assert body.index("<hm-bar>") < body.index('id="root"')
    # mount rule 1: no inline script (script-src 'self').
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", body)
    assert not re.search(r"\son[a-z]+=", body)


@pytest.mark.skipif(not FRONTEND_IS_REAL, reason="sw.js and icons.json come from the built bundle; CI's tests job has the stub")
def test_sw_is_substituted_and_namespaced(anon):
    r = anon.get(_u("/sw.js"))
    assert r.status_code == 200
    body = r.text
    assert "__HMTREE_BASE__" not in body
    assert "__VERSION__" not in body
    assert f"const BASE = '{mount.BASE}'" in body
    assert f"const VERSION = '{VERSION}'" in body


def _code_lines(src: str):
    """sw.js source without `//` and block comments, so a comment that
    mentions `caches.delete` does not count as a call."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return [ln for ln in src.splitlines() if not ln.strip().startswith("//")]


def test_sw_deletes_only_its_own_caches():
    """Cache Storage is per origin, and under HMC the origin is shared: a
    sweep that deletes a name outside the install's prefix (or the two legacy prefixes)
    is another app's outage. Static, because the failure only shows on a
    phone that has two apps' caches in it."""
    src = SW_SRC.read_text(encoding="utf-8")
    assert "const NAME = BASE.slice(1) || 'hmtree'" in src and "const PREFIX = NAME + ':'" in src
    assert "const LEGACY = ['hmtree-shell-', 'hmtree-assets-']" in src
    assert "const SHELL = `${PREFIX}shell-${VERSION}`" in src
    assert "const ASSETS = `${PREFIX}assets-${VERSION}`" in src
    deletes = [ln for ln in _code_lines(src) if "caches.delete(" in ln]
    assert len(deletes) == 3          # activate, signout, uninstall
    for ln in deletes:
        assert re.search(r"\b(ours|legacy)\(k\)", ln), f"unguarded delete: {ln.strip()}"
    # And every open() names one of the prefixed constants, never a literal.
    for ln in _code_lines(src):
        for m in re.finditer(r"caches\.open\(([^)]*)\)", ln):
            assert m.group(1).strip() in ("SHELL", "ASSETS"), ln.strip()


def test_sw_paths_hang_off_base():
    src = "\n".join(_code_lines(SW_SRC.read_text(encoding="utf-8")))
    # A path test or precache URL that is not BASE-prefixed answers another
    # app's requests from this app's cache.
    for lit in ("'/assets/'", "'/static/", "'/api/", "'/ping'", "'/metrics'", "'/healthz'"):
        for m in re.finditer(re.escape(lit), src):
            assert src[max(0, m.start() - 8):m.start()].rstrip().endswith("BASE +"), \
                f"{lit} not prefixed by BASE in sw.js"


@pytest.mark.skipif(not (DIST / "assets").is_dir(), reason="no built web/dist in this tree")
def test_built_bundle_has_no_bare_root_relative_url():
    """The same rule hmkit tools/mount-check applies to shipped JS: a quoted
    `/api`, `/static`, `/assets`, `/sw.js` is only acceptable as the right-
    hand side of a `+` (BASE + '/api/x'). Bare, it lands in another app when
    mounted. (`/ping` is not in the list: vendored netdot.js keeps it as a
    default that is never used, because NetDot passes `ping: BASE + '/ping'`.)"""
    bare = re.compile(
        r"(?<![\w)\]]\s\+\s)(?<![\w)\]]\+\s)(?<![\w)\]]\s\+)(?<![\w)\]]\+)"
        r"([\"'`])(/(?:api|assets|static|sw\.js|healthz)\b[^\"'`\s]*)\1")
    bad = []
    for f in sorted((DIST / "assets").glob("*.js")):
        text = f.read_text(encoding="utf-8", errors="replace")
        bad += [(f.name, m.group(2)) for m in bare.finditer(text)]
        assert "__HMTREE_BASE__" not in text, f"{f.name} carries the placeholder"
    assert bad == [], bad[:10]


def test_version_is_readable_signed_out_and_says_nothing_else(anon):
    r = anon.get(_u("/api/version"))
    assert r.status_code == 200
    assert set(r.json()) == {"version"}


@pytest.mark.skipif(not FRONTEND_IS_REAL, reason="sw.js and icons.json come from the built bundle; CI's tests job has the stub")
def test_file_mounts_answer_under_the_base(anon):
    """`/assets` and `/static` are Starlette Mounts, not routes, and a Mount
    resolves its file from `scope["root_path"]`: the first live run of
    mount-check found every one of them 404 under `/hmtree` while every route
    test passed. Read a real file from each, in whatever mode this runs."""
    static = anon.get(_u("/static/icons.json"))
    assert static.status_code == 200, static.status_code
    assert static.json()["svg"]
    assets = DIST / "assets"
    if assets.is_dir():
        name = next(p.name for p in assets.iterdir() if p.suffix == ".js")
        r = anon.get(_u(f"/assets/{name}"))
        assert r.status_code == 200, r.status_code
        assert "javascript" in r.headers["content-type"]
