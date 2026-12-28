/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../api'
import { t } from '../i18n'

/* Replaces window.prompt(). prompt() cannot validate, cannot offer a sex
   picker, blocks the whole page, and on iOS renders a cramped system sheet
   that ignores the app entirely. */
export function Modal({ title, onClose, children }: any) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    addEventListener('keydown', esc)
    // Only text inputs, never a <select>: focusing a select on iOS pops the
    // wheel picker open the moment the dialog appears. And skip autofocus
    // entirely on touch, where it would raise the keyboard over the form.
    const coarse = matchMedia('(pointer: coarse)').matches
    if (!coarse) ref.current?.querySelector<HTMLInputElement>('input:not([type=hidden])')?.focus()
    return () => removeEventListener('keydown', esc)
  }, [])
  return (
    <div className="modal-bg" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
      <div className="modal" ref={ref} role="dialog" aria-modal="true">
        {/* The ✕ IS `close` here — the one place in this app where that glyph
            is the right one — and it still needs a name: an icon-only control
            that says nothing to a screen reader is not a shorter label, it is
            no label. */}
        <header><b>{title}</b>
          <button className="btn sec" onClick={onClose}
                  title={t('close')} aria-label={t('close')}>✕</button>
        </header>
        <div className="mbody">{children}</div>
      </div>
    </div>
  )
}

/* THE CONFIRMATION, AS A PIECE (hmkit blocks/ui.md).
 *
 * It replaces `confirm()`, `prompt()` and `alert()` in the administration
 * sheet and the media panel. A native dialog cannot be styled, cannot say more
 * than one line, cannot be read in the app's own language on every platform,
 * and looks like nothing else here — which for a destructive verb is the worst
 * place to be unfamiliar. `prompt()` was the worst of the three: it was the
 * gate on REPLACING every tree in the instance.
 *
 * INLINE, NOT A SECOND MODAL. The admin panel is itself a sheet, and a dialog
 * over a dialog is how you end up unable to see what you are agreeing to. This
 * renders in place, under the row it belongs to, in the same `.confirmbox` the
 * person panel has used for "delete this person" since that existed — so the
 * app has ONE confirmation, not a native one and a hand-rolled one.
 *
 * Cancel first, the destructive verb second, and the verb is a WORD: the house
 * accent is a red-orange and `--danger` is its neighbour, so colour alone
 * cannot separate "the main action" from "the irreversible one".
 */
export function Confirm({ ask, detail, verb, typed, busy, onYes, onNo }: {
  /** The question, worded to be read rather than tapped through. */
  ask: ReactNode
  /** What it will actually do, if that is not obvious from the question. */
  detail?: ReactNode
  /** The destructive button's word. */
  verb: string
  /** Require this word to be typed first — for the ones with no undo. */
  typed?: string
  busy?: boolean
  onYes: () => void
  onNo: () => void
}) {
  const [word, setWord] = useState('')
  const ok = !typed || word.trim().toUpperCase() === typed.toUpperCase()
  return (
    <div className={'confirmbox' + (typed ? ' hard' : '')}>
      <b>{ask}</b>
      {detail !== undefined && <div className="hint">{detail}</div>}
      {typed && (
        <input value={word} onChange={e => setWord(e.target.value)}
               placeholder={typed} autoCapitalize="characters" autoCorrect="off" />
      )}
      <div className="chips">
        <button className="btn sec" onClick={onNo}>{t('cancel')}</button>
        <button className="btn danger" disabled={busy || !ok} onClick={onYes}>{verb}</button>
      </div>
    </div>
  )
}

/* `treeId` on these forms is a hint, not the mechanism.
 *
 * The server derives a new relative's tree from the person they are attached
 * to (tools.inherit_trees), because these forms open from a card and a card
 * does not always know which tab is showing — and on the "all trees" tab there
 * is no single answer to pass. Sending it anyway means the record is filed
 * correctly at the moment it is created rather than a request later, which
 * matters if the second call fails: what is left behind is then a person in a
 * tree, not a person nobody can reach. 0 is a fine value; the server reads it
 * as "you tell me". */
export function AddChildForm({ unionId, parentId, treeId, onDone, onClose }: any) {
  const [f, setF] = useState({ given: '', surname: '', sex: 'U', birth: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  /* An existing person can be attached as a child, which this form could not do
     — so re-parenting somebody meant creating a duplicate. That is not
     hypothetical: it is exactly how this tree ended up with two people called
     Эдгар Минасян, one under each of their father's marriages. */
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<any[] | null>(null)
  const timer = useRef<any>(null)

  useEffect(() => {
    clearTimeout(timer.current)
    if (q.trim().length < 2) { setHits(null); return }
    timer.current = setTimeout(async () => setHits(await api.search(q.trim())), 250)
    return () => clearTimeout(timer.current)
  }, [q])

  async function attach(child_id: number) {
    setBusy(true); setErr('')
    try {
      await api.addChild({ child_id, union_id: unionId,
                           parent_id: unionId ? null : parentId }, parentId)
      onDone()
    } catch (e: any) { setErr(e.message || String(e)) } finally { setBusy(false) }
  }

  async function go(e: any) {
    e.preventDefault()
    if (!f.given.trim() || busy) return
    setBusy(true); setErr('')
    try {
      await api.addChild({ ...f, union_id: unionId, parent_id: unionId ? null : parentId,
                           tree_id: treeId }, parentId)
      onDone()
    } catch (e: any) { setErr(e.message || String(e)) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={go}>
      <label className="f">{t('existingPerson')}</label>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder={t('startTyping')}
             autoCapitalize="none" />
      {hits && hits.length > 0 && (
        <div className="picklist">
          {hits.slice(0, 10).map((h: any) => (
            <button key={h.id} type="button" className="pick" disabled={busy}
                    onClick={() => attach(h.id)}>
              <b>{h.name}</b>
              <span>{h.birth_text || '—'}
                {h.parents?.length ? ' · ' + t('parents') + ': ' + h.parents.join(', ') : ''}</span>
            </button>
          ))}
        </div>
      )}
      {q.trim().length >= 2 && hits && hits.length === 0 &&
        <div className="hint">{t('nobodyFound')}</div>}
      {err && <div className="err">{err}</div>}

      <label className="f" style={{ marginTop: 14 }}>{t('orNewPerson')}</label>
      <label className="f">{t('name')} *</label>
      <input value={f.given} onChange={e => setF({ ...f, given: e.target.value })}
             placeholder="…" />
      <label className="f">{t('surname')}</label>
      <input value={f.surname} onChange={e => setF({ ...f, surname: e.target.value })} />
      <label className="f">{t('sex')}</label>
      <div className="segmented">
        {[['M', t('boy')], ['F', t('girl')], ['U', t('unknownSex')]].map(([v, l]) => (
          <button key={v} type="button" className={f.sex === v ? 'on' : ''}
                  onClick={() => setF({ ...f, sex: v })}>{l}</button>
        ))}
      </div>
      <label className="f">{t('birthDate')}</label>
      <input value={f.birth} onChange={e => setF({ ...f, birth: e.target.value })}
             placeholder="03.03.2011 · 03.2011 · 2011" inputMode="numeric" />
      <div className="hint">{t('yearOnlyHint')}</div>
      <div className="chips" style={{ marginTop: 16 }}>
        <button className="btn" disabled={busy || !f.given.trim()}>
          {busy ? t('adding') : t('add')}
        </button>
        <button type="button" className="btn sec" onClick={onClose}>{t('cancel')}</button>
      </div>
    </form>
  )
}

export function AddParentForm({ personId, treeId, onDone, onClose }: any) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<any[] | null>(null)
  const [f, setF] = useState({ given: '', surname: '', sex: 'U', birth: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const timer = useRef<any>(null)

  useEffect(() => {
    clearTimeout(timer.current)
    if (q.trim().length < 2) { setHits(null); return }
    timer.current = setTimeout(async () => setHits(await api.search(q.trim())), 250)
    return () => clearTimeout(timer.current)
  }, [q])

  async function attach(parent_id?: number) {
    setErr(''); setBusy(true)
    try {
      await api.addParent(personId, parent_id ? { parent_id } : { ...f, tree_id: treeId })
      onDone()
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <div>
      <label className="f">{t('existingPerson')}</label>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder={t('startTyping')}
             autoCapitalize="none" />
      {hits && hits.length > 0 && (
        <div className="picklist">
          {hits.slice(0, 10).map(h => (
            <button key={h.id} className="pick" disabled={busy} onClick={() => attach(h.id)}>
              <b>{h.name}</b>
              <span>{h.birth_text || '—'}{h.parents?.length ? ' · ' + h.parents.join(', ') : ''}</span>
            </button>
          ))}
        </div>
      )}
      <label className="f" style={{ marginTop: 14 }}>{t('orNewPerson')}</label>
      <input value={f.given} onChange={e => setF({ ...f, given: e.target.value })}
             placeholder={t('name')} />
      <input style={{ marginTop: 8 }} value={f.surname} placeholder={t('surname')}
             onChange={e => setF({ ...f, surname: e.target.value })} />
      <div className="segmented" style={{ marginTop: 8 }}>
        {[['M', t('male')], ['F', t('female')], ['U', t('unknownSex')]].map(([v, l]) => (
          <button key={v} type="button" className={f.sex === v ? 'on' : ''}
                  onClick={() => setF({ ...f, sex: v as string })}>{l}</button>
        ))}
      </div>
      <input style={{ marginTop: 8 }} value={f.birth} placeholder={t('birthDate')}
             inputMode="numeric" onChange={e => setF({ ...f, birth: e.target.value })} />
      <div className="chips">
        <button className="btn" disabled={busy || !f.given.trim()} onClick={() => attach()}>
          {busy ? t('adding') : t('add')}
        </button>
        <button className="btn sec" onClick={onClose}>{t('cancel')}</button>
      </div>
      {err && <div className="warnbox" style={{ background: '#ffebee', borderColor: '#ef9a9a' }}>{err}</div>}
    </div>
  )
}

export function AddSpouseForm({ personId, treeId, onDone, onClose }: any) {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<any[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [sex, setSex] = useState('U')
  // NOT `t` — that is the translator, imported at the top of this file. Naming
  // the debounce timer `t` shadowed it for the whole component and every
  // t('…') below became a call on a ref: this form threw the moment it opened.
  const timer = useRef<any>(null)

  useEffect(() => {
    clearTimeout(timer.current)
    if (q.trim().length < 2) { setHits(null); return }
    timer.current = setTimeout(async () => setHits(await api.search(q.trim())), 250)
    return () => clearTimeout(timer.current)
  }, [q])

  async function pick(otherId: number) {
    setBusy(true)
    try { await api.addUnion({ a_id: personId, b_id: otherId }); onDone() }
    finally { setBusy(false) }
  }
  /* This is the call that produced two invisible husbands. It created the
     person with no tree at all, so the marriage was recorded, the card was
     not, and the tree looked as though nothing had happened. Both halves of
     the fix are live: the tree goes up with the person, and the union puts a
     tree-less partner into the anchor's trees regardless. */
  async function createNew() {
    setBusy(true)
    try {
      await api.addSpouse(personId, { given: q.trim(), sex, tree_id: treeId })
      onDone()
    } finally { setBusy(false) }
  }

  return (
    <div>
      <label className="f">{t('spouseName')}</label>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder={t('startTyping')} />
      {/* One field, two outcomes — and it has to SAY so. The search and the
          "create" button are the same input, which is neat and completely
          invisible: the box looked like a name field, so nobody discovered
          that an existing person could be married in at all. */}
      <div className="hint">{t('spouseSearchHint')}</div>
      {hits && hits.length > 0 && (
        <>
          <div className="hint" style={{ marginTop: 10 }}>
            {t('foundInTree')}
          </div>
          <div className="picklist">
            {hits.slice(0, 12).map(h => (
              <button key={h.id} className="pick" disabled={busy} onClick={() => pick(h.id)}>
                <b>{h.name}</b>
                <span>{h.birth_text || '—'}{h.parents?.length ? ' · ' + t('parents') + ': ' + h.parents.join(', ') : ''}</span>
              </button>
            ))}
          </div>
        </>
      )}
      {q.trim().length >= 2 && hits && hits.length === 0 &&
        <div className="hint" style={{ marginTop: 10 }}>{t('nobodyFound')}</div>}
      {q.trim().length >= 2 && (
        <>
          <label className="f" style={{ marginTop: 14 }}>{t('orCreate')}</label>
          <div className="segmented">
            {[['M', t('male')], ['F', t('female')], ['U', t('unknownSex')]].map(([v, l]) => (
              <button key={v} type="button" className={sex === v ? 'on' : ''}
                      onClick={() => setSex(v)}>{l}</button>
            ))}
          </div>
          <div className="chips" style={{ marginTop: 12 }}>
            <button className="btn" disabled={busy} onClick={createNew}>
              {t('createAndLink')} «{q.trim()}»
            </button>
            <button className="btn sec" onClick={onClose}>{t('cancel')}</button>
          </div>
        </>
      )}
    </div>
  )
}
