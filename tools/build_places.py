#!/usr/bin/env python3
"""Build data/places.sqlite — the offline country and city list.

RUN THIS BY HAND, COMMIT THE RESULT. It is not part of the image build.
hmtrip learned that the expensive way (`:v55`): its station reference was
assembled from two upstream CSVs on every build, so a deploy needed both hosts
up and generous, and one answered HTTP 429 after a day of rebuilds and nothing
could ship. Derived data has no business being fetched at build time.

    python3 tools/build_places.py /path/to/downloads
    git add data/places.sqlite

Inputs, downloaded once into that directory:

    https://download.geonames.org/export/dump/cities15000.zip   (CC BY 4.0)
    https://download.geonames.org/export/dump/alternateNamesV2.zip
    https://download.geonames.org/export/dump/countryInfo.txt
    https://raw.githubusercontent.com/unicode-org/cldr-json/main/cldr-json/
        cldr-localenames-full/main/<lang>/territories.json      (Unicode licence)

WHY TWO SOURCES. GeoNames knows where places are; it does NOT reliably know
what they are called in a given language at country level. CLDR does, and its
territory names are the ones every operating system shows. Countries therefore
come from CLDR and cities from GeoNames.

WHY NOT FILTER ALTERNATE NAMES BY SCRIPT. It is tempting — cities15000.txt
already carries a comma list of alternate names, and picking the Cyrillic ones
looks like Russian for free. It is not. Measured on this data: the first
Cyrillic alternate for Moscow is `Маскав` and for Yerevan it is `Єреван`,
which are Bashkir and Ukrainian. Cyrillic is a script, not a language, and a
family tree that tells an Armenian family their capital is called `Єреван` in
Russian is worse than one that says `Yerevan`. So the 780 MB alternate-names
dump is read for its `isolanguage` column, which is the only thing that
actually answers the question, and `isPreferredName` breaks ties.
"""
import json, os, sqlite3, sys, unicodedata

LANGS = ("en", "ru", "hy")


def fold(s: str) -> str:
    """What a search matches against: lowercase, unaccented, no punctuation.

    NFKD, not NFD, and Armenian is the reason. `Երևան` and `Երեւան` are the
    same word — the first uses U+0587, the ligature ech-yiwn, and the second
    spells it out. GeoNames holds both and a phone keyboard types the first.
    U+0587 has a COMPATIBILITY decomposition, not a canonical one, so NFD
    leaves it alone and the two spellings never match; NFKD folds them
    together. Measured: with NFD, typing `Երև` returned nothing at all.

    Accent-stripping matters in both directions too — somebody types `Malaga`
    for `Málaga` — and it is done by decomposition rather than a table so it
    works for every script at once."""
    s = unicodedata.normalize("NFKD", s.strip().lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() or c.isspace() else " " for c in s).split())


def main(src: str, out: str):
    db = sqlite3.connect(out)
    db.executescript("""
    PRAGMA journal_mode=DELETE;      -- a committed file has no business with a WAL
    DROP TABLE IF EXISTS place;
    DROP TABLE IF EXISTS place_name;
    CREATE TABLE place (
      key        TEXT PRIMARY KEY,   -- 'c:AM' for a country, 'g:616052' for a city
      kind       TEXT NOT NULL,      -- country | city
      cc         TEXT NOT NULL,
      lat        REAL, lon REAL,
      population INTEGER NOT NULL DEFAULT 0,
      name       TEXT NOT NULL       -- the base name, used for any language
    );                               -- that has nothing better

    -- ONLY where a language differs from the base name. Most of these 34k
    -- cities have no Armenian spelling and many no Russian one, so storing a
    -- row per language per place meant holding the identical string three
    -- times: 103k rows and 12.3 MB, against 40k rows and a third of the size
    -- for the same answers. The file is committed and lives forever, so the
    -- duplication is worth removing once.
    CREATE TABLE place_name (
      key  TEXT NOT NULL,
      lang TEXT NOT NULL,
      name TEXT NOT NULL
    );

    -- Every spelling that should FIND this place, which is a different set
    -- from what is shown: somebody types the name they know — historic,
    -- transliterated, the other Armenian orthography — and should still land
    -- on the city, then see it under the name it goes by now.
    -- lang '*' matches in any interface language.
    CREATE TABLE place_fold (
      key  TEXT NOT NULL,
      lang TEXT NOT NULL,
      fold TEXT NOT NULL
    );
    """)

    # ---- countries: CLDR for the names, GeoNames for a point -----------------
    cc_point, cc_pop = {}, {}
    with open(os.path.join(src, "countryInfo.txt"), encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 8 or not f[0]:
                continue
            cc_pop[f[0]] = int(f[7] or 0)

    names = {}
    for lang in LANGS:
        d = json.load(open(os.path.join(src, f"terr-{lang}.json"), encoding="utf-8"))
        names[lang] = d["main"][lang]["localeDisplayNames"]["territories"]

    # A country's point is its most populous city, not a centroid: a centroid
    # can land in the sea (Indonesia) or in an empty quarter, and a pin that
    # marks nothing is worse than one that marks the place people mean.
    best_city = {}

    # ---- cities --------------------------------------------------------------
    keep = {}
    with open(os.path.join(src, "cities15000.txt"), encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            gid, name, cc = f[0], f[1], f[8]
            if not cc:
                continue
            pop = int(f[14] or 0)
            keep[gid] = (name, cc, float(f[4]), float(f[5]), pop)
            if pop > best_city.get(cc, (0,))[0]:
                best_city[cc] = (pop, float(f[4]), float(f[5]))

    # ---- the localised city names, from the only column that knows -----------
    # 780 MB read once, streamed, keeping only the ids we kept and the three
    # languages the interface speaks.
    # THE COLUMNS, written out because getting them one off is silent and I did
    # exactly that on the first pass: alternateNameId, geonameid, isolanguage,
    # alternate name, isPreferredName, isShortName, isColloquial, isHistoric,
    # from, to. Reading isPreferredName from index 5 instead of 4 cost Yerevan
    # its modern Armenian spelling — the file HAS `Երևան` flagged preferred,
    # and the build silently kept the older `Երեւան` instead. Nothing errors;
    # you just get the wrong name.
    I_GID, I_LANG, I_NAME, I_PREF, I_SHORT, I_COLLOQ, I_HIST = 1, 2, 3, 4, 5, 6, 7

    # display[gid][lang] = (name, preferred) — what is SHOWN.
    # search[gid][lang]  = {names}           — what is MATCHED.
    #
    # Those are deliberately different sets. Somebody types the spelling they
    # know, which may be historic (`Тифлис`), a transliteration, or the other
    # Armenian orthography; they should still find the city, and then see it
    # under the name it goes by now.
    display, search = {}, {}
    path = os.path.join(src, "alternateNamesV2.txt")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            if len(f) <= I_NAME:
                continue
            gid, lang, name = f[I_GID], f[I_LANG], f[I_NAME]
            if lang not in LANGS or gid not in keep or not name:
                continue
            # A comma-joined bundle of variants is one row in this file; it is
            # searchable but never a display name.
            variants = [v.strip() for v in name.split(",") if v.strip()]
            search.setdefault(gid, {}).setdefault(lang, set()).update(variants)
            if len(variants) > 1:
                continue
            flag = lambda i: len(f) > i and f[i] == "1"
            if flag(I_COLLOQ) or flag(I_HIST):
                continue                      # searchable, never offered first
            preferred = 1 if flag(I_PREF) else 0
            cur = display.setdefault(gid, {}).get(lang)
            # preferred wins; otherwise the first seen, which is the lowest
            # alternateNameId and so the oldest and most established.
            if cur is None or (preferred and not cur[1]):
                display[gid][lang] = (name, preferred)

    rows_p, rows_n, rows_f = [], [], []

    def emit(key, kind, cc, lat, lon, pop, base, per_lang, aliases):
        """One place: the base name, whatever differs per language, and every
        spelling that should find it."""
        rows_p.append((key, kind, cc, lat, lon, pop, base))
        folds = {fold(base): "*"}
        for lang in LANGS:
            n = per_lang.get(lang)
            if n and n != base:
                rows_n.append((key, lang, n))
                folds.setdefault(fold(n), lang)
        for v, lang in aliases:
            f = fold(v)
            if f and f not in folds:
                folds[f] = lang
        for f, lang in folds.items():
            rows_f.append((key, lang, f))

    for cc, disp in names["en"].items():
        if len(cc) != 2 or cc not in cc_pop:
            continue                       # skip CLDR's groupings like "419"
        _, lat, lon = best_city.get(cc, (0, None, None))
        # The base is the English name, so `Armenia` finds it in any interface
        # language — half the world types the English name out of habit.
        emit(f"c:{cc}", "country", cc, lat, lon, cc_pop.get(cc, 0), disp,
             {l: names[l].get(cc) or disp for l in LANGS}, [])

    for gid, (name, cc, lat, lon, pop) in keep.items():
        key = f"g:{gid}"
        # Base = the GeoNames default, which is the local or best-known
        # spelling. Better a Latin `Gyumri` in a Russian interface than a city
        # that cannot be found at all.
        per = {l: (display.get(gid, {}).get(l) or (None,))[0] for l in LANGS}
        aliases = [(v, l) for l in LANGS for v in sorted(search.get(gid, {}).get(l, ()))]
        emit(key, "city", cc, lat, lon, pop, name, per, aliases)

    db.executemany("INSERT OR REPLACE INTO place VALUES (?,?,?,?,?,?,?)", rows_p)
    db.executemany("INSERT INTO place_name VALUES (?,?,?)", rows_n)
    db.executemany("INSERT INTO place_fold VALUES (?,?,?)", rows_f)
    # Prefix search rides this index: `fold LIKE 'ере%'` with the default
    # BINARY collation is a range scan, which is why fold() lowercases rather
    # than relying on COLLATE NOCASE (which is ASCII-only in SQLite and would
    # silently not fold Cyrillic or Armenian at all).
    db.executescript("""
    CREATE INDEX ix_fold ON place_fold(fold);
    CREATE INDEX ix_name ON place_name(key, lang);
    ANALYZE;
    """)
    db.commit()
    db.execute("VACUUM")
    db.close()
    print(f"  {len(rows_p)} places ({sum(1 for r in rows_p if r[1] == 'country')} countries, "
          f"{sum(1 for r in rows_p if r[1] == 'city')} cities), "
          f"{len(rows_n)} localised names, {len(rows_f)} searchable spellings")
    print(f"  {out}: {os.path.getsize(out) / 1048576:.1f} MB")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "."
    out = sys.argv[2] if len(sys.argv) > 2 else "data/places.sqlite"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    if os.path.exists(out):
        os.unlink(out)
    main(src, out)
