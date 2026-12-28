#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""A field's description is one short sentence (hmkit blocks/ui.md).

Operator, 2026-09-12. These screens had drifted to **26 of 42 descriptions
over the line**, worst case 38 words across two sentences, and every long one
had grown the same way: by justifying a DECISION on screen. That argument
belongs in the code, where the next developer reads it.

    python3 tools/verify_descriptions.py

**The cap differs by language on purpose.** One sentence everywhere - that is
about the screen, and it is the same screen in every language. The 14-word cap
applies to the languages this project AUTHORS (en, ru); a translation that
runs long is a matter for whoever supplies it, and word counts are not
comparable across languages anyway. Being explicit about that beats a check
that fails on Armenian for being Armenian.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(HERE, "backend", "i18n")

AUTHORED = {"en", "ru"}
MAX_WORDS = 14
MAX_PLACEHOLDER_WORDS = 6
DESCRIPTIVE = re.compile(r"(Hint|Note|Help)$")
PLACEHOLDER = re.compile(r"Ph$")

# Prose, not a field's description: sections meant to be read as prose.
EXEMPT = {"aboutBody", "privacyBody", "helpBody"}

problems = []


def sentences(text):
    """ARMENIAN ENDS A SENTENCE WITH `։` (U+0589), not with a full stop.

    The first version of this split on `[.!?]` only, so an Armenian string of
    two sentences counted as one and passed — the check was measuring Latin
    punctuation and calling it prose. It was found by writing a two-sentence
    hint in all three languages and watching exactly two of them fail.

    `։` is the Armenian full stop; `՜` and `՞` are its exclamation and question
    marks, which sit INSIDE the word rather than after it, so they are
    deliberately not split points — splitting on them would cut a question in
    half and report one sentence as two.
    """
    return len([s for s in re.split(r"(?<=[.!?\u0589])\s+", text.strip()) if s])


def main():
    for name in sorted(os.listdir(I18N)):
        if not name.endswith(".json"):
            continue
        code = name[:-5]
        d = json.load(open(os.path.join(I18N, name), encoding="utf-8"))
        strings = d.get("strings", {})
        over = []
        for key, value in strings.items():
            if not isinstance(value, str) or key in EXEMPT or "<" in value:
                continue
            words = len(value.split())
            if PLACEHOLDER.search(key):
                if words > MAX_PLACEHOLDER_WORDS:
                    over.append(f"{key} ({words}w, placeholder)")
                continue
            if not DESCRIPTIVE.search(key):
                continue
            if sentences(value) > 1:
                over.append(f"{key} ({sentences(value)} sentences)")
            elif code in AUTHORED and words > MAX_WORDS:
                over.append(f"{key} ({words}w)")
        if over:
            problems.append(f"{code}: {', '.join(over)}")
            print(f"  FAIL {code}: {len(over)} over")
            for o in over:
                print(f"        {o}")
        else:
            print(f"  ok   {code}: {len(strings)} strings, none over")

    print(f"\n--- {len(problems)} problems ---")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
