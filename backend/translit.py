# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Searching a Cyrillic and Armenian tree from a Latin keyboard.

`Stell` has to find `Стелла`, because the phone in someone's hand is often set
to English and switching layouts to look somebody up is enough friction to stop
people looking. It has to work the other way too — `Стелл` finding a person
recorded as `Stella` — and both are the same problem seen from two sides.

SO THERE IS ONE CANONICAL FORM, NOT A LIST OF VARIANTS. Everything is reduced
to a Latin skeleton, and the search compares skeleton to skeleton. Expanding
the query into "the Cyrillic spelling, the Latin spelling, the original" was
the alternative: three times the SQL, and still wrong whenever a name was
stored in the script nobody guessed.

The mapping is one convention, not every convention. `ш` becomes `sh` and `щ`
becomes `sch`, so somebody typing `Shukin` for `Щукин` still misses — the
skeleton is a large improvement, not a phonetic engine, and the app's own
`matched` list shows which field answered so a near miss is visible rather
than mysterious.
"""

# Russian/Ukrainian Cyrillic. Multi-letter values first is not required — the
# table is applied per character — but the digraphs are what make the result
# readable to someone typing English.
CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "і": "i", "й": "y", "к": "k", "л": "l",
    "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ґ": "g", "є": "e", "ї": "i",
}

# Armenian. The household's surnames are Armenian even where the given names
# are Russian, so a tree spelled in one script is searched in the other.
ARM = {
    "ա": "a", "բ": "b", "գ": "g", "դ": "d", "ե": "e", "զ": "z", "է": "e",
    "ը": "y", "թ": "t", "ժ": "zh", "ի": "i", "լ": "l", "խ": "kh", "ծ": "c",
    "կ": "k", "հ": "h", "ձ": "dz", "ղ": "gh", "ճ": "ch", "մ": "m", "յ": "y",
    "ն": "n", "շ": "sh", "ո": "o", "չ": "ch", "պ": "p", "ջ": "j", "ռ": "r",
    "ս": "s", "վ": "v", "տ": "t", "ր": "r", "ց": "c", "ու": "u", "փ": "p",
    "ք": "q", "օ": "o", "ֆ": "f", "և": "ev",
}

# Latin letters that carry the same sound as a digraph above, folded so a name
# typed either way lands on the same skeleton.
LATIN_FOLD = {"ё": "e", "ä": "a", "ö": "o", "ü": "u", "é": "e", "è": "e",
              "á": "a", "à": "a", "í": "i", "ó": "o", "ú": "u", "ñ": "n",
              "ç": "c", "ş": "s", "ğ": "g", "ı": "i"}

_MAP = {**CYR, **ARM, **LATIN_FOLD}


def skeleton(s):
    """A Latin, lowercase, punctuation-free form of `s`.

    Deterministic, which is what lets SQLite use it as a registered function
    inside a query. Unknown characters are kept if they are alphanumeric and
    dropped otherwise, so a hyphenated or apostrophised name still matches the
    same name typed plainly.
    """
    if not isinstance(s, str):
        return ""
    out = []
    i = 0
    low = s.lower()
    while i < len(low):
        # "ու" is the only two-character source, and it must beat "ո" alone.
        pair = low[i:i + 2]
        if pair in _MAP:
            out.append(_MAP[pair]); i += 2; continue
        ch = low[i]
        i += 1
        if ch in _MAP:
            out.append(_MAP[ch])
        elif ch.isalnum():
            out.append(ch)
        elif ch.isspace():
            out.append(" ")
        # everything else — hyphens, apostrophes, dots — is dropped
    return "".join(out)
