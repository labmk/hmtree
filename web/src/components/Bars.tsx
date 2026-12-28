/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { t } from '../i18n'
import { icon } from '../vendor/icons'
import '../vendor/bars.css'

/* THE SHARED BARS (hmkit design/maui.md), drawn by React. The markup is that of hmkit ui/bars.py and the look is
 * the vendored ui/bars.css, so the header is the same one every app of the household has. ui/bars.js is not used:
 * it replaces the page's <main> and turns the page over, and here React owns the page.
 *
 * What an app decides is what stands in each place, never the places: the way home, the name with one line under
 * it, the sections, the search, the options, the tools, and the account last. */
export type Entry = 'rule' | {
  key: string; label: string; run: () => void
  /** One of a choice: ticked when it is the current one. */
  on?: boolean
  /** The menu stays open, for a switch whose effect is behind it. */
  stay?: boolean
}

const Ico = ({ name }: { name: string }) => <i className="icobox" dangerouslySetInnerHTML={{ __html: icon(name, { size: 22, cls: 'ico' }) }} />

export function Menu({ name, label, items, cls = '', dot }: {
  name: string; label: string; items: Entry[]; cls?: string; dot?: boolean
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDetailsElement>(null)
  /* `pointerdown` rather than `click`: a menu that waits for the full click stays open under the thing the person
     was reaching for, so the first press is spent closing it. Escape gives the focus back to the button. */
  useEffect(() => {
    if (!open) return
    const away = (e: Event) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { setOpen(false); box.current?.querySelector('summary')?.focus() }
    }
    addEventListener('pointerdown', away, true)
    addEventListener('keydown', esc)
    return () => { removeEventListener('pointerdown', away, true); removeEventListener('keydown', esc) }
  }, [open])
  return (
    <details className={'hdr-menu ' + cls} open={open} ref={box}>
      <summary className="b" aria-haspopup="menu" aria-expanded={open} aria-label={label} title={label}
               onClick={e => { e.preventDefault(); setOpen(v => !v) }}>
        <Ico name={name} />{dot && <i className="dot" />}
      </summary>
      <div className="hdr-panel" role="menu" aria-label={label}>
        {items.map((it, i) => it === 'rule' ? <hr role="none" key={i} /> : (
          <button type="button" key={it.key} data-act={it.key}
                  role={it.on === undefined ? 'menuitem' : 'menuitemradio'} aria-checked={it.on}
                  onClick={() => { if (!it.stay) setOpen(false); it.run() }}>
            {it.label}{it.on && <Ico name="check" />}
          </button>
        ))}
      </div>
    </details>
  )
}

type Tab = { key: string; label: string; href: string; on: boolean; n?: number; go: () => void }

const Tabs = ({ cls, label, tabs }: { cls: string; label: string; tabs: Tab[] }) => {
  const strip = useRef<HTMLElement>(null)
  /* The open one is in sight: a strip that overflows hides precisely the one that says where you are. */
  const at = tabs.find(x => x.on)?.key
  useEffect(() => {
    strip.current?.querySelector('.on')?.scrollIntoView({ inline: 'nearest', block: 'nearest' })
  }, [at, tabs.length])
  return (
    <nav className={cls} aria-label={label} ref={strip}>
      {tabs.map(x => (
        <a key={x.key} href={x.href} data-tab={x.key} className={x.on ? 'on' : undefined} aria-current={x.on ? 'page' : undefined}
           onClick={e => { if (!e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); x.go() } }}>
          {x.label}{!!x.n && <span className="n">{x.n}</span>}
        </a>
      ))}
    </nav>
  )
}

export function Bars({ name, context, onContext, contextLabel, sections, subjects, q, onQ, onEnter, options, tools, account }: {
  name: string
  context: string
  /** The line under the name answers a tap while there is something to do about it: the next match, or a retry. */
  onContext?: () => void; contextLabel?: string
  sections: Tab[]; subjects: Tab[]
  q: string; onQ: (q: string) => void; onEnter: () => void
  options?: ReactNode; tools?: ReactNode; account: ReactNode
}) {
  const [finding, setFinding] = useState(false)
  const field = useRef<HTMLInputElement>(null)
  useEffect(() => { document.body.classList.toggle('finding', finding) }, [finding])
  /* The field stands on the keyboard: iOS moves the visual viewport and leaves the page's own height as it was. */
  useEffect(() => {
    const v = window.visualViewport
    if (!v) return
    const kb = () => document.documentElement.style.setProperty('--kb',
      Math.max(0, Math.round(innerHeight - v.height - v.offsetTop)) + 'px')
    v.addEventListener('resize', kb); v.addEventListener('scroll', kb)
    return () => { v.removeEventListener('resize', kb); v.removeEventListener('scroll', kb) }
  }, [])
  const shut = () => { onQ(''); setFinding(false); field.current?.blur() }
  /* From wherever the focus is: a tap on the line under the name takes it out of the field. */
  useEffect(() => {
    if (!finding) return
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.modal-bg')) shut() }
    addEventListener('keydown', esc)
    return () => removeEventListener('keydown', esc)
  })
  return (
    <header className="top">
      <div className="toprow">
        {/* <hm-bar> puts HMC's own button first in this slot; the link behind it is the same way home for the
            moment before that. */}
        <div className="lead" data-hm-bar-slot="b hmc"><a className="b hmc hmc0" href="/_hmc/" aria-label="HMC">HMC</a></div>
        <div className="name">
          <h1>{name}</h1>
          <p id="context" role="status">{onContext
            ? <button type="button" onClick={onContext} title={contextLabel}>{context}</button> : context}</p>
        </div>
        {sections.length > 1 && <Tabs cls="pill" label={t('barSections')} tabs={sections} />}
        <span className="sp" />
        <form className="find" role="search" onSubmit={e => { e.preventDefault(); onEnter() }}>
          <Ico name="search" />
          <input ref={field} type="search" value={q} placeholder={t('search')} aria-label={t('search')} autoCapitalize="none"
                 autoComplete="off" enterKeyHint="search" onChange={e => onQ(e.target.value)} onFocus={() => setFinding(true)} />
          <button type="button" className="findx" onClick={shut} aria-label={t('clearSearch')} title={t('clearSearch')}><Ico name="close" /></button>
        </form>
        {/* The class goes on by hand first: iOS opens the keyboard only for a focus made inside the press itself, and the
            field is not drawn before the class is on. */}
        <button type="button" className="b findbtn" aria-label={t('search')} title={t('search')}
                onClick={() => { document.body.classList.add('finding'); setFinding(true); field.current?.focus() }}><Ico name="search" /></button>
        {options}{tools}{account}
      </div>
      {subjects.length > 1 && <Tabs cls="subjects" label={t('trees')} tabs={subjects} />}
    </header>
  )
}
