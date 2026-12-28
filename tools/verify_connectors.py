"""hmtree: every line between relatives, MEASURED IN THE RENDERED CANVAS.

Why this exists, and why tools/layout_rules.mjs is not enough.

The connectors have now drifted three times, and the three causes were in
three different layers:

  * the join dot computed across the wrong pair of cards (unions of a
    remarried person, 2026-08-17)
  * the React Flow NODE sized from one card constant while the card PAINTED
    its own smaller size, so every handle sat where the middle of a 184px card
    would have been (2026-08-23, PR #17)
  * the join dot placed at the average of two card CENTRES instead of in the
    gap between them, which is the same number only while both cards are
    equally wide (2026-08-24, PR #26)

`layout_rules.mjs` can only ever see the first and third: it runs
`computeLayout` in node and never draws anything, so a layout that is correct
and rendered wrong is invisible to it. This harness asserts the opposite half
— it measures **what is on the screen**: the painted card rectangles, the join
dot's rectangle, and the actual endpoints of the actual SVG paths.

THE ORACLE IS THE PICTURE, NOT THE ARITHMETIC. Nothing here recomputes a
formula out of layout.ts; every assertion is a statement you could check by
looking at the screen with a ruler:

  1. a join dot sits in the GAP between its two parents, never inside a card
  2. a descent line leaves that dot and lands on the child's card, centred
  3. a marriage bond is horizontal, spans the gap, and crosses neither card
  4. and all of it holds in every card shape the app can be put into

Point 4 is the one that matters most. The 2026-08-24 defect needed two cards
of DIFFERENT widths in one marriage, which happens beside-with-photographs and
nowhere else — the other three shapes are structurally incapable of showing
it, and the default is one of those three.

Needs a scratch instance seeded from seed/sample.ged (invented people) with a
photograph on exactly one partner of each couple — see docs/development.md, "Browser harnesses". Never
point it at the live instance: it writes settings on the account it signs in
as, and the real tree is not test material.
"""
import asyncio, json, os, sys
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
OUT = os.environ.get("SHOT_OUT", "/out")
ENGINES = os.environ.get("SHOT_ENGINES", "chromium,webkit").split(",")

# ONE SHAPE. There were four, chosen by two switches in Settings, and this file
# ran all four because the misplacement it hunts needs two cards of different
# widths in one marriage — true in exactly one of them. The switches were
# removed on 2026-08-24: there is one card and the photograph takes width only
# when there is a photograph, so the condition is present whenever anybody in
# the fixture has one. The list stays a list so that a future variant is one
# line rather than a rewrite.
SHAPES = [("card", {})]

# Tolerance in CANVAS pixels — the measurement is reported in flow
# coordinates, so this means the same thing at every zoom. Generous enough for sub-pixel layout and a 1.6px stroke, far tighter than
# any of the three defects above (the smallest was 16px).
TOL = 3.0

MEASURE = """(spec) => {
  const flow = document.querySelector('.react-flow');
  const vp = document.querySelector('.react-flow__viewport');
  if (!flow || !vp) return { error: 'no canvas' };

  /* EVERYTHING IS REPORTED IN FLOW COORDINATES — the canvas's own pixels,
   * the ones layout.ts computes in — never in screen pixels.
   *
   * Not a preference. The edges are <path> elements inside a CSS-transformed
   * HTML ancestor, and the obvious way to place a point on the screen,
   * `path.getScreenCTM()`, IS NOT THE SAME FUNCTION IN THE TWO ENGINES:
   * measured here, Chromium returns the ancestor's full transform (scale
   * 1.1) and WebKit returns scale 1 with the translation intact. So WebKit
   * points come out wrong by an amount that GROWS WITH DISTANCE from the
   * canvas origin — 12px on one card, 38px on another, which reads exactly
   * like a real layout bug and is not one. The first version of this file
   * "found" 69 of them.
   *
   * getBoundingClientRect agrees between the engines, and so does the
   * computed transform, so the mapping is built from those two and the path
   * points are used raw: a path inside .react-flow__viewport is already in
   * flow units. Tolerances are then plain canvas pixels at any zoom. */
  const m = new DOMMatrixReadOnly(getComputedStyle(vp).transform);
  const fr = flow.getBoundingClientRect();
  const fx = sx => (sx - fr.left - m.e) / m.a;
  const fy = sy => (sy - fr.top - m.f) / m.d;
  const box = el => { const r = el.getBoundingClientRect();
                      return { l: fx(r.left), r: fx(r.right),
                               t: fy(r.top), b: fy(r.bottom),
                               cx: fx(r.left + r.width / 2),
                               cy: fy(r.top + r.height / 2),
                               w: r.width / m.a, h: r.height / m.d }; };

  const out = { zoom: m.a, cards: {}, nodes: {}, dots: {}, edges: {} };
  for (const id of spec.people) {
    const n = document.querySelector('.react-flow__node[data-id="p' + id + '"]');
    if (!n) continue;
    // THE PAINTED CARD, not the node. When those two disagree the picture is
    // wrong while every number in the layout is right — that was PR #17, and
    // it is the whole reason this file measures .pcard separately.
    const card = n.querySelector('.pcard');
    out.nodes[id] = box(n);
    out.cards[id] = box(card || n);
  }
  for (const id of spec.unions) {
    const n = document.querySelector('.react-flow__node[data-id="u' + id + '"]');
    if (n) out.dots[id] = box(n);
  }
  for (const eid of spec.edges) {
    const p = document.querySelector(
      '.react-flow__edge[data-id="' + eid + '"] path.react-flow__edge-path');
    if (!p) continue;
    // getPointAtLength is the only way to ask a <path> where it actually
    // starts; reading the `d` attribute back would be parsing our own output.
    const at = l => { const q = p.getPointAtLength(l); return { x: q.x, y: q.y }; };
    out.edges[eid] = { start: at(0), end: at(p.getTotalLength()) };
  }
  return out;
}"""


def check(shape, g, M, problems):
    """Every assertion is about the picture. `M` is what was on the screen,
    in flow coordinates, so `TOL` is canvas pixels at any zoom."""
    tol = TOL
    people = {p["id"]: p for p in g["people"]}
    name = {}
    for p in g["people"]:
        n = (p.get("names") or [{}])[0]
        name[p["id"]] = (f"{n.get('given') or ''} {n.get('surname') or ''}".strip()
                         or f"#{p['id']}")
    seen = {"dots": 0, "descents": 0, "bonds": 0}
    # every |dot - child centre| this run saw, so the harness can say whether
    # it exercised the straight-line path at all
    straight = []

    for u in g["unions"]:
        a, b = u.get("a_id"), u.get("b_id")
        ca, cb = M["cards"].get(str(a)), M["cards"].get(str(b))
        dot = M["dots"].get(str(u["id"]))

        # ---- 1. the dot sits in the gap between the two cards ----------
        if ca and cb and dot and u["children"]:
            L, R = (ca, cb) if ca["cx"] <= cb["cx"] else (cb, ca)
            ln, rn = (name[a], name[b]) if ca["cx"] <= cb["cx"] else (name[b], name[a])
            same_row = abs(L["t"] - R["t"]) <= tol
            touching = R["l"] - L["r"] <= max(L["w"], R["w"])   # not across a stranger
            if same_row and touching:
                seen["dots"] += 1
                if dot["cx"] < L["r"] - tol or dot["cx"] > R["l"] + tol:
                    where = ("inside " + ln if dot["cx"] < L["r"]
                             else "inside " + rn)
                    problems.append(
                        f"{shape}: union {u['id']} ({ln} {L['w']:.0f}px / "
                        f"{rn} {R['w']:.0f}px) — join dot at x={dot['cx']:.0f} is "
                        f"{where}, not in the gap {L['r']:.0f}..{R['l']:.0f}")

        # ---- 2. a descent line leaves the dot and lands on the child ---
        for c in u["children"]:
            e = M["edges"].get(f"c{u['id']}-{c}")
            cc = M["cards"].get(str(c))
            if not (e and cc and dot):
                continue
            seen["descents"] += 1
            if abs(e["start"]["x"] - dot["cx"]) > tol:
                problems.append(
                    f"{shape}: union {u['id']} -> {name[c]} — the line starts at "
                    f"x={e['start']['x']:.0f}, the dot is at x={dot['cx']:.0f}")
            # THE LINE LANDS IN THE MIDDLE THIRD OF THE CHILD'S CARD.
            #
            # Not "on its centre", which is what this asserted until the
            # middle-child fix. When a child sits only a few pixels to one side
            # of the join dot the connector is now drawn as a single straight
            # vertical rather than a smoothstep with two 4px arcs — an 8.7px
            # lateral step is invisible, a kink in one is not — so the line
            # meets the card slightly off centre by design.
            #
            # The middle third is the property that actually matters and the one
            # you could check with a ruler: the line unmistakably belongs to
            # this card and to no other. Restating the 14px threshold here would
            # be testing the formula against itself, which is how the join-dot
            # error survived a release.
            third = cc["w"] / 6.0
            if abs(e["end"]["x"] - cc["cx"]) > max(third, tol):
                problems.append(
                    f"{shape}: union {u['id']} -> {name[c]} — the line lands at "
                    f"x={e['end']['x']:.0f}, outside the middle third of "
                    f"{name[c]}'s card ({cc['l']:.0f}..{cc['r']:.0f}, "
                    f"centre {cc['cx']:.0f})")
            straight.append(abs(dot["cx"] - cc["cx"]))
            if abs(e["end"]["y"] - cc["t"]) > tol:
                problems.append(
                    f"{shape}: union {u['id']} -> {name[c]} — the line meets "
                    f"y={e['end']['y']:.0f}, the card's top edge is y={cc['t']:.0f}")

        # ---- 3. a marriage bond spans the gap and crosses no card ------
        if not (a and b and ca and cb):
            continue
        e = M["edges"].get(f"b{a}-{b}") or M["edges"].get(f"b{b}-{a}")
        if not e:
            continue
        seen["bonds"] += 1
        L, R = (ca, cb) if ca["cx"] <= cb["cx"] else (cb, ca)
        lo, hi = sorted((e["start"]["x"], e["end"]["x"]))
        if abs(e["start"]["y"] - e["end"]["y"]) > 1:
            problems.append(f"{shape}: bond {a}-{b} is not horizontal "
                            f"({e['start']['y']:.0f} to {e['end']['y']:.0f})")
        if lo < L["r"] - tol or hi > R["l"] + tol:
            problems.append(
                f"{shape}: bond {a}-{b} runs {lo:.0f}..{hi:.0f}, across a card — "
                f"the gap is {L['r']:.0f}..{R['l']:.0f}")
        if not (L["t"] - tol <= e["start"]["y"] <= L["b"] + tol):
            problems.append(
                f"{shape}: bond {a}-{b} sits at y={e['start']['y']:.0f}, outside "
                f"{name[a]}'s card ({L['t']:.0f}..{L['b']:.0f})")
    seen["snap_band"] = sum(1 for d in straight if d < 14)
    return seen


async def run(engine, g, spec, results):
    async with async_playwright() as pw:
        br = await getattr(pw, engine).launch(
            args=["--no-sandbox"] if engine == "chromium" else [])
        ctx = await br.new_context(viewport={"width": 1280, "height": 900})
        p = await ctx.new_page()
        await sign_in(p, BASE, wait_until="load")
        await p.wait_for_timeout(2100)

        for shape, settings in SHAPES:
            problems = []
            if settings:
                await p.evaluate(
                    """s => fetch('/api/me', {method:'PATCH', credentials:'same-origin',
                         headers:{'Content-Type':'application/json'},
                         body: JSON.stringify({settings: s})}).then(r => r.status)""",
                    settings)
            await p.reload(wait_until="load")
            # The canvas lays out asynchronously (elk) and then fits; measuring
            # before that is measuring the previous tree, or nothing.
            await p.wait_for_selector(".react-flow__node", timeout=15000)
            await p.wait_for_timeout(2500)
            M = await p.evaluate(MEASURE, spec)
            await p.screenshot(path=f"{OUT}/connectors-{engine}-{shape}.png")
            if M.get("error"):
                results.append({"where": f"{engine}/{shape}",
                                "problems": [M["error"]], "seen": {}})
                continue
            seen = check(shape, g, M, problems)

            # LOUDLY, NOT SILENTLY. The straight-line rule for a child that
            # sits almost under the join dot is only exercised when some child
            # is within 14px of it. The ten-person fixture put every child at
            # least 41px away and this printed a warning every run; the
            # four-generation tree that replaced it has three, so the path is
            # covered — the note stays for whoever changes the fixture next.
            if not seen.get("snap_band"):
                print(f"  note: {shape} exercised no connector within 14px of "
                      "its join dot, so the straight-line rule is UNTESTED here")
            # COVERAGE IS REPORTED, AND A FLOOR IS ENFORCED.
            #
            # This used to demand every connector in the graph, which was right
            # while the fixture was ten people and the canvas showed all of it.
            # The fixture is forty-six now, the canvas culls what is off screen
            # (`onlyRenderVisibleElements`), and the opening fit deliberately
            # does not show the whole tree — past the readability floor it
            # frames the generations that fit. Demanding 100% here fails on a
            # correct app.
            #
            # What this harness is for is that the RENDERED thing matches the
            # layout, and a sample demonstrates that about the render layer.
            # Whole-graph geometry is tools/layout_rules.mjs, which runs the
            # real computeLayout over every union with nothing culled and
            # asserts the same gap rule. The floor is what stops this becoming
            # the five-bonds-of-fifty-five check: below it a run is vacuous.
            FLOOR = {"dots": 2, "descents": 6, "bonds": 3}
            for kind, want in spec["expect"].items():
                got = seen.get(kind, 0)
                if got < FLOOR.get(kind, 1):
                    problems.append(f"{shape}: only {got} {kind} on screen of {want} — "
                                    "too few to mean anything; widen the viewport "
                                    "or zoom out")
                elif got < want:
                    print(f"  note: {shape} measured {got} {kind} of {want} — the "
                          "rest are culled off screen; layout_rules.mjs covers "
                          "the whole graph")
            results.append({"where": f"{engine}/{shape}", "zoom": round(M["zoom"], 3),
                            "seen": seen, "problems": problems})
        await ctx.close(); await br.close()


async def main():
    async with async_playwright() as pw:
        br = await pw.chromium.launch(args=["--no-sandbox"])
        ctx = await br.new_context()
        p = await ctx.new_page()
        await sign_in(p, BASE, wait_until="load")
        await p.wait_for_timeout(1600)
        g = await p.evaluate(
            "() => fetch('/api/graph', {credentials:'same-origin'}).then(r => r.json())")
        await ctx.close(); await br.close()

    two_parent = [u for u in g["unions"] if u.get("a_id") and u.get("b_id")]
    spec = {
        "people": [p["id"] for p in g["people"]],
        "unions": [u["id"] for u in g["unions"]],
        "edges": ([f"c{u['id']}-{c}" for u in g["unions"] for c in u["children"]]
                  + [f"b{u['a_id']}-{u['b_id']}" for u in two_parent]
                  + [f"b{u['b_id']}-{u['a_id']}" for u in two_parent]),
        "expect": {
            "dots": len([u for u in two_parent if u["children"]]),
            "descents": sum(len(u["children"]) for u in g["unions"]),
            "bonds": len(two_parent),
        },
    }
    with_photo = [p["id"] for p in g["people"] if p.get("photo")]
    mixed = [u["id"] for u in two_parent
             if (u["a_id"] in with_photo) != (u["b_id"] in with_photo)]
    # THE FIXTURE HAS TO CONTAIN THE CONDITION. Two cards of different widths
    # in one marriage is the only way the beside orientation can show the
    # defect this file was written for; without it every shape passes and the
    # harness proves nothing.
    if not mixed:
        print("FIXTURE: no couple where exactly one partner has a photograph — "
              "this run cannot see the defect it exists for", file=sys.stderr)
        sys.exit(2)
    print(f"  fixture: {len(g['people'])} people, {len(two_parent)} couples, "
          f"{len(mixed)} of them with one photographed partner ({mixed})")

    results = []
    for engine in ENGINES:
        await run(engine, g, spec, results)

    bad = 0
    for r in results:
        mark = "ok" if not r["problems"] else "FAIL"
        print(f"  {mark:4} {r['where']:24} zoom {r.get('zoom')}  {r['seen']}")
        for x in r["problems"]:
            print("        -", x); bad += 1
    print(f"\n  shots in {OUT}")
    if bad:
        print(f"  {bad} PROBLEM(S)"); sys.exit(1)
    print("  every line between relatives lands where it is drawn to")

asyncio.run(main())
