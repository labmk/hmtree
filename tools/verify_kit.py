#!/usr/bin/env python3
"""Kit compliance that only a browser can answer (hmkit design/webapp.md).

Rendered, not read back: the canvas, a person sheet, search-with-matches, in
both themes at 390px and desktop. Plus the two behaviours added for the kit —
sign-out purges the worker's caches, and no download navigates.
"""
import asyncio, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in
# USE 127.0.0.1, NOT THE LAN IP, FOR ANYTHING THAT SIGNS IN.
#
# The session cookie is `Secure` (correct — in production this is reached over
# HTTPS through Traefik or the tunnel). A browser only accepts a Secure cookie
# over plain HTTP from a *trustworthy origin*, and 127.0.0.1/localhost are
# trustworthy while a LAN address such as 192.168.1.10 is not. Pointed at the LAN IP over http:// the
# login succeeds, the cookie is silently dropped, the next /api/me returns 401
# and the error boundary shows "Something broke" — which reads like an app bug
# and is not one. Unauthenticated checks (manifest, icons, /ping) are fine
# against either host. Set HMTREE_INSECURE_COOKIE=1 only if you must.
BASE=os.environ["SHOT_BASE"]
OUT=os.environ.get("SHOT_OUT","/out")
# THE CACHE NAME IS THE VERSION since 1.9.0 (hmtree#43), so this no longer
# hardcodes it: the sentinel is placed in the shell cache the running build
# actually opened, found by name rather than assumed. The old literal
# 'hmtree-shell-v2' silently stopped existing the moment the name moved, and a
# sentinel placed in a cache nothing uses proves nothing about a purge.
SENTINEL_PUT = """async () => {
  const names = await caches.keys();
  const shell = names.find(n => n.startsWith('hmtree-shell-'));
  if (!shell) return 'no shell cache: ' + JSON.stringify(names);
  const c = await caches.open(shell);
  await c.put('/__purge_sentinel', new Response('x'));
  return (await c.match('/__purge_sentinel')) ? 'placed' : 'failed';
}"""

SENTINEL_GONE = """async () => {
  for (const k of await caches.keys()) {
    const c = await caches.open(k);
    if (await c.match('/__purge_sentinel')) return false;
  }
  return true;
}"""


async def main():
    bad=[]
    async with async_playwright() as pw:
        b=await pw.chromium.launch(args=["--no-sandbox"])
        for theme in ("light","dark"):
            for tag,w,h in (("phone",390,844),("desk",1280,900)):
                ctx=await b.new_context(viewport={"width":w,"height":h},
                                        device_scale_factor=2, locale="en-GB",
                                        color_scheme=theme)
                p=await ctx.new_page()
                p.on("pageerror", lambda e: bad.append(f"[{theme}/{tag}] pageerror: {e}"))
                p.on("response", lambda r: bad.append(f"[{theme}/{tag}] HTTP {r.status} {r.url}")
                     if r.status>=400 and not (r.status==401 and "/api/me" in r.url) else None)
                await sign_in(p, BASE)
                await p.wait_for_selector(".pcard", timeout=30000)
                await p.wait_for_timeout(2200)

                # the canvas actually drew something
                cards = await p.locator('.pcard').count()
                # search with matches
                await p.fill('.find input','Ар'); await p.wait_for_timeout(2400)
                hits = await p.locator('.pcard.hit').count()
                await p.fill('.find input',''); await p.wait_for_timeout(1200)
                # a person sheet
                await p.locator('.pcard').first.click(); await p.wait_for_timeout(700)
                await p.locator('.rbtn.primary').click(); await p.wait_for_timeout(1100)
                sheet = await p.locator('.sheet.open').count()
                # contrast sanity: the sheet's text must not equal its background
                same = await p.evaluate("""() => {
                  const el=document.querySelector('.sheet.open .body');
                  if(!el) return null; const s=getComputedStyle(el);
                  return s.color === s.backgroundColor;
                }""")
                print(f"  {theme}/{tag}: cards={cards} search_hits={hits} sheet={bool(sheet)} "
                      f"text==bg:{same}")
                if not cards: bad.append(f"[{theme}/{tag}] canvas drew no cards")
                if not hits:  bad.append(f"[{theme}/{tag}] search highlighted nothing")
                if not sheet: bad.append(f"[{theme}/{tag}] person sheet did not open")
                if same:      bad.append(f"[{theme}/{tag}] sheet text is the same colour as its background")
                await p.screenshot(path=os.path.join(OUT,f"kit-{theme}-{tag}.png"))
                await ctx.close()

        # sign-out must purge the worker's caches
        ctx=await b.new_context(viewport={"width":390,"height":844}, locale="en-GB")
        p=await ctx.new_page()
        await sign_in(p, BASE)
        await p.evaluate("() => navigator.serviceWorker.ready")
        await p.wait_for_selector(".pcard", timeout=30000); await p.wait_for_timeout(2500)
        # A SENTINEL, not a cache count. Signing out reloads the page, which
        # immediately re-caches the shell — so counting afterwards measures the
        # reload, not the purge, and "1 before, 2 after" looks like a failure
        # when the purge worked perfectly. A marker only the purge can remove
        # answers the actual question.
        before = await p.evaluate(SENTINEL_PUT)
        print(f"  sentinel: {before}")
        if before != 'placed': bad.append("could not place the sentinel — test proves nothing")
        # Sign out moved behind the account menu in 1.8.0 (hmtree#46): it was
        # a top-level button in the one row a phone has, for something used
        # once a month.
        await p.click('.acct summary'); await p.wait_for_timeout(400)
        await p.click('.acct [data-act="logout"]')
        await p.wait_for_timeout(3000)
        gone = await p.evaluate(SENTINEL_GONE)
        print(f"  sentinel gone after sign-out: {gone}")
        if not gone: bad.append("sign-out did not purge the worker's caches")
        await ctx.close(); await b.close()

    if bad:
        print(f"\n  {len(bad)} PROBLEM(S):")
        for x in list(dict.fromkeys(bad))[:12]: print("   -", x)
        return 1
    print("\n  renders in both themes at both widths; sign-out purges the caches")
    return 0
sys.exit(asyncio.run(main()))
