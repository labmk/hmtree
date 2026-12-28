#!/usr/bin/env python3
"""The review sheet with the completeness meter, in a real browser.

An HTTP 200 and a correct JSON body prove the number was computed; they say
nothing about whether it reached the screen. This app's characteristic failure
is rendering nothing while answering 200, so the check is: open the sheet, read
the text off the DOM, and confirm the bar has a width.
"""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8142")
OUT = os.environ.get("SHOT_OUT", "/out")

async def main():
    problems = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=["--no-sandbox"])
        for tag, w, h in (("phone", 390, 844), ("desk", 1280, 800)):
            ctx = await b.new_context(viewport={"width": w, "height": h},
                                      device_scale_factor=2, locale="ru-RU")
            p = await ctx.new_page()
            p.on("console", lambda m: problems.append(f"console.{m.type}: {m.text}")
                 if m.type == "error" and "401" not in m.text else None)
            p.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
            p.on("response", lambda r: problems.append(f"HTTP {r.status} {r.url}")
                 if r.status >= 400 and not (r.status == 401 and "/api/me" in r.url) else None)

            await sign_in(p, BASE)
            await p.wait_for_selector(".pcard", timeout=30000)
            await p.wait_for_timeout(1500)

            # the row of Tools that opens the queue says how much is recorded
            await p.click(".corner summary")
            row = p.locator('.corner [data-act="review"]')
            txt = (await row.inner_text()) if await row.count() else None
            print(f"  {tag}: review row = {txt!r}")
            if not txt or "%" not in txt:
                problems.append(f"{tag}: no percentage on the review row")

            await row.click()
            await p.wait_for_timeout(900)
            head = p.locator(".cmp .cmphead b")
            if await head.count():
                print(f"  {tag}: sheet headline = {(await head.inner_text())!r}")
            else:
                problems.append(f"{tag}: completeness block did not render in the sheet")
            rows = await p.locator(".cmpf").count()
            print(f"  {tag}: per-field rows = {rows}")
            if rows < 5:
                problems.append(f"{tag}: only {rows} field rows")
            # a bar with no width is the blank-card failure in miniature
            width = await p.evaluate(
                "() => { const i = document.querySelector('.cmp .cmpbar i');"
                " return i ? getComputedStyle(i).width : null; }")
            print(f"  {tag}: filled bar width = {width}")
            if not width or width in ("0px", "auto"):
                problems.append(f"{tag}: completeness bar has no width")

            await p.screenshot(path=os.path.join(OUT, f"{tag}-review.png"))
            await ctx.close()
        await b.close()

    if problems:
        print(f"\n  {len(problems)} PROBLEM(S):")
        for x in dict.fromkeys(problems):
            print(f"    - {x}")
        return 1
    print("\n  no console errors, no failed requests, meter rendered")
    return 0

sys.exit(asyncio.run(main()))
