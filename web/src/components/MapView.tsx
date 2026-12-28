/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useRef, useState } from 'react'
import { api, type Graph, type Person } from '../api'
import { PersonCard, sexClass } from './PersonNode'
import { t } from '../i18n'

/* MapLibre is loaded on demand.
 *
 * It is ~200KB gzipped — as much again as the rest of the app — and most
 * sessions never open the map. A static import would make everyone pay for it
 * on first paint, on a phone, before they see a single card. */
export function MapView({ treeId, matches, only, graph, onShowInTree }: {
  treeId: number; matches: Set<number> | null
  /** Who may be shown at all (the options' Living only); null is everybody. */
  only: Set<number> | null; graph: Graph | null
  /** Hand this person to the tree view. NOT `onSelect` — tapping a pin used to
   *  open the details panel over the map, which is a different question from
   *  the one being asked. See `picked` below. */
  onShowInTree: (id: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const [msg, setMsg] = useState<string>('')
  const [count, setCount] = useState<number | null>(null)
  /* The person whose pin was tapped. A card on the map, not the details panel:
     tapping a pin asks "who is this?", and answering it by covering the map
     with a full editing panel loses the thing you were looking at. */
  const [picked, setPicked] = useState<number | null>(null)

  useEffect(() => {
    let map: any = null
    let dead = false
    ;(async () => {
      /* CLEAR THE MESSAGE FIRST. It used to be set and never reset, so the
         first time a search matched somebody with no place the panel said so
         — and went on saying so over a perfectly good map for the rest of the
         session, through every later query and through clearing the search.
         Measured: search a person with no place, then one with a place, then
         clear it; pins went 0 -> 1 -> 2 while the message never moved. */
      setMsg(''); setCount(null)
      const [cfg, every] = await Promise.all([api.mapConfig(), api.mapPoints(treeId)])
      if (dead) return
      const all = only ? every.filter((p: any) => only.has(p.id)) : every
      // Same rule as the other views: a search narrows what is shown.
      const pts = matches && matches.size
        ? all.filter((p: any) => matches.has(p.id)) : all
      setCount(pts.length)
      if (matches && matches.size && !pts.length) { setMsg(t('mapNoMatches')); return }
      if (!cfg.style) { setMsg(t('mapNotConfigured')); return }
      if (!pts.length) { setMsg(t('mapNoPlaces')); return }

      const maplibre = (await import('maplibre-gl')).default
      await import('maplibre-gl/dist/maplibre-gl.css')
      if (dead || !box.current) return

      map = new maplibre.Map({
        container: box.current,
        style: cfg.style,
        attributionControl: { compact: true },
      })
      map.addControl(new maplibre.NavigationControl({ showCompass: false }), 'bottom-left')

      const bounds = new maplibre.LngLatBounds()
      for (const p of pts) {
        const el = document.createElement('button')
        el.className = 'mpin ' + (p.sex === 'M' ? 'm' : p.sex === 'F' ? 'f' : 'u')
        el.title = p.name + (p.place ? ' — ' + p.place : '')
        el.setAttribute('aria-label', el.title)
        el.onclick = () => setPicked(p.id)
        /* No maplibre Popup. It would be a second way of drawing a person —
           and a hand-built copy of the card's markup drifts from the real one
           within a release, which this project has paid for more than once. The
           card below is the SAME COMPONENT the canvas draws. */
        new maplibre.Marker({ element: el }).setLngLat([p.lon, p.lat]).addTo(map)
        bounds.extend([p.lon, p.lat])
      }
      map.fitBounds(bounds, { padding: 60, maxZoom: 12, duration: 0 })
    })().catch(e => setMsg(String(e?.message || e)))
    return () => { dead = true; if (map) map.remove() }
  }, [treeId, matches, only])

  // A pin that is no longer on the map must not leave its card behind.
  useEffect(() => { setPicked(null) }, [treeId, matches, only])

  const person: Person | undefined = picked == null ? undefined
    : graph?.people.find(x => x.id === picked)

  return (
    <div className="canvas mapwrap">
      <div ref={box} className="mapbox" />
      {msg && <div className="center"><div className="mapmsg">{msg}</div></div>}
      {count === 0 && !msg && <div className="center">{t('mapNoPlaces')}</div>}
      {/* The card sits over the map rather than replacing it, low enough to
          leave the pin visible — a place card, the way every maps app does it,
          because the question "who is this?" should not cost you the view you
          were reading. */}
      {person && (
        <div className="mapcard">
          <PersonCard p={person} cls={sexClass(person)} />
          <div className="mapcardact">
            <button className="btn sec" onClick={() => onShowInTree(person.id)}
                    title={t('showInTree')} aria-label={t('showInTree')}>
              {/* The same mark the tree view's own tab carries, so "this takes
                  you to the tree" needs no explaining. */}
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"
                   focusable="false">
                <g fill="none" stroke="currentColor" strokeWidth="1.8"
                   strokeLinecap="round">
                  <circle cx="12" cy="4.6" r="2.6" />
                  <circle cx="5.4" cy="19.4" r="2.6" />
                  <circle cx="18.6" cy="19.4" r="2.6" />
                  <path d="M12 7.2v4.4M5.4 16.8v-2.6h13.2v2.6M12 11.6v2.6" />
                </g>
              </svg>
            </button>
            <button className="btn sec" onClick={() => setPicked(null)}
                    aria-label={t('close')}>✕</button>
          </div>
        </div>
      )}
    </div>
  )
}
