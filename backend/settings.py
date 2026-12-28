# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""The settings hmtree declares to HMC (contract 2.0, hmkit spec.md §1 `settings`; hmtree#163).

HMC stores every value and shows them in Settings, Apps, hmtree; the app pulls them
(runtime.py). The document declares them as `settings`, the same `hm-settings/1` items
`admin.schema` served until 3.00.0, which is gone: nothing here is edited inside the app.

"""
from __future__ import annotations

from . import access, purposes

INSTANCE_SETTINGS = [
    {"key": "theme", "layer": "instance", "type": "enum", "choices": list(access.THEMES),
     "default": "auto", "ref": "hm/theme", "label": "Theme", "group": "look",
     "help": "auto follows each device's light or dark"},
    {"key": "default_open_to_linking", "layer": "instance", "type": "bool", "default": True,
     "label": "New trees open to linking", "group": "trees",
     "help": "whether a tree a person creates may take part in cross-tree link proposals"},
] + purposes.schema_entries()

KEYS = tuple(s["key"] for s in INSTANCE_SETTINGS)
