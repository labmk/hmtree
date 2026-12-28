/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Layered layout via ELK, laid out in COUPLE UNITS.
 *
 * The previous version gave ELK one node per person. ELK then spaced every
 * card equally, so a row read `Артур | Марина | Анжела | Артур Санян` with no
 * way to tell which pair was married and which were siblings — the couples
 * were only implied by a dot underneath them.
 *
 * Now the unit of layout is the COUPLE, not the person: a person plus their
 * spouses becomes one ELK node whose width covers all of them. ELK therefore
 * cannot separate a married pair, and the gap it inserts between units is the
 * sibling gap. Spouses end up touching; siblings end up merely near. The
 * spouse bond is then drawn explicitly between the two cards.
 *
 * Why not d3-hierarchy: the graph has a cousin marriage in it, so it is a DAG
 * with a cycle, not a tree.
 */
import ELK from 'elkjs/lib/elk.bundled.js'
import type { Graph } from './api'

const elk = new ELK()

/* The BASE card. Everything is measured from these two numbers, and the text
 * size control multiplies both — see cardBox().
 *
 * The box has to grow with the type, not just clip it: at the largest step a
 * two-line Armenian surname simply did not fit a 184x64 card, and a card that
 * hides the name is worse than a small one. Because elk lays out from these
 * dimensions, changing the size means a fresh layout — which is why the scale
 * is an argument to computeLayout rather than a CSS variable applied after. */
export const CARD_W = 184   // text column + a CARD_H square photo
// Was 232. See the .pcard rule in styles.css for the measurements: the
// widest name in a 200-person tree needed 62% of the column it had, and
// card width multiplies out across the widest generation.
export const CARD_H = 64
export const SPOUSE_GAP = 8        // tight: these two are married
/* The gap between generations. Long enough that a connector between offset
 * cards is a wide, gentle Z rather than a cramped S — the run available to a
 * child edge is this minus UNION_DROP, so 170-34 = 136px of vertical travel.
 *
 * ONE CONSTANT, because two places need the same number: elk is told it as
 * `spacing.nodeNodeBetweenLayers`, and the compaction pass that re-seats each
 * layer at its real height has to reproduce the spacing elk was working to. A
 * literal in both would drift the first time anybody tuned it. */
export const LAYER_GAP = 170

/** The gap between generations, as a function of the card.
 *
 * 170 was a constant, chosen so a connector between offset cards is a wide,
 * gentle Z rather than a cramped S — the run available to a child edge is this
 * minus UNION_DROP. That reasoning holds for a STACKED card, which is 188 tall
 * with a photograph. It is indefensible for a BESIDE card, which is 64: the gap
 * was two and a half times the height of the thing it separates, so on a phone
 * at fit zoom you saw one row of cards and then most of a screen of nothing,
 * over and over. Reported five times as "empty room at the bottom" and it was
 * never at the bottom — it is between every pair of rows.
 *
 * Tied to the card now, with a floor that keeps the connector legible: the
 * distance that makes a line readable is a property of what it connects, not a
 * number. Beside: 102. Stacked without photographs: 115. Stacked with: 170,
 * exactly what it was.
 */
export function layerGap(cardH: number): number {
  return Math.max(96, Math.min(LAYER_GAP, Math.round(cardH * 1.6)))
}
export const UNION_DROP = 34       // how far the join dot sits below the couple

/* ONE CARD SHAPE, and the photo takes width only when there is a photo.
 *
 * There were four (beside/stacked x photo/no-photo), reachable through two
 * switches in Settings, and they were removed on 2026-08-24 to cut the
 * variability out of both the interface and the tests: four shapes meant four
 * layouts to reason about, four to render-check, and a defect that lived in
 * exactly one of them survived a release (the join dot, PR #26).
 *
 * What is left is the shape that was always the honest one:
 *
 *   with a photograph     184 x 64    text column + a CARD_H square photo
 *   without               120 x 64    the photo's width is simply not reserved
 *
 * NO EMPTY FRAME. A person with no photograph does not get a hatched square
 * where a face would go; the card is narrower. In this family 205 of 207 have
 * none, so reserving it was most of the canvas.
 *
 * Every card is now the SAME HEIGHT, which retires a whole class of bug: the
 * stacked card was the only one whose height varied with its content, and that
 * is what put a generation on four different baselines (PR #14).
 */
export function cardBox(scale = 1, hasPhoto = true) {
  return { w: Math.round((hasPhoto ? CARD_W : CARD_W - CARD_H) * scale),
           h: Math.round(CARD_H * scale) }
}

export type Positioned = {
  /** `h` is the card's own height: a person with no photograph gets the short
   *  card. The canvas needs it because React Flow is told each node's size. */
  people: Record<number, { x: number; y: number; w: number; h: number }>
  unions: Record<number, { x: number; y: number; stem: number }>
  bonds: { a: number; b: number }[]     // spouse pairs drawn as a direct bond
  width: number
  height: number
}

export async function computeLayout(g: Graph, scale = 1): Promise<Positioned> {
  /* No single CW/CH here on purpose. Every measurement below asks per person
   * (`personW`/`personH`), because a card's size depends on whether that
   * person has a photograph; a function-wide "the card is this big" is the
   * variable every geometry bug in this file has been written against. */
  const spouses = new Map<number, Set<number>>()
  const add = (a: number, b: number) => {
    if (!spouses.has(a)) spouses.set(a, new Set())
    spouses.get(a)!.add(b)
  }
  for (const u of g.unions) {
    if (u.a_id && u.b_id) { add(u.a_id, u.b_id); add(u.b_id, u.a_id) }
  }

  /* --- build units: a person and their (not yet placed) spouses ------------
   *
   * THE REMARRIED PERSON GOES IN THE MIDDLE. If Артем is married to Наташа and
   * to Маша, and those two are not married to each other, the row must read
   * Наташа — Артем — Маша. Laid out as Артем | Наташа | Маша it read as three
   * people in a row with no way to tell who was married to whom, and it was
   * actively misleading: the second marriage looked like it was Наташа's.
   *
   * Centring the hub is also what makes the join dots land correctly. A dot
   * sits at the midpoint of its two partners, so with the hub on the end the
   * dot for the SECOND marriage was computed across the first spouse and came
   * out underneath her card — a line that appeared to descend from the wrong
   * woman. With the hub in the middle both partners of both marriages are
   * adjacent, and both midpoints fall in a gap where they belong.
   *
   * Hubs are claimed FIRST, before the birth-year pass, because otherwise an
   * older spouse gets processed first, claims the hub into her unit, and the
   * second spouse is stranded in a unit of her own halfway across the canvas.
   */
  const unitOf = new Map<number, number>()
  const units: number[][] = []
  const byAge = (a: number, b: number) => {
    const pa = g.people.find(p => p.id === a), pb = g.people.find(p => p.id === b)
    return (pa?.birth_y || 9999) - (pb?.birth_y || 9999) || a - b
  }
  const claim = (members: number[]) => {
    const idx = units.length
    units.push(members)
    for (const m of members) unitOf.set(m, idx)
  }

  /* A DIVORCED SPOUSE SITS ON THE LEFT, the current one on the right.
   *
   * Side now carries meaning: left is the marriage that ended, right is the one
   * that stands. It reads chronologically for the common case — the earlier
   * marriage is usually the dissolved one — and it means a divorce is legible
   * from the shape of the row before you read a single label. Previously the
   * spouses were split half and half by nothing more than sort order, so which
   * side a person landed on said nothing at all.
   *
   * `divorced` is a property of the UNION, so it is read per pair here rather
   * than per person: the same man can have one marriage that ended and one that
   * did not, and he must appear between them. */
  const divorcedWith = (a: number, b: number) =>
    g.unions.some(u => !!u.divorced &&
      ((u.a_id === a && u.b_id === b) || (u.a_id === b && u.b_id === a)))

  const ordered = [...g.people].sort((a, b) => (a.birth_y || 9999) - (b.birth_y || 9999) || a.id - b.id)
  // Pass 1 — anyone with more than one spouse, placed among them.
  for (const p of ordered) {
    const mine = [...(spouses.get(p.id) || [])]
    if (mine.length < 2 || unitOf.has(p.id)) continue
    const free = mine.filter(s => !unitOf.has(s)).sort(byAge)
    if (free.length < 2) continue
    const left = free.filter(s => divorcedWith(p.id, s))
    const right = free.filter(s => !divorcedWith(p.id, s))
    // With no divorce recorded this is the old behaviour exactly — half and
    // half around the hub — so nothing that was readable becomes less so.
    if (!left.length) {
      const half = Math.floor(right.length / 2)
      claim([...right.slice(0, half), p.id, ...right.slice(half)])
    } else {
      claim([...left, p.id, ...right])
    }
  }
  // Pass 2 — everyone else, oldest first, taking any spouse still unplaced.
  for (const p of ordered) {
    if (unitOf.has(p.id)) continue
    const free = [...(spouses.get(p.id) || [])].filter(s => !unitOf.has(s))
    const left = free.filter(s => divorcedWith(p.id, s))
    const right = free.filter(s => !divorcedWith(p.id, s))
    claim([...left, p.id, ...right])
  }

  /* PER-PERSON CARD WIDTH. Someone with no photograph does not get an empty
   * frame where a face would go — the card is simply narrower. In this tree
   * 205 of 207 have none, so reserving that width for everybody was most of
   * the canvas.
   *
   * WIDTH only: every card is the same height now. Getting the width
   * half-done is the dangerous version — leave `unitW` on a uniform width and
   * a narrow card beside a wide one in the same marriage overlaps its spouse. */
  const hasPhoto = new Set(g.people.filter((p: any) => p.photo).map((p: any) => p.id))
  const big = cardBox(scale, true)
  const small = cardBox(scale, false)
  const personW = (id: number) => (hasPhoto.has(id) ? big.w : small.w)
  const personH = (_id: number) => big.h        // one height for every card
  /* Where the marriage bond meets a card: the middle. With one card height
   * that is also the middle of the text block, so the bond is level whatever
   * the pair. It stays a named value because PersonNode pins its handles to it
   * and the two must agree. */
  const bondMid = big.h / 2

  const unitW = (u: number[]) =>
    u.reduce((acc, id) => acc + personW(id), 0) + (u.length - 1) * SPOUSE_GAP
  const unitH = (_u: number[]) => big.h
  /* ONE HEIGHT, EVERYWHERE — now by construction rather than by arrangement.
   *
   * This used to be the fix for a real defect: elk was handed units of unequal
   * height, distributed the slack itself, and a generation's 58 cards ended up
   * at four different tops spread 87px (PR #14). That could only happen with
   * the stacked card, the one shape whose height varied with whether a person
   * had a photograph — and that shape is gone. Every card is CARD_H tall, so
   * there is no slack for elk to distribute and a generation sits on one
   * baseline because it cannot do anything else.
   *
   * Kept as a named value rather than inlined: elk is told it, and the layer
   * pass below reproduces the spacing elk was working to. A literal in both
   * would drift the first time anybody tuned it. */
  const uniformH = big.h

  const children: any[] = units.map((u, i) => ({
    id: `n${i}`, width: unitW(u), height: uniformH,
  }))

  // One edge per (parent unit -> child unit), deduplicated: several children in
  // the same unit must not multiply the edge count ELK has to route.
  const seen = new Set<string>()
  const edges: any[] = []
  for (const u of g.unions) {
    const parentUnit = u.a_id != null ? unitOf.get(u.a_id)
                     : u.b_id != null ? unitOf.get(u.b_id) : undefined
    if (parentUnit === undefined) continue
    for (const c of u.children) {
      const cu = unitOf.get(c)
      if (cu === undefined || cu === parentUnit) continue
      const key = `${parentUnit}->${cu}`
      if (seen.has(key)) continue
      seen.add(key)
      edges.push({ id: `e${key}`, sources: [`n${parentUnit}`], targets: [`n${cu}`] })
    }
  }

  const res: any = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.layered.spacing.nodeNodeBetweenLayers': String(layerGap(uniformH)),
      'elk.spacing.nodeNode': '44',                 // sibling gap, >> SPOUSE_GAP
      'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
      // Centres a parent over the span of its children instead of hugging the
      // leftmost one. BK runs four alignment passes; BALANCED averages them,
      // which is what puts the ancestor on the children's axis.
      'elk.layered.nodePlacement.bk.fixedAlignment': 'BALANCED',
      'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
      'elk.layered.cycleBreaking.strategy': 'GREEDY',   // the cousin marriage
      'elk.separateConnectedComponents': 'true',
      'elk.spacing.componentComponent': '70',
    },
    children,
    edges,
  })

  const unitPos: Record<number, { x: number; y: number }> = {}
  let width = 0, height = 0
  for (const c of res.children || []) {
    const i = Number(c.id.slice(1))
    unitPos[i] = { x: c.x || 0, y: c.y || 0 }
    width = Math.max(width, (c.x || 0) + (c.width || 0))
    height = Math.max(height, (c.y || 0) + (c.height || 0))
  }

  /* --- one baseline per generation, and no wasted height -------------------
   *
   * With one height for every unit, elk puts a generation's units at exactly
   * one y — so grouping by that y IS the generation, with no geometry to
   * guess at. Each layer is then re-seated at the height its own cards need,
   * `elk.layered.spacing.nodeNodeBetweenLayers` apart, which is the gap elk
   * was working to anyway.
   *
   * Order matters: this runs BEFORE the units are exploded into cards, so the
   * join dots, the stems and the edges all follow from the moved positions
   * rather than needing to be moved themselves. */
  const layers = new Map<number, number[]>()
  units.forEach((_, i) => {
    const pos = unitPos[i]
    if (!pos) return
    const key = Math.round(pos.y)
    if (!layers.has(key)) layers.set(key, [])
    layers.get(key)!.push(i)
  })
  const layerYs = [...layers.keys()].sort((a, b) => a - b)
  let cursor = layerYs.length ? layerYs[0] : 0
  height = 0
  for (const key of layerYs) {
    const members = layers.get(key)!
    const tall = Math.max(...members.map(i => unitH(units[i])))
    for (const i of members) unitPos[i].y = cursor
    height = Math.max(height, cursor + tall)
    cursor += tall + layerGap(uniformH)
  }

  // --- explode units back into individual cards ----------------------------
  const people: Record<number, { x: number; y: number; w: number; h: number }> = {}
  const bonds: { a: number; b: number }[] = []
  units.forEach((members, i) => {
    const base = unitPos[i]; if (!base) return
    let x = base.x
    members.forEach(pid => {
      people[pid] = { x, y: base.y, w: personW(pid), h: personH(pid) }
      x += personW(pid) + SPOUSE_GAP
    })
    // A bond means "these two are married", so it is drawn ONLY where that is
    // true. The old code bonded every adjacent pair in the unit, which on a
    // three-person unit drew a marriage line between the two SPOUSES of the
    // hub — Наташа to Маша, who have never met.
    for (let k = 0; k + 1 < members.length; k++) {
      if (spouses.get(members[k])?.has(members[k + 1])) {
        bonds.push({ a: members[k], b: members[k + 1] })
      }
    }
  })

  /* Where a descent line starts. One rule, two cases:
   *
   *   both parents recorded -> the meeting point BETWEEN their two cards
   *   one parent recorded   -> that person's own card
   *
   * The second case is not a degenerate version of the first, it is a
   * different statement: "these two had this child" against "this person had
   * this child, and we do not know or do not record the other parent". Half
   * the unions in a hand-transcribed tree are the second kind, and hanging
   * them off a phantom midpoint invented a second parent on the canvas.
   *
   * The midpoint is only meaningful when the two cards are neighbours. They
   * always are now that a remarried person sits between their spouses — but
   * with three or more marriages someone must end up non-adjacent, and a
   * midpoint computed across an unrelated card in between would put the dot
   * under a stranger. In that case the line comes off the partner who is not
   * the hub, which is at least a card that belongs to the marriage.
   */
  /* Adjacent means TOUCHING, measured between the facing edges — never
   * `|a.x - b.x| <= someCardWidth`. Cards inside a unit are packed
   * `SPOUSE_GAP` apart, so this is exact for any pair of widths; the version
   * it replaces compared against the CW constant, which is the width of a
   * card WITH a photograph and therefore wrong about 205 of this tree's 207
   * people. Same class of mistake as the one tools/layout_rules.mjs made for
   * weeks: when card geometry is per-person, a constant is a guess. */
  const unions: Record<number, { x: number; y: number; stem: number }> = {}
  for (const u of g.unions) {
    const a = u.a_id != null ? people[u.a_id] : undefined
    const b = u.b_id != null ? people[u.b_id] : undefined
    const anchor = a || b
    if (!anchor) continue
    // Left and right by position, because "a" and "b" are union columns and
    // say nothing about which side of the row a person ended up on.
    const [L, R] = a && b ? (a.x <= b.x ? [a, b] : [b, a]) : [undefined, undefined]
    const adjacent = !!(L && R) && L.y === R.y
      && R.x - (L.x + L.w) <= SPOUSE_GAP + 1        // +1 for float slop
    let cx: number
    let drop: number          // how far below the unit's top the dot sits
    let top: number           // the y the stem has to reach back up to
    if (adjacent) {
      /* THE DOT HANGS UNDER THE BOND, so it is the midpoint of the GAP
       * between the two cards — not the average of their two centres.
       *
       * Those are the same number only while both cards are the same width,
       * which stopped being true when a card without a photograph became
       * narrower than one with. Beside, that is 120 against 184, and the
       * average of the centres lands (184-120)/4 = 16px off the gap — far
       * enough to put the dot and its vertical stem INSIDE the wider card,
       * so the descent line appeared to leave from under one parent instead
       * of from between the pair. Measured on the live tree: both of the two
       * unions with a photographed partner, 16px, and the dot inside a card
       * in both. Stacked never showed it (every card is 116 wide, only the
       * height varies) and hide-photos never showed it (every card equal) —
       * which is exactly the shape of the operator's report.
       *
       * The bond edge runs from L's right handle to R's left handle, so this
       * is literally the middle of the line the dot descends from. */
      cx = (L!.x + L!.w + R!.x) / 2
      drop = Math.max(a!.h, b!.h)
      top = anchor.y + bondMid          // the bond line, which both cards share
    } else if (a && b) {
      // Non-adjacent partners: hang it under whichever of them has only this
      // one marriage, so the line still leaves a card that is part of it.
      const aHub = (spouses.get(u.a_id!)?.size || 0) > 1
      const pick = aHub ? b : a
      cx = pick.x + pick.w / 2
      drop = pick.h
      top = pick.y + pick.h             // that card's own bottom edge
    } else {
      cx = anchor.x + anchor.w / 2
      drop = anchor.h
      top = anchor.y + anchor.h
    }
    unions[u.id] = {
      x: cx - 5,
      y: anchor.y + drop + UNION_DROP,
      // A pair's stem starts at the bond line between the cards; anything
      // anchored on a single card starts at that card's bottom edge. Measured
      // rather than assumed, because neither is a fixed offset any more.
      // Drawn by the node itself so it is always exactly vertical — routing it
      // as an edge produced the S kinks.
      stem: anchor.y + drop + UNION_DROP - top,
    }
  }

  return { people, unions, bonds, width, height }
}
