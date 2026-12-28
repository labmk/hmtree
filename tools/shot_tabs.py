"""hmtree: the tree tab strip, both engines, macOS and iOS sizes.

The counterpart of hmtrip's tools/shot_tabs.py, against the same kit rule
(hmkit blocks/ui.md, "One project per tab"). hmtree is an SPA, so a tab is a
<button> rather than a link — the vendored stylesheet covers both, and this
harness exists to prove the two apps actually landed in the same place.
"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
OUT = os.environ.get("SHOT_OUT", "/out")
# How many tabs this instance should have: 3 trees + "All". Set WANT_TABS=0 to
# check the other half of the rule — with one tree, "Malunz" and "All" are the
# same people twice, so the strip must not be drawn at all.
WANT = int(os.environ.get("WANT_TABS", "4"))
SIZES = [("macos", 1440, 900), ("ipad", 820, 1180),
         ("iphone", 390, 844), ("iphone-mini", 375, 667)]

CURRENT_VISIBLE = """() => {
  const strip = document.querySelector('.subjects');
  const on = strip && strip.querySelector('.on');
  if (!strip || !on) return null;
  const s = strip.getBoundingClientRect(), r = on.getBoundingClientRect();
  if (r.right <= s.left + 1 || r.left >= s.right - 1) return false;
  const x = Math.min(Math.max(r.left + r.width / 2, s.left + 2), s.right - 2);
  const hit = document.elementFromPoint(x, r.top + r.height / 2);
  return !!(hit && (hit === on || on.contains(hit) || hit.contains(on)));
}"""

async def run(engine, name, w, h, results):
    problems = []
    async with async_playwright() as pw:
        br = await getattr(pw, engine).launch(
            args=["--no-sandbox"] if engine == "chromium" else [])
        ctx = await br.new_context(viewport={"width": w, "height": h},
                                   device_scale_factor=2 if w < 900 else 1,
                                   is_mobile=w < 900, has_touch=w < 900)
        p = await ctx.new_page()
        await sign_in(p, BASE, wait_until="load")
        await p.wait_for_timeout(2100)

        tag = f"{engine}-{name}"
        await p.screenshot(path=f"{OUT}/treetabs-{tag}.png", full_page=False)

        n = await p.locator(".subjects > a").count()
        on = await p.locator(".subjects > a.on").count()
        current = await p.evaluate(CURRENT_VISIBLE)
        box = await p.evaluate(
            "() => { const a = document.querySelector('.subjects > a');"
            "  if (!a) return null; const r = a.getBoundingClientRect();"
            "  return [r.height, r.width]; }")
        overflow = await p.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")

        # three trees + "All" = four tabs
        if n != WANT: problems.append(f"{n} tabs, want {WANT}")
        if WANT == 0:
            results.append({"where": tag, "tabs": n, "tab_px": None,
                            "problems": problems})
            await ctx.close(); await br.close(); return
        if on != 1: problems.append(f"{on} current tabs, want exactly 1")
        if current is not True: problems.append(f"current tab not visible ({current})")
        if box and box[0] < 43.5: problems.append(f"tab {box[0]:.1f}px tall, under 44")
        if box and box[0] > 60: problems.append(f"tab {box[0]:.1f}px tall — stretched")
        if overflow > 0: problems.append(f"page scrolls sideways by {overflow}px")
        results.append({"where": tag, "tabs": n,
                        "tab_px": round(box[0], 1) if box else None,
                        "problems": problems})
        await ctx.close(); await br.close()

async def main():
    results = []
    for engine in ("chromium", "webkit"):
        for name, w, h in SIZES:
            await run(engine, name, w, h, results)
    bad = 0
    for r in results:
        flag = "  !!" if r["problems"] else "    "
        print(f'{flag}{r["where"]:22} {r["tabs"]} tabs · {r["tab_px"]}px tall')
        for p in r["problems"]:
            print(f"        - {p}"); bad += 1
    print(f"\n{len(results)} renders, {bad} problem(s)")
    json.dump(results, open(f"{OUT}/treetabs.json", "w"), indent=1)
    sys.exit(1 if bad else 0)

asyncio.run(main())
