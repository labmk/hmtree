/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useRef, useState } from 'react'
import { api, primaryName, type Graph } from '../api'
import { t } from '../i18n'
import { Modal } from './Dialog'

type Rel = 'child' | 'spouse' | 'parent' | 'alone'

/* One place to add a person, whatever their relationship.
 *
 * Adding a child or a spouse was reachable only from an already-open card, and
 * adding a PARENT was not possible at all — which made the very first person of
 * an older generation impossible to enter without editing the database. */
export function AddPersonDialog({ graph, trees, treeId, anchorId, presetRel, onClose, onDone }: {
  graph: Graph | null; trees: any[]; treeId: number; anchorId: number | null
  /** Chosen on the canvas by the radial menu, which already asked "what kind
   *  of relative". Arriving with it set means the dialog opens on the right
   *  form instead of asking the same question a second time. */
  presetRel?: Rel | null
  onClose: () => void; onDone: (id?: number) => void
}) {
  const [rel, setRel] = useState<Rel>(presetRel || (anchorId ? 'child' : 'alone'))
  const [anchor, setAnchor] = useState<number | null>(anchorId)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<any[] | null>(null)
  const [f, setF] = useState({ given: '', surname: '', sex: 'U', birth: '' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const timer = useRef<any>(null)

  /* On the "all trees" tab treeId is 0, and a person with a relative is fine —
   * the server files them alongside that relative. A person with NO relative
   * has nothing to be filed alongside, and 0 used to mean they were created
   * into no tree at all and vanished. So that is the one case that has to ask.
   */
  const live = trees.filter(x => !x.archived)
  const [tree, setTree] = useState<number>(treeId || (live.length === 1 ? live[0].id : 0))
  const mustPickTree = rel === 'alone' && !tree

  const anchorName = anchor
    ? primaryName(graph?.people.find(p => p.id === anchor)) : ''

  useEffect(() => {
    clearTimeout(timer.current)
    if (q.trim().length < 2) { setHits(null); return }
    timer.current = setTimeout(async () => setHits(await api.search(q.trim())), 250)
    return () => clearTimeout(timer.current)
  }, [q])

  const needsAnchor = rel !== 'alone'

  async function go() {
    setErr('')
    if (!f.given.trim()) return
    if (needsAnchor && !anchor) { setErr(t('pickRelative')); return }
    if (mustPickTree) { setErr(t('pickTree')); return }
    setBusy(true)
    try {
      let newId: number | undefined
      if (rel === 'alone') {
        newId = (await api.createPerson({ ...f, tree_id: tree })).id
      } else if (rel === 'child') {
        const r = await api.addChild({ ...f, parent_id: anchor, tree_id: tree })
        newId = r.id
      } else if (rel === 'spouse') {
        newId = (await api.addSpouse(anchor!, { ...f, tree_id: tree })).id
      } else {
        const r = await api.addParent(anchor!, { ...f, tree_id: tree })
        newId = r.parent_id
      }
      onDone(newId)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <Modal title={t('addPerson')} onClose={onClose}>
      <label className="f">{t('relationship')}</label>
      <div className="segmented wrap">
        {([['child', 'relChild'], ['spouse', 'relSpouse'],
           ['parent', 'relParent'], ['alone', 'relAlone']] as const).map(([v, k]) => (
          <button key={v} type="button" className={rel === v ? 'on' : ''}
                  onClick={() => setRel(v)}>{t(k)}</button>
        ))}
      </div>

      {needsAnchor && (
        <>
          <label className="f">{t('relativeOf')}</label>
          {anchor ? (
            <div className="anchorbox">
              <b>{anchorName}</b>
              <button className="btn sec" onClick={() => { setAnchor(null); setQ('') }}>
                {t('change')}
              </button>
            </div>
          ) : (
            <>
              <input value={q} onChange={e => setQ(e.target.value)}
                     placeholder={t('startTyping')} autoCapitalize="none" />
              {hits && hits.length > 0 && (
                <div className="picklist">
                  {hits.slice(0, 10).map(h => (
                    <button key={h.id} className="pick" onClick={() => { setAnchor(h.id); setQ('') }}>
                      <b>{h.name}</b>
                      <span>{h.birth_text || '—'}
                        {h.parents?.length ? ' · ' + h.parents.join(', ') : ''}</span>
                    </button>
                  ))}
                </div>
              )}
              {hits && hits.length === 0 && <div className="hint">{t('nobodyFound')}</div>}
            </>
          )}
          <div className="hint">
            {rel === 'child' && t('hintChild')}
            {rel === 'spouse' && t('hintSpouse')}
            {rel === 'parent' && t('hintParent')}
          </div>
        </>
      )}

      {rel === 'alone' && !treeId && live.length > 1 && (
        <>
          <label className="f">{t('whichTree')} *</label>
          <div className="segmented wrap">
            {live.map(x => (
              <button key={x.id} type="button" className={tree === x.id ? 'on' : ''}
                      onClick={() => setTree(x.id)}>{x.name}</button>
            ))}
          </div>
        </>
      )}

      <label className="f">{t('name')} *</label>
      <input value={f.given} onChange={e => setF({ ...f, given: e.target.value })} />
      <label className="f">{t('surname')}</label>
      <input value={f.surname} onChange={e => setF({ ...f, surname: e.target.value })} />
      <label className="f">{t('sex')}</label>
      <div className="segmented">
        {([['M', 'male'], ['F', 'female'], ['U', 'unknownSex']] as const).map(([v, k]) => (
          <button key={v} type="button" className={f.sex === v ? 'on' : ''}
                  onClick={() => setF({ ...f, sex: v })}>{t(k)}</button>
        ))}
      </div>
      <label className="f">{t('birthDate')}</label>
      <input value={f.birth} onChange={e => setF({ ...f, birth: e.target.value })}
             placeholder="03.03.2011 · 03.2011 · 2011" inputMode="numeric" />
      <div className="hint">{t('yearOnlyHint')}</div>

      <div className="chips" style={{ marginTop: 14 }}>
        <button className="btn" disabled={busy || !f.given.trim() || mustPickTree} onClick={go}>
          {busy ? t('adding') : t('add')}
        </button>
        <button className="btn sec" onClick={onClose}>{t('cancel')}</button>
      </div>
      {err && <div className="warnbox" style={{ background: '#ffebee', borderColor: '#ef9a9a' }}>{err}</div>}
    </Modal>
  )
}
