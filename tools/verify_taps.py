#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""Every control clears the 44px tap floor and says what it is, in a browser.

Written for the hmkit sweep (hmtree#34) and kept because it earned it: it
found the recenter button at **30x30 at every width**, which no reading of the
stylesheet would have shown — that button's rule says 30px plainly, and what
is missing is the comparison against the floor.

It also settled a rule that looked broken and was not: `@media
(max-width:560px)` shrank the view buttons to 40px, and `.viewicons button` is
defined again later in the same file at the same specificity, so the later
rule won and the shrink had never applied. Measured 44px at 390px, which is
the answer the file could not give.

**Two things were added for 1.9.1 (hmtree#45), and the first came out of the
harness being wrong.** It measured `button, a.btn` and the header and no
inputs at all, so the smallest controls in the app were outside the
tap-target harness: two **20x20** checkboxes in the administration access
matrix, at every width, which `shot_folds.py` reported by accident while
something else was being changed. A check named after the floor that cannot
see the controls nearest it is the "measures the frame, not the door" trap.

The second is the accessible name. **A SINGLE-GLYPH BUTTON WITH NO NAME IS NOT
A SHORTER LABEL, IT IS NO LABEL**: a screen reader on the backup list read
"button, button" for download and delete. That is not visible in any rendering
and not measurable with a ruler, which is why it is asserted here — the rule is
`hmkit blocks/ui.md` → Iconography: the word moves into `title=`/`aria-label=`,
it does not disappear. Only single-glyph buttons, because a button whose face
is a word already says it.

    podman run --rm --network=host \
      -e PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
      -e SHOT_BASE=http://127.0.0.1:8142 \
      -v "$PWD:/repo:ro,Z" \
      mcr.microsoft.com/playwright/python:v1.49.0-jammy \
      bash -lc 'pip install -q playwright==1.49.0 >/dev/null 2>&1; python /repo/tools/verify_taps.py'

Exits non-zero if anything is under the floor or unnamed, and says which.

**It only sees what is on screen**, so the Settings sheet is opened before
measuring: a harness that stops at the canvas was never going to find the small
controls in there. (It measured the administration sheet until hmtree#163 moved
administration to HMC's menu: 6 problems against `:v190`, 0 against `:v191`.)
The instance runs against mock-hmc and the token is minted for it, see
tools/hmcsession.py.
"""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8142")

async def main():
    """Signed in, three widths, BOTH ENGINES, counting painted rectangles.

    WebKit is Safari, which is every phone in this house, and a control's
    painted size is not the same number in the two engines — a check that runs
    only in Chromium is a check of the browser nobody here uses.
    """
    async with async_playwright() as pw:
      for engine in ("chromium", "webkit"):
        b = await getattr(pw, engine).launch()
        for w, tag in ((390, "phone"), (768, "tablet"), (1280, "desktop")):
            label = f"{engine}-{tag}"
            ctx = await b.new_context(viewport={"width": w, "height": 844}, has_touch=w < 900, is_mobile=w < 900)
            p = await ctx.new_page()
            await sign_in(p, BASE)
            await p.wait_for_timeout(1500)
            # THE CONTROLS UNDER TEST ARE MOSTLY NOT ON THE CANVAS. Open the
            # account menu and the Settings sheet, and unfold it: the trees,
            # export and erasure controls are where the small and the unnamed live.
            # (Administration is HMC's menu since hmtree#163, not a sheet here.)
            opened = False
            if await p.locator(".acct summary").count():
                await p.click(".acct summary")
                await p.wait_for_timeout(400)
                if await p.locator('.acct [data-act="account"]').count():
                    await p.click('.acct [data-act="account"]')
                    try:
                        await p.wait_for_selector(".modal", timeout=8000)
                        await p.wait_for_timeout(2200)
                        await p.evaluate(
                            "() => document.querySelectorAll('.modal details')"
                            ".forEach(d => { d.open = true })")
                        await p.wait_for_timeout(900)
                        opened = True
                    except Exception as e:
                        problems.append(f"{label}: could not open the settings sheet ({e})")
            if not opened:
                problems.append(f"{label}: no settings sheet to measure — "
                                "every control in it is unchecked")
            got = await p.evaluate("""() => {
                const out = [];
                const sel = 'button, a.btn, .top a, .top summary, ' +
                            'input[type=checkbox], input[type=radio]';
                document.querySelectorAll(sel).forEach(el => {
                    // A checkbox is as big as the label that wraps it, because
                    // that is what a thumb hits. Same rule the fold harness
                    // uses, so the two cannot disagree about one control.
                    const box = (el.matches('input') && el.closest('label')) || el;
                    const r = box.getBoundingClientRect();
                    if (r.width < 1 || r.height < 1) return;
                    const text = (el.textContent || '').trim();
                    const aria = (el.getAttribute('aria-label') ||
                                  el.getAttribute('title') || '').trim();
                    const name = (el.className || el.type || '') + '|' +
                                 (aria || text || '').slice(0, 24);
                    out.push({ name, text, aria,
                               w: Math.round(r.width), h: Math.round(r.height),
                               tag: el.tagName.toLowerCase() });
                });
                return out;
            }""")
            under = [g for g in got if g["h"] < 44 or g["w"] < 44]
            # A GLYPH IS NOT A LABEL. One visible character (plus a possible
            # combining mark or variation selector) and nothing in aria-label
            # or title: an icon-only control that announces nothing.
            nameless = [g for g in got
                        if g["tag"] == "button" and not g["aria"]
                        and 0 < len([c for c in g["text"] if c.isprintable()]) <= 2
                        and not any(c.isalnum() for c in g["text"])]
            print(f"{label} {w}px: {len(got)} controls, {len(under)} under 44px, "
                  f"{len(nameless)} unnamed glyphs")
            seen = set()
            for u in under:
                k = (u["name"], u["w"], u["h"])
                if k in seen: continue
                seen.add(k)
                print(f"    {u['w']}x{u['h']}  {u['name'][:60]}")
            for g in nameless:
                print(f"    no name   {g['text']!r}  {g['name'][:60]}")
            if under:
                problems.extend(f"{label}: {u['w']}x{u['h']} {u['name'][:50]}"
                                for u in under)
            problems.extend(f"{label}: glyph {g['text']!r} with no name ({g['name'][:40]})"
                            for g in nameless)
            await ctx.close()
        await b.close()
    print(f"\n--- {len(problems)} problems ---")
    for x in dict.fromkeys(problems):
        print(f"  {x}")
    return 1 if problems else 0


problems = []
sys.exit(asyncio.run(main()))
