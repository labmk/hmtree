"""hmtree: the map view actually draws a map.

WHY THIS EXISTS, AND WHY IT CHECKS PIXELS. The map view rendered nothing on
every platform the operator tried — installed PWA, iOS Safari, macOS Safari,
macOS Chrome — and a first pass at diagnosing it reported "renders fine in
Chromium" on the strength of a `<canvas>` element being present and two `.mpin`
markers existing in the DOM. Both were true. The map was blank.

That is this project's oldest trap in a new costume: a blank card still returns
200, and a maplibre canvas exists whether or not anything is painted on it. So
the assertions here are:

  1. the map CONTAINER has real height — the actual bug was
     `.mapbox` computing to 0px, because maplibre-gl.css ships
     `.maplibregl-map{position:relative}` at the same specificity as our
     `.mapbox{position:absolute;inset:0}` and is imported later, so `inset:0`
     stopped applying and the box collapsed;
  2. every request to the tile host answered 2xx;
  3. and the rendered area is NOT a flat colour — a real basemap has hundreds
     of distinct pixel values, an empty one has one or two.

(3) is the only one of the three that could not be argued away, which is why it
is here.
"""
import asyncio, os, sys, zlib, struct
from playwright.async_api import async_playwright
from hmcsession import sign_in

BASE = os.environ.get("SHOT_BASE", "http://127.0.0.1:8181")
OUT = os.environ.get("SHOT_OUT", "/out")
ENGINES = os.environ.get("SHOT_ENGINES", "chromium,webkit").split(",")


def distinct_colours(png: bytes, cap=4000):
    """Count distinct pixels in a PNG, without an imaging library.

    The image is ours and always 8-bit RGB or RGBA from a browser screenshot,
    so a minimal decoder is enough and beats adding Pillow to the container.
    """
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        return -1
    pos, w, h, depth, ctype, idat = 8, 0, 0, 0, 0, b""
    while pos < len(png):
        ln = struct.unpack(">I", png[pos:pos + 4])[0]
        typ = png[pos + 4:pos + 8]
        data = png[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", data[:10])
        elif typ == b"IDAT":
            idat += data
        elif typ == b"IEND":
            break
        pos += 12 + ln
    if depth != 8 or ctype not in (2, 6):
        return -1
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(idat)
    stride = w * bpp
    out = bytearray(stride * h)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        # the five PNG filters, unfiltered in place
        if f == 1:
            for i in range(bpp, stride): line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride): line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                c = prev[i - bpp] if i >= bpp else 0
                b = prev[i]
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    seen = set()
    for y in range(0, h, 2):
        row = out[y * stride:(y + 1) * stride]
        for x in range(0, stride, bpp * 2):
            seen.add(bytes(row[x:x + 3]))
            if len(seen) >= cap:
                return len(seen)
    return len(seen)


async def run(engine, problems):
    async with async_playwright() as pw:
        br = await getattr(pw, engine).launch(
            args=["--no-sandbox"] if engine == "chromium" else [])
        ctx = await br.new_context(viewport={"width": 430, "height": 873})
        p = await ctx.new_page()
        tiles = []
        p.on("response", lambda r: tiles.append((r.status, r.url))
             if "openfreemap" in r.url else None)
        p.on("requestfailed", lambda r: tiles.append(("FAILED", r.url))
             if "openfreemap" in r.url else None)
        await sign_in(p, BASE, wait_until="load"); await p.wait_for_timeout(2700)
        await p.locator(".pill [data-tab=map]").click()
        await p.wait_for_timeout(7000)

        box = await p.evaluate("""() => {
          const e = document.querySelector('.mapbox'); if (!e) return null;
          const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
          return {w: Math.round(r.width), h: Math.round(r.height), pos: s.position,
                  msg: document.querySelector('.mapmsg')?.textContent || null,
                  pins: document.querySelectorAll('.mpin').length}; }""")
        if not box:
            problems.append(f"{engine}: no .mapbox at all"); await br.close(); return
        # 1. the container has height
        if box["h"] < 300:
            problems.append(f"{engine}: .mapbox is {box['w']}x{box['h']} "
                            f"(position:{box['pos']}) — the map has no room to draw")
        if box["msg"]:
            problems.append(f"{engine}: a message is covering the map: {box['msg']!r}")
        if box["pins"] < 1:
            problems.append(f"{engine}: no pins, so there is nothing to look at")
        # 2. the tiles answered
        bad = [t for t in tiles if t[0] != 200]
        if bad:
            problems.append(f"{engine}: {len(bad)} tile request(s) not 200, e.g. {bad[0]}")
        if not tiles:
            problems.append(f"{engine}: the map never asked for a single tile")
        # 3. AND SOMETHING IS ACTUALLY PAINTED.
        # Only if there is something to photograph: an element of zero height
        # is "not visible" to playwright, and asking for its screenshot spends
        # thirty seconds and then reports a timeout instead of the diagnosis
        # that is already sitting in `problems`.
        if box["h"] < 10:
            print(f"  {engine:9} {box['w']}x{box['h']} position:{box['pos']} — "
                  "nothing to photograph")
            await ctx.close(); await br.close(); return
        shot = await p.locator(".mapbox").screenshot()
        open(f"{OUT}/map-{engine}.png", "wb").write(shot)
        n = distinct_colours(shot)
        print(f"  {engine:9} {box['w']}x{box['h']} position:{box['pos']} "
              f"pins={box['pins']} tiles={len(tiles)} distinct-colours={n}")
        if n >= 0 and n < 50:
            problems.append(f"{engine}: the map area has {n} distinct colours — "
                            "that is a flat fill, not a map")
        await ctx.close(); await br.close()


async def main():
    problems = []
    for e in ENGINES:
        await run(e, problems)
    for x in problems:
        print("   -", x)
    print(f"\n  shots in {OUT}")
    if problems:
        print(f"  {len(problems)} PROBLEM(S)"); sys.exit(1)
    print("  the map has room, its tiles arrive, and something is painted on it")

asyncio.run(main())
