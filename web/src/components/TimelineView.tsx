/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'

/* Lifespan chart: one row per person, a bar from birth to death.
 *
 * Built by hand rather than with a Gantt library — the shape is a rectangle
 * per row against a shared year axis, and a chart library would cost more
 * bytes than the whole view.
 *
 * Two honesties the view has to carry: people with only ONE date get an open
 * bar (still living, or a death with no birth), and people with no dates at
 * all are counted rather than silently dropped. */
const ROW = 26

export function TimelineView({ treeId, matches, only, onSelect }: {
  treeId: number; matches: Set<number> | null; only: Set<number> | null; onSelect: (id: number) => void
}) {
  const [d, setD] = useState<any>(null)
  const [zoom, setZoom] = useState(6)          // px per year
  const wrap = useRef<HTMLDivElement>(null)

  useEffect(() => { api.timeline(treeId).then(setD) }, [treeId])

  const model = useMemo(() => {
    if (!d) return null
    const now = new Date().getFullYear()
    // Searching filters the timeline instead of highlighting it: a bar chart
    // with three of forty rows tinted is harder to read than a chart with
    // three rows in it.
    const all = only ? d.people.filter((p: any) => only.has(p.id)) : d.people
    const src = matches && matches.size
      ? all.filter((p: any) => matches.has(p.id)) : all
    if (!src.length) return { rows: [], lo: 0, hi: 0, empty: true }
    const rows = src.map((p: any) => {
      const from = p.birth_y ?? p.death_y
      const to = p.death_y ?? (p.birth_y && now - p.birth_y < 110 ? now : p.birth_y)
      return { ...p, from, to, open: !p.death_y, unknownStart: !p.birth_y }
    })
    const min = Math.min(...rows.map((r: any) => r.from))
    const max = Math.max(...rows.map((r: any) => r.to))
    const lo = Math.floor(min / 10) * 10, hi = Math.ceil(max / 10) * 10
    return { rows, lo, hi }
  }, [d, matches, only])

  if (!d) return <div className="canvas"><div className="center"><span className="spin" /></div></div>
  if (!model || !model.rows.length) {
    return <div className="canvas"><div className="center">{t('timelineNoDates')}</div></div>
  }

  const { rows, lo, hi } = model
  const W = (hi - lo) * zoom
  const decades: number[] = []
  for (let y = lo; y <= hi; y += 10) decades.push(y)

  return (
    <div className="canvas tlwrap">
      <div className="tlbar">
        <span>{rows.length} {t('withDates')}</span>
        {d.undated > 0 && <span className="warn">· {d.undated} {t('withoutDates')}</span>}
        <span className="spacer" />
        {/* A glyph is not a label, even an obvious one: "button, button" is
            what a screen reader had here. */}
        <button className="btn sec" onClick={() => setZoom(z => Math.max(2, z - 2))}
                title={t('zoomOut')} aria-label={t('zoomOut')}>−</button>
        <button className="btn sec" onClick={() => setZoom(z => Math.min(24, z + 2))}
                title={t('zoomIn')} aria-label={t('zoomIn')}>+</button>
      </div>
      <div className="tlscroll" ref={wrap}>
        <div className="tlinner" style={{ width: W + 190 }}>
          <div className="tlaxis" style={{ marginLeft: 190, width: W }}>
            {decades.map(y => (
              <span key={y} className="tick" style={{ left: (y - lo) * zoom }}>{y}</span>
            ))}
          </div>
          {rows.map((r: any, i: number) => (
            /* BANDED ROWS. A birth in 1985 puts the bar most of a screen to
               the right of the name, and with 44 rows of plain background the
               eye loses the line between them — reported from a phone as "hard
               to track which line belongs to whom". The band spans the whole
               scrollable width, so it is still under the bar wherever the bar
               is; `.tlname` is sticky and paints over its own part of it. */
            <div className={'tlrow' + (i % 2 ? ' alt' : '')} key={r.id}
                 style={{ top: i * ROW + 26 }}>
              <button className="tlname" onClick={() => onSelect(r.id)} title={r.name}>
                {r.name}
              </button>
              <div className="tltrack" style={{ width: W }}>
                <div className={'tlbarr ' + (r.sex === 'M' ? 'm' : r.sex === 'F' ? 'f' : 'u')
                                + (r.open ? ' open' : '') + (r.unknownStart ? ' ustart' : '')}
                     style={{ left: (r.from - lo) * zoom,
                              width: Math.max(3, (r.to - r.from) * zoom) }}>
                  <span className="lbl">
                    {r.unknownStart ? '?' : r.from}–{r.open ? '' : r.to}
                  </span>
                </div>
              </div>
            </div>
          ))}
          <div style={{ height: rows.length * ROW + 60 }} />
        </div>
      </div>
    </div>
  )
}
