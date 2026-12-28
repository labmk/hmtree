/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Who counts as a blood relative.
 *
 * "Blood" here means born into the family, as opposed to married into it: the
 * apex ancestor plus every descendant. A spouse who joined by marriage is not
 * blood, and neither are their own parents if those were recorded.
 *
 * The apex is whichever parentless person has the largest descendant subtree —
 * on this data that is Айк, and detecting it beats hard-coding an id that
 * breaks the moment someone adds an earlier generation.
 */
import type { Graph } from './api'

export function bloodline(g: Graph, rootId?: number): Set<number> {
  const kidsOf = new Map<number, number[]>()
  const hasParent = new Set<number>()
  const partners = new Map<number, Set<number>>()
  const pair = (a: number, b: number) => {
    if (!partners.has(a)) partners.set(a, new Set())
    partners.get(a)!.add(b)
  }
  for (const u of g.unions) {
    if (u.a_id && u.b_id) { pair(u.a_id, u.b_id); pair(u.b_id, u.a_id) }
    for (const p of [u.a_id, u.b_id]) {
      if (!p) continue
      const arr = kidsOf.get(p) || []
      for (const c of u.children) { arr.push(c); hasParent.add(c) }
      kidsOf.set(p, arr)
    }
  }
  // The root couple counts as blood on both sides. Strictly, the apex's spouse
  // married in — but they are where the tree starts, and greying out one half
  // of the founding pair reads as a mistake rather than as a rule.
  const withRootSpouses = (set: Set<number>, apex: number) => {
    for (const s of partners.get(apex) || []) set.add(s)
    return set
  }
  const descend = (start: number) => {
    const out = new Set<number>([start])
    const stack = [start]
    while (stack.length) {
      const x = stack.pop()!
      for (const c of kidsOf.get(x) || []) if (!out.has(c)) { out.add(c); stack.push(c) }
    }
    return out
  }
  if (rootId && g.people.some(p => p.id === rootId))
    return withRootSpouses(descend(rootId), rootId)

  let best: Set<number> = new Set()
  let bestApex = -1
  for (const p of g.people) {
    if (hasParent.has(p.id)) continue           // not an apex
    if (!(kidsOf.get(p.id) || []).length) continue
    const d = descend(p.id)
    if (d.size > best.size) { best = d; bestApex = p.id }
  }
  return bestApex >= 0 ? withRootSpouses(best, bestApex) : best
}
