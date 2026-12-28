"""#84: on a desktop a click opens the details panel; a finger still gets the ring.

Desktop (1440x900, mouse): click a card -> the side panel opens, no ring, and
the clicked card is centred in the canvas LEFT of the panel rather than under
it; clicking a second card swaps the panel; right-click brings the ring back.
Tablet (1180x820, touch) and phone (430x932, touch): a tap is the ring, never
the panel. Point it at a scratch instance, never the live one.
"""
import asyncio, os
from playwright.async_api import async_playwright
from hmcsession import sign_in
BASE=os.environ["SHOT_BASE"]
OUT=os.environ.get("SHOT_OUT","/out")
ENGINES=os.environ.get("SHOT_ENGINES","chromium,webkit").split(",")

async def signin(p):
    await sign_in(p, BASE)
    await p.wait_for_load_state("networkidle")
    await p.wait_for_timeout(1500)
    await p.wait_for_selector(".pcard", timeout=30000)
    await p.wait_for_timeout(1500)

async def desktop(b, eng, bad):
    ctx=await b.new_context(viewport={"width":1440,"height":900}, locale="en-GB")
    p=await ctx.new_page(); p.on("pageerror", lambda e: bad.append(f"{eng} pageerror: {e}"))
    await signin(p)
    cards=p.locator('.pcard')
    await cards.nth(0).click(); await p.wait_for_timeout(900)
    rings=await p.locator('.rbtn').count(); sheet=await p.locator('.sheet.open').count()
    print(f"  {eng} desktop click: sheet={bool(sheet)} ring buttons={rings}")
    if not sheet: bad.append(f"{eng} desktop: a click did not open the details panel")
    if rings: bad.append(f"{eng} desktop: a click opened the ring as well")
    name1=(await p.locator('.sheet.open header b').inner_text()).strip()
    sb=await p.locator('.sheet.open').bounding_box()
    sel=p.locator('.react-flow__node.selected .pcard').first
    cb=await sel.bounding_box() if await sel.count() else None
    if not sb or sb['x'] < 1440-400: bad.append(f"{eng} desktop: panel is not a side panel ({sb})")
    if cb and sb and cb['x']+cb['width'] > sb['x']:
        bad.append(f"{eng} desktop: selected card ends at {cb['x']+cb['width']:.0f}, under the panel at {sb['x']:.0f}")
    elif cb: print(f"  {eng} card right edge {cb['x']+cb['width']:.0f} < panel {sb['x']:.0f}")
    await p.screenshot(path=os.path.join(OUT,f"desktop-{eng}.png"))
    # a second card, visible left of the panel, swaps the panel
    other=None
    for i in range(await cards.count()):
        c=cards.nth(i); bb=await c.bounding_box()
        if bb and 20 < bb['x'] and bb['x']+bb['width'] < sb['x']-20 and 80 < bb['y'] < 860 \
           and (await c.inner_text()).split("\n")[0].strip() not in name1:
            other=c; break
    if other:
        print(f"  {eng} second card: {(await other.inner_text()).split(chr(10))[0]!r} at {bb['x']:.0f},{bb['y']:.0f}")
        await other.click(); await p.wait_for_timeout(900)
        name2=(await p.locator('.sheet.open header b').inner_text()).strip()
        print(f"  {eng} second click: {name1!r} -> {name2!r}")
        if name2==name1: bad.append(f"{eng} desktop: clicking another card did not swap the panel")
        if await p.locator('.rbtn').count(): bad.append(f"{eng} desktop: second click opened the ring")
    else: bad.append(f"{eng} desktop: no second card visible to click")
    # right-click is the ring
    tgt=p.locator('.react-flow__node.selected .pcard').first
    await tgt.click(button="right"); await p.wait_for_timeout(900)
    rings=await p.locator('.rbtn').count()
    print(f"  {eng} right-click: ring buttons={rings}")
    if rings!=6: bad.append(f"{eng} desktop: right-click gave {rings} ring buttons, want 6")
    await ctx.close()

async def touch(b, eng, bad, w, h, label):
    ctx=await b.new_context(viewport={"width":w,"height":h}, has_touch=True, is_mobile=(eng=="chromium"),
                            locale="en-GB")
    p=await ctx.new_page(); p.on("pageerror", lambda e: bad.append(f"{eng} pageerror: {e}"))
    await signin(p)
    card=p.locator('.pcard').first
    await card.tap(); await p.wait_for_timeout(900)
    rings=await p.locator('.rbtn').count(); sheet=await p.locator('.sheet.open').count()
    print(f"  {eng} {label} tap: ring buttons={rings} sheet={bool(sheet)}")
    if rings!=6: bad.append(f"{eng} {label}: a tap gave {rings} ring buttons, want 6")
    if sheet: bad.append(f"{eng} {label}: a tap opened the panel")
    await ctx.close()

async def main():
    bad=[]
    async with async_playwright() as pw:
        for eng in ENGINES:
            b=await getattr(pw, eng).launch(**({"args":["--no-sandbox"]} if eng=="chromium" else {}))
            await desktop(b, eng, bad)
            await touch(b, eng, bad, 1180, 820, "tablet")
            await touch(b, eng, bad, 430, 932, "phone")
            await b.close()
    if bad:
        print("  PROBLEMS:"); [print("   -",x) for x in bad]; raise SystemExit(1)
    print("  ok")
asyncio.run(main())
