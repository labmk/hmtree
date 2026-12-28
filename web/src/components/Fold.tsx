/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Settings and Administration are stacks of folds.
 *
 * FOLDED, THE PAGE IS AN INDEX — what exists and how much of it there is. That
 * is the whole reason this is an improvement and not a game of hide and seek,
 * so a summary always carries a count (`n`) or the current value (`sub`). A
 * section that says neither makes you open all of them to find the one that
 * matters, which is worse than the flat list it replaced. The rule and its
 * reasoning: hmkit blocks/settings.md → "The fold".
 *
 * <details>, not a div and a piece of state. It is keyboard-operable and
 * announced as a disclosure for free, Safari's find-in-page can reach into it,
 * and there is nothing to reset when the panel is closed and reopened. The one
 * thing it cannot do is be FORCED open by CSS — `open` is an attribute and no
 * selector sets one — so a "folded on a phone, open on a desktop" rule needs
 * the checkbox form instead. Measured 2026-08-22: the workaround that looks
 * like it works, `::details-content { content-visibility: visible }`, does so
 * in Chromium 131 and does nothing in WebKit 18.2, i.e. it would pass on the
 * laptop and fail on every phone in this house.
 *
 * The section heading keeps hmtree's own type (13px bold, sentence case, `label.f`):
 * the shared thing is the STRUCTURE, not the type scale.
 */
import type { ReactNode } from 'react'
import { t } from '../i18n'

/* THE TRAFFIC LIGHT (hmkit blocks/ui.md, blocks/settings.md).
 *
 * Three states, because "not answering" has two causes that need different
 * actions: nothing configured is your turn, configured but not chosen is pick
 * it. And it is a WORD first and a colour second - red and green are the pair
 * a colour-blind reader cannot separate, and this app's accent sits next to
 * --danger on the wheel - so the state is written in the summary, put on
 * `title` and `aria-label` for a screen reader, and carried in `data-state`
 * where a check can read it without comparing pixels. The dot itself differs
 * in FILL as well as hue (ring / half / solid) so it survives greyscale.
 */
export type FoldState = 'absent' | 'ready' | 'live'

export function StateDot({ state }: { state: FoldState }) {
  const label = t(`state_${state}`)
  return <span className={`statedot dot-${state}`} data-state={state}
               title={label} aria-label={label} />
}

export function Fold({ id, title, n, sub, open, attn, state, children }: {
  /** A stable name for this section, rendered as `data-fold`. The render
   *  checks key on it instead of on the title: the sheet's language follows
   *  the browser's, so a harness that matches "Translations" proves the
   *  English build and nothing else. */
  id: string
  title: ReactNode
  /** A count. Shown even when zero — "Banned addresses 0" is an answer. */
  n?: number
  /** …or the current value, for a setting rather than a list. */
  sub?: ReactNode
  /** Only what can be WAITING on you starts open. */
  open?: boolean
  /** Draws the count in the warning colour: something needs attention. */
  attn?: boolean
  /** A traffic light, AND IT BELONGS TO THE FEATURE RATHER THAN CLIMBING
   *  (hmtree#71, hmkit blocks/settings.md 3.5.0).
   *
   *  This SUPERSEDES "a section shows the worst of its children", which was
   *  true of this file until 2.4.2 and is kept here because its reason has not
   *  gone away: with no propagation, a closed parent says nothing about
   *  something inside it being unconfigured. What changed is the DEPTH. At two
   *  levels a parent's dot points at the one child that needs attention; at
   *  three — Plugins over AI over four providers — a state composed upward
   *  twice is a red that could mean any of nine things, and the reader opens
   *  every fold exactly as if there had been no dot. A signal that cannot say
   *  what is wrong is not a signal.
   *
   *  THE COMPOSED COUNT STILL TRAVELS: a number keeps its meaning when it is
   *  added up and a colour does not. So a parent answers with `n`/`sub` and
   *  the dot sits on the thing it is actually about. `verify_folds.py` asserts
   *  a fold with a dot has no descendant that also has one. */
  state?: FoldState
  children: ReactNode
}) {
  return (
    <details className="foldsec" data-fold={id} open={!!open}>
      <summary>
        {state && <StateDot state={state} />}
        <span className="ftitle">{title}</span>
        {n !== undefined && <span className={'fold-n' + (attn ? ' attn' : '')}>{n}</span>}
        {sub !== undefined && <span className="fold-sub">{sub}</span>}
      </summary>
      <div className="fold-body">{children}</div>
    </details>
  )
}

/* One row of a list that needs more than a line — a person, a tree.
 *
 * The summary carries what you SCAN for and nothing else, and it truncates
 * rather than wrapping: a folded row that takes two lines has saved nothing,
 * which is the entire point of folding it. */
export function FoldItem({ title, sub, state, open, children }: {
  title: ReactNode; sub?: ReactNode; state?: FoldState
  open?: boolean; children: ReactNode
}) {
  return (
    <details className="folditem" open={!!open}>
      <summary>
        {state && <StateDot state={state} />}
        <span className="ftitle">{title}</span>
        {sub !== undefined && <span className="fold-sub">{sub}</span>}
      </summary>
      <div className="fold-body">{children}</div>
    </details>
  )
}
