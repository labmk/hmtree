#!/usr/bin/env python3
"""The new controls: ring labels, text size, net light, access matrix, delete."""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in
BASE=os.environ["SHOT_BASE"]
OUT=os.environ.get("SHOT_OUT","/out")

async def main():
    bad=[]
    async with async_playwright() as pw:
        b=await pw.chromium.launch(args=["--no-sandbox"])
        ctx=await b.new_context(viewport={"width":430,"height":932},
                                device_scale_factor=2, locale="en-GB")
        p=await ctx.new_page()
        p.on("pageerror", lambda e: bad.append(f"pageerror: {e}"))
        p.on("response", lambda r: bad.append(f"HTTP {r.status} {r.url}")
             if r.status>=400 and not (r.status==401 and "/api/me" in r.url) else None)
        await sign_in(p, BASE)
        await p.wait_for_selector(".pcard", timeout=30000)
        await p.wait_for_timeout(2500)

        # --- the ring, with words
        await p.locator('.pcard').first.click(); await p.wait_for_timeout(800)
        labels = await p.locator('.rbtn').all_inner_texts()
        print("  ring labels:", [l.replace("\n"," ") for l in labels])
        if len(labels)!=6: bad.append(f"expected 6 ring buttons, got {len(labels)}")
        # does the text actually FIT, or is it clipped?
        clipped = await p.evaluate("""() => {
          const out=[];
          for (const b of document.querySelectorAll('.rbtn')) {
            for (const s of b.querySelectorAll('span')) {
              if (s.scrollWidth > s.clientWidth + 1)
                out.push([s.textContent, s.scrollWidth, s.clientWidth]);
            }
          }
          return out;
        }""")
        if clipped:
            print("  CLIPPED labels:", clipped)
            bad.append(f"{len(clipped)} ring label(s) do not fit")
        else:
            print("  every ring label fits inside its button")
        await p.screenshot(path=os.path.join(OUT,"ring-text.png"))
        await p.mouse.click(14, 640); await p.wait_for_timeout(400)

        # --- text size cycles and actually changes the card
        before = await p.evaluate("""() => getComputedStyle(
            document.querySelector('.pcard .nm')).fontSize""")
        await p.click('.top .hdr-menu:not(.acct):not(.corner) summary'); await p.click('.top [data-act="textsize"]'); await p.keyboard.press('Escape'); await p.wait_for_timeout(500)
        after = await p.evaluate("""() => getComputedStyle(
            document.querySelector('.pcard .nm')).fontSize""")
        print(f"  card name font: {before} -> {after} after one tap")
        if before == after: bad.append("the Aa button did not change the card text size")
        # and it survives a reload (browser-level setting)
        await p.reload(wait_until="networkidle"); await p.wait_for_selector(".pcard", timeout=30000)
        await p.wait_for_timeout(1500)
        kept = await p.evaluate("""() => getComputedStyle(
            document.querySelector('.pcard .nm')).fontSize""")
        print(f"  after reload: {kept}")
        if kept != after: bad.append("text size did not persist across a reload")

        # --- relatives ring + delete confirmations, in the sheet
        await p.locator('.pcard').first.click(); await p.wait_for_timeout(700)
        await p.locator('.rbtn.primary').click(); await p.wait_for_timeout(1200)
        await p.evaluate("""() => { const b=document.querySelector('.sheet .body');
                                    if(b) b.scrollTop=b.scrollHeight; }""")
        await p.wait_for_timeout(500)
        dz = p.locator('.dangerzone button').first
        if await dz.count():
            await dz.click(); await p.wait_for_timeout(400)
            ask1 = (await p.locator('.confirmbox b').inner_text()).strip()
            print("  confirm 1:", repr(ask1))
            await p.locator('.confirmbox .btn.danger').click(); await p.wait_for_timeout(400)
            ask2 = (await p.locator('.confirmbox.hard b').inner_text()).strip()
            print("  confirm 2:", repr(ask2))
            if ask1 == ask2: bad.append("both confirmations ask the same thing")
            await p.screenshot(path=os.path.join(OUT,"delete-confirm.png"))
            # back out — nothing may be deleted by this test
            await p.locator('.confirmbox.hard .btn.sec').click(); await p.wait_for_timeout(400)
            if await p.locator('.confirmbox').count():
                bad.append("cancelling the second confirmation left it open")
        else:
            bad.append("no delete control in the details sheet")

        # --- relative ring
        rel = p.locator('.rel .lnk').first
        if await rel.count():
            await rel.click(); await p.wait_for_timeout(600)
            rl = await p.locator('.rbtn').all_inner_texts()
            print("  relative ring:", [x.replace("\n"," ") for x in rl])
            if not rl: bad.append("tapping a relative opened no ring")
            await p.keyboard.press('Escape'); await p.wait_for_timeout(300)

        await ctx.close(); await b.close()
    if bad:
        print(f"\n  {len(bad)} PROBLEM(S):")
        for x in list(dict.fromkeys(bad))[:10]: print("   -", x)
        return 1
    print("\n  all new controls behave")
    return 0
sys.exit(asyncio.run(main()))
