#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""The shared bars (hmkit design/maui.md), measured on the painted boxes.

Position, and what a press opens, are not visible in the source: the header is JSX in one file, the look is the
vendored bars.css, and on a phone half of the controls leave the row for the bottom of the screen.

* every control stands in one place in Tree, Map and Timeline, at every width;
* the account is last, and holds exactly the household's items;
* the name does not change with the section; the line under it does;
* a search counts under the name, a tap there goes on, Escape ends it;
* nothing is wider than the window, no control is under 44 px.

The fixture and the run command are in docs/development.md ("Browser harnesses"). `SHOT_CHANNEL=chrome` uses the
installed Chrome instead of playwright's own browsers. `SHOT_QUERY` is a word at least two people match.
Exits non-zero and names what it measured.
"""
import asyncio
import os
import sys

from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
QUERY = os.environ.get("SHOT_QUERY", "Ар")
CHANNEL = os.environ.get("SHOT_CHANNEL")
ACCOUNT = ["account", "about", "app-settings", "reload", "logout"]      # the harness signs in as an admin
PLACES = """() => Object.fromEntries(['.lead', '.pill', '.find', '.findbtn', '.hdr-menu:not(.acct):not(.corner)', '.corner', '.acct']
  .map(q => { const r = document.querySelector(q).getBoundingClientRect(); return [q, [r.x, r.y, r.width, r.height].map(Math.round).join(' ')] }))"""
SMALL = """() => [...document.querySelectorAll('.top a, .top button, .top summary')].map(e => [e, e.getBoundingClientRect()])
  .filter(([e, r]) => r.width && !e.closest('#context') && !e.closest('.pill') && !e.matches('.findx') && r.height < 44).map(([e]) => e.outerHTML.slice(0, 80))"""
problems = []


async def run(browser, engine, width):
    where = f"{engine}-{width}"

    def fail(msg):
        problems.append(f"{where}: {msg}")
        print(f"  {where}: ✗ {msg}")
    ctx = await browser.new_context(viewport={"width": width, "height": 844}, has_touch=width < 900, locale="en-GB")
    p = await ctx.new_page()
    p.on("pageerror", lambda e: fail(f"script error {e}"))
    await sign_in(p, BASE)
    await p.wait_for_selector(".pcard", timeout=20000)
    await p.wait_for_timeout(600)
    first, lines = await p.evaluate(PLACES), set()
    for tab in ("tree", "map", "timeline"):
        await p.click(f".pill [data-tab={tab}]")
        await p.wait_for_timeout(500)
        now = await p.evaluate(PLACES)
        moved = {k: (first[k], now[k]) for k in now if now[k] != first[k]}
        if moved:
            fail(f"{tab} moves {moved}")
        if await p.inner_text(".name h1") != "HMTree":
            fail(f"{tab} changes the name")
        lines.add(await p.inner_text("#context"))
        if await p.evaluate("document.documentElement.scrollWidth > innerWidth"):
            fail(f"{tab} is wider than the window")
    if len(lines) != 3:
        fail(f"the line under the name does not say the section: {lines}")
    if small := await p.evaluate(SMALL):
        fail(f"under 44 px: {small}")
    last = await p.evaluate("[...document.querySelectorAll('.toprow > *')].at(-1).className")
    if "acct" not in last:
        fail(f"the account is not last ({last})")
    await p.click(".acct summary")
    acts = await p.evaluate("[...document.querySelectorAll('.acct [role=menuitem]')].map(e => e.dataset.act)")
    if acts != ACCOUNT:
        fail(f"the account menu holds {acts}")
    await p.keyboard.press("Escape")
    if await p.locator(".acct[open]").count():
        fail("Escape leaves the menu open")
    await p.click(".pill [data-tab=tree]")
    rest = await p.inner_text("#context")
    await p.click(".findbtn" if await p.locator(".findbtn").is_visible() else ".find input")
    await p.keyboard.type(QUERY)
    await p.wait_for_timeout(1200)
    counted = await p.inner_text("#context")
    await p.click("#context button")
    if await p.inner_text("#context") == counted:
        fail("a tap on the count does not go to the next match")
    await p.keyboard.press("Escape")
    await p.wait_for_timeout(300)
    if await p.inner_text("#context") != rest:
        fail("Escape does not end the search")
    print(f"  {where}: {lines}, search {counted!r}")
    await ctx.close()


async def main():
    async with async_playwright() as pw:
        for engine in (["chromium"] if CHANNEL else ["chromium", "webkit"]):
            browser = await getattr(pw, engine).launch(**({"channel": CHANNEL} if CHANNEL else {}))
            for width in (360, 390, 700, 1280):
                await run(browser, engine, width)
            await browser.close()
    print(f"--- {len(problems)} problems ---")
    sys.exit(bool(problems))

asyncio.run(main())
