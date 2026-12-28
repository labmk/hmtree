#!/usr/bin/env python3
"""Does the canvas zoom when a Safari trackpad pinch arrives?

The gesture cannot be produced by a trackpad here, but it CAN be delivered:
the handler only reads `scale`, `clientX` and `clientY`, so a synthetic event
carrying those exercises the real code path — listener registration, the
clamp, the zoom-about-the-pointer maths and the call into React Flow — all the
way to the transform actually on the DOM. What is not covered is WebKit's
decision to emit the event in the first place, which is a macOS behaviour and
needs a Mac.

Two contexts, because the handler must do OPPOSITE things in them:
  desktop (maxTouchPoints 0) -> zoom the canvas
  touch   (maxTouchPoints>0) -> do nothing, React Flow already pinches
"""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8142")

FIRE = """([scale]) => {
  const el = document.querySelector('.canvas');
  const box = el.getBoundingClientRect();
  const cx = box.left + box.width / 2, cy = box.top + box.height / 2;
  const mk = (type, s) => {
    const e = new Event(type, { bubbles: true, cancelable: true });
    e.scale = s; e.rotation = 0; e.clientX = cx; e.clientY = cy;
    return e;
  };
  el.dispatchEvent(mk('gesturestart', 1));
  el.dispatchEvent(mk('gesturechange', scale));
  el.dispatchEvent(mk('gestureend', scale));
}"""

VP = """() => {
  const v = document.querySelector('.react-flow__viewport');
  return v ? v.style.transform : null;
}"""

async def scenario(b, touch):
    ctx = await b.new_context(viewport={"width": 1280, "height": 800},
                             has_touch=touch)
    p = await ctx.new_page()
    await sign_in(p, BASE)
    await p.wait_for_selector(".pcard", timeout=30000)
    await p.wait_for_timeout(1500)

    touchpoints = await p.evaluate("() => navigator.maxTouchPoints")
    before = await p.evaluate(VP)
    await p.evaluate(FIRE, [2.0])          # pinch out to 2x
    await p.wait_for_timeout(400)
    after = await p.evaluate(VP)
    await ctx.close()
    return touchpoints, before, after

async def main():
    rc = 0
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=["--no-sandbox"])

        tp, before, after = await scenario(b, touch=False)
        print(f"  desktop (maxTouchPoints={tp})")
        print(f"    before: {before}")
        print(f"    after : {after}")
        if before == after:
            print("    !! FAIL — a pinch did not move the canvas")
            rc = 1
        else:
            print("    ok — the pinch zoomed the canvas")

        tp, before, after = await scenario(b, touch=True)
        print(f"  touch   (maxTouchPoints={tp})")
        print(f"    before: {before}")
        print(f"    after : {after}")
        if before != after:
            print("    !! FAIL — handler acted on a touch device, so iOS "
                  "would apply the pinch twice")
            rc = 1
        else:
            print("    ok — inert, React Flow owns the pinch here")

        await b.close()
    return rc

sys.exit(asyncio.run(main()))
