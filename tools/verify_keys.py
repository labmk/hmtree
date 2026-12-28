#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""Every `t('key')` in the interface names a string that exists.

WHY THIS EXISTS. `t()` returns the key itself when it does not know one — which
is the right behaviour, because empty space is invisible and `passwordRule` on
screen is not. But nothing ever asked, so three of them shipped: the 2026-09-12
description sweep renamed keys to the `Hint` convention and left the callers
behind, and `needsCurrentPassword` had never had a string at all, in FOUR
places. All three were on the security panel, and all three had been read as
prose by whoever reviewed the sweep.

It is a text check and it runs in milliseconds, which is the argument for it:
the failure it catches is not subtle, it is just silent, and nothing was looking.

    python3 tools/verify_keys.py

`appName` is the one deliberate exception and it is asserted BY NAME rather
than by a pattern — the product name is not translated, and `i18n.ts` says so
in a comment next to it. An exception list that can be grown by a regular
expression stops being a list of exceptions.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(HERE, "backend", "i18n")
WEB = os.path.join(HERE, "web", "src")

# Never translated: the product's own name.
EXEMPT = {"appName"}

CALL = re.compile(r"\bt\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*\)")


def main():
    with open(os.path.join(I18N, "en.json"), encoding="utf-8") as fh:
        known = set(json.load(fh)["strings"])

    problems = []
    seen = 0
    for root, _dirs, files in os.walk(WEB):
        for name in files:
            if not name.endswith((".ts", ".tsx")):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            for key in CALL.findall(src):
                seen += 1
                if key in EXEMPT or key in known:
                    continue
                problems.append(f"{os.path.relpath(path, HERE)}: t('{key}') names no string "
                                f"- it renders as “{key}” on screen")

    # A SWEEP THAT FINDS NOTHING TO SWEEP IS NOT A PASS. If the call shape ever
    # changes, this file would go quietly green over an interface it is no
    # longer reading.
    if seen < 50:
        problems.append(f"only {seen} t(...) calls found - has the call shape changed?")

    print(f"  {seen} t(...) calls against {len(known)} strings")
    # PARITY BETWEEN THE CATALOGUES MOVED TO tools/check_i18n.py (2026-09-20).
    # It lived here as a postscript and checked only the key sets; the new file
    # owns that axis properly — placeholders, `_meta`, empty strings — and two
    # files reporting on the same thing is how one of them goes stale while
    # still printing a green line. This file owns exactly one question: does
    # every `t('key')` in the interface name a string that exists.

    print(f"\n--- {len(problems)} problems ---")
    for p in problems:
        print("  " + p)
    return 1 if problems else 0


sys.exit(main())
