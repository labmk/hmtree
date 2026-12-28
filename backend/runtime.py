# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""What HMC holds for hmtree, pulled (hmkit contract/spec.md §4 App state, 2.0; hmtree#163).

HMC is the one store of the instance settings and of the people: the document declares `settings` (main.py INSTANCE_SETTINGS), HMC's
Settings page edits them, and this module holds the copy `hmstate.py` keeps current by a long
poll. Nothing here writes a value and nothing reaches the database: a secret lives in memory only
(spec §4, "never in its database, a log or a backup").

Why no owner flag any more: it existed so a value could be edited here OR in HMC and the two
agree. With one store there is nothing to agree.

`on_first(fn)` registers `fn()`, called once when the first copy arrives; `on_change(fn)`
registers `fn(before, after)`, called on the poll thread after each later copy. The app serves
before the first copy (hmstate: HMC reads the document from the running app, so waiting for HMC
first was a deadlock, hmtrip 2.42.0), so what needs HMC's values at start runs there, not at import.

Same shape as hmtrip's `app/settings_store.py`, plus `people()` and `level()`.
"""
from __future__ import annotations

import os

from . import hmstate, mount

STATE = None
_hooks: list = []
_first: list = []


class _Pulled(hmstate.AppState):
    def refresh(self, wait=0):
        # Not on the first copy: that is a start, not a change.
        before, first = dict(self.settings), self.version is None
        changed = super().refresh(wait)
        if changed:
            calls = [(fn, ()) for fn in _first] if first else \
                [(fn, (before, dict(self.settings))) for fn in _hooks]
            if first:
                print(f"[settings] first copy from HMC, {len(self.settings)} key(s)", flush=True)
            for fn, args in calls:
                try:
                    fn(*args)
                except Exception as e:      # a reaction failing must not stop the poll
                    print(f"[settings] hook failed: {type(e).__name__}", flush=True)
        return changed


class Fixed:
    """A copy that never changes: the tests' stand-in for HMC (`use`)."""
    def __init__(self, values: dict, people=None):
        self.settings, self.people, self.version = dict(values), list(people or []), "fixed"

    def stop(self):
        pass


def use(values: dict, people=None) -> None:
    """Tests only: hold `values` and `people` as HMC's copy."""
    global STATE
    STATE = Fixed(values, people)


def start() -> None:
    """The first copy and then the long poll, on a thread (hmstate.AppState.start): returns at
    once, every value unset until the copy. Call it after the hooks are registered. Without
    HMTREE_HMC_URL and HMTREE_HMC_APP_KEY hmtree refuses to start (RuntimeError from hmstate):
    it runs only under HMC."""
    global STATE
    if STATE is not None:
        return
    STATE = _Pulled(os.environ.get("HMTREE_HMC_URL"), os.environ.get("HMTREE_HMC_APP_KEY"), mount.NAME)
    STATE.start()


def on_change(fn) -> None:
    _hooks.append(fn)


def on_first(fn) -> None:
    _first.append(fn)


def have_copy() -> bool:
    return STATE is not None and STATE.version is not None


def value(key: str):
    """The typed value HMC holds (its default when nothing is set), None when unset."""
    return STATE.settings.get(key) if STATE is not None else None


def people() -> dict:
    """{handle: {"display", "email", "level"}} of the people who may use hmtree."""
    if STATE is None:
        return {}
    return {p["handle"]: {"display": p.get("display") or p["handle"], "email": p.get("email"),
                          "level": p.get("level")} for p in STATE.people}


def level(handle: str):
    """`user`, `admin`, or None for someone HMC does not list (or before the first copy)."""
    lv = people().get(handle, {}).get("level")
    return lv if lv in ("user", "admin") else None
