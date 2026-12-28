"""hmtree: the place picker, driven in a real browser, plus the one invariant
that cannot be checked from outside.

WHAT THIS IS GUARDING. The place field used to ask for a free-text address and
two numbers, `lat` and `lon`. Measured on the live database the day it was
replaced: 2 people of 207 had a place and ZERO had coordinates — the map had
been empty for the entire life of the feature. The replacement only earns its
place if picking somewhere is genuinely two keystrokes and a tap, so that is
what is asserted here, in a browser, rather than reasoned about.

THE INVARIANT: `backend/places.fold()` and `tools/build_places.fold()` must
agree. The database stores folded strings and the query folds what you typed;
if the two ever drift, search silently returns NOTHING for the affected
spellings — no error, no log line, just a list that never appears. Armenian
already found this once: U+0587 (`և`) has only a compatibility decomposition,
so under NFD the two spellings of Երևան never matched and typing the one a
phone keyboard produces returned nothing at all.
"""
import asyncio, importlib.util, os, sys, unicodedata
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
OUT = os.environ.get("SHOT_OUT", "/out")

# Typed spelling -> a substring that must appear in the first suggestion, per
# interface language. The point of the table is that every one of these is a
# way somebody in THIS family would actually type it.
CASES = [
    ("en", "yerev",   "Yerevan"),
    ("en", "ере",     "Yerevan"),      # Cyrillic in an English interface
    ("en", "Երև",     "Yerevan"),      # Armenian, ligature spelling
    ("ru", "ере",     "Ереван"),
    ("ru", "Yerevan", "Ереван"),       # English in a Russian interface
    ("ru", "арм",     "Армения"),      # a country, which must sort first
    ("ru", "малага",  "Малага"),
    ("en", "malaga",  "Málaga"),       # unaccented input, accented answer
    ("hy", "Երեւ",    "Երևան"),        # the other Armenian orthography
]


# Where the two fold() implementations live. This harness is normally run with
# the script mounted at /v.py inside the playwright image, so the repository is
# NOT two directories up from __file__ — mount it and say where it is.
REPO = os.environ.get("HMTREE_REPO", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def fold_checks():
    """Both fold() implementations, over the strings that have bitten us."""
    if not os.path.isdir(os.path.join(REPO, "backend")):
        # Loudly, not silently. A skipped invariant check that prints nothing
        # is the same as a passing one to whoever reads the output.
        return [f"HMTREE_REPO={REPO!r} has no backend/ — mount the repository "
                "so the fold invariant can be checked; it is the one thing "
                "here that fails silently in production"]
    sys.path.insert(0, REPO)
    from backend.places import fold as server_fold
    spec = importlib.util.spec_from_file_location(
        "build_places", os.path.join(REPO, "tools", "build_places.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    bad = []
    for s in ["Երևան", "Երեւան", "Ереван", "Málaga", "Malaga", "Nuremberg",
              "St. Petersburg", "Ростов-на-Дону", "İstanbul", "Ёлкино"]:
        a, b = server_fold(s), mod.fold(s)
        if a != b:
            bad.append(f"fold({s!r}): server {a!r} != builder {b!r}")
    # And the two Armenian spellings must land on the SAME folded string, or
    # the ligature bug is back.
    if server_fold("Երևան") != server_fold("Երեւան"):
        bad.append("the two spellings of Երևան do not fold together — "
                   "NFKD has been changed back to NFD")
    return bad


async def main():
    problems = fold_checks()
    async with async_playwright() as pw:
        for engine in os.environ.get("SHOT_ENGINES", "chromium,webkit").split(","):
            br = await getattr(pw, engine).launch(
                args=["--no-sandbox"] if engine == "chromium" else [])
            ctx = await br.new_context(viewport={"width": 390, "height": 844},
                                       is_mobile=True, has_touch=True)
            p = await ctx.new_page()
            await sign_in(p, BASE, wait_until="load"); await p.wait_for_timeout(2100)

            for lang, typed, want in CASES:
                got = await p.evaluate(
                    """async ([q, lang]) => {
                         const r = await fetch('/api/places?lang=' + lang + '&q='
                           + encodeURIComponent(q) + '&limit=3',
                           {credentials:'same-origin'});
                         const d = await r.json();
                         return (d.results || []).map(x => x.label);
                       }""", [typed, lang])
                if not got or want not in got[0]:
                    problems.append(f"{engine}: typing {typed!r} in {lang} gave "
                                    f"{got} — wanted {want!r} first")

            # ---- the field itself, in the person panel --------------------
            # Through the TIMELINE, not the canvas. A timeline row opens the
            # panel with one click (`onSelect`), whereas from the canvas it is
            # tap-card-then-tap-the-ring — two gestures, one of them on a
            # radial menu positioned against a card's screen rectangle, which
            # is a lot of moving parts to walk through to reach a text field.
            # The panel is the same panel either way.
            await p.locator('.pill [data-tab=timeline]').click()
            await p.wait_for_timeout(1200)
            row = p.locator(".tlname").first
            if not await row.count():
                problems.append(f"{engine}: no timeline rows to open a person from")
            else:
                await row.click()
                await p.wait_for_timeout(1200)

            field = p.locator('input[placeholder*="ountry"], input[placeholder*="тран"], '
                              'input[placeholder*="երկ"]').first
            if not await field.count():
                problems.append(f"{engine}: no place field on the person panel")
            else:
                await field.fill("ере")
                await p.wait_for_timeout(900)
                picks = p.locator(".picklist .pick")
                n = await picks.count()
                if n == 0:
                    problems.append(f"{engine}: two letters produced no suggestions")
                else:
                    txt = (await picks.first.inner_text()).strip()
                    print(f"  {engine}: 'ере' -> {n} suggestion(s), first {txt!r}")
                    box = await picks.first.bounding_box()
                    # A suggestion is something you tap on a phone.
                    if box and box["height"] < 43.5:
                        problems.append(f"{engine}: suggestion row {box['height']:.0f}px "
                                        "tall, under the 44px tap floor")
                await p.screenshot(path=f"{OUT}/places-{engine}.png")
            await ctx.close(); await br.close()

    for x in problems:
        print("   -", x)
    print(f"\n  shots in {OUT}")
    if problems:
        print(f"  {len(problems)} PROBLEM(S)"); sys.exit(1)
    print("  every spelling finds its place, in every interface language, "
          "and the two folds agree")

asyncio.run(main())
