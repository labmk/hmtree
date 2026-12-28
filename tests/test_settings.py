"""The settings are HMC's (hmtree#163): declared in the document, pulled, read by key.

A declared key reads HMC's copy and the declared default until it arrives; nothing about a value
touches the database, and a secret is never in a response."""
from __future__ import annotations

import sys
from pathlib import Path

from backend import access, purposes, runtime, settings
from conftest import _u

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "vendor" / "hmkit" / "tools"))
import hmcontract as hc   # noqa: E402


def test_settings_are_hm_settings_1_items(anon):
    doc = anon.get(_u("/.well-known/hm-app.json")).json()
    assert hc.settings_errors({"schema": "hm-settings/1", "settings": doc["settings"]}) == []
    assert hc.validate(doc) == []
    assert [s["key"] for s in doc["settings"]] == [
        "theme", "default_open_to_linking", "ai_ask", "ai_extract"]
    assert all(s["layer"] == "instance" for s in doc["settings"]), "no deploy-layer item is HMC's to edit"
    assert doc["managed_by"] == "hmc"


def test_the_keys_read_from_hmc_are_the_keys_declared():
    assert set(access.INSTANCE_KEYS) == set(settings.KEYS)


def test_a_declared_key_reads_hmcs_copy_and_the_default_until_then():
    assert access.get_setting("theme") == "auto" and access.get_setting("default_open_to_linking") is True
    runtime.use({"theme": "dark", "default_open_to_linking": False})
    assert access.get_setting("theme") == "dark" and access.get_setting("default_open_to_linking") is False


def test_a_new_tree_follows_the_default_hmc_holds(editor):
    runtime.STATE.settings["default_open_to_linking"] = False
    tid = editor.post(_u("/api/trees"), json={"name": "Закрытое"}).json()["id"]
    assert [t["open_to_linking"] for t in editor.get(_u("/api/trees")).json() if t["id"] == tid] == [0]


def test_a_purpose_is_always_obeyed_with_its_default_until_set():
    assert purposes.held("text.ask") == purposes.PURPOSES["text.ask"]["default"]
    runtime.STATE.settings["ai_ask"] = {"backend": "none", "model": None, "endpoint": None}
    assert purposes.held("text.ask")["backend"] == "none"
