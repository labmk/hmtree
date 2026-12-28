#!/usr/bin/env python3
# hmtree — a family tree you host yourself.
# Copyright (C) 2026 the hmtree contributors
#
# Licensed under the MIT License. See LICENSE.

"""Generate the application icon and every raster derived from it.

    python3 tools/make_icon.py            # writes into web/public/
    python3 tools/make_icon.py --dark     # same design on the app-bar tile

THIS SCRIPT IS THE SOURCE, not `icon.svg`. The stalks are tapered, and SVG
strokes cannot taper — so each one is a sampled bezier centreline offset into a
filled polygon of ~100 points. That path data is machine-written and must not
be hand-edited; change the numbers here and re-run instead.

The design: one trunk, two branches, three heads at three heights, reading as
generations. Drawn from a hand sketch by the project owner — original work,
MIT like the rest of hmtree. See THIRD-PARTY.md for why we do
not ship a stock icon.

Two constraints are enforced, not eyeballed:

  * MASKABLE SAFE AREA. The manifest declares `purpose: "any maskable"`, so a
    launcher may crop to a circle of radius 205 on the 512 canvas. The script
    measures the furthest drawn pixel and scales the whole drawing down if it
    would overflow. It cannot silently ship a design that loses a head.
  * NO TRANSPARENT EDGE. The background rect is full bleed. A maskable icon
    with a transparent edge shows the launcher's crop shape as a hole.
"""
import argparse
import glob
import hashlib
import json
import math
import os
import re
import sys

try:
    import cairosvg
    from PIL import Image
except ImportError:
    sys.exit("needs cairosvg and pillow:  pip install cairosvg pillow")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(ROOT, "web", "public")

TRUNK  = "#7CC242"
BRANCH = "#4E9E51"
NAVY   = "#26323D"
BLUE   = "#2E6C9E"
DARK   = "#1E2B22"
PAPER  = "#FFFFFF"
SLATE  = "#37474F"     # matches <meta name="theme-color">

CANVAS = 512
CENTRE = CANVAS / 2
CROP_R = 205           # launcher crop radius
FIT_R  = 200           # what we fit to, leaving slack for the rasteriser


def _cubic(t, p):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p
    m = 1 - t
    a, b, c, d = m*m*m, 3*m*m*t, 3*m*t*t, t*t*t
    return (a*x0 + b*x1 + c*x2 + d*x3, a*y0 + b*y1 + c*y2 + d*y3)


def _deriv(t, p):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p
    m = 1 - t
    a, b, c = 3*m*m, 6*m*t, 3*t*t
    return (a*(x1-x0) + b*(x2-x1) + c*(x3-x2),
            a*(y1-y0) + b*(y2-y1) + c*(y3-y2))


def stalk(pts, color, w_tip, w_base, power=0.62, n=48):
    """A tapered stalk along a cubic. t=0 is the pointed end."""
    left, right, spine = [], [], []
    for i in range(n + 1):
        t = i / n
        x, y = _cubic(t, pts)
        dx, dy = _deriv(t, pts)
        h = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / h, dx / h
        w = (w_tip + (w_base - w_tip) * (t ** power)) / 2
        left.append((x + nx*w, y + ny*w))
        right.append((x - nx*w, y - ny*w))
        spine.append((x, y, w))
    ring = left + right[::-1]
    d = "M%.1f,%.1f " % ring[0] + " ".join("L%.1f,%.1f" % q for q in ring[1:]) + " Z"
    return f'<path d="{d}" fill="{color}"/>', spine


def head(cx, cy, size, color, sw, accent=None):
    """A rounded-square ring — the person token."""
    x, y = cx - size/2, cy - size/2
    s = (f'<rect x="{x:.1f}" y="{y:.1f}" width="{size}" height="{size}" '
         f'rx="{size*0.34:.1f}" fill="none" stroke="{color}" stroke-width="{sw}"/>')
    if accent:
        s += (f'<circle cx="{cx:.1f}" cy="{cy + (size-sw)*0.14:.1f}" '
              f'r="{(size-sw)*0.22:.1f}" fill="{accent}"/>')
    hw = size/2 + sw/2
    return s, [(cx-hw, cy-hw, 0), (cx+hw, cy-hw, 0),
               (cx-hw, cy+hw, 0), (cx+hw, cy+hw, 0)]


def build(dark=False):
    # --- geometry -----------------------------------------------------------
    # Branches are drawn before the trunk so their thick ends disappear behind
    # it; heads last so each ring sits on top of what carries it.
    branch_l = stalk([(146, 330), (188, 336), (226, 348), (254, 366)], BRANCH, 3, 20)
    branch_r = stalk([(370, 244), (330, 250), (296, 262), (260, 278)], BRANCH, 3, 20)
    trunk    = stalk([(250, 460), (252, 380), (256, 300), (262, 176)], TRUNK, 4, 30)
    parts = [
        branch_l, branch_r, trunk,
        head(262, 140, 84, NAVY, 24, TRUNK),
        head(374, 208, 66, DARK, 20),
        head(140, 296, 66, BLUE, 20),
    ]

    far = max(math.hypot(x - CENTRE, y - CENTRE) + w
              for _, spine in parts for (x, y, w) in spine)

    body = "".join(svg for svg, _ in parts)
    scale = 1.0
    if far > FIT_R:
        scale = FIT_R / far
        body = (f'<g transform="translate({CENTRE},{CENTRE}) scale({scale:.4f}) '
                f'translate(-{CENTRE},-{CENTRE})">{body}</g>')

    bg = SLATE if dark else PAPER
    svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- hmtree application icon. GENERATED — do not hand-edit.
     Source: tools/make_icon.py. Original work, MIT.
     Furthest drawn pixel {far*scale:.1f}px from centre; maskable crop is {CROP_R}px. -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CANVAS} {CANVAS}" \
width="{CANVAS}" height="{CANVAS}" role="img" aria-label="Family tree">
<title>hmtree</title>
<rect width="{CANVAS}" height="{CANVAS}" fill="{bg}"/>
{body}
</svg>
'''
    return svg, far * scale


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dark", action="store_true",
                    help="render on the slate app-bar tile instead of white")
    ap.add_argument("--out", default=PUBLIC)
    args = ap.parse_args()

    svg, far = build(args.dark)
    if far > CROP_R:
        sys.exit(f"REFUSING: content reaches {far:.1f}px, past the {CROP_R}px "
                 f"maskable crop — a launcher would cut a head off.")

    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, "icon.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"  icon.svg              (safe radius {far:.1f}/{CROP_R})")

    # ---- content-hashed filenames -----------------------------------------
    # iOS caches a home-screen web-clip icon BY URL, and that cache survives
    # clearing history and website data — a changed icon at an unchanged path
    # keeps serving the old picture until the device forgets it, which it may
    # never do. Same class of problem in every HTTP cache in between. So the
    # filename carries a hash of the contents: a different icon is a different
    # URL, and there is nothing left to go stale.
    #
    # (An already-installed home-screen clip still keeps the icon it was
    # created with — iOS bakes it in at add time. That one has to be deleted
    # and re-added; no server change can reach it.)
    stale = (glob.glob(os.path.join(args.out, "icon-[0-9]*.png")) +
             glob.glob(os.path.join(args.out, "apple-touch-icon*.png")) +
             glob.glob(os.path.join(args.out, "favicon-[0-9]*.png")))
    for old_file in stale:
        os.remove(old_file)

    rev = hashlib.sha1(svg.encode()).hexdigest()[:8]
    raster = [("icon-192", 192), ("icon-512", 512), ("apple-touch-icon", 180),
              ("favicon-32", 32), ("favicon-16", 16)]
    names = {}
    for stem, px in raster:
        name = f"{stem}.{rev}.png"
        cairosvg.svg2png(bytestring=svg.encode(), output_width=px, output_height=px,
                         write_to=os.path.join(args.out, name))
        names[stem] = name
        print(f"  {name:30}{px}x{px}")

    # .ico carries three sizes in one file; browsers still ask for /favicon.ico
    # by that exact name, so this one cannot be hashed.
    Image.open(os.path.join(args.out, names["favicon-32"])).convert("RGBA").save(
        os.path.join(args.out, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)])
    names["ico"] = "favicon.ico"
    names["svg"] = "icon.svg"
    print("  favicon.ico                   16/32/48")

    # The backend reads this to build the web manifest, so the icon URLs there
    # follow the hash too instead of being written out twice and drifting.
    with open(os.path.join(args.out, "icons.json"), "w", encoding="utf-8") as f:
        json.dump(names, f, indent=2)

    # index.html is static and cannot look the hash up at runtime — rewrite the
    # tags here, so one command keeps the icons and their references in step.
    html = os.path.join(ROOT, "web", "index.html")
    if os.path.exists(html):
        src = open(html, encoding="utf-8").read()
        src = re.sub(r'(<link rel="icon" href="/static/favicon\.ico")',
                     r'\1', src)
        src = re.sub(r'href="/static/apple-touch-icon[^"]*\.png"',
                     f'href="/static/{names["apple-touch-icon"]}"', src)
        open(html, "w", encoding="utf-8").write(src)
        print(f"  index.html -> {names['apple-touch-icon']}")


if __name__ == "__main__":
    main()
