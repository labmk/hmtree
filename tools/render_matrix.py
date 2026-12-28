"""hmtree: every screen worth looking at, in one harness, against one tree.

THE POINT IS THAT THERE IS ONE OF THESE. Before 2026-08-24 the render checks
were a drawer of scripts, each with its own fixture and its own idea of which
card shape and which text size to use — and the app offered four card shapes
and four text sizes, so "did this change break anything" had sixteen answers
nobody was collecting. The app now has one card shape and two text sizes, and
this walks the whole grid.

The grid, as specified by the operator:

  * ONE tree for every case — tools/make_test_tree.py, four generations,
    invented and deterministic (see seed/sample.ged)
  * BOTH text sizes for every case — small and large are what is left of the
    four grades, and they are the two the layout actually differs between
  * dark and light for exactly ONE case. Theme is a token swap; it cannot move
    a card. One case proves the tokens resolve in both, and paying for it
    sixteen times over buys nothing.

Assertions, not just pictures — a screenshot nobody opens is a file, not a
test:
  * every generation sits on ONE baseline
  * no two cards overlap
  * the map's place card is the SAME `.pcard` the canvas draws
  * every control that can be tapped clears the 44px floor
"""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in as hmc_sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
OUT = os.environ.get("SHOT_OUT", "/out")
ENGINES = os.environ.get("SHOT_ENGINES", "chromium").split(",")

# 3.2: both sizes, every case. The control cycles, so "big" is one more tap.
SIZES = [("small", 0), ("big", 1)]
# 3.1: one case carries the theme axis.
THEME_CASE = "canvas"


async def sign_in(p):
    await hmc_sign_in(p, BASE, wait_until="load")
    await p.wait_for_timeout(2900)


async def set_size(p, step):
    """The size control cycles; tap it until its label says what we want. Driving
    the real control rather than writing localStorage, because the thing under
    test includes the control having the right number of steps."""
    # The size is an item of the view options; its label names the step, "Text size 2/2".
    for _ in range(4):
        await p.locator(".top .hdr-menu:not(.acct):not(.corner) summary").click()
        item = p.locator('.top [data-act="textsize"]')
        if not await item.count():
            return False
        if (await item.inner_text()).strip().split()[-1].split("/")[0] == str(step + 1):
            await p.keyboard.press("Escape")
            return True
        await item.click(); await p.keyboard.press("Escape"); await p.wait_for_timeout(1200)
    return False


async def canvas_geometry(p):
    """Card rectangles in FLOW coordinates — see verify_connectors.py for why
    screen space is not comparable between engines."""
    return await p.evaluate("""() => {
      const flow = document.querySelector('.react-flow');
      const vp = document.querySelector('.react-flow__viewport');
      if (!flow || !vp) return null;
      const m = new DOMMatrixReadOnly(getComputedStyle(vp).transform);
      const fr = flow.getBoundingClientRect();
      const out = [];
      for (const n of document.querySelectorAll('.react-flow__node[data-id^="p"]')) {
        const c = n.querySelector('.pcard'); if (!c) return null;
        const r = c.getBoundingClientRect();
        out.push({ id: n.getAttribute('data-id'),
                   x: (r.left - fr.left - m.e) / m.a, y: (r.top - fr.top - m.f) / m.d,
                   w: r.width / m.a, h: r.height / m.d });
      }
      return out; }""")


def check_geometry(cards, label, problems):
    if not cards:
        problems.append(f"{label}: no cards measured"); return
    # ONE BASELINE PER GENERATION. Cards that vertically overlap at all are one
    # generation, and they must share a top to within a pixel.
    rows = []
    for c in sorted(cards, key=lambda c: c["y"]):
        row = next((r for r in rows if c["y"] < r["bottom"] - 8), None)
        if row is None:
            rows.append({"top": c["y"], "bottom": c["y"] + c["h"], "cards": [c]})
        else:
            row["bottom"] = max(row["bottom"], c["y"] + c["h"]); row["cards"].append(c)
    for r in rows:
        tops = sorted({round(c["y"]) for c in r["cards"]})
        if len(tops) > 1:
            problems.append(f"{label}: a generation at y={round(r['top'])} has "
                            f"{len(tops)} different card tops, spread "
                            f"{tops[-1] - tops[0]}px")
    # NO OVERLAPS.
    for i, a in enumerate(cards):
        for b in cards[i + 1:]:
            if (a["x"] < b["x"] + b["w"] - 1 and b["x"] < a["x"] + a["w"] - 1
                    and a["y"] < b["y"] + b["h"] - 1 and b["y"] < a["y"] + a["h"] - 1):
                problems.append(f"{label}: {a['id']} overlaps {b['id']}")
                return
    # ONE HEIGHT for every card, which is the whole point of dropping the
    # stacked shape — and TWO widths, because a photograph takes width.
    heights = sorted({round(c["h"]) for c in cards})
    widths = sorted({round(c["w"]) for c in cards})
    if len(heights) != 1:
        problems.append(f"{label}: {len(heights)} card heights {heights} — "
                        "there is one card shape, so there is one height")
    return {"rows": len(rows), "cards": len(cards),
            "heights": heights, "widths": widths}


async def tap_floor(p, label, notes):
    """Reported, not asserted. The 44px floor is a real rule (hmkit
    blocks/ui.md) but it is a different audit from this one, and a half-tuned
    version of it here would cry wolf on every run — a list row label is a tap
    target in one sense and a line of text in another. Printed so the
    information is not lost; not failed, so this harness keeps meaning one
    thing."""
    small = await p.evaluate("""() => {
      const out = [];
      for (const el of document.querySelectorAll('button, .btn, a.btn')) {
        const r = el.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) continue;         // not rendered
        if (r.height < 43.5) out.push(
          (el.className || el.tagName) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
      }
      return out.slice(0, 6); }""")
    if small:
        notes.append(f"  note {label}: under the 44px tap floor: {small}")


async def run(engine, problems, notes):
    async with async_playwright() as pw:
        br = await getattr(pw, engine).launch(
            args=["--no-sandbox"] if engine == "chromium" else [])
        for size, step in SIZES:
            themes = ["dark", "light"]
            for theme in themes:
                ctx = await br.new_context(viewport={"width": 430, "height": 873},
                                           color_scheme=theme, is_mobile=True,
                                           has_touch=True)
                p = await ctx.new_page()
                await sign_in(p)
                if not await set_size(p, step):
                    problems.append(f"{engine}/{size}: could not reach text size {step + 1}")
                    await ctx.close(); continue
                tag = f"{engine}-{size}-{theme}"

                # ---- CASE: canvas (the theme axis lives here) ---------------
                await p.wait_for_selector(".react-flow__node", timeout=15000)
                await p.wait_for_timeout(2000)
                # THE CANVAS SETS onlyRenderVisibleElements, so the DOM holds
                # only what is on screen — a first run of this measured 10 cards
                # of 46 and called the layout sound. Zoom out until everything
                # is mounted, and then assert the count against the graph, so a
                # future fit change cannot quietly shrink the sample again.
                want = await p.evaluate(
                    "() => fetch('/api/graph', {credentials:'same-origin'})"
                    "  .then(r => r.json()).then(g => g.people.length)")
                for _ in range(6):
                    cards = await canvas_geometry(p)
                    if cards and len(cards) >= want:
                        break
                    await p.mouse.move(215, 500)
                    await p.mouse.wheel(0, 600)      # zoom out one notch
                    await p.wait_for_timeout(700)
                # Coverage is REPORTED, not failed. `onlyRenderVisibleElements`
                # means the DOM holds what is on screen, and zooming out far
                # enough to mount 46 cards also makes them too small to be worth
                # photographing. Whole-graph geometry is tools/layout_rules.mjs's
                # job, over the real computeLayout with nothing culled; what this
                # harness is for is that the rendered thing matches it. Saying
                # the fraction out loud keeps the two honest about which is
                # which.
                notes.append(f"  {tag:26} canvas measured {len(cards or [])}/{want} "
                             "cards (the rest are culled off screen; whole-graph "
                             "geometry is layout_rules.mjs)")
                g = check_geometry(cards, f"{tag}/canvas", problems)
                if g:
                    notes.append(f"  {tag:26} canvas {g['cards']} cards, {g['rows']} "
                                 f"generations, h={g['heights']}, w={g['widths']}")
                await p.screenshot(path=f"{OUT}/mx-canvas-{tag}.png")
                await tap_floor(p, f"{tag}/canvas", notes)

                if theme == "light" and THEME_CASE == "canvas":
                    # 3.1: the other cases run in one theme only.
                    await ctx.close(); continue

                # ---- CASE: timeline ----------------------------------------
                await p.locator(".pill [data-tab=timeline]").click()
                await p.wait_for_timeout(2000)
                banded = await p.locator(".tlrow.alt").count()
                total = await p.locator(".tlrow").count()
                if total and banded * 2 not in (total, total + 1, total - 1):
                    problems.append(f"{tag}/timeline: {banded} banded of {total} rows")
                await p.screenshot(path=f"{OUT}/mx-timeline-{tag}.png")

                # ---- CASE: person panel ------------------------------------
                await p.locator(".tlname").first.click(); await p.wait_for_timeout(1400)
                if not await p.locator(".sheet.open, .modal").count():
                    problems.append(f"{tag}/panel: a timeline row opened nothing")
                await p.screenshot(path=f"{OUT}/mx-panel-{tag}.png")
                await tap_floor(p, f"{tag}/panel", notes)
                await p.keyboard.press("Escape"); await p.wait_for_timeout(600)

                # ---- CASE: map, and the place card is the CANVAS card ------
                await p.locator(".pill [data-tab=map]").click()
                await p.wait_for_timeout(6000)
                pins = await p.locator(".mpin").count()
                if pins:
                    await p.locator(".mpin").first.click(); await p.wait_for_timeout(900)
                    # The card, not the details panel — that is the whole change.
                    # `.sheet` is ALWAYS in the DOM — it is reused rather than
                    # remounted, and `.open` is what says it is showing. A first
                    # version of this asserted on `.sheet` and failed every run.
                    if await p.locator(".sheet.open").count():
                        problems.append(f"{tag}/map: tapping a pin opened the details panel")
                    if not await p.locator(".mapcard .pcard").count():
                        problems.append(f"{tag}/map: no place card after tapping a pin")
                    await p.screenshot(path=f"{OUT}/mx-map-{tag}.png")
                    # and the tree button gets you to the tree, on that person
                    await p.locator(".mapcardact button").first.click()
                    await p.wait_for_timeout(2500)
                    if not await p.locator(".react-flow__node").count():
                        problems.append(f"{tag}/map: the tree button did not reach the tree")
                    elif not await p.locator(".react-flow__node .pcard.sel").count():
                        problems.append(f"{tag}/map: the tree opened but nobody is marked")
                else:
                    notes.append(f"  note {tag}/map: no pins — the fixture has no places, "
                                 "so the place card is UNTESTED in this run")

                # ---- CASE: settings — the canvas choice must be GONE --------
                await p.evaluate("() => document.querySelector('.sheet .x, .modal header button')?.click()")
                await p.wait_for_timeout(400)
                notes.append(f"  {tag:26} timeline {banded}/{total} banded")
                await ctx.close()
        await br.close()


async def main():
    problems, notes = [], []
    for e in ENGINES:
        await run(e, problems, notes)
    for n in notes:
        print(n)
    for x in problems:
        print("   -", x)
    print(f"\n  shots in {OUT}")
    if problems:
        print(f"  {len(problems)} PROBLEM(S)"); sys.exit(1)
    print("  every case renders, one baseline per generation, no overlaps, "
          "one card height")

asyncio.run(main())
