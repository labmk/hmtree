# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Base-path mounting (hmkit contract/spec.md §1 & §2). Ported from hmedia's `app/mount.py`, itself ported
from hmbi's/hmtrip's — same shape, so a person who has read one reads the
others for free.

`HMTREE_BASE_PATH` is where a request arrives under, because the same image
answers at `/` standalone and at `/hmtree/` mounted under HMC's one origin.
The name this install goes by comes from the same value (`NAME`).

`BASE` is `""` for `/` and `/hmtree` otherwise, so `url(p) = BASE + p` is
exactly `p` when standalone — "standalone behaviour must not change" is this
line, not a second code path to keep in step.
"""
from __future__ import annotations

import os
import re
import sys

_BASE_PATTERN = re.compile(r"^/[a-z][a-z0-9]{1,23}$")


def _base_path() -> str:
    raw = os.environ.get("HMTREE_BASE_PATH", "/")
    if raw == "/":
        return ""
    if not _BASE_PATTERN.match(raw):
        sys.exit(
            "HMTREE_BASE_PATH must be \"/\" or \"/<name>\" matching "
            f"^/[a-z][a-z0-9]{{1,23}}$ (hmkit contract/spec.md §2), got {raw!r}"
        )
    return raw


# Computed once at import, like every other environment-read constant in this
# app (`config.py`'s MOVED_TO_ADMINISTRATION check runs at the same time) —
# tests that need a different value monkeypatch the environment and
# `importlib.reload(mount)`.
BASE = _base_path()
# Instance-clean (hmkit contract 2.23, spec.md §2 rule 8): HMC may run this image twice, as
# /hmtree and /hmtree2. Everything hmtree names itself by (the contract's `app`, the token's
# apps entry, hm:// URIs, storage and cache names, its HMC app key) is NAME, never a literal.
NAME = BASE.lstrip("/") or "hmtree"


def base() -> str:
    """`BASE`, through a function rather than a bare import — a bare
    `from .mount import BASE` copies today's value and goes stale across a
    test's `importlib.reload(mount)`, where a function stays live because its
    own `__globals__` is this module's (reloaded) namespace."""
    return BASE


def url(p: str) -> str:
    """`BASE + p` for a root-relative `p`.

    Every emitted root-relative URL goes through this: HTML href/src/action,
    every redirect, `Location` headers, the manifest's icon URLs, and
    anything else the server writes into a response body.
    """
    assert p.startswith("/"), f"url() takes a root-relative path, got {p!r}"
    return BASE + p


class MountMiddleware:
    """Outermost ASGI middleware; a no-op with BASE empty.

    With a non-empty BASE: `BASE` alone redirects 308 to `BASE/`, and `/`
    302 to `BASE/`; `BASE/...` is served with the prefix stripped from
    `scope["path"]`, so every route underneath sees the same path it would
    standalone; anything else is 404
    — HMC is the only thing that may put another app's traffic on this
    origin, and it always addresses this deployment under `BASE`.

    `scope["root_path"]` is deliberately NOT set. Starlette's `Mount` (the
    `/assets` and `/static` file mounts) resolves a file by removing
    `root_path + <mount prefix>` from `scope["path"]`; with the path already
    stripped here AND a root_path of `BASE`, the prefix it removes ("/hmtree/
    assets") is never at the front of "/assets/x", so every mounted file was a
    404 under `BASE` while every plain route worked. Found by running
    mount-check against a live instance: the contract icon and the bundle
    404ed, which no TestClient route test touched. Nothing in this app reads
    `root_path` (no `url_for`, no redirect built from it), so leaving it empty
    costs nothing.
    """

    def __init__(self, app):
        self.app = app

    def __getattr__(self, name):
        """Transparent access to the wrapped app for everything this class
        does not define itself. `main.py` reassigns its module-level `app`
        to `MountMiddleware(app)` so uvicorn serves through it, and
        `tests/conftest.py` does `from backend.main import app` and drives it
        with `TestClient(app)` — a raw ASGI wrapper with no such attribute
        would break every test that reaches for `app.dependency_overrides`
        or similar FastAPI-specific attributes."""
        return getattr(self.app, name)

    async def __call__(self, scope, receive, send):
        if not BASE or scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path == BASE:
            await _redirect(send, BASE + "/")
            return
        if path == "/":
            # Only the deployment's own hostname ever sends "/" here: on
            # HMC's origin Traefik gives "/" to HMC. So the LAN break-glass
            # address keeps working while mounted. 302, not 308: unenroll
            # takes the base path away again.
            await _redirect(send, BASE + "/", 302)
            return
        if path.startswith(BASE + "/"):
            scope = dict(scope)
            scope["path"] = path[len(BASE):]
            await self.app(scope, receive, send)
            return
        await _not_found(send)


async def _redirect(send, location: str, status: int = 308) -> None:
    await send({"type": "http.response.start", "status": status,
               "headers": [(b"location", location.encode())]})
    await send({"type": "http.response.body", "body": b""})


async def _not_found(send) -> None:
    await send({"type": "http.response.start", "status": 404,
               "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"not found"})
