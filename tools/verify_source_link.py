#!/usr/bin/env python3
"""The source link in the Help panel.

MIT since 2026-11-16: the link is no longer a licence obligation. It was once on the sign-in
screen (AGPL section 13 reaches whoever interacts over a network); hmtree has no sign-in screen
since hmtree#163, HMC's is the first one a person meets, so the Help panel is where it lives.
"""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8142")
OUT = os.environ.get("SHOT_OUT", "/out")
WANT = "https://github.com/labmk/hmtree"

async def main():
    problems = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 1280, "height": 800}, locale="ru-RU")
        p = await ctx.new_page()
        p.on("console", lambda m: problems.append(f"console.{m.type}: {m.text}")
             if m.type == "error" and "401" not in m.text else None)
        p.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))

        await sign_in(p, BASE)
        await p.wait_for_selector(".pcard", timeout=30000)
        await p.wait_for_timeout(1200)
        await p.click('.acct summary')
        await p.click('.acct [data-act="about"]')
        await p.wait_for_timeout(700)
        rows = p.locator(".helprow", has_text="github.com/labmk/hmtree")
        if await rows.count():
            print("  help panel row  :", repr((await rows.first.inner_text()).strip()[:90]))
            href = await p.locator('.helprow a[href*="github"]').get_attribute("href")
            print("  help panel href :", href)
            if href != WANT:
                problems.append(f"help link is {href}, expected {WANT}")
        else:
            problems.append("no source row in the help panel")
        await p.screenshot(path=os.path.join(OUT, "help-source.png"))
        await ctx.close(); await b.close()

    if problems:
        print(f"\n  {len(problems)} PROBLEM(S):")
        for x in dict.fromkeys(problems): print("    -", x)
        return 1
    print("\n  source link present in Help, no console errors")
    return 0

sys.exit(asyncio.run(main()))
