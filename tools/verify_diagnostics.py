"""hmtree: the diagnostics export actually exports, and says the right things.

Two halves, and the second is the one that matters.

FIRST: the button produces a file without navigating. A headless browser has no
share sheet, so it takes the anchor route — which is the same route a laptop
takes, and is the branch that can be checked here. The iOS share-sheet branch
cannot be produced headlessly and is checked on the device (design/webapp.md §9).

SECOND: the file answers the question it was built for. The bottom-band
investigation turns on whether the web view is placed at the TOP of the screen
with the shortfall below it, or below a reserved strip with the shortfall
above — so `placement.screenY`, `unaccountedAbove` and `unaccountedBelow` must
be present and must add up to the difference between the screen and the window.
A field that is silently missing is worse than a wrong one: the reading comes
back from a phone a day later and cannot be retaken cheaply.

AND: no family data. Asserted as an ALLOWLIST of top-level keys, so a field
added later fails this test rather than quietly travelling in a file the
operator forwards to somebody.

THIRD, since 1.9.6: the file says WHAT THREW. A `console.error` and a rejected
promise are forced into the running page, and both have to come back in the
`log` array with the exception's `name` beside its message rather than melted
into it. And the rule that makes a log safe to forward is checked the only way
it can be — by logging something that MUST NOT come out: an object carrying a
surname. The entry has to read `[object]`. A scrubber is something you hope is
right; recording a value's type instead of its value is something you can
measure, and this measures it.
"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
OUT = os.environ.get("SHOT_OUT", "/out")

ALLOWED = {"app", "version", "taken", "contains", "displayMode", "standalone",
           "takenThrough", "window", "screen", "placement", "visualViewport",
           "safeArea", "document", "boxes", "hitTest", "log", "userAgent",
           "language", "readout"}
# Logged deliberately, from inside the page, so the export has something to
# carry. The surname is the point of the third one: it is inside an OBJECT, and
# an object is recorded as its type, so this name must not survive into the
# file. It is a name that appears nowhere in the fixture tree either, so
# finding it anywhere in the export means it came from here.
# NO "hmtree" IN THE PROBE STRINGS. The family-data scan below used to match
# the bare substring "tree", which is inside "hmtree" — harmless while the
# export carried only geometry, and a false failure the moment it started
# carrying log lines, half of which the app writes with its own name in them.
PROBE_MSG = "probe-console-error-xyzzy"
# "Load failed" is in it on purpose. An unhandled rejection that is NOT
# network-shaped puts Boundary's crash screen over the whole app, and the Help
# panel — which is where the button being tested lives — goes with it. The
# probe is therefore shaped like the one kind of rejection the app declines to
# crash on, which is a statement about this harness and not a weakening of the
# check: what is being measured is that the RING caught the rejection, and the
# ring's listener is installed in main.tsx before React mounts and runs before
# Boundary's ever sees it.
PROBE_REJECT = "Load failed: probe-rejection-xyzzy"
PROBE_SURNAME = "Пробников"
# Every box between the shell and the canvas pattern has to be REPORTED, or
# "which box is short" cannot be answered from the file.
WANT_BOXES = {"html", "body", "#root", ".app", ".bar", ".viewwrap", ".canvas",
              ".react-flow", ".react-flow__pane", ".react-flow__background"}
# ...but only these exist in every view. `.viewwrap` renders for the tree view
# only, and the React Flow boxes only once the canvas has mounted, so the map
# and timeline views legitimately report them absent. The first real reading
# was taken in one of those and their absence read as a finding — which is why
# `takenThrough.view` is now asserted alongside.
ALWAYS_PRESENT = {"html", "body", "#root", ".app", ".bar", ".canvas"}


async def main():
    problems = []
    async with async_playwright() as pw:
        br = await pw.chromium.launch(args=["--no-sandbox"])
        ctx = await br.new_context(viewport={"width": 390, "height": 844},
                                   device_scale_factor=3, is_mobile=True, has_touch=True,
                                   accept_downloads=True)
        p = await ctx.new_page()
        await sign_in(p, BASE, wait_until="load")
        await p.wait_for_selector(".react-flow__node", timeout=15000)
        await p.wait_for_timeout(2000)

        # Make something go wrong, on purpose, before the file is taken. A log
        # is only evidence if it was running when the fault happened, so these
        # are thrown into the LIVE page rather than injected into the export.
        await p.evaluate(
            """([msg, rej, surname]) => {
                   console.error(msg, new TypeError('probe type error'));
                   console.error('carrying', { surname, given: 'Пробник' });
                   Promise.reject(new RangeError(rej));
               }""",
            [PROBE_MSG, PROBE_REJECT, PROBE_SURNAME])
        await p.wait_for_timeout(400)

        await p.locator('button[aria-label], button', has_text="?").first.click(timeout=5000)
        await p.wait_for_timeout(600)
        await p.screenshot(path=f"{OUT}/diagnostics-help.png")

        async with p.expect_download(timeout=15000) as dl:
            await p.get_by_role("button", name="Save diagnostics").click()
        path = await (await dl.value).path()
        d = json.loads(open(path, encoding="utf-8").read())

        # The instance's real people, for the family-data scan. Taken from the
        # signed-in page, so it is this deployment's tree and not a list that
        # can go stale in this file.
        graph = await p.evaluate(
            "() => fetch('/api/graph', {credentials:'same-origin'}).then(r => r.json())")
        open(f"{OUT}/diagnostics.json", "w", encoding="utf-8").write(json.dumps(d, indent=1))

    extra = set(d) - ALLOWED
    if extra:
        problems.append(f"unexpected top-level keys in the export: {sorted(extra)} — "
                        "this file gets forwarded to people, so a new field needs "
                        "a decision, not a default")
    if d.get("version") != "1.2.0" and not d.get("version"):
        problems.append("no version in the export — it cannot be tied to a build")

    # The reading is taken from inside the Help panel, so the panel is ALWAYS
    # over the screen when the button is pressed. The file has to say so, or
    # its hit tests and its missing canvas read as findings — which is exactly
    # what happened to the first real reading.
    tt = d.get("takenThrough") or {}
    if "view" not in tt or "canvasMounted" not in tt:
        problems.append("takenThrough missing — a reading that cannot say which "
                        "view it was taken in is not interpretable")
    if not (tt.get("overlay") or {}).get("covers"):
        problems.append("the export does not record the Help panel covering the "
                        "screen, and it was open when the button was pressed")

    pl = d.get("placement") or {}
    for k in ("screenY", "unaccountedAbove", "unaccountedBelow", "availHeight",
              "windowMinusViewport", "screenMinusViewport"):
        if k not in pl:
            problems.append(f"placement.{k} missing — the placement question "
                            "cannot be answered from this file")
    if pl.get("screenY") is not None:
        total = (pl["unaccountedAbove"] or 0) + (pl["unaccountedBelow"] or 0)
        want = d["screen"]["height"] - d["window"]["innerHeight"]
        if total != want:
            problems.append(f"above+below = {total}, screen-window = {want} — "
                            "the two do not account for each other")

    have = {b["sel"] for b in d.get("boxes", [])}
    if not WANT_BOXES <= have:
        problems.append(f"boxes missing from the export: {sorted(WANT_BOXES - have)}")
    absent = {b["sel"] for b in d.get("boxes", []) if not b.get("present")}
    if absent & ALWAYS_PRESENT:
        problems.append(f"shell boxes missing that exist in every view: "
                        f"{sorted(absent & ALWAYS_PRESENT)}")
    if absent - ALWAYS_PRESENT:
        print(f"  (absent, view-dependent, not a fault: {sorted(absent - ALWAYS_PRESENT)})")
    if len(d.get("hitTest", [])) < 6:
        problems.append("fewer than six hit-test samples — a band of unknown "
                        "depth needs bracketing, not one guessed height")

    # ------------------------------------------------------------- the ring
    log = d.get("log")
    if not isinstance(log, list):
        problems.append("no `log` array in the export — an installed app has no "
                        "console, so a fault on a phone is a sentence in a chat "
                        "and every round trip after it costs a day")
        log = []
    texts = [str(e.get("message", "")) for e in log if isinstance(e, dict)]
    names = [e.get("name") for e in log if isinstance(e, dict)]

    hit = [e for e in log if isinstance(e, dict) and PROBE_MSG in str(e.get("message", ""))]
    if not hit:
        problems.append(f"a console.error did not reach the log: {texts[:6]}")
    elif hit[0].get("name") != "TypeError":
        problems.append(f"the exception's name is not recorded beside its message: "
                        f"{hit[0]!r} — TypeError and SecurityError carry the same "
                        f"sentence routinely, so the name is the half that "
                        f"distinguishes them")

    rej = [e for e in log if isinstance(e, dict) and PROBE_REJECT in str(e.get("message", ""))]
    if not rej:
        problems.append(f"a rejected promise did not reach the log: {texts[:6]}")
    elif rej[0].get("name") != "RangeError":
        problems.append(f"the rejection's name is missing: {rej[0]!r}")

    # THE RULE THAT MAKES IT SENDABLE, measured rather than trusted.
    carried = [e for e in log if isinstance(e, dict)
               and str(e.get("message", "")).startswith("carrying")]
    if not carried:
        problems.append("the object-valued console.error did not reach the log at all")
    elif "[object]" not in str(carried[0].get("message")):
        problems.append(f"an object was written down as its VALUE, not its type: "
                        f"{carried[0]['message']!r} — a log made to be forwarded "
                        f"may record that there was an object, never what was in it")

    if log:
        ats = [e.get("at") for e in log if isinstance(e, dict)]
        if any(not isinstance(a, int) or a < 0 for a in ats):
            problems.append(f"log entries need a relative timestamp: {ats[:5]}")

    print(f"  log: {len(log)} entries, names {sorted(set(n for n in names if n))}")

    # ------------------------------------------------- no family data, measured
    #
    # THIS USED TO BE A LIST OF WORDS and it was a proxy, not an oracle: it
    # scanned for "given", "surname", "person" and "tree" as bare substrings,
    # so it would have matched "tree" inside the app's own name and missed
    # every relative whose record leaked without a JSON key beside it. It
    # passed for as long as the file held nothing but geometry, which is to
    # say it was never asked the question.
    #
    # It asks the instance for its actual people now, and looks for THEM. The
    # names come from the running app rather than from a list in this file,
    # so a fixture change cannot leave the check testing yesterday's tree.
    names = set()
    for person in (graph or {}).get("people", []):
        for n in person.get("names", []):
            for part in (n.get("given"), n.get("surname")):
                if part and len(part) > 2:
                    names.add(part)
    print(f"  scanning the export for {len(names)} real names from the instance")
    if len(names) < 5:
        problems.append(f"only {len(names)} names to scan for — this check "
                        "cannot fail, which makes it worse than no check")

    blob = json.dumps(d, ensure_ascii=False)
    for word in sorted(names) + [PROBE_SURNAME, '"surname"', '"given"', '"names"']:
        if word in blob:
            problems.append(f"the export contains {word!r} — no family data may "
                            "travel in a file made to be forwarded")

    print(f"  taken through: view={tt.get('view')} canvas={tt.get('canvasMounted')} "
          f"overlay={(tt.get('overlay') or {}).get('title')}")
    print(f"  version {d.get('version')} · {len(d.get('boxes', []))} boxes · "
          f"{len(d.get('hitTest', []))} hit tests · "
          f"screenY={pl.get('screenY')} above={pl.get('unaccountedAbove')} "
          f"below={pl.get('unaccountedBelow')}")
    print(f"  readout: {d.get('readout')}")
    for x in problems:
        print("   -", x)
    print(f"\n  file in {OUT}/diagnostics.json")
    sys.exit(1 if problems else 0)

asyncio.run(main())
