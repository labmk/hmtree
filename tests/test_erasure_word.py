"""The word a person is told to type to delete their account is a word the
server accepts, in every shipped language.

The prompt lives in `backend/i18n/<lang>.json` and the list of accepted words
in `me_delete`; nothing joined the two, so adding a language meant a prompt
that asked for a word the route refused with "type the confirmation word".
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import _u

I18N = Path(__file__).resolve().parent.parent / "backend" / "i18n"
QUOTED = re.compile(r"[“„«\"]([^”“»\"]+)[”“»\"]")


@pytest.mark.parametrize("cat", sorted(I18N.glob("*.json")), ids=lambda p: p.stem)
def test_the_prompted_word_deletes(admin, account, cat):
    # `admin` is there so the leaving account is never the last administrator.
    prompt = json.loads(cat.read_text(encoding="utf-8"))["strings"]["erasureType"]
    word = QUOTED.search(prompt)
    assert word, f"{cat.stem}: no quoted word in {prompt!r}"
    me = account(f"leaving_{cat.stem}", "editor")
    r = me.post(_u("/api/me/delete"), json={"confirm": word.group(1)})
    assert r.status_code == 200, (cat.stem, word.group(1), r.status_code, r.text[:200])
