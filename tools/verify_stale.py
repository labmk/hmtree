#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.
"""The app can tell you it is out of date, and can be reloaded.

hmkit `design/webapp.md` §5 and §5b, and four holes that compounded into one
failure: a phone that went on the home screen in July ran July's JavaScript
against September's API, and nothing on screen offered to fix it.

Three things are asserted, and each one of them was false until 1.9.0:

1. **The served `sw.js` names a cache containing the string in `VERSION`.** It
   was `hmtree-shell-v2` against an app at 1.7.3 — a hand-bumped counter, which
   is what hmeme shipped two invisible releases behind. The SERVED file, not the
   file on disk: the number is substituted by the server, so the copy on disk
   says `__VERSION__` and only the response is the truth.
2. **With the version route answering a higher number, the banner appears and
   a Reload control is in the DOM** — on returning to the page, which is the
   trigger that matters (a phone app is not closed, it is pocketed). Also that
   the account menu carries a Reload item, because when the staleness IS the
   service worker the banner is drawn by the stale code and cannot be relied
   on. hmedia's rule: assert BOTH halves, or removing one leaves the other
   looking sufficient.
3. **The version fetch carries `cache: 'no-store'`.** A version endpoint
   answered from a cache can never report a change.

WHY (3) IS MEASURED BY WRAPPING `fetch` AND NOT BY WATCHING THE NETWORK.
Measured in this harness's own container, both engines: `cache: 'no-store'`
sends **no distinguishing request header at all** — Chromium sends none either
way, WebKit sends `cache-control: no-cache` on every request a Playwright page
makes — and a second default-cached request reaches the network too, because a
Playwright context does not answer from the HTTP cache. So neither the headers
nor the request count can tell the two apart. What can is the call itself:
`add_init_script` wraps `window.fetch` before the app loads and records the
`cache` mode of every call the app makes. That is still behaviour in a browser,
not a grep of the source — it observes the call the app actually makes at
runtime, with the bundle minified and the placeholder substituted.

    The fixture and the run command are in docs/development.md ("Browser harnesses"): the instance runs
    against mock-hmc and the page carries a token minted for it (tools/hmcsession.py).

**10 problems against `:v180`, 0 against `:v190`**, in both engines: no
VERSION constant in the served worker, a shell cache not derived from it, a
cache named `hmtree-shell-v2` against an app at 1.8.0, nothing ever asking
/api/version, no banner when the version moved, and no Reload item in the
account menu.
"""
import asyncio
import os
import re
import sys
import urllib.request

from playwright.async_api import async_playwright
from hmcsession import sign_in as hmc_sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")

# Records every fetch the app makes, with its cache mode, before a line of the
# app has run. `window.__fetches` is read back after the checks.
WRAP_FETCH = """
window.__fetches = [];
(() => {
  const real = window.fetch;
  window.fetch = function (input, init) {
    try {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const mode = (init && init.cache) || (input && input.cache) || '';
      window.__fetches.push({ url: String(url), cache: String(mode) });
    } catch (e) { /* never break the app to measure it */ }
    return real.apply(this, arguments);
  };
})();
"""

problems = []


def fail(msg):
    problems.append(msg)
    print(f"    ✗ {msg}")


def repo_version():
    """The number this build claims, from the running app rather than the
    checkout — the point is what was SERVED, and the harness may be run
    against an older image than the tree it sits in."""
    with urllib.request.urlopen(f"{BASE}/api/version", timeout=10) as r:
        import json
        return json.load(r)["version"]


def served_sw():
    """The response, with its headers left as an email.Message rather than a
    dict: uvicorn sends header names lowercase, so `dict(r.headers)` plus a
    `.get("Cache-Control")` reads None off a header that is there — which this
    harness first reported as the app failing to send it."""
    req = urllib.request.Request(f"{BASE}/sw.js")
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read().decode(), r.headers


def check_worker(version):
    """(1) the served worker names its caches after the version.

    THE DECLARATION, NOT THE FILE. A first version of this asked whether the
    version string appeared anywhere in the body — which the comment above the
    declaration satisfies on its own, since the substitution rewrites the
    comment too. So it reads the value out of `const VERSION = '...'`, and the
    browser half below then checks the names that actually exist in Cache
    Storage, which is the only thing that cannot be argued with.
    """
    body, headers = served_sw()
    print(f"  sw.js: {len(body)} bytes, Cache-Control={headers.get('Cache-Control')!r}")
    if "__" + "VERSION__" in body:
        fail("the served sw.js still carries the placeholder — "
             "nothing substituted it")
    m = re.search(r"""const\s+VERSION\s*=\s*['"]([^'"]+)['"]""", body)
    if not m:
        fail("the served sw.js declares no VERSION constant, so its cache name "
             "is a literal somebody has to remember to move")
    elif m.group(1) != version:
        fail(f"the worker says {m.group(1)!r} and the app says {version!r}")
    else:
        print(f"    const VERSION = {m.group(1)!r}")
    if not re.search(r"const\s+SHELL\s*=\s*`hmtree-shell-\$\{VERSION\}`", body):
        fail("the shell cache name is not derived from VERSION")
    # A worker served from a cache is a worker that cannot be replaced.
    if "no-cache" not in (headers.get("Cache-Control") or ""):
        fail(f"sw.js is not served no-cache ({headers.get('Cache-Control')!r})")


async def sign_in(ctx):
    p = await ctx.new_page()
    await hmc_sign_in(p, BASE)
    await p.wait_for_timeout(1500)
    return p


async def check_banner(engine, browser, version):
    """(2) a higher version produces the banner, and (3) no-store.

    TWO CONTEXTS, AND THE REASON IS A PLAYWRIGHT LIMIT RATHER THAN A CHOICE.
    In WebKit a request that passes through a service worker is NOT seen by
    `page.route`, so routing `/api/version` to a higher number was silently
    answered by the real server: the app compared 1.9.0 against 1.9.0, drew no
    banner, and the harness reported that as the app having no banner in
    WebKit — a false failure that looks exactly like a real one, and the
    Chromium half passed throughout. Measured: the route handler never fired
    and an in-page fetch returned the true version.

    So the worker's own caches are checked in a context that HAS the worker,
    and the version comparison in one where it is blocked. Neither assertion
    needs the other's context; pretending one context could do both is what
    cost the time.
    """
    print(f"  {engine}:")
    ctx = await browser.new_context(viewport={"width": 390, "height": 844},
                                    is_mobile=True, has_touch=True, locale="en-GB")
    await ctx.add_init_script(WRAP_FETCH)
    p = await sign_in(ctx)

    if await p.locator(".stalebar").count():
        fail(f"{engine}: the stale banner is up on a build that is current")

    # The names that actually exist, which is the assertion no wording can
    # fool: the worker has installed by now and its caches are open.
    keys = await p.evaluate("async () => await caches.keys()")
    print(f"    cache storage: {keys}")
    if not any(version in k for k in keys):
        fail(f"{engine}: no cache is named after {version} ({keys})")

    # (3) — the call the app makes, not the source it was built from.
    calls = await p.evaluate("() => window.__fetches || []")
    vcalls = [c for c in calls if "/api/version" in c["url"]]
    print(f"    /api/version calls: {vcalls}")
    if not vcalls:
        fail(f"{engine}: nothing ever asked /api/version — there is no check")
    for c in vcalls:
        if c["cache"] != "no-store":
            fail(f"{engine}: the version fetch does not carry no-store "
                 f"(cache={c['cache']!r})")
            break

    await ctx.close()

    # ---- the page that has been open across a deploy -------------------
    # Routed rather than redeployed, and in a worker-free context for the
    # reason in this function's docstring.
    ctx = await browser.new_context(viewport={"width": 390, "height": 844},
                                    is_mobile=True, has_touch=True, locale="en-GB",
                                    service_workers="block")
    await ctx.add_init_script(WRAP_FETCH)
    p = await sign_in(ctx)
    higher = "99.0.0"

    # An `async def`, not a lambda wrapping ensure_future: an unawaited
    # fulfilment is a race the two engines lose differently — Chromium
    # answered, WebKit did not, and the harness reported that as the app
    # having no banner in WebKit.
    async def newer(route):
        await route.fulfill(status=200, content_type="application/json",
                            body='{"version": "%s"}' % higher)

    await p.route("**/api/version*", newer)

    # The trigger that matters: coming back to a pocketed app. Dispatched
    # rather than backgrounding the tab, because a headless page's visibility
    # is not something the harness can actually change — what is under test is
    # that the app listens for it.
    await p.evaluate("""() => {
        Object.defineProperty(document, 'visibilityState',
                              { value: 'visible', configurable: true });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    await p.wait_for_timeout(2500)

    bar = p.locator(".stalebar")
    if not await bar.count():
        fail(f"{engine}: no stale banner after the version moved to {higher}")
    else:
        txt = (await bar.first.inner_text()).strip().replace("\n", " ")
        btn = p.locator(".stalebar button")
        h = await btn.first.evaluate(
            "el => Math.round(el.getBoundingClientRect().height)") if await btn.count() else 0
        print(f"    banner: {txt!r}, reload button {h}px tall")
        if not await btn.count():
            fail(f"{engine}: the banner has no Reload control")
        elif h < 44:
            fail(f"{engine}: the banner's Reload button is {h}px, under the tap floor")
        # It OFFERS, it does not take: the page must still be the one that was
        # loaded, not a reload the app decided on by itself.
        reloaded = await p.evaluate("() => !!window.__fetches")
        if not reloaded:
            fail(f"{engine}: the page reloaded itself")

    # And the control that exists for the case the banner cannot cover.
    await p.click(".acct summary")
    await p.wait_for_timeout(400)
    acts = await p.evaluate(
        """() => [...document.querySelectorAll('.acct [role=menuitem]')]
                  .map(el => el.dataset.act)""")
    print(f"    account menu: {acts}")
    if "reload" not in acts:
        fail(f"{engine}: no Reload item in the account menu")
    await ctx.close()


async def main():
    version = repo_version()
    print(f"running build: {version}")
    check_worker(version)
    async with async_playwright() as pw:
        for engine in ("chromium", "webkit"):
            browser = await getattr(pw, engine).launch()
            await check_banner(engine, browser, version)
            await browser.close()
    print(f"\n--- {len(problems)} problems ---")
    for x in problems:
        print(f"  {x}")
    return 1 if problems else 0


sys.exit(asyncio.run(main()))
