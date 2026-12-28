# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""AI purposes (hmkit contract 1.7, spec.md §10; hmtree#109,
): the two jobs hmtree uses a model for, and which
model HMC says does each.

An app asks for a PURPOSE, never a model. hmtree declares:

* `text.ask`, setting `ai_ask`: the bot (`llm.py`). Questions over the tree
  and proposed edits; writes stay proposals applied after a confirm (B-4).
* `vision.extract`, setting `ai_extract`: a photographed hand-made chart
  read into people and links before the bot works on it. Not
  `vision.describe`: that is prose about a picture, and prose kept the names
  and lost the lines (contract 1.7).

THE VALUE ALWAYS APPLIES (hmtree#163): HMC holds both settings and answers
their declared default until a household chooses, so there is no app-side
provider picker, no owner flag and no "not held" path any more. A photograph
goes to the `vision.extract` model first and the `text.ask` model works on the
text.

`vision.extract` SPLITS A PHOTO TURN IN TWO, the way `readfile.py`
already works for spreadsheets: the vision model extracts, the person sees
the transcript, the `text.ask` model works on the text. Reason: HMC's `full`
tier holds `text.ask` on a model with no vision.

ITS CHOICES INCLUDE THE CLOUD ONES, AND THE PHOTOGRAPH THEN LEAVES THE HOUSE. The
local `qwen2.5vl:7b` read a chart's names and lost who is linked to whom, so
HMC defaults `vision.extract` to a cloud model and does not mark it
`local_only`. That reverses the 2026-10-07 "photos
stay local" decision for this one job: a household that keeps photographs
local sets the row to `ollama` or `none` in HMC's Models section.

`none` IS ALWAYS ACCEPTED and takes no model (spec §10). `text.ask` none turns
the chat off; `vision.extract` none refuses photographs and keeps text chat.
The tree, GEDCOM import and health are untouched either way.

The app holds no provider key and makes no provider call: each purpose goes through HMC's
gateway (`llm.py`, contract 2.19, 2.20), and HMC holds the keys and picks the model. The value
is still pulled, because `none` tells the app a feature is off before it asks.

The values are HMC's (runtime.py, read through `access.get_setting`).
"""
from __future__ import annotations

from typing import Any, Optional

from . import access

FIELDS = {"backend", "model", "endpoint"}

PURPOSES = {
    "text.ask": {
        "key": "ai_ask", "choices": ("ollama", "openai", "anthropic", "gemini"),
        "default": {"backend": "ollama", "model": "qwen2.5:7b-instruct", "endpoint": None},
        "label": "Tree assistant model",
        "help": "answers questions about the tree and proposes edits, applied only after a confirm",
    },
    "vision.extract": {
        "key": "ai_extract", "choices": ("ollama", "openai", "anthropic", "gemini"),
        "default": {"backend": "openai", "model": "gpt-6.1-sol", "endpoint": None},
        "label": "Chart photo reader",
        "help": "reads a photographed hand-made chart into people and links for the assistant",
    },
}
KEYS = {p["key"]: name for name, p in PURPOSES.items()}


def ref(purpose: str) -> str:
    return f"ai/{purpose}"


def schema_entries() -> list[dict]:
    return [{"key": p["key"], "layer": "instance", "type": "purpose", "ref": ref(name),
             "choices": list(p["choices"]), "default": dict(p["default"]),
             "label": p["label"], "help": p["help"], "group": "ai"}
            for name, p in PURPOSES.items()]


def normalise(purpose: str, value: Any) -> dict:
    """The stored form, or ValueError with the reason the 400 carries. HMC
    marks a holding ok only when the GET returns what it pushed, so a complete
    value comes back unchanged."""
    p = PURPOSES[purpose]
    if not isinstance(value, dict):
        raise ValueError("a purpose value is an object {backend, model, endpoint}")
    extra = sorted(set(value) - FIELDS)
    if extra:
        raise ValueError(f"unknown field {extra[0]!r}")
    backend = value.get("backend")
    if backend == "none":
        return {"backend": "none", "model": None, "endpoint": None}
    if not isinstance(backend, str) or backend not in p["choices"]:
        raise ValueError(f"backend must be one of {', '.join(p['choices'])} or none")
    model, endpoint = value.get("model"), value.get("endpoint")
    if model is not None and not isinstance(model, str):
        raise ValueError("model must be a string")
    if endpoint is not None and not isinstance(endpoint, str):
        raise ValueError("endpoint must be a string or null")
    endpoint = (endpoint or "").strip() or None
    if endpoint and not endpoint.startswith(("http://", "https://")):
        raise ValueError("endpoint must be an http(s) URL")
    if backend != "ollama":
        endpoint = None     # a cloud provider's endpoint is its own
    model = (model or "").strip()
    if not model:
        model = p["default"]["model"] if backend == p["default"]["backend"] else None
    return {"backend": backend, "model": model, "endpoint": endpoint}


def stored(purpose: str) -> Optional[dict]:
    raw = access.get_setting(PURPOSES[purpose]["key"])
    if not raw:
        return None
    try:
        return normalise(purpose, raw)
    except (ValueError, TypeError):
        return None     # a value HMC should not hold: the default beats a broken chat


def config_value(purpose: str) -> dict:
    """What the purpose does now: HMC's value, else the declared default."""
    return stored(purpose) or dict(PURPOSES[purpose]["default"])


def held(purpose: str) -> dict:
    """The value hmtree obeys: always one (the default until HMC's copy has a value)."""
    return config_value(purpose)
