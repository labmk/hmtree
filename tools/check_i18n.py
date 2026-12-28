#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""The catalogues carry the same keys, and every placeholder survives.

WHY THIS EXISTS. `t()` falls back to English for a key a catalogue does not
have, which is the right behaviour at runtime — a half-finished translation
degrades to mixed language instead of blank labels — and it is exactly what
makes a gap invisible. Nobody reads Armenian on the settings panel to notice
that four labels came back in English. hmkit `blocks/i18n.md` said for weeks
that "hmtree runs tools/check_i18n.py in CI for exactly this"; it did not, and
the catalogues were in sync by hand and by luck (435 keys each, measured
2026-09-12; 486 on 2026-09-20).

The template is `en.json` and it is the canonical list, in both directions:

* a key the template has and a translation lacks is a **gap** — a string that
  will silently appear in English;
* a key a translation has and the template lacks is an **orphan** — almost
  always a rename that stopped after the first file, and dead weight after
  that. `verify_keys.py` checks the other axis (every `t(key)` in the
  interface names a string that exists); this one checks the catalogues
  against each other.

Placeholders are checked because `{name}` is not translated prose: a
translation that drops it loses the person the sentence is about, and one that
invents `{n}` renders the brace text to the family.

    python3 tools/check_i18n.py

Exit 0 and a count when the catalogues agree; exit 1 and every problem listed
otherwise — all of them, not the first, because fixing these one CI run at a
time is how a five-key drift takes five pushes.
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(HERE, "backend", "i18n")
TEMPLATE = "en"

PLACEHOLDER = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")


def load(path):
    """Parse one catalogue, or return the parse error as a problem."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    problems = []
    cats = {}

    for path in sorted(glob.glob(os.path.join(I18N, "*.json"))):
        code = os.path.splitext(os.path.basename(path))[0]
        try:
            cats[code] = load(path)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            # A catalogue that does not parse takes the language out of
            # Settings entirely at runtime, with nothing on screen to say so.
            problems.append(f"{code}.json: does not parse — {e}")

    if TEMPLATE not in cats:
        print(f"--- {TEMPLATE}.json is missing; it is the template ---")
        return 1

    for code, cat in sorted(cats.items()):
        meta = cat.get("_meta") or {}
        if meta.get("code") != code:
            problems.append(
                f"{code}.json: _meta.code is {meta.get(code)!r}, not {code!r} — "
                "the file name is what i18n.py scans by"
            )
        if not (meta.get("label") or "").strip():
            problems.append(f"{code}.json: _meta.label is empty — Settings lists it by that label")
        if not isinstance(cat.get("strings"), dict):
            problems.append(f"{code}.json: no strings object")

    template = cats[TEMPLATE].get("strings", {})
    for key, value in sorted(template.items()):
        if not str(value).strip():
            problems.append(f"{TEMPLATE}.json: {key} is empty")

    for code, cat in sorted(cats.items()):
        if code == TEMPLATE:
            continue
        strings = cat.get("strings")
        if not isinstance(strings, dict):
            continue

        for key in sorted(set(template) - set(strings)):
            problems.append(f"{code}.json: missing {key} — falls back to English, invisibly")
        for key in sorted(set(strings) - set(template)):
            problems.append(f"{code}.json: {key} is not in {TEMPLATE}.json — renamed, or dead")

        for key in sorted(set(template) & set(strings)):
            want = set(PLACEHOLDER.findall(str(template[key])))
            got = set(PLACEHOLDER.findall(str(strings[key])))
            for lost in sorted(want - got):
                problems.append(f"{code}.json: {key} drops {lost}")
            for invented in sorted(got - want):
                problems.append(f"{code}.json: {key} invents {invented} — it renders as literal text")
            if not str(strings[key]).strip():
                problems.append(f"{code}.json: {key} is empty")

    langs = ", ".join(sorted(cats))
    print(f"  {len(template)} keys in {TEMPLATE}.json, against {langs}")
    if problems:
        print()
        for p in problems:
            print(f"  {p}")
        print(f"\n--- {len(problems)} problems ---")
        return 1
    print("\n--- 0 problems ---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
