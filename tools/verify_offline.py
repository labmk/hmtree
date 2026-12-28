#!/usr/bin/env python3
"""Does the offline shell work, does the carried copy open the tree with no
connection, and does either leak the family into the cache?

The last matters most. Cache Storage never holds /api/*, so that is asserted
directly against it rather than inferred from the code; the carried copy lives
in a per-account IndexedDB database instead (src/carry.ts, hmtree#139), which
is asserted to exist after "Keep it here" and to be what the offline tree is
drawn from.

With the network cut it then writes through the app's own dialogs (step 4c,
the outbox): an edit, a new spouse and a child of that new spouse, a delete,
and an edit of someone a second session changes on the server meanwhile, plus
a photo picked in the person's card (contract 1.33 staged files), an existing
person married to the queued child, a place in words and a social link. It
saves both GEDCOM exports from the copy. Once
the network returns each must reach the server exactly once, the conflicting edit
over the server's without asking, and sign-out must ask while anything waits.
"""
import asyncio, hashlib, os, re, struct, sys, zlib
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
from hmcsession import sign_in

# PLAYWRIGHT'S OFFLINE DOES NOT REACH THE SERVICE WORKER. `set_offline` cuts
# the page, and the worker went on fetching from the server, so the carried
# copy's fallback in sw.js was never exercised and a green run proved nothing.
# With this flag the context's routes see the worker's requests, and the cut
# below aborts them as a dropped connection would. Set before the driver starts.
os.environ.setdefault("PW_EXPERIMENTAL_SERVICE_WORKER_NETWORK_EVENTS", "1")

BASE = os.environ["SHOT_BASE"]
MOUNT = urlsplit(BASE).path.rstrip("/")
USER = os.environ.get("SHOT_USER", "ci")   # the handle: hmcsession.py mints the token for it
OUT = os.environ.get("SHOT_OUT", "/out")


CACHED = """async () => {
  const out = [];
  for (const n of await caches.keys()) {
    const c = await caches.open(n);
    for (const r of await c.keys()) out.push(n + ' ' + new URL(r.url).pathname);
  }
  return out.sort();
}"""

# The carried copy's state: the account database's `complete` marker and how
# many items and files it holds, or null when there is no such database.
COPY = """async (user) => {
  const dbs = (await indexedDB.databases()).map(d => d.name);
  const name = dbs.find(n => n.endsWith(':carry:' + user));
  if (!name) return null;
  const db = await new Promise((ok, no) => {
    const r = indexedDB.open(name); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  });
  const ask = (s, f) => new Promise(ok => { const r = f(db.transaction(s).objectStore(s)); r.onsuccess = () => ok(r.result); });
  const out = { complete: await ask('meta', s => s.get('complete')),
                items: await ask('items', s => s.count()), files: await ask('files', s => s.count()) };
  db.close();
  return out;
}"""

# The outbox: every operation's kind, state and refusal status.
OUTBOX = """async (user) => {
  const dbs = (await indexedDB.databases()).map(d => d.name);
  const name = dbs.find(n => n.endsWith(':carry:' + user));
  if (!name) return null;
  const db = await new Promise((ok, no) => {
    const r = indexedDB.open(name); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  });
  if (!db.objectStoreNames.contains('outbox')) { db.close(); return []; }
  const all = await new Promise(ok => { const r = db.transaction('outbox').objectStore('outbox').getAll(); r.onsuccess = () => ok(r.result); });
  db.close();
  return all.map(o => ({ what: o.what, state: o.state, status: o.error && o.error.status }));
}"""

# The files the outbox holds staged, by stage id.
STAGES = """async (user) => {
  const dbs = (await indexedDB.databases()).map(d => d.name);
  const name = dbs.find(n => n.endsWith(':carry:' + user));
  const db = await new Promise(ok => { const r = indexedDB.open(name); r.onsuccess = () => ok(r.result); });
  const all = await new Promise(ok => { const r = db.transaction('outbox').objectStore('outbox').getAll(); r.onsuccess = () => ok(r.result); });
  db.close();
  return all.flatMap(o => (o.stages || []).map(st => st.id));
}"""

# A person's media as the server has it: [id, sha256 of the served bytes].
MEDIA = """async (id) => {
  const p = await (await fetch('api/person/' + id, { cache: 'no-store' })).json();
  const out = [];
  for (const m of p.media || []) {
    const b = await (await fetch('api/media/' + m.id, { cache: 'no-store' })).arrayBuffer();
    out.push([m.id, [...new Uint8Array(await crypto.subtle.digest('SHA-256', b))].map(x => x.toString(16).padStart(2, '0')).join('')]);
  }
  return out;
}"""


def png(w=24, h=16, rgb=(40, 120, 200)):
    """An invented picture, built here: no real photograph in a fixture."""
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

PHOTO = png()


# The server's graph, by given name, read online by the page itself.
SERVER = """async () => {
  const g = await (await fetch('api/graph', { cache: 'no-store' })).json();
  return { people: g.people.map(x => ({ id: x.id, given: (x.names[0] || {}).given, surname: (x.names[0] || {}).surname })),
           unions: g.unions };
}"""


async def open_card(p, given):
    """The details sheet of the person whose card says `given`, as a finger
    gets there: search, tap the card, the ring's centre."""
    await p.fill('input[enterkeyhint="search"]', given)
    await p.wait_for_timeout(900)
    # Enter centres the first match: the canvas draws only the cards in view.
    await p.press('input[enterkeyhint="search"]', "Enter")
    await p.wait_for_timeout(900)
    await p.locator(f'.pcard:has-text("{given}")').first.click()
    await p.locator(".rbtn.primary").click()
    await p.wait_for_selector(".sheet.open .body", timeout=8000)


async def close_card(p):
    await p.locator(".sheet.open header button").click()
    await p.wait_for_timeout(400)
    await p.fill('input[enterkeyhint="search"]', "")
    await p.wait_for_timeout(600)


async def ring(p, given, label):
    await p.fill('input[enterkeyhint="search"]', given)
    await p.wait_for_timeout(900)
    # Enter centres the first match: the canvas draws only the cards in view.
    await p.press('input[enterkeyhint="search"]', "Enter")
    await p.wait_for_timeout(900)
    await p.locator(f'.pcard:has-text("{given}")').first.click()
    await p.locator(f'.rbtn[aria-label*="{label}"]').click()
    await p.wait_for_selector(".modal", timeout=8000)


async def main():
    bad = []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, locale="en-GB")
        p = await ctx.new_page()
        p.on("pageerror", lambda e: bad.append(f"pageerror: {e}"))

        await sign_in(p, BASE)     # the cookie first: signed out the app leaves for HMC's sign-in
        reg = await p.evaluate("""async () => {
            const r = await navigator.serviceWorker.ready.catch(() => null);
            return r ? (r.active ? 'active' : 'registered') : 'none';
        }""")
        print("  service worker:", reg)
        if reg != "active":
            bad.append(f"worker never activated ({reg})")

        await p.wait_for_selector(".pcard", timeout=30000)
        await p.wait_for_timeout(2000)
        print("  signed in, tree rendered")

        # --- the question, then the carried copy
        await p.wait_for_selector(".offlinebar >> text=Keep it here", timeout=15000)
        await p.click(".offlinebar >> text=Keep it here")
        copy = None
        for _ in range(60):
            copy = await p.evaluate(COPY, USER)
            if copy and copy.get("complete"):
                break
            await p.wait_for_timeout(500)
        print("  carried copy:", copy and {k: copy[k] for k in ("items", "files")})
        if not (copy and copy.get("complete")):
            bad.append(f"no complete carried copy after Keep it here: {copy}")
        cards_online = await p.locator(".pcard").count()
        # Three people with a given name nobody else has: one to edit, one a
        # second session changes meanwhile, one to delete. The deleted one is
        # the last: a leaf, so no family is emptied around them.
        srv = await p.evaluate(SERVER)
        counts = {}
        for x in srv["people"]:
            counts[x["given"]] = counts.get(x["given"], 0) + 1
        uniq = [x for x in srv["people"] if x["given"] and counts[x["given"]] == 1]
        kids = {c for u in srv["unions"] for c in u["children"]}
        parents = {u[k] for u in srv["unions"] for k in ("a_id", "b_id")}
        leaf = next((x for x in reversed(uniq) if x["id"] in kids and x["id"] not in parents), None)
        rest = [x for x in uniq if leaf is None or x["id"] != leaf["id"]]
        if leaf is None or len(rest) < 2:
            print("  fixture has too few people with unique given names to write with")
            return 2
        if len(rest) < 3:
            print("  fixture has too few people with unique given names to write with")
            return 2
        A, C, D, E = rest[0], rest[1], leaf, rest[2]
        print(f"  writing with: edit {A['given']}, conflict {C['given']}, delete {D['given']}, attach {E['given']}")

        # --- the privacy assertion
        # An ALLOWLIST, not a blanket "no /api". The i18n reads are cached on
        # purpose (they are the interface's own words, identical for everyone),
        # and a test that simply banned /api would have to be loosened every
        # time — until it meant nothing. Anything else under /api appearing
        # here is a leak of somebody's family and fails.
        ALLOWED_API = re.compile(re.escape(MOUNT) + r"/api/(i18n(/[a-z]{2,3})?|social-fields)$")
        entries = await p.evaluate(CACHED)
        print(f"  cache entries: {len(entries)}")
        for e in entries[:10]:
            print("   ", e)
        leaked = [e for e in entries
                  if "/api/" in e and not ALLOWED_API.match(e.split(" ", 1)[1])]
        if leaked:
            bad.append(f"PERSONAL DATA CACHED: {leaked}")
        else:
            print("  no personal-data endpoints cached (i18n text is allowed)")

        # And positively: the endpoints that carry the family must be absent.
        for probe in ("/api/graph", "/api/person/", "/api/media/", "/api/review"):
            if any(probe in e for e in entries):
                bad.append(f"{probe} was cached")
        print("  graph / person / media / review: absent from cache")

        # An ONLINE reload first. The worker only starts controlling the page
        # after it activates, so on the very first visit the assets are fetched
        # around it and its cache stays empty — which is how the offline shell
        # came to be resting on the browser's own heuristic cache rather than
        # on anything this file guarantees.
        await p.reload(wait_until="networkidle")
        await p.wait_for_timeout(2000)
        entries = await p.evaluate(CACHED)
        assets = [e for e in entries if "/assets/" in e]
        print(f"  after a controlled reload, assets cached: {len(assets)}")
        for a in assets[:4]:
            print("   ", a)
        if not assets:
            bad.append("the worker cached no assets — offline is relying on the HTTP cache")

        # --- go offline for real and reload
        # The browser's HTTP cache goes first: an /api/ answer stored there
        # would draw the tree offline without the carried copy, and did, until
        # the API said no-store. Only the copy may answer from here on.
        media_before = await p.evaluate(MEDIA, A["id"])
        cdp = await ctx.new_cdp_session(p)
        await cdp.send("Network.clearBrowserCache")
        await ctx.route("**/*", lambda r: r.abort("internetdisconnected"))
        await ctx.set_offline(True)
        print("  --- network cut ---")
        await p.reload(wait_until="domcontentloaded")
        await p.wait_for_timeout(2500)
        body = (await p.locator("body").inner_text()).strip().replace("\n", " ")[:110]
        got_shell = await p.locator(".offlinestart, .offlinebar, .app").count()
        print("  offline reload renders:", repr(body[:90]))
        if not got_shell:
            bad.append("offline reload rendered nothing — the shell did not come from cache")
        if "ERR_INTERNET_DISCONNECTED" in body or "No internet" in body:
            bad.append("browser error page, not the app")
        # The carried copy draws the same tree, and says how old it is.
        try:
            await p.wait_for_selector(".pcard", timeout=15000)
        except Exception:
            pass
        cards_offline = await p.locator(".pcard").count()
        bar = await p.locator(".offlinebar").all_inner_texts()
        print(f"  offline tree: {cards_offline} cards (online {cards_online}); bar: {bar}")
        # The canvas draws only the cards in view, so the count of cards depends
        # on where it is centred; the people in the graph it reads do not.
        n_off = await p.evaluate("async () => (await (await fetch('api/graph')).json()).people.length")
        print(f"  offline graph: {n_off} people (online {len(srv['people'])})")
        if n_off != len(srv["people"]) or not cards_offline:
            bad.append(f"offline tree read {n_off} people and drew {cards_offline} cards, online {len(srv['people'])}")
        if not any("your copy from" in x for x in bar):
            bad.append(f"offline bar does not say the copy's age: {bar}")
        photos = await p.evaluate(
            "() => [...document.querySelectorAll('img.ph')].map(i => i.complete && i.naturalWidth > 0)")
        print(f"  offline portraits drawn: {sum(photos)} of {len(photos)}")
        if photos and not all(photos):
            bad.append(f"offline portraits missing: {photos.count(False)} of {len(photos)}")
        # Search with no connection runs over the carried people.
        first = (await p.locator(".pcard").first.inner_text()).split("\n")[0].split()[0]
        await p.fill('input[enterkeyhint="search"]', first)
        try:
            await p.wait_for_selector(".nav b", timeout=5000)
            print(f"  offline search {first!r}: {await p.locator('.nav b').inner_text()} found")
        except Exception:
            bad.append(f"offline search for {first!r} found nothing")
        await p.fill('input[enterkeyhint="search"]', "")
        # Both GEDCOM exports come from the copy: the Trees screen's own reads.
        ged = await p.evaluate("""async () => {
          const trees = await (await fetch('api/trees')).json();
          const out = [];
          for (const k of ['ged', 'ged7']) {
            const r = await fetch('api/trees/' + trees[0].id + '/export.' + k);
            out.push([k, r.status, r.headers.has('X-Hmtree-Carried'), (await r.text()).slice(0, 6)]);
          }
          return out;
        }""")
        print(f"  offline exports: {ged}")
        if any(g[1] != 200 or not g[2] or g[3] != "0 HEAD" for g in ged):
            bad.append(f"a GEDCOM export is not answered from the copy offline: {ged}")
        entries = await p.evaluate(CACHED)
        if any("/api/" in e and not ALLOWED_API.match(e.split(" ", 1)[1]) for e in entries):
            bad.append("an /api/ read reached Cache Storage while offline")
        await p.screenshot(path=os.path.join(OUT, "offline.png"))

        # --- writes with no connection (step 4c)
        # A second session changes C on the server meanwhile: the device's
        # edit of C was made over an older copy, is answered 412 and goes again.
        ctx2 = await b.new_context(locale="en-GB")
        p2 = await ctx2.new_page()
        await sign_in(p2, BASE)
        await p2.wait_for_selector(".pcard", timeout=30000)
        st = await p2.evaluate("""async (id) => (await fetch('api/person/' + id, { method: 'PATCH',
            headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ surname: 'Serverside' }) })).status""", C["id"])
        print(f"  second session changed {C['given']} on the server: {st}")
        await ctx2.close()

        async def edit(person, given):
            await open_card(p, person["given"])
            await p.locator(".sheet.open .body .row input").first.fill(given)
            await p.locator('.sheet.open button:has-text("Save")').click()
            await p.wait_for_timeout(800)
            await close_card(p)

        await edit(A, "Offedit")
        # A photo from the card's own dialog: kept on the device, sent later.
        await open_card(p, "Offedit")
        await p.locator('.sheet.open input[type=file][accept="image/*"]').set_input_files(
            {"name": "offline.png", "mimeType": "image/png", "buffer": PHOTO})
        try:
            await p.wait_for_selector(".sheet.open .hint.queued", timeout=8000)
        except Exception:
            bad.append("the photo picked offline is not shown as kept on the device")
        await close_card(p)
        await edit(C, "Offconflict")
        # A new spouse of the edited person, then a child of that new spouse:
        # the child's operation names a person the server has not made yet.
        await ring(p, "Offedit", "spouse")
        await p.locator(".modal input").first.fill("Offspouse")
        await p.wait_for_timeout(600)
        await p.locator('.modal button:has-text("Offspouse")').click()
        await p.wait_for_timeout(1000)
        await p.fill('input[enterkeyhint="search"]', "")
        await p.wait_for_timeout(600)
        await ring(p, "Offspouse", "child")
        await p.locator('.modal input[placeholder="…"]').fill("Offchild")
        await p.locator('.modal form button.btn:not(.sec)').click()
        await p.wait_for_timeout(1000)
        await p.fill('input[enterkeyhint="search"]', "")
        await p.wait_for_timeout(600)
        await open_card(p, D["given"])
        await p.locator('.sheet.open button:has-text("Delete this person")').click()
        await p.locator('.sheet.open .confirmbox button.btn.danger').click()
        await p.locator('.sheet.open .confirmbox.hard button.btn.danger').click()
        await p.wait_for_timeout(800)
        await p.fill('input[enterkeyhint="search"]', "")
        await p.wait_for_timeout(800)
        # An existing person married to the queued child: the operation names
        # two people, one the server has not made yet.
        await ring(p, "Offchild", "spouse")
        await p.locator(".modal input").first.fill(E["given"])
        await p.locator(f'.modal .picklist button.pick:has-text("{E["given"]}")').first.click()
        await p.wait_for_timeout(1000)
        await p.fill('input[enterkeyhint="search"]', "")
        await p.wait_for_timeout(600)
        # A place in words and a social link, in the card of the edited person.
        await open_card(p, "Offedit")
        await p.locator('.sheet.open input[autocorrect="off"]').fill("Offvillage")
        await p.locator('.sheet.open .picklist button.pick:has-text("Offvillage")').click()
        await p.wait_for_timeout(800)
        # The social block's own "+ N", the first after its label: other blocks have one too.
        await p.locator('.sheet.open label.f:has-text("Social networks") ~ button.btn.sec').first.click()
        await p.locator(".sheet.open .sociRow input").first.fill("offlinks")
        await p.locator('.sheet.open .chips button.btn:has-text("Save")').click()
        await p.wait_for_timeout(800)
        if not await p.locator('.sheet.open .chip:has-text("Offvillage")').count():
            bad.append("the place kept offline is not shown on the card")
        await close_card(p)

        queued = await p.evaluate(OUTBOX, USER)
        print(f"  outbox offline: {queued}")
        if [o["what"] for o in queued or []] != ["edit", "media", "edit", "spouse", "child", "delete",
                                                  "attach-spouse", "place", "links"]:
            bad.append(f"the outbox does not hold the nine writes in order: {queued}")
        staged = await p.evaluate(STAGES, USER)
        # Drawn with the writes applied, through a reload: the outbox is durable.
        await p.reload(wait_until="domcontentloaded")
        await p.wait_for_selector(".pcard", timeout=15000)
        await p.wait_for_timeout(1500)
        # Found and drawn, each by search: the canvas draws only what is in view.
        for want in ("Offedit", "Offconflict", "Offspouse", "Offchild"):
            await p.fill('input[enterkeyhint="search"]', want)
            await p.wait_for_timeout(900)
            await p.press('input[enterkeyhint="search"]', "Enter")
            await p.wait_for_timeout(900)
            card = p.locator(f'.pcard:has-text("{want}")')
            if not await card.count():
                bad.append(f"{want} is not drawn from the outbox offline")
            elif not await p.locator(f'.pcard.pending:has-text("{want}")').count():
                bad.append(f"{want} is drawn but not marked as not sent")
        print("  offline, after a reload: the four drawn, marked not sent")
        await p.fill('input[enterkeyhint="search"]', D["given"])
        await p.wait_for_timeout(900)
        await p.press('input[enterkeyhint="search"]', "Enter")
        await p.wait_for_timeout(900)
        if await p.locator(f'.pcard:has-text("{D["given"]}")').count():
            bad.append(f"{D['given']} is still drawn after the offline delete")
        await p.fill('input[enterkeyhint="search"]', "")
        await p.wait_for_timeout(600)
        bar = " ".join(await p.locator(".offlinebar").all_inner_texts())
        if "Changes not sent yet: 9" not in bar:
            bad.append(f"the bar does not count the unsent changes: {bar!r}")
        # Sign-out asks while anything waits, and Cancel keeps it all.
        await p.locator(".acct summary").first.click()
        await p.wait_for_timeout(350)
        await p.locator('.acct [data-act="logout"]').first.click()
        try:
            await p.wait_for_selector('.modal .confirmbox:has-text("not sent will be lost")', timeout=4000)
            await p.locator('.modal .confirmbox button.btn.sec').click()
            print("  sign-out asked first")
        except Exception:
            bad.append("sign-out with unsent changes did not ask")
        await p.wait_for_timeout(500)
        if len(await p.evaluate(OUTBOX, USER) or []) != 9:
            bad.append("cancelling the sign-out lost the outbox")
        await p.screenshot(path=os.path.join(OUT, "offline-writes.png"))

        # --- and recovers: the outbox goes, exactly once each
        await ctx.unroute("**/*")
        await ctx.set_offline(False)
        left = None
        for _ in range(60):
            left = await p.evaluate(OUTBOX, USER)
            if left == []:
                break
            await p.wait_for_timeout(500)
        print(f"  back online, outbox: {left}")
        if left != []:
            bad.append(f"the outbox did not empty: {left}")
        back = await p.locator(".app").count()
        print("  back online, app renders:", back > 0)
        if not back:
            bad.append("did not recover when the network returned")
        srv = await p.evaluate(SERVER)
        by = {}
        for x in srv["people"]:
            by.setdefault(x["given"], []).append(x)
        ok = lambda n: len(by.get(n, [])) == 1
        print("  on the server: " + ", ".join(f"{n} x{len(by.get(n, []))}"
                                              for n in ("Offedit", "Offspouse", "Offchild", D["given"])))
        for n in ("Offedit", "Offspouse", "Offchild"):
            if not ok(n):
                bad.append(f"{n} is on the server {len(by.get(n, []))} times, not once")
        if by.get(D["given"]):
            bad.append(f"{D['given']} was not deleted on the server")
        if ok("Offspouse") and ok("Offchild") and ok("Offedit"):
            s_id, c_id, a_id = by["Offspouse"][0]["id"], by["Offchild"][0]["id"], by["Offedit"][0]["id"]
            fam = [u for u in srv["unions"] if {u["a_id"], u["b_id"]} == {a_id, s_id}]
            if not (fam and c_id in fam[0]["children"]):
                bad.append("Offchild is not the child of Offedit and Offspouse on the server")
            wed = [u for u in srv["unions"] if {u["a_id"], u["b_id"]} == {c_id, E["id"]}]
            if len(wed) != 1:
                bad.append(f"{E['given']} is not married to Offchild exactly once on the server: {wed}")
            card = await p.evaluate("async id => await (await fetch('api/person/' + id, { cache: 'no-store' })).json()", a_id)
            print(f"  Offedit on the server: address {card.get('address')!r}, links {card.get('links')}")
            if card.get("address") != "Offvillage":
                bad.append(f"the place in words did not reach the server: {card.get('address')!r}")
            if "offlinks" not in (card.get("links") or {}).values():
                bad.append(f"the social link did not reach the server: {card.get('links')}")
        media = await p.evaluate(MEDIA, A["id"])
        new = [m for m in media if m[0] not in {x[0] for x in media_before}]
        print(f"  photo from offline: {len(new)} new media row(s), stages {len(staged)}")
        if len(new) != 1 or new[0][1] != hashlib.sha256(PHOTO).hexdigest():
            bad.append(f"the offline photo is not on the server exactly once with its bytes: {new}")
        for sid in staged:
            st = await p.evaluate("async id => (await (await fetch('api/hm/stage/' + id)).json()).attached", sid)
            if not st:
                bad.append(f"stage {sid} is not attached after the send")
        # The latest change wins: the draft landed over the second session's edit
        # with every field it carried.
        mine = by.get("Offconflict", [])
        print(f"  the conflicting edit on the server: {mine}")
        if len(mine) != 1 or mine[0]["surname"] != C["surname"]:
            bad.append(f"the conflicting edit did not land over the server's: {mine}")
        await p.reload(wait_until="networkidle")
        await p.wait_for_timeout(1500)

        # --- "not on this device" in Settings deletes the copy
        await p.wait_for_selector(".pcard", timeout=30000)
        await p.locator(".acct summary").first.click()
        await p.wait_for_timeout(350)
        await p.locator('.acct [data-act="account"]').first.click()
        await p.wait_for_selector('[data-fold="carry"]', timeout=8000)
        await p.locator('[data-fold="carry"] > summary').click()
        await p.locator('[data-fold="carry"] input[type=checkbox]').uncheck()
        await p.wait_for_timeout(1500)
        left = await p.evaluate(COPY, USER)
        print("  after turning it off, copy:", left)
        if left is not None:
            bad.append(f"turning the copy off left it on the device: {left}")
        await ctx.close(); await b.close()

    if bad:
        print(f"\n  {len(bad)} PROBLEM(S):")
        for x in dict.fromkeys(bad): print("   -", x)
        return 1
    print("\n  offline shell and carried copy work; no family data in Cache Storage")
    return 0

sys.exit(asyncio.run(main()))
