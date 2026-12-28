/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */

/* Offline for the APP SHELL, and deliberately nothing more.
 *
 * What this buys: opening the installed app with no signal shows hmtree saying
 * it is offline, instead of Safari's error page. On a bad hotel connection that
 * is the difference between an app that is loading and an app that is broken.
 *
 * WHAT IT DELIBERATELY DOES NOT DO: cache a single byte of anybody's family.
 * Cache Storage never holds `/api/*`: not the graph, not a person, not the
 * photographs under /api/media. Three reasons, in order of weight:
 *
 *   1. It is personal data about living people. Cached responses sit in Cache
 *      Storage on every phone that ever opened the app, outliving the session
 *      and surviving sign-out, where nothing in this app can reach them.
 *   2. The responses are per-user. Two family members share a household iPad;
 *      caching by URL alone would hand one of them the other's visible tree.
 *   3. A cached tree is a tree that is quietly WRONG. Genealogy is edited
 *      rarely and read for years, so a stale answer would not look stale.
 *
 * Browsing the tree offline is the CARRIED COPY (src/carry.ts, hmtree#139):
 * per-account IndexedDB, synced from the server's revision log, deleted at
 * sign-out, with its age on screen. This file only READS it, in `carried()`
 * below, when a read the copy holds fails on the network. It never writes it.
 *
 * NO BUILD STEP, and that is what keeps it small. Everything under /assets is
 * content-hashed by Vite and therefore immutable, so it can be cached on sight
 * the first time it is requested — there is no precache list to generate, and
 * nothing to keep in step with the bundler. The navigation request is
 * network-first, so a deploy is picked up the moment there is a connection:
 * new index.html, new hashes, new assets fetched. A service worker that could
 * pin the household to a stale build would be worse than no offline mode.
 */

/* THE CACHE NAME IS THE APP VERSION, not a counter somebody bumps
 * (hmkit design/webapp.md §5). It was `v2` while the app was at 1.7.3 — a
 * hand-maintained number that had moved twice in seven releases.
 *
 * That is not a tidiness point, it is the bug hmeme paid for: its counter was
 * moved for 3.0.0 and not for 3.0.1 or 3.0.2, so two releases of fixes went
 * out under the shell 3.0.0 had installed and were invisible to the person
 * they were written for. It fails in the cruellest way available, because the
 * app's STRINGS come from the API and are fetched fresh — so the screen shows
 * the new release's wording describing behaviour the running code does not
 * have.
 *
 * `__VERSION__` is substituted by the server (`spa()` in backend/main.py) from
 * the VERSION file in the image, so there is one number and nothing to keep in
 * step: a release always moves VERSION, therefore a release always renames the
 * cache. activate() deletes any cache not in KEEP, so the rename IS the
 * migration. A cache name carrying the placeholder rather than a number means
 * this file reached the browser from something that does not substitute — a
 * silent, permanent name — which is what tools/verify_stale.py catches, by
 * reading the SERVED file rather than this one. (The comment cannot spell the
 * placeholder out: the substitution would rewrite it here too.) */
const VERSION = '__VERSION__'

/* WHERE THIS WORKER LIVES. Substituted by the server like the version: "" when
 * the app is served at the root, "/hmtree" when HMC mounts it. The leading
 * slash is part of the placeholder so the root case collapses to "" and never
 * to "//static/...", which a browser reads as a different host. One build, one
 * worker file, both mounts. Every path test and every URL below hangs off it,
 * because under HMC this origin is shared with other apps and a bare '/assets/'
 * test would be answering THEIR requests from OUR cache. */
const BASE = '/__HMTREE_BASE__'

/* THE INSTALL'S NAME IN FRONT OF EVERY CACHE NAME (hmkit contract/spec.md §2). Cache
 * Storage is per ORIGIN, not per scope, and the origin is shared: the old
 * "delete everything not in KEEP" sweep would erase every neighbouring app's
 * caches on each of our releases, and an unfiltered sign-out sweep every
 * neighbour's on each sign-out. Everything here only ever touches names that
 * start with the prefix. */
const NAME = BASE.slice(1) || 'hmtree'
const PREFIX = NAME + ':'
const SHELL = `${PREFIX}shell-${VERSION}`
const ASSETS = `${PREFIX}assets-${VERSION}`
const KEEP = [SHELL, ASSETS]

/* The names before the prefix existed. Matched by exact prefix and removed on
 * activate, once: they are ours (nobody else names a cache hmtree-shell-*),
 * and left alone they would sit on every phone forever, since the sweep below
 * no longer reaches names outside the prefix. */
const LEGACY = ['hmtree-shell-', 'hmtree-assets-']
const ours = (k) => k.startsWith(PREFIX)
const legacy = (k) => LEGACY.some((p) => k.startsWith(p))

// The shell entry. Only the document: everything it references is hashed and
// arrives through the /assets rule below on first load.
const INDEX = BASE + '/'

self.addEventListener('install', (e) => {
  e.waitUntil((async () => {
    const c = await caches.open(SHELL)
    // One at a time, not addAll: addAll is atomic, so a single 404 — an icon
    // renamed between builds, say — would throw away the whole install and
    // leave no offline mode at all, silently.
    for (const url of [INDEX, BASE + '/static/icon.svg', BASE + '/static/manifest.webmanifest']) {
      try { await c.add(new Request(url, { cache: 'reload' })) } catch { /* keep going */ }
    }
    await self.skipWaiting()
  })())
})

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) {
      if ((ours(k) && !KEEP.includes(k)) || legacy(k)) await caches.delete(k)
    }
    await self.clients.claim()
  })())
})

/* An escape hatch that costs three lines.
 *
 * A service worker outlives the page that installed it and updates only when
 * the browser fetches this file again, so a bad one is the hardest kind of bug
 * to reach — it is on the family's phones, not on the server. This lets the
 * app tell it to uninstall itself and drop everything it holds. */
self.addEventListener('message', (e) => {
  /* Signing out drops everything the worker holds.
   *
   * The caches survive a sign-out on their own — they are keyed by URL, not by
   * session — so the shell, the icons and the interface's own words would sit
   * on a shared iPad after somebody left. None of that is personal data (the
   * worker never touches /api), but "sign out" has to mean the app forgets, and
   * an app that keeps ANYTHING after being told to forget is one nobody can
   * reason about. The page posts this; it does not wait for an answer.
   */
  if (e.data === 'hmtree-sw-signout') {
    e.waitUntil((async () => {
      for (const k of await caches.keys()) if (ours(k)) await caches.delete(k)
    })())
    return
  }
  if (e.data === 'hmtree-sw-uninstall') {
    e.waitUntil((async () => {
      for (const k of await caches.keys()) if (ours(k)) await caches.delete(k)
      await self.registration.unregister()
    })())
  }
})

/* The ONE exception to "never cache /api", and it is worth stating why.
 *
 * /api/i18n and /api/i18n/<code> are the interface's own words. They take no
 * user, no session and no tree — every caller gets byte-identical text — so
 * none of the three objections at the top of this file apply: there is nothing
 * personal in them, nothing per-user to leak between family members, and
 * nothing that goes quietly out of date in a way that matters.
 *
 * Without this the offline screen renders its own translation KEYS. The
 * strings are fetched over the network, so the one screen guaranteed to appear
 * when the network is gone was the one screen guaranteed not to have them:
 * "offlineTitle offlineBody retry", which reads as a broken app rather than a
 * missing connection. Found by actually cutting the network, not by reading
 * the code.
 *
 * Deliberately not a prefix match on /api/i18n — /api/i18n/template.json is an
 * 18 KB translator scaffold nobody needs offline, and /api/admin/i18n is a
 * write. Only the two read paths.
 *
 * /api/social-fields is the same kind of read (step 4c): the list of link
 * kinds the details sheet offers, from a constant in tools.py, identical for
 * every caller. Not carried, it rejected offline, and the sheet's unhandled
 * rejection took the whole app down to "Something broke" on the first card
 * opened with no connection. */
const isI18n = (url) =>
  url.pathname === BASE + '/api/i18n' ||
  url.pathname === BASE + '/api/social-fields' ||
  new RegExp('^' + BASE + '/api/i18n/[a-z]{2,3}$').test(url.pathname)

const bypass = (url) =>
  url.pathname.startsWith(BASE + '/api/') ||
  url.pathname.startsWith(BASE + '/metrics') ||
  url.pathname.startsWith(BASE + '/healthz') ||
  // The link probe measures the NETWORK. Answering it from a cache would
  // report a perfect connection with the cable unplugged.
  url.pathname === BASE + '/ping'

/* A NETWORK THAT DROPS PACKETS NEVER REJECTS. No RST, no ICMP, no DNS failure —
 * fetch() simply never settles, so every `catch` below never runs, respondWith
 * never resolves, and the browser shows A BLANK PAGE for as long as the reader
 * is willing to look at it. Every fallback in this file was already correct;
 * none of it executed. (2026-08-22, on a connection whose ISP null-routes the
 * Cloudflare range this app is published on.)
 *
 * AbortController rather than Promise.race: racing leaves the original request
 * running with nobody listening — on a hung link, exactly the one worth
 * cancelling — and aborting makes fetch REJECT, so the catch that was already
 * written is still the only failure path.
 *
 * 6s for a document: this app answers in well under a second on a working link,
 * and the fallback is the shell it would have served anyway, so falling back
 * early is nearly free. 4s for the strings, which are small and have a cached
 * copy behind them. Rule and reasoning: hmkit design/webapp.md §5. */
const NAV_DEADLINE = 6000
const API_DEADLINE = 4000

function fetchWithin(req, ms) {
  const ctl = new AbortController()
  const timer = setTimeout(() => ctl.abort(), ms)
  return fetch(req, { signal: ctl.signal }).finally(() => clearTimeout(timer))
}

/* THE CARRIED COPY ANSWERS A FAILED READ, and only one. Network first, so a
 * page with a connection never sees the copy; the copy only for the reads it
 * holds at their own paths (the module reads, the card, the media, the tree
 * list) and `api/me`, which the app asks before anything else and which the
 * copy keeps from its last complete sync. Anything else fails as it would.
 *
 * WHOSE COPY: the page writes the signed-in account into the pointer database
 * when it starts carrying and deletes it at sign-out. No pointer, no answer, so
 * a signed-out device has nothing to read. A missing account database is never
 * created here: the upgrade is aborted, which reads as "no copy".
 *
 * `X-Hmtree-Carried` carries the copy's age, which is how the page knows to say
 * "offline, your copy from…" and how carry.ts refuses to walk from the copy.
 *
 * 7s, under api.ts's 8s: the page's own deadline must not fire first, or it
 * calls the app offline while the copy was a second away. */
const CARRY = PREFIX + BASE + ':carry'
const CARRY_DEADLINE = 7000
const CARRIED_API = '(me|trees|graph|map|timeline|person/\\d+|media/\\d+|trees/\\d+/export\\.ged7?)$'
const CARRIED = new RegExp('^' + BASE + '/api/' + CARRIED_API)

function idb(name, ver, create) {
  return new Promise((ok, fail) => {
    const r = ver ? indexedDB.open(name, ver) : indexedDB.open(name)
    r.onupgradeneeded = () => { if (create) create(r.result); else r.transaction.abort() }
    r.onsuccess = () => { r.result.onversionchange = () => r.result.close(); ok(r.result) }
    r.onerror = () => fail(r.error)
    r.onblocked = () => fail(new Error('blocked'))
  })
}
function idbGet(db, store, key) {
  return new Promise((ok, fail) => {
    const r = db.transaction(store).objectStore(store).get(key)
    r.onsuccess = () => ok(r.result)
    r.onerror = () => fail(r.error)
  })
}

async function carried(url) {
  let ptr, db
  try {
    ptr = await idb(CARRY, 1, (d) => d.createObjectStore('meta'))
    const user = await idbGet(ptr, 'meta', 'current')
    if (!user) return null
    // No version: the page's database is at 2 since step 4c; asking for 1 fails.
    db = await idb(CARRY + ':' + user, 0, null)
    const complete = await idbGet(db, 'meta', 'complete')
    if (!complete) return null
    const path = url.pathname.slice(BASE.length + 1) + url.search
    const headers = { 'X-Hmtree-Carried': String(complete.at), 'Cache-Control': 'no-store' }
    if (path === 'api/me') {
      const me = await idbGet(db, 'meta', 'me')
      return me ? new Response(JSON.stringify(me),
                               { headers: { ...headers, 'Content-Type': 'application/json' } }) : null
    }
    const f = await idbGet(db, 'files', path)
    return f ? new Response(f.blob, { headers: { ...headers, 'Content-Type': f.mime } }) : null
  } catch {
    return null
  } finally {
    try { ptr && ptr.close() } catch {}
    try { db && db.close() } catch {}
  }
}

self.addEventListener('fetch', (e) => {
  const req = e.request
  // Only ever GET. A POST that went through a cache path could be replayed or
  // swallowed, and every write in this app is a POST/PATCH/PUT/DELETE.
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  // The scope already confines the page's requests, but a worker is asked about
  // everything its clients fetch, and on a shared origin that can include
  // another app's path. Anything outside BASE is not ours to answer.
  if (BASE && url.pathname !== BASE && !url.pathname.startsWith(BASE + '/')) return
  // Before the bypass: these are UI text, not anybody's data. See isI18n.
  if (isI18n(url)) {
    /* NETWORK FIRST, cache only as the fallback.
     *
     * This was stale-while-revalidate, and that was a bug with teeth: the
     * strings live at a URL with no hash in it, while the bundle that asks for
     * them is content-hashed. So every deploy that ADDED a string paired a new
     * bundle with yesterday's translations, and the app rendered its own key
     * names — "radAdd radParent" on a button, "deleteAsk1" as a question. It
     * corrected itself on the next load, which is exactly what made it hard to
     * believe.
     *
     * No test caught it because every test starts with an empty cache, where
     * stale-while-revalidate and network-first are indistinguishable. The
     * regression test now poisons the cache on purpose.
     *
     * Offline is unaffected: with no network the cached copy is still served,
     * which is the only reason this URL is cached at all.
     */
    e.respondWith((async () => {
      const c = await caches.open(SHELL)
      try {
        const fresh = await fetchWithin(req, API_DEADLINE)
        if (fresh && fresh.ok && fresh.type === 'basic') c.put(req, fresh.clone())
        return fresh
      } catch {
        return (await c.match(req)) || Response.error()
      }
    })())
    return
  }
  if (CARRIED.test(url.pathname) && !req.headers.has('range')) {
    e.respondWith(fetchWithin(req, CARRY_DEADLINE)
      .catch(async () => (await carried(url)) || Response.error()))
    return
  }
  if (bypass(url)) return
  // Range requests are how <video> and <audio> seek. Serving one from a cache
  // that holds a complete 200 breaks playback, so leave them to the network.
  if (req.headers.has('range')) return

  // The document: network first, so a deploy lands as soon as there is a
  // connection, with the cached shell as the fallback that makes the app open
  // at all when there is not.
  if (req.mode === 'navigate') {
    e.respondWith((async () => {
      try {
        const fresh = await fetchWithin(req, NAV_DEADLINE)
        if (fresh && fresh.ok) {
          const c = await caches.open(SHELL)
          c.put(INDEX, fresh.clone())
        }
        return fresh
      } catch {
        return (await caches.match(INDEX, { cacheName: SHELL })) || Response.error()
      }
    })())
    return
  }

  // Content-hashed and immutable: if it is in the cache it is by definition
  // still correct, so serve it and do not revalidate.
  if (url.pathname.startsWith(BASE + '/assets/')) {
    e.respondWith((async () => {
      const hit = await caches.match(req, { cacheName: ASSETS })
      if (hit) return hit
      const res = await fetchWithin(req, API_DEADLINE)
      if (res && res.ok && res.type === 'basic') {
        const c = await caches.open(ASSETS)
        c.put(req, res.clone())
      }
      return res
    })())
    return
  }

  // Icons and the manifest: named without a hash, so they can change under the
  // same URL. Serve the copy we have and refresh it in the background.
  if (url.pathname.startsWith(BASE + '/static/')) {
    e.respondWith((async () => {
      const c = await caches.open(SHELL)
      const hit = await c.match(req)
      const net = fetchWithin(req, API_DEADLINE).then((res) => {
        if (res && res.ok && res.type === 'basic') c.put(req, res.clone())
        return res
      }).catch(() => null)
      return hit || (await net) || Response.error()
    })())
  }
})
