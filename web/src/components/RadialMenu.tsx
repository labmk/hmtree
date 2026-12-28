/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* The ring that opens on a tapped card — person, or relative in the sheet.
 *
 * THE POSITIONS MEAN WHAT THEY MEAN ON THE CANVAS. A parent is above, a child
 * is below, a spouse is beside — the same geometry the tree uses, so the menu
 * teaches the layout and the layout teaches the menu. Media has no place in a
 * family tree's geometry, so it takes the right-hand diagonals, away from the
 * three that do.
 *
 * IT SAYS WORDS, NOT PICTURES. It shipped with icons — an up arrow, two
 * circles, a camera — and nobody could tell what they meant: two overlapping
 * circles is not "spouse" to anyone who has not been told, and an up arrow is
 * as much "scroll" as "parent". Labels are two lines so a real verb fits in a
 * button narrow enough to sit beside a card ("add" over "parent"), which is the
 * width that decided the shape.
 *
 * The ring is placed against the card's SCREEN rectangle rather than at a fixed
 * radius, because a card is 110px wide at the fit-to-height zoom and 460px
 * zoomed in — a fixed radius would sit inside the card at one end of that range
 * and halfway across the screen at the other.
 *
 * File pickers are real <label>s over hidden inputs, not buttons that later
 * open one: opening a file dialog needs a user gesture, and a gesture does not
 * survive a React render.
 */
import { useEffect } from 'react'
import { t } from '../i18n'

export type RadialAt = { id: number; rect: DOMRect }

/** Where a button sits relative to the card. */
export type Slot = 'up' | 'down' | 'left' | 'right' | 'ne' | 'se' | 'centre'

export type RadialItem = {
  key: string
  slot: Slot
  /** One or two lines. Two is the normal case: a verb and its object. */
  lines: string[]
  /** A file picker instead of a button — accept string for the input. */
  accept?: string
  onPick?: (files: FileList | null) => void
  onClick?: () => void
  /** Renders as the primary target. Used for the middle one. */
  primary?: boolean
  danger?: boolean
  /** Outlined emphasis — as visible as `danger`, without the warning. */
  mark?: boolean
  busy?: boolean
}

const B = 62          // button width; two short lines fit at this size
const H = 42          // button height
const PAD = 8         // gap between the card edge and the ring

export function RadialMenu({ at, items, onClose }: {
  at: RadialAt
  items: RadialItem[]
  onClose: () => void
}) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    addEventListener('keydown', esc)
    return () => removeEventListener('keydown', esc)
  }, [onClose])

  const r = at.rect
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2
  // Clamped into the viewport, so a person at the very edge of the canvas
  // still gets a whole menu rather than half of one off-screen.
  const at_ = (x: number, y: number): React.CSSProperties => ({
    left: Math.min(innerWidth - B - 6, Math.max(6, x - B / 2)),
    top: Math.min(innerHeight - H - 6, Math.max(6, y - H / 2)),
    width: B, height: H,
  })
  const place = (s: Slot) => ({
    up: at_(cx, r.top - PAD - H / 2),
    down: at_(cx, r.bottom + PAD + H / 2),
    left: at_(r.left - PAD - B / 2, cy),
    right: at_(r.right + PAD + B / 2, cy),
    ne: at_(r.right + PAD + B / 2, r.top - 2),
    se: at_(r.right + PAD + B / 2, r.bottom + 2),
    centre: at_(cx, cy),
  }[s])

  const body = (it: RadialItem) => it.busy
    ? <span className="spin" />
    : it.lines.map((l, i) => <span key={i}>{l}</span>)

  return (
    <div className="radial" onPointerDown={e => { if (e.target === e.currentTarget) onClose() }}>
      {/* Ring the card so it is obvious who these actions belong to once the
          menu covers its neighbours. */}
      <div className="radialcard" style={{
        left: r.left, top: r.top, width: r.width, height: r.height }} />

      {items.map(it => {
        const cls = 'rbtn' + (it.primary ? ' primary' : '') + (it.danger ? ' danger' : '')
                  + (it.mark ? ' mark' : '') + (it.busy ? ' busy' : '')
        const label = it.lines.join(' ')
        return it.accept ? (
          <label key={it.key} className={cls} style={place(it.slot)}
                 title={label} aria-label={label}>
            {body(it)}
            <input type="file" hidden multiple accept={it.accept}
                   onChange={e => it.onPick?.(e.target.files)} />
          </label>
        ) : (
          <button key={it.key} className={cls} style={place(it.slot)}
                  title={label} aria-label={label}
                  onClick={() => { it.onClick?.(); }}>
            {body(it)}
          </button>
        )
      })}
    </div>
  )
}

/** The six actions for a person on the canvas. */
export function personItems(opts: {
  onDetails: () => void
  onAdd: (rel: 'parent' | 'spouse' | 'child') => void
  onPickPhoto: (f: FileList | null) => void
  onPickAV: (f: FileList | null) => void
  busy?: string
}): RadialItem[] {
  const add = t('radAdd')
  return [
    { key: 'parent', slot: 'up', lines: [add, t('radParent')],
      onClick: () => opts.onAdd('parent') },
    { key: 'child', slot: 'down', lines: [add, t('radChild')],
      onClick: () => opts.onAdd('child') },
    { key: 'spouse', slot: 'left', lines: [add, t('radSpouse')],
      onClick: () => opts.onAdd('spouse') },
    { key: 'photo', slot: 'ne', lines: [add, t('radPhoto')],
      accept: 'image/*', onPick: opts.onPickPhoto, busy: opts.busy === 'photo' },
    { key: 'av', slot: 'se', lines: [add, t('radAudio')],
      accept: 'audio/*,video/*', onPick: opts.onPickAV, busy: opts.busy === 'av' },
    { key: 'info', slot: 'centre', lines: [t('radInfo')], primary: true,
      onClick: opts.onDetails },
  ]
}

/** The actions for a RELATIVE tapped in the details sheet.
 *
 * Two, plus one for a marriage. "Remove" takes apart the RELATIONSHIP and says
 * so — both people stay in the tree. That distinction is the whole reason this
 * is not called delete: the common mistake is a child hooked to the wrong
 * marriage, and the fix is to unhook them, not to erase a person who exists.
 * Erasing is on that person's own card, behind two confirmations.
 *
 * Divorce is offered only on a spouse because it is a fact about the marriage —
 * it is stored once, on the union, and either partner's card can set it.
 */
export function relativeItems(
  at: { rel: 'parent' | 'spouse' | 'child'; union?: number; divorced?: boolean },
  _selfId: number,
  h: { onGo: () => void; onDetach: () => void; onDivorce: () => void },
): RadialItem[] {
  const items: RadialItem[] = [
    { key: 'go', slot: 'up', lines: [t('radGoTo')], primary: true, onClick: h.onGo },
    { key: 'detach', slot: 'down', lines: [t('radRemove'), t('rel_' + at.rel)],
      danger: true, onClick: h.onDetach },
  ]
  if (at.rel === 'spouse' && at.union) {
    // Outlined like Remove, not flat. As a plain button it rendered in
    // bg-raised, which against a dark canvas is near-black on near-black and
    // reads as disabled — the one action on this ring that looked unavailable
    // was the one that works. Accent rather than danger: it has the same
    // weight as Remove without claiming to be destructive, because recording a
    // divorce takes nothing away.
    items.push({ key: 'div', slot: 'left', mark: true,
                 lines: at.divorced ? [t('radUndiv')] : [t('radDivorced')],
                 onClick: h.onDivorce })
  }
  return items
}
