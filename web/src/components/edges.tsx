/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { BaseEdge, getSmoothStepPath, type EdgeProps } from '@xyflow/react'

/* COLOURS COME FROM TOKENS, never from a literal here. These were three hex
 * values in this file and so did not follow the theme, while the join dot's
 * stem — the same line, a few pixels lower — was drawn in CSS and did. In dark
 * mode one connector was therefore two colours. `var(--edge)` resolves on an
 * SVG element exactly as it does in a stylesheet; see styles.css. */

/* Rounded orthogonal connectors, as in Gramps.
 *
 * Passing `pathOptions: { borderRadius }` on the edge object did not take
 * effect, so the corners rendered square. Calling getSmoothStepPath directly
 * with an explicit borderRadius is unambiguous and cannot be silently ignored. */
export function RoundedEdge({ sourceX, sourceY, targetX, targetY,
                              sourcePosition, targetPosition, style }: EdgeProps) {
  const dx = Math.abs(targetX - sourceX)

  /* STRAIGHT DOWN WHENEVER THERE IS NO ROOM FOR A REAL CORNER.
   *
   * This was `dx < 2`, which was measured for an ONLY child — one sitting
   * almost exactly under the join dot — and never revisited for the middle
   * child of three, which is where it actually bites. Reported as "the middle
   * connector has drifted left", and it had: ELK centres a parent UNIT over
   * its children while the dot sits at the marriage's own gap, so the middle
   * child lands a few pixels to one side. Measured on the live tree, Мария in
   * union 30 is 8.7px left of her parents' dot — and at that distance
   * smoothstep clamps its radius to dx/2 = 4.35px and draws two tiny arcs
   * where the eye expects a single vertical. A 9px lateral step is invisible;
   * a kink in a 9px step is not.
   *
   * 14px is the threshold because below it the two arcs are under 7px each and
   * read as a defect rather than a turn, and because 14px is at most 12% of
   * the narrowest card this canvas draws (116px stacked) — so a straight line
   * still meets its own child unmistakably, just off its centre.
   *
   * Distribution over the live tree's 145 child connectors: 10 under 2px, 2
   * between 2 and 8, 9 between 8 and 32, 124 beyond — so this changes about a
   * dozen lines and leaves every real Z alone. */
  if (dx < 14) {
    return <BaseEdge path={`M${sourceX},${sourceY} L${sourceX},${targetY}`}
                     style={{ stroke: 'var(--edge)', strokeWidth: 1.6, ...style }} />
  }

  // Otherwise clamp the radius so it can never exceed half the distance it has
  // to turn in, in either axis.
  const dy = Math.abs(targetY - sourceY)
  const borderRadius = Math.max(2, Math.min(16, dx / 2, dy / 2))
  const [d] = getSmoothStepPath({
    sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, borderRadius,
  })
  return <BaseEdge path={d} style={{ stroke: 'var(--edge)', strokeWidth: 1.6, ...style }} />
}

/* The marriage bond: a short, heavier, straight line joining two adjacent
   cards. It is visually distinct from a parent-child connector on purpose —
   that distinction is the whole point of the change. */
export function BondEdge({ sourceX, sourceY, targetX, targetY }: EdgeProps) {
  const y = (sourceY + targetY) / 2
  return (
    <BaseEdge path={`M${sourceX},${y} L${targetX},${y}`}
              style={{ stroke: 'var(--edge-bond)', strokeWidth: 3 }} />
  )
}
