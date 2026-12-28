/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useRef, useState } from 'react'
import { api, type Place } from '../api'
import { t } from '../i18n'

/* Social handles live on the person page only, never on the card — a card is
 * a name and two dates, and the tree stops being readable the moment it also
 * carries contact details. */
/* WHERE SOMEBODY IS FROM — picked from a list, never typed as coordinates.
 *
 * What this replaced, and why it had to go: a free-text address, two number
 * fields called `lat` and `lon`, and a lookup button that only appeared when
 * an external geocoder was configured. It never was. Measured on the live
 * database the day this was written: **2 people of 207 had a place at all and
 * ZERO had coordinates.** The map had been empty for the entire life of the
 * feature, because the only route to a pin was to find a latitude yourself and
 * type it in. That is not a feature people failed to use; it asked for
 * something nobody has.
 *
 * Now: type two letters, pick from the list. 250 countries and 34,107 cities
 * ship with the app, so completion works with the network down, cannot be rate
 * limited, and — the part that matters most for a family's private history —
 * **nothing about where a living relative lives leaves this machine.**
 *
 * The client sends a KEY and never a label or a coordinate. The server derives
 * both from the same bundled row, so a stored place always exists in the list
 * and always agrees with its own pin, and the NAME is resolved per reader: the
 * same person is `Ереван` in Russian and `Երևան` in Armenian with nothing
 * re-entered.
 */
export function PlacePanel({ personId, place, address, onChanged }: {
  personId: number; place?: Place | null; address?: string | null; onChanged: () => void
}) {
  const [q, setQ] = useState('')
  const [sugg, setSugg] = useState<Place[]>([])
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState(false)
  const timer = useRef<any>(null)
  const seq = useRef(0)

  useEffect(() => { setQ(''); setSugg([]); setOpen(false) }, [personId, place?.key, address])

  /* 200ms, and two characters. Shorter than the 350ms the old field used,
     because that delay was politeness to somebody else's geocoder and this
     reads a local file — the only cost now is a query the server answers off
     an index. */
  useEffect(() => {
    clearTimeout(timer.current)
    const term = q.trim()
    if (term.length < 2) { setSugg([]); return }
    timer.current = setTimeout(async () => {
      /* A sequence number, because keystrokes race: type `ере`, then `ерев`,
         and the two requests can land in either order — without this the list
         under `ерев` is sometimes the answer to `ере`. */
      const mine = ++seq.current
      try {
        const r = await api.places(term)
        if (mine === seq.current) { setSugg(r.results || []); setOpen(true) }
      } catch { if (mine === seq.current) setSugg([]) }
    }, 200)
    return () => clearTimeout(timer.current)
  }, [q])

  async function pick(p: Place) {
    setBusy(true)
    try { await api.setPlace(personId, { place_key: p.key }, p.label); setQ(''); setOpen(false); onChanged() }
    finally { setBusy(false) }
  }
  async function clear() {
    setBusy(true)
    try { await api.setPlace(personId, {}); setQ(''); setOpen(false); onChanged() }
    finally { setBusy(false) }
  }
  /* The free-text fallback. A village that is not in a list of places over
     15,000 people, or a house that no longer stands, is still worth recording
     — and it is stored WITHOUT coordinates, which is the honest outcome: no
     pin rather than a pin in the wrong place. */
  async function keepTyped() {
    const v = q.trim()
    if (!v) return
    setBusy(true)
    try { await api.setPlace(personId, { address: v }); setQ(''); setOpen(false); onChanged() }
    finally { setBusy(false) }
  }

  const current = place?.label || address || ''

  return (
    <>
      <label className="f" style={{ marginTop: 18 }}>{t('place')}</label>
      {!!current && (
        <div className="chips">
          <span className="chip">
            {current}
            {!place && <i className="hint"> · {t('placeNotOnMap')}</i>}
            <button onClick={clear} disabled={busy} aria-label={t('remove')}>✕</button>
          </span>
        </div>
      )}
      <input value={q} onChange={e => setQ(e.target.value)}
             placeholder={current ? t('placeChange') : t('placePlaceholder')}
             autoComplete="off" autoCorrect="off" spellCheck={false}
             onFocus={() => setOpen(true)} />
      {open && sugg.length > 0 && (
        <div className="picklist">
          {sugg.map(p => (
            <button key={p.key} type="button" className="pick" disabled={busy}
                    onClick={() => pick(p)}>
              <b>{p.name}</b>
              {/* A city is shown with its country, because `Москва` exists in
                  Russia and in Idaho and the list has to be choosable without
                  a second thought. */}
              {p.country && <span className="hint"> {p.country}</span>}
            </button>
          ))}
        </div>
      )}
      {open && q.trim().length >= 2 && sugg.length === 0 && (
        <div className="picklist">
          <button type="button" className="pick" disabled={busy} onClick={keepTyped}>
            {/* t() takes no parameters here, so the typed text is rendered
                beside the phrase rather than interpolated into it. */}
            <b>{t('placeKeep')} “{q.trim()}”</b>
            <span className="hint"> {t('placeKeepHint')}</span>
          </button>
        </div>
      )}
      <div className="hint">{t('placeHint')}</div>
    </>
  )
}

export function SocialPanel({ personId, links, onChanged }: {
  personId: number; links: Record<string, string>; onChanged: () => void
}) {
  const [fields, setFields] = useState<any[]>([])
  const [v, setV] = useState<Record<string, string>>(links || {})
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)

  // The worker keeps this list for offline (public/sw.js); should it still
  // fail, the links already filed are shown under their own keys.
  useEffect(() => {
    api.socialFields().then(setFields)
      .catch(() => setFields(Object.keys(links || {}).map(k => ({ key: k, label: k, prefix: '' }))))
  }, [])
  useEffect(() => { setV(links || {}); setDirty(false) }, [personId, links])

  async function save() {
    setBusy(true)
    try { await api.setLinks(personId, v); setDirty(false); onChanged() }
    finally { setBusy(false) }
  }

  const filled = fields.filter(f => (v[f.key] || '').trim())
  const empty = fields.filter(f => !(v[f.key] || '').trim())
  const [showAll, setShowAll] = useState(false)
  const shown = showAll ? fields : filled

  return (
    <>
      <label className="f" style={{ marginTop: 18 }}>{t('socialLinks')}</label>
      {shown.map(f => (
        <div className="sociRow" key={f.key}>
          <label className="k">{f.label}</label>
          <div className="inp">
            {f.prefix && <span className="pre">{f.prefix}</span>}
            <input value={v[f.key] || ''} autoCapitalize="none" spellCheck={false}
                   inputMode={f.prefix === '+' ? 'tel' : 'text'}
                   onChange={e => { setV({ ...v, [f.key]: e.target.value }); setDirty(true) }} />
          </div>
        </div>
      ))}
      {!showAll && empty.length > 0 && (
        <button className="btn sec" style={{ marginTop: 8 }} onClick={() => setShowAll(true)}>
          + {empty.length}
        </button>
      )}
      {dirty && (
        <div className="chips">
          <button className="btn" disabled={busy} onClick={save}>
            {busy ? t('saving') : t('save')}
          </button>
        </div>
      )}
      <div className="hint">{t('socialHint')}</div>
    </>
  )
}
