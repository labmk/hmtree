"""hmtree: render Settings folded and open, both engines.

Same checks as hmtrip's tools/shot_folds.py. hmtree is an SPA behind a modal
sheet, so the panel is reached by signing in (tools/hmcsession.py), opening the
account menu at the far right of the bar, and picking Settings. Administration
is HMC's menu nodes now, not a sheet of this app (hmtree#163).
"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE=os.environ.get("SHOT_BASE","http://127.0.0.1:8181")
OUT=os.environ.get("SHOT_OUT","/out")
SIZES=[("macos",1440,900),("macos-small",1280,800),("ipad",820,1180),
       ("iphone",390,844),("iphone-mini",375,667)]

VISIBLE="""sel => {
  const e = document.querySelector(sel);
  if (!e) return null;
  const r = e.getBoundingClientRect();
  if (r.width === 0 || r.height === 0) return false;
  const hit = document.elementFromPoint(r.left + r.width/2, r.top + Math.min(r.height/2, 10));
  return !!(hit && (hit === e || e.contains(hit) || hit.contains(e)));
}"""

SMALL = """() => {
  const bad = [];
  for (const el of document.querySelectorAll('.modal summary, .modal input, .modal select, .modal button')) {
    const cs = getComputedStyle(el);
    const target = (el.matches('input[type=checkbox], input[type=radio]') && el.closest('label')) || el;
    const r = target.getBoundingClientRect();
    if (r.height === 0 || r.width <= 1 || cs.pointerEvents === 'none'
        || cs.opacity === '0' || cs.visibility === 'hidden') continue;
    const fs = parseFloat(cs.fontSize);
    const what = el.tagName + ' .' + (el.className || '') + ' "'
               + (el.textContent || el.name || '').trim().slice(0,18) + '"';
    if (el.matches('input, select, textarea') && fs < 16) bad.push(['font<16', what, fs]);
    if (r.height < 43.5) bad.push(['tap<44', what, +r.height.toFixed(1)]);
  }
  return bad;
}"""

async def run(br, engine, name, w, h, tab, results):
    # ONE BROWSER PER ENGINE, a context per size. Starting playwright twenty
    # times in a row killed the run with "Target page, context or browser has
    # been closed" — a harness failure that reads exactly like an app crash.
    problems=[]
    if True:
        ctx=await br.new_context(viewport={"width":w,"height":h},
                                 device_scale_factor=2 if w<900 else 1,
                                 is_mobile=w<900, has_touch=w<900, locale="en-GB")
        p=await ctx.new_page()
        await sign_in(p, BASE)
        await p.wait_for_timeout(2500)
        # The account button opens a menu; Settings is its one sheet. `tab` names it.
        await p.click('.acct summary', timeout=8000)
        await p.wait_for_timeout(400)
        await p.click('.acct [data-act="account"]')
        await p.wait_for_selector('.modal', timeout=8000)
        await p.wait_for_timeout(1200)

        tag=f"{engine}-{name}-{tab}"
        await p.screenshot(path=f"{OUT}/tree-{tag}-folded.png")
        n_sec=await p.locator('.modal details.foldsec').count()
        open_now=await p.locator('.modal details.foldsec[open]').count()
        body_h=await p.evaluate("() => {const b=document.querySelector('.modal .mbody'); return b ? b.scrollHeight : 0}")
        overflow=await p.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        await p.evaluate("() => document.querySelectorAll('.modal details').forEach(d => d.open = true)")
        await p.wait_for_timeout(400)
        open_h=await p.evaluate("() => {const b=document.querySelector('.modal .mbody'); return b ? b.scrollHeight : 0}")
        await p.screenshot(path=f"{OUT}/tree-{tag}-open.png")
        await p.evaluate("() => document.querySelectorAll('.modal details').forEach(d => d.open = false)")
        await p.evaluate("() => {const b=document.querySelector('.modal .mbody'); if (b) b.scrollTop = 0}")
        await p.wait_for_timeout(250)
        before=await p.evaluate(VISIBLE, ".modal details.foldsec .fold-body")
        await p.locator('.modal details.foldsec > summary').first.click(timeout=8000)
        await p.wait_for_timeout(300)
        after=await p.evaluate(VISIBLE, ".modal details.foldsec .fold-body")
        small=await p.evaluate(SMALL)

        if overflow>0: problems.append(f"page scrolls sideways by {overflow}px")
        if n_sec<3: problems.append(f"only {n_sec} sections")
        # folded must FIT: the whole point is that the shut page is an index
        if body_h > h: problems.append(f"folded page {body_h}px does not fit {h}px viewport")
        if before is not False: problems.append(f"closed fold body visible ({before})")
        if after is not True: problems.append(f"clicking summary did NOT reveal body ({after})")
        if small: problems.append(f"undersized ({len(small)}): {small[:4]}")
        results.append({"where":tag,"sections":n_sec,"open":open_now,
                        "folded_px":body_h,"open_px":open_h,
                        "saved":(f"{100-round(100*body_h/open_h)}%" if open_h else "n/a"),
                        "problems":problems})
        await ctx.close()

async def main():
    res=[]
    async with async_playwright() as pw:
        for engine in ("chromium","webkit"):
            br=await getattr(pw,engine).launch(
                args=["--no-sandbox"] if engine=="chromium" else [])
            for name,w,h in SIZES:
                for tab in ("settings",):
                    await run(br,engine,name,w,h,tab,res)
            await br.close()
    bad=0
    for r in res:
        print(f'{"  !!" if r["problems"] else "    "}{r["where"]:34} {r["sections"]} sec · open {r["open"]} · '
              f'{r["folded_px"]}px folded vs {r["open_px"]}px open ({r["saved"]} shorter)')
        for pr in r["problems"]:
            print("        -", pr); bad+=1
    print(f"\n{len(res)} renders, {bad} problem(s)")
    json.dump(res, open(f"{OUT}/tree-folds.json","w"), indent=1)
    sys.exit(1 if bad else 0)
asyncio.run(main())
