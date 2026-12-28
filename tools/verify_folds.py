#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""Folded, the page is an INDEX — and a second level has to answer too.

hmkit `blocks/settings.md` → "The fold": a closed summary must ANSWER, with a
count (`.fold-n`) or the current value (`.fold-sub`), and a section starts open
only if it is waiting on you AND the folded page still fits one screen. Same
file, further up: change the passphrase, download my data and delete my account
belong together in ONE section, because they are the same question asked three
ways.

hmtree had them as three folds, two of which carried no summary at all. `Fold.tsx`
documents the rule in its own docstring and three callers ignored it. Since hmtree#163 the
passphrase, second factor and passkeys are HMC's, so what is left in the section is two buttons,
export and erase, and the administration sheet is HMC's menu: this walks Settings only.

WHY THIS NEEDS A BROWSER. Two of the three assertions are about the rendered
page and not the source: whether a summary carries a non-empty value is a
question about what `sub={pwAge()}` evaluated to at render time (a helper that
returns `''` produces a `<span>` that passes any markup check and answers
nothing on screen), and the 844px fit is a measurement of painted boxes. The
third — three buttons inside one `<details>` — could be read out of the JSX,
but only by trusting that the JSX nesting is the DOM nesting.

    python3 vendor/hmkit/tools/mock-hmc --host 0.0.0.0 --port 8796 \\
      --audience http://host.containers.internal:8796 &
    SP=/tmp/hmtree-fixture; mkdir -p $SP/seed $SP/data
    cp seed/sample.ged $SP/seed/small.ged
    HMTREE_HMC_AUD=http://host.containers.internal:8796 python3 tools/hmcsession.py env > $SP/hmc.env
    podman run -d --name hmtree-shot -p 127.0.0.1:8181:8000 --env-file $SP/hmc.env \\
      -v $SP/data:/data:z -e HMTREE_DB=/data/hmtree.sqlite \\
      -v $SP/seed:/seed:ro,z localhost/hmtree:vNNN
    podman run --rm --network=host -e PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \\
      -e SHOT_BASE=http://127.0.0.1:8181 -e HMTREE_HMC_AUD=http://host.containers.internal:8796 \\
      -v "$PWD:/repo:ro,Z" \\
      mcr.microsoft.com/playwright/python:v1.49.0-jammy \\
      bash -lc 'pip install -q playwright==1.49.0 >/dev/null 2>&1; python /repo/tools/verify_folds.py'

The token the page carries is minted for the mock (tools/hmcsession.py), so without the cookie
every signed-in assertion here is made against HMC's sign-in, which an instance alone cannot
serve. WebKit is Safari, which is every phone in this house.

The three actions are found by `data-act`, never by their label — the fixture's
language follows the browser's, and a harness that matches "Download my data"
proves the English build and nothing else.

SINCE 2.4.2 (hmtree#71) IT ALSO CHECKS THE SECOND LEVEL, because a level of
depth that gives nothing back is worse than the flat list it replaced:

* **A state light belongs to the feature and does not climb.** This inverts the
  rule this file used to hold — *a parent shows the worst of its children* — and
  the assertion is inverted with it rather than deleted, because left pointing
  the old way ("a parent is at least as bad as its worst child") it passes
  VACUOUSLY: with no parent carrying a dot the condition is trivially true and
  propagation could come back green. Stated the new way it bites: a fold with a
  dot has no descendant that also has one.
* **A section body must not use a heading as a DIVIDER.** That is the flat list
  one level down, and it is a measurable invariant that needs no list of section
  names to go stale. A heading *inside* a subfold titles part of one thing and
  is fine.
* **Every subfold answers while shut**, checked by its TEXT — an empty
  `<span class="fold-n">` satisfies every structural assertion and tells a
  reader nothing.
* **A section that genuinely has one job stays flat and is NAMED** in
  `FLAT_BY_DESIGN` with its reason, so removing the exemption fails rather than
  passing.

Sections are keyed by `data-fold`, never by their title: the sheet's language
follows the browser's, and a harness that matches "Translations" proves the
English build and nothing else — the same rule as `data-act` above.

COUNTS (`--counts`, hmtree#162): the same walk also prints, for each screen it
opens and for each outermost fold of that screen, how many words are visible
and how many things there are to press, so a change that claims to take
elements out of a screen can say how many. Counted as hmkit
`blocks/ui.md` counts: inputs, buttons and selects as
*controls*, `<summary>` as *folds*, and descriptions over 14 words. The screen
line is the folded screen as a person first sees it; a fold line is that fold
opened with every subfold in it. One line per measure, greppable:

    COUNT chromium-390 settings SCREEN words=95 controls=3 folds=7 long=0
    COUNT chromium-390 settings security words=61 controls=9 folds=3 long=0

Exits non-zero and names what it measured. **16 problems against `:v192`,
0 against `:v193`; the second-level rules above: 88 against `:v241`, 0 against
`:v242`.**
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
COUNTS = "--counts" in sys.argv

# The phone this house actually uses. The rule is "one screen", and a screen
# here is 844 CSS pixels tall.
PHONE_H = 844

# SECTIONS THAT STAY FLAT ON PURPOSE, keyed by `data-fold`, with the reason.
# Named rather than skipped: a section that grows a subfold has to come off this
# list, and one that quietly acquires three screens of body is caught by the
# divider assertion instead.
FLAT_BY_DESIGN = {
    "account": "who you are: HMC's name and email, told, not edited",
    "aiSupport": "one button, which opens the assistant",
    "carry": "one switch, and what it has kept",
}

# `security` is "My data": two buttons, export and erase (the passphrase and the second factor
# that shared it are HMC's, hmtree#163).
FLAT_BY_DESIGN["security"] = "my data: the export and the erasure, two buttons"

problems = []


def fail(where, msg):
    problems.append(f"{where}: {msg}")
    print(f"    ✗ {msg}")


async def login(p):
    await sign_in(p, BASE)
    await p.wait_for_timeout(1200)
    return await p.locator(".top").count() > 0


async def open_sheet(p, act):
    """The Settings sheet hangs off the account menu (1.8.0)."""
    btn = p.locator(".acct summary")
    if not await btn.count():
        return False
    await btn.first.click()
    await p.wait_for_timeout(350)
    item = p.locator(f'.acct [data-act="{act}"]')
    if not await item.count():
        await p.keyboard.press("Escape")
        return False
    await item.first.click()
    await p.wait_for_selector(".modal", timeout=8000)
    await p.wait_for_timeout(1500)
    return True


async def summaries(p):
    """Every fold of the open sheet: what its closed line says, and how it sits.

    One pass, because every assertion below is about the same tree: what a shut
    line answers, whether a dot is composed upward, whether a body is divided by
    headings instead of folds, and which sections are flat.
    """
    return await p.evaluate("""() => [...document.querySelectorAll(
            '.modal details.foldsec')].map(d => {
        const s = d.querySelector(':scope > summary');
        const body = d.querySelector(':scope > .fold-body');
        const parent = d.parentElement.closest('details.foldsec');
        return {
            id:    d.dataset.fold || null,
            title: (s?.querySelector('.ftitle')?.textContent || '').trim(),
            n:     s?.querySelector('.fold-n')?.textContent?.trim() ?? null,
            sub:   s?.querySelector('.fold-sub')?.textContent?.trim() ?? null,
            open:  !!d.open,
            parent: parent ? (parent.dataset.fold || '?') : null,
            // The dot is the one on THIS summary; the descendant flag is any
            // dot anywhere below it, which is what "does not climb" means.
            dot:   s?.querySelector(':scope > .statedot')?.dataset.state ?? null,
            dotBelow: !!body?.querySelector('.statedot'),
            // A heading that is a DIRECT child of the section body. `label.f`
            // is this app's heading idiom; the same element inside a subfold or
            // a list row is a field label and is none of this check's business.
            // A heading that divides THIS body. Two idioms, because the app
            // has two: `label.f` written straight into the body, and `.eg`
            // inside a `.subsec` wrapper — the second is the one that hid
            // Backups and Logs inside Operations, and a check that knew only
            // the first reported that section clean.
            dividers: [...(body?.querySelectorAll(
                ':scope > h1, :scope > h2, :scope > h3, :scope > h4,'
                + ' :scope > h5, :scope > h6, :scope > label.f,'
                + ' :scope > .eg, :scope > .subsec > .eg') || [])]
                .map(e => e.textContent.trim()),
            subfolds: (body?.querySelectorAll(':scope > details.foldsec') || []).length,
        };
    })""")


async def strays(p):
    """Summaries written by hand instead of through the funnel.

    hmedia found two fold summaries built by reaching for `getElementById`
    rather than going through its summary helper; both named ids that had
    moved, both were null, both were silent, and the check that polices the
    helper could not see them because it reads the helper. Here the funnel is
    `components/Fold.tsx` and the shape it produces is the oracle: a `<summary>`
    that is not a direct child of a fold, or that carries no `.ftitle`, was
    written by somebody else.
    """
    return await p.evaluate("""() => [...document.querySelectorAll('.modal summary')]
        .filter(s => {
            const d = s.parentElement;
            const inFold = d && d.tagName === 'DETAILS'
                && (d.classList.contains('foldsec') || d.classList.contains('folditem'));
            return !inFold || !s.querySelector('.ftitle');
        })
        .map(s => (s.textContent || '').trim().slice(0, 40))""")


async def check_answers(p, where, sheet):
    rows = await summaries(p)
    for x in await strays(p):
        fail(where, f"{sheet}: summary “{x}” was not written by Fold.tsx — "
                    "a second writer is how a summary goes silently empty")
    if not rows:
        fail(where, f"{sheet}: no folds at all")
        return rows
    check_second_level(where, sheet, rows)
    print(f"    {sheet}: " + " | ".join(
        f"{r['title']}→{r['n'] if r['n'] is not None else ''}"
        f"{'·' if r['n'] is not None and r['sub'] else ''}{r['sub'] or ''}"
        for r in rows))
    for r in rows:
        # An EMPTY span is the interesting failure: `sub={x}` where x is '' or
        # undefined renders an element that a markup check accepts and a reader
        # gets nothing from. So the test is on the text, not on the node.
        if not (r["n"] or r["sub"]):
            fail(where, f"{sheet}: “{r['title']}” answers nothing when folded")
    return rows


def check_second_level(where, sheet, rows):
    """The three rules a second level has to earn (hmtree#71)."""
    for r in rows:
        if r["id"] is None:
            fail(where, f"{sheet}: “{r['title']}” has no data-fold — a check that "
                        "matches it by title only ever proves one language")

        # 1. A LIGHT BELONGS TO THE FEATURE AND DOES NOT CLIMB. Stated as the
        # new invariant rather than as the negation of the old one: "a parent is
        # at least as bad as its worst child" passes vacuously once no parent
        # carries a dot, so propagation could come back green.
        if r["dot"] and r["dotBelow"]:
            fail(where, f"{sheet}: “{r['title']}” carries a {r['dot']} dot AND has "
                        "one below it — composed upward, a colour stops being able "
                        "to say what is wrong")

        # 2. A BODY DIVIDED BY HEADINGS IS THE FLAT LIST, ONE LEVEL DOWN.
        if r["dividers"]:
            fail(where, f"{sheet}: “{r['title']}” uses {r['dividers']} as headings "
                        "in its body — each is a subfold that would answer while shut")

        # 3. A SUBFOLD THAT ANSWERS NOTHING HAS TAKEN A LEVEL AND GIVEN NOTHING
        # BACK. Checked by text, like every summary here.
        if r["parent"] and not (r["n"] or r["sub"]):
            fail(where, f"{sheet}: subfold “{r['title']}” under “{r['parent']}” "
                        "answers nothing when folded")

    # 4. A SECTION WITH ONE JOB STAYS FLAT AND IS NAMED, so removing the
    # exemption fails instead of passing.
    for r in rows:
        if r["parent"] or r["id"] is None:
            continue
        flat = FLAT_BY_DESIGN
        if r["subfolds"] == 0 and r["id"] not in flat:
            fail(where, f"{sheet}: “{r['title']}” ({r['id']}) is flat and is not in "
                        "FLAT_BY_DESIGN — either it has one job and says so there, "
                        "or its body wants folding")
        if r["subfolds"] and r["id"] in flat:
            fail(where, f"{sheet}: “{r['title']}” ({r['id']}) has {r['subfolds']} "
                        "subfolds and is still listed as flat by design")


async def check_fit(p, where, sheet):
    """The folded page has to be an index, which means it has to fit a screen."""
    h = await p.evaluate("""() => {
        const m = document.querySelector('.modal');
        const head = m.querySelector('header'), body = m.querySelector('.mbody');
        return Math.round((head?.offsetHeight || 0) + (body?.scrollHeight || 0));
    }""")
    print(f"    {sheet}: folded height {h}px")
    if h > PHONE_H:
        fail(where, f"{sheet}: the folded panel is {h}px on an {PHONE_H}px screen "
                    f"— it has stopped being an index")
    return h


async def counts(p, where, sheet):
    """Words and things to press, for the screen and for each outermost fold.

    `innerText`, not `textContent`: it leaves out what is not painted, which is
    the whole point of counting what a person reads. Controls are filtered on
    `getClientRects()` for the same reason: a closed `<details>` body has none.
    """
    rows = await p.evaluate("""() => {
        const words = t => (t.match(/[\\p{L}\\p{N}]+/gu) || []).length;
        // Painted, as a person would say it. `getClientRects` alone is wrong
        // in Chromium, which keeps boxes for the body of a CLOSED <details>
        // (content-visibility), and WebKit does not: the same page counted 20
        // controls in one engine and 4 in the other. So a closed <details>
        // hides everything in it except its own <summary>.
        const shown = el => {
            if (!el.getClientRects().length) return false;
            for (let d = el.closest('details'); d; d = d.parentElement?.closest('details')) {
                if (!d.open && !el.closest('summary')?.parentElement?.isSameNode(d)) return false;
            }
            return getComputedStyle(el).visibility !== 'hidden';
        };
        // Text nodes rather than `innerText`: Chromium's `innerText` includes
        // every <option> of a <select>, WebKit's does not, and the options are
        // a menu a person has not opened. The chosen one and placeholders are
        // read, so they count.
        const wordsIn = root => {
            let n = 0;
            const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
            for (let t = w.nextNode(); t; t = w.nextNode()) {
                const el = t.parentElement;
                if (!el || el.closest('select, script, style') || !shown(el)) continue;
                n += words(t.nodeValue);
            }
            for (const i of root.querySelectorAll('input[placeholder], textarea[placeholder]'))
                if (shown(i) && !i.value) n += words(i.placeholder);
            for (const s of root.querySelectorAll('select'))
                if (shown(s)) n += words(s.selectedOptions[0]?.textContent || '');
            return n;
        };
        const measure = root => {
            const ctl = [...root.querySelectorAll(
                'input:not([type=hidden]), button, select, textarea')].filter(shown);
            return {
                words: wordsIn(root),
                controls: ctl.length,
                folds: [...root.querySelectorAll('summary')].filter(shown).length,
                long: [...root.querySelectorAll('.hint')].filter(shown)
                    .filter(h => wordsIn(h) > 14).length,
            };
        };
        const modal = document.querySelector('.modal');
        const out = [{ id: 'SCREEN', ...measure(modal) }];
        const secs = [...modal.querySelectorAll('details.foldsec')]
            .filter(d => !d.parentElement.closest('details.foldsec'));
        for (const d of secs) {
            // Open it and everything inside it, measure, put it back.
            const all = [d, ...d.querySelectorAll('details')];
            const was = all.map(x => x.open);
            all.forEach(x => { x.open = true; });
            out.push({ id: d.dataset.fold || '?', ...measure(d) });
            all.forEach((x, i) => { x.open = was[i]; });
        }
        return out;
    }""")
    for r in rows:
        print(f"COUNT {where} {sheet} {r['id']} words={r['words']} "
              f"controls={r['controls']} folds={r['folds']} long={r['long']}")



async def run(browser, engine, width):
    where = f"{engine}-{width}"
    print(f"  {where}:")
    ctx = await browser.new_context(
        viewport={"width": width, "height": PHONE_H},
        is_mobile=width < 900, has_touch=width < 900, locale="en-GB")
    p = await ctx.new_page()
    if not await login(p):
        fail(where, "never got past HMC's sign-in (is the instance running against the "
                    "mock-hmc the token was minted for? see tools/hmcsession.py)")
        await ctx.close()
        return

    # ---- settings ----------------------------------------------------
    if not await open_sheet(p, "account"):
        fail(where, "could not open Settings from the account menu")
        await ctx.close()
        return

    rows = await check_answers(p, where, "settings")
    # SECTIONS, not folds: the sheet has subfolds now, and counting them here
    # made "security is third" fail on a sheet where it still is.
    titles = [r["title"] for r in rows if not r["parent"]]

    # THE THREE SELF-SERVICE ACTIONS, IN ONE SECTION. Located by data-act and
    # compared by the `<details>` each one is inside — three folds is the
    # defect, and three buttons that merely look adjacent is not the fix.
    #
    # AND IT HAS TO BITE AGAINST THE BUILD THAT HAD THE DEFECT. `data-act`
    # landed with the fix, so a check that only knows about it reports "no such
    # control" on 1.9.2 — true, and about the attribute rather than about the
    # three sections. Two of the three can be found structurally in any build:
    # the passphrase form owns the only `autocomplete="new-password"` field on
    # the sheet, and deleting the account is the only `.danger` button drawn
    # before anything is confirmed. Those two in different sections IS the
    # defect, so the assertion is real on both builds.
    acts = await p.evaluate("""() => {
        // THE OUTERMOST FOLD, not the nearest one. Since 2.4.2 the section
        // has subfolds, and `closest` would answer "Your data" for the export
        // and "Security and your data" for the passphrase — two homes, and the
        // rule they would be breaking is one this sheet keeps.
        const home = el => {
            if (!el) return null;
            let sec = null, at = el;
            while (at && (at = at.closest('details.foldsec'))) {
                sec = at; at = at.parentElement;
            }
            return sec ? (sec.querySelector(':scope > summary .ftitle')?.textContent || '?').trim()
                       : '(in no section)';
        };
        const pick = (a, fallback) =>
            home(document.querySelector(`.modal [data-act="${a}"]`))
            ?? home(fallback && document.querySelector(fallback));
        return {
            password: pick('password', '.modal input[autocomplete="new-password"]'),  // must be null
            export:   pick('export', null),
            erase:    pick('erase', '.modal .btn.danger'),
        };
    }""")
    print(f"    self-service: {acts}")
    if acts["password"] is not None:
        fail(where, "a passphrase form is back on Settings (it is HMC's, hmtree#163)")
    acts = {a: v for a, v in acts.items() if a != "password"}
    missing = [a for a, v in acts.items() if v is None]
    if missing:
        fail(where, f"no control for {missing} on the settings sheet")
    homes = {v for v in acts.values() if v}
    if len(homes) > 1:
        fail(where, "the self-service actions are in "
                    f"{len(homes)} sections: {acts}")

    # Section ORDER: identity, language, security-and-data, then what belongs
    # to this app. Read off the rendered sheet, since the order is JSX order
    # and nothing else enforces it.
    if not missing and len(homes) == 1:
        sec = next(iter(homes))
        if sec in titles:
            i = titles.index(sec)
            if i != 2:
                fail(where, f"the security section is #{i + 1} of {len(titles)}, "
                            f"not third ({titles})")

    await check_fit(p, where, "settings")
    if COUNTS:
        await counts(p, where, "settings")
    await p.click(".modal header button")
    await p.wait_for_timeout(400)

    await ctx.close()


async def main():
    async with async_playwright() as pw:
        for engine in ("chromium", "webkit"):
            browser = await getattr(pw, engine).launch()
            for width in (390, 1280):
                await run(browser, engine, width)
            await browser.close()
    print(f"\n--- {len(problems)} problems ---")
    for x in problems:
        print(f"  {x}")
    return 1 if problems else 0


sys.exit(asyncio.run(main()))
