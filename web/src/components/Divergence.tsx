/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { Modal } from './Dialog'

/* Copy-first has one real cost: copies rot as the original is corrected.
 * This is the mitigation — a badge when the source has moved on, and a
 * side-by-side take-over dialog.
 *
 * It only works while the source is still readable. If the other owner
 * revoked access, deleted the record, or closed their tree to linking, the
 * badge disappears: a copy must not become a permanent read channel into a
 * tree you were removed from. */
export function DivergenceBadge({ personId, div, onChanged }: {
  personId: number; div: any; onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  if (!div?.copied) return null

  if (!div.source_available) {
    const why = div.reason === 'deleted' ? t('srcDeleted')
      : div.reason === 'closed' ? t('srcClosed') : t('srcNoAccess')
    return <div className="hint" style={{ marginTop: 8 }}>{t('copiedRecord')} · {why}</div>
  }
  if (!div.diverged) {
    return <div className="divbadge same">✓ {t('inSyncWithSource')}</div>
  }
  return (
    <>
      <button className="divbadge diff" onClick={() => setOpen(true)}>
        ⇄ {t('divergedFields')}: {div.diverged}
      </button>
      {open && <AlignDialog personId={personId} onClose={() => setOpen(false)}
                            onChanged={() => { setOpen(false); onChanged() }} />}
    </>
  )
}

function AlignDialog({ personId, onClose, onChanged }: {
  personId: number; onClose: () => void; onChanged: () => void
}) {
  const [d, setD] = useState<any>(null)
  const [take, setTake] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)

  // Not carried: with no connection the badge has nothing more to say.
  useEffect(() => { api.divergence(personId).then(setD).catch(() => {}) }, [personId])

  async function apply() {
    setBusy(true)
    try { await api.adopt(personId, [...take]); onChanged() } finally { setBusy(false) }
  }

  return (
    <Modal title={t('alignWithSource')} onClose={onClose}>
      {!d ? <div className="hint">…</div> : (
        <>
          <div className="alignhead">
            <span>{t('mine')}</span>
            <span />
            <span>{t('theirs')}</span>
          </div>
          {d.fields.map((f: any) => (
            <div className={'alignrow' + (f.differs ? ' diff' : '')} key={f.key}>
              <div className="side">
                <label className="k">{f.label}</label>
                <div className="v">{f.mine || <i>—</i>}</div>
              </div>
              <div className="mid">
                {f.differs ? (
                  <button className={'takebtn' + (take.has(f.key) ? ' on' : '')}
                          title={t('takeTheirs')}
                          onClick={() => setTake(s => {
                            const n = new Set(s)
                            n.has(f.key) ? n.delete(f.key) : n.add(f.key)
                            return n
                          })}>←</button>
                ) : <span className="eq">=</span>}
              </div>
              <div className="side">
                <label className="k">&nbsp;</label>
                <div className="v">{f.theirs || <i>—</i>}</div>
              </div>
            </div>
          ))}
          <div className="hint">{t('alignHint')}</div>
          <div className="chips">
            <button className="btn" disabled={busy || !take.size} onClick={apply}>
              {t('takeSelected')} ({take.size})
            </button>
            <button className="btn sec" onClick={onClose}>{t('cancel')}</button>
          </div>
        </>
      )}
    </Modal>
  )
}
