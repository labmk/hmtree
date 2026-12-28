/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { memo } from 'react'
import { Handle, Position } from '@xyflow/react'
import { lifespan, otherNames, type Person } from '../api'
import { t } from '../i18n'
import { BASE } from '../base'

/* Cards are React components, so they size to their content — which matters
   for names like "Гозала Григорьевна Арстамянц". The previous build clipped
   them at a fixed width. */
/* THE CARD ITSELF, separated from the canvas node that carries it.
 *
 * The map view shows the same card when you tap a pin, and a second hand-built
 * copy of this markup would drift from it within a release — that lesson is
 * already written down twice in this project (a display rule living in one
 * renderer is one the other renderers will contradict). So there is one
 * component and the canvas node wraps it with React Flow's handles.
 */
export function PersonCard({ p, cls, marked, dim, hit, cur, selected, children }: {
  p: Person; cls: string; marked?: boolean; dim?: boolean; hit?: boolean
  cur?: boolean; selected?: boolean; children?: any
}) {
  const aka = otherNames(p)
  return (
    <div className={`pcard ${cls}${p.photo ? '' : ' nopic'}${selected ? ' sel' : ''}${p.pending ? ' pending' : ''}`
                    + `${dim ? ' dim' : ''}${hit ? ' hit' : ''}${cur ? ' cur' : ''}`}>
      {children}
      {/* A BROKEN CHAIN LINK: two halves pulled apart, with a small burst
          where they parted. Drawn here rather than fetched — the reference was
          an iStock/Getty asset, which cannot go into an open-source repository headed
          for a public host whatever it looks like. This is the same idea in the
          app's own single-stroke style.

          It means one thing only: this person married INTO the family and that
          marriage ended. Not "married in" — half the tree married in, and the
          shape of the tree already says so. Not "divorced" either, or it would
          also mark the blood relative, who is still where they always were.
          The mark is for the person whose only link to this family was the
          marriage, once that link is gone. */}
      {marked && (
        <svg className="brokenlink" viewBox="0 0 24 24" aria-hidden="true"
             focusable="false">
          <title>{t('marriedInDivorced')}</title>
          <path d="M9.6 14.4 6.9 17.1a3.6 3.6 0 0 1-5.1-5.1l2.7-2.7"
                fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round"/>
          <path d="M14.4 9.6 17.1 6.9a3.6 3.6 0 0 1 5.1 5.1l-2.7 2.7"
                fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round"/>
          <path d="M12.9 6.2l1.1-2.6M17.8 11.1l2.6-1.1M6.2 12.9l-2.6 1.1M11.1 17.8l-1.1 2.6"
                fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/>
        </svg>
      )}
      <div className="txt">
        {/* Given name and surname on separate lines, always — a long
            Armenian surname otherwise pushed the given name out of view. */}
        <div className="nm">{p.names?.[0]?.given || '—'}</div>
        {!!p.names?.[0]?.surname && <div className="sn">{p.names[0].surname}</div>}
        {aka.length > 0 && <div className="aka" title={aka.join(', ')}>({aka.join(', ')})</div>}
        <div className="dt">{lifespan(p)}</div>
      </div>
      {/* NO PHOTOGRAPH, NO FRAME. This used to draw a hatched square for the
          205 people of 207 who have none, which is an empty box saying "there
          could have been a face here" over and over. The card is narrower
          instead — layout.ts measures the same way, per person, so elk reserves
          exactly this. */}
      {p.photo && <img className="ph" src={BASE + `/api/media/${p.photo}`} alt="" loading="lazy" />}
    </div>
  )
}

export const sexClass = (p: Person) => p.sex === 'M' ? 'm' : p.sex === 'F' ? 'f' : 'u'

/* Cards are React components, so they size to their content — which matters
   for names like "Гозала Григорьевна Арстамянц". The previous build clipped
   them at a fixed width. */
export const PersonNode = memo(({ data, selected }: any) => {
  const p: Person = data.person
  return (
    <PersonCard p={p} cls={sexClass(p)} marked={data.marked} dim={data.dim}
                hit={data.hit} cur={data.cur} selected={selected}>
      {/* Every handle has an explicit id and every edge names the handle it
          wants. Without ids React Flow picked whichever source handle came
          first, so parent stems left from the card's RIGHT edge and curled
          back — the stray loops in the render. */}
      <Handle type="target" id="t" position={Position.Top} />
      {/* THE MARRIAGE BOND MEETS THE MIDDLE of the card, which with one card
          height is also the middle of the text block. `--bond-mid` is set per
          layout in styles.css and must agree with layout.ts's `bondMid`. */}
      <Handle type="target" id="l" position={Position.Left}
              style={{ top: 'var(--bond-mid)' }} />
      <Handle type="source" id="r" position={Position.Right}
              style={{ top: 'var(--bond-mid)' }} />
      <Handle type="source" id="b" position={Position.Bottom} />
    </PersonCard>
  )
})

/* The join point between a couple and their children. Tiny on purpose: it is
   structure, not content. */
export const UnionNode = memo(({ data }: any) => (
  <div className="unode"
       style={{ '--stem': `${data?.stem ?? 20}px` } as any}>
    <Handle type="target" id="t" position={Position.Top} />
    <Handle type="source" id="b" position={Position.Bottom} />
  </div>
))
