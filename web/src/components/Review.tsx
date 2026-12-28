/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* The review queue — one screen for everything the app is unsure about.
 *
 * Two columns: who and what is wrong on the left, the fix on the right. Every
 * row is answerable where it stands, because the alternative is opening a
 * person, editing, closing, and losing your place in a list of fifty.
 *
 * Rows leave the list the moment they are answered rather than on a reload:
 * with 48 inferred sexes to work through, a list that reshuffles under you
 * after every tap is unusable.
 */
import { useEffect, useState } from 'react'
import { api } from '../api'
import { Modal } from './Dialog'
import { t } from '../i18n'

type Item = {
  person_id: number
  name: string
  kind: string
  current?: string | null
  born?: number
}

const SEX_KINDS = ['sex_guessed', 'sex_missing']
const DATE_KINDS = ['birth_missing', 'birth_partial', 'death_missing']

type Comp = {
  percent: number; filled: number; applicable: number; people: number
  fields: { key: string; filled: number; applicable: number }[]
}

/* How much of what could be known is written down.
 *
 * One bar and one number, then the same number taken apart by field. The
 * breakdown is not decoration: a single percentage that nobody can decompose
 * is a percentage nobody believes, and the row that is 4/200 is the actual
 * instruction — it says "photographs", which no headline figure ever could.
 *
 * A field only counts where it could be answered, so the denominators differ
 * per row and 100% is genuinely reachable. Contact details are counted for
 * people who are probably alive; a death date for people who are probably not.
 */
function Completeness({ c }: { c: Comp }) {
  if (!c || !c.applicable) return null
  return (
    <div className="cmp">
      <div className="cmphead">
        <b>{t('recorded')} {c.percent}%</b>
        <span className="hint">{c.filled} / {c.applicable} · {c.people} {t('peopleShort')}</span>
      </div>
      <div className="cmpbar"><i style={{ width: `${c.percent}%` }} /></div>
      <div className="cmpfields">
        {c.fields.filter(f => f.applicable > 0).map(f => {
          const pct = Math.round(100 * f.filled / f.applicable)
          return (
            <div className="cmpf" key={f.key}>
              <span className="cmpk">{t('cf_' + f.key)}</span>
              <span className="cmpbar sm"><i style={{ width: `${pct}%` }} /></span>
              <span className="cmpn">{f.filled}/{f.applicable}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export function Review({ treeId, onClose, onOpen, onChanged }: {
  treeId: number
  onClose: () => void
  onOpen: (id: number) => void
  onChanged: () => void
}) {
  const [d, setD] = useState<{ items: Item[]; counts: any; total: number
                               completeness: Comp } | null>(null)
  const [filter, setFilter] = useState<string>('all')
  const [busy, setBusy] = useState<string>('')
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [err, setErr] = useState('')

  const load = async () => setD(await api.review(treeId))
  useEffect(() => { load() }, [treeId])

  const key = (i: Item) => `${i.person_id}:${i.kind}`

  async function act(i: Item, action: 'set' | 'dismiss', value?: string) {
    setBusy(key(i)); setErr('')
    try {
      await api.reviewResolve(i.person_id, i.kind, action, value)
      // Drop it locally instead of refetching: the list must not jump.
      setD(cur => cur && {
        ...cur,
        items: cur.items.filter(x => key(x) !== key(i)),
        total: cur.total - 1,
        counts: { ...cur.counts, [i.kind]: Math.max(0, (cur.counts[i.kind] || 1) - 1) },
      })
      onChanged()
      // Refresh the score alone. Re-fetching the whole queue would recompute
      // the list under the user's finger, which is exactly what the local drop
      // above exists to avoid.
      api.completeness(treeId).then(c => setD(cur => cur && { ...cur, completeness: c }))
        .catch(() => {})
    } catch (e: any) { setErr(e.message || String(e)) }
    finally { setBusy('') }
  }

  if (!d) {
    return (
      <Modal title={t('review')} onClose={onClose}>
        <div className="center"><span className="spin" /></div>
      </Modal>
    )
  }

  const shown = filter === 'all' ? d.items : d.items.filter(i => i.kind === filter)
  const kinds = Object.keys(d.counts).filter(k => d.counts[k] > 0)

  return (
    <Modal title={t('review')} onClose={onClose}>
      <>
        {/* Above the queue, and shown even when the queue is empty: an empty
            queue means nothing is *flagged*, which is not the same as the
            family being written down. */}
        <Completeness c={d.completeness} />
        {d.total === 0 ? (
          <div className="sentbox"><b>{t('reviewClear')}</b>
            <div className="hint">{t('reviewClearHint')}</div></div>
        ) : (
          <>
            <div className="hint">{t('reviewHint')}</div>
            <div className="chips rvfilter">
              <button className={'btn sec' + (filter === 'all' ? ' on' : '')}
                      onClick={() => setFilter('all')}>
                {t('all')} <span className="n">{d.total}</span>
              </button>
              {kinds.map(k => (
                <button key={k} className={'btn sec' + (filter === k ? ' on' : '')}
                        onClick={() => setFilter(k)}>
                  {t('rk_' + k)} <span className="n">{d.counts[k]}</span>
                </button>
              ))}
            </div>
            {err && <div className="err">{err}</div>}

            <div className="rvlist">
              {shown.map(i => (
                <div className="rvrow" key={key(i)}>
                  <div className="rvwho">
                    <button className="lnk" onClick={() => { onOpen(i.person_id); onClose() }}>
                      {i.name}
                    </button>
                    <span className="rvwhat">
                      {t('rk_' + i.kind)}
                      {i.kind === 'sex_guessed' && i.current &&
                        ` · ${t('weGuessed')} ${t('sex_' + i.current)}`}
                      {i.kind === 'birth_partial' && i.current && ` · ${i.current}`}
                      {i.kind === 'death_missing' && i.born && ` · ${t('bornShort')} ${i.born}`}
                    </span>
                  </div>
                  <div className="rvfix">
                    {SEX_KINDS.includes(i.kind) ? (
                      <>
                        {/* A guess already has a value, so the common case is
                            one tap to confirm it, not a dropdown to re-pick. */}
                        {i.kind === 'sex_guessed' && (
                          <button className="btn" disabled={!!busy}
                                  onClick={() => act(i, 'set', i.current || 'U')}>
                            {t('confirm')}
                          </button>
                        )}
                        <select value={draft[key(i)] ?? (i.current || 'U')}
                                disabled={!!busy}
                                onChange={e => {
                                  setDraft(v => ({ ...v, [key(i)]: e.target.value }))
                                  act(i, 'set', e.target.value)
                                }}>
                          <option value="M">{t('sex_M')}</option>
                          <option value="F">{t('sex_F')}</option>
                          <option value="U">{t('sex_U')}</option>
                        </select>
                      </>
                    ) : (
                      <>
                        <input value={draft[key(i)] ?? ''} disabled={!!busy}
                               placeholder={t('datePlaceholder')}
                               onChange={e => setDraft(v => ({ ...v, [key(i)]: e.target.value }))}
                               onKeyDown={e => {
                                 if (e.key === 'Enter' && draft[key(i)]) act(i, 'set', draft[key(i)])
                               }} />
                        <button className="btn" disabled={!!busy || !draft[key(i)]}
                                onClick={() => act(i, 'set', draft[key(i)])}>
                          {t('save')}
                        </button>
                      </>
                    )}
                    {/* "Nobody knows" is a real answer and has to be recordable,
                        or the same row is offered forever. */}
                    <button className="btn sec" disabled={!!busy}
                            title={t('reviewUnknownHint')}
                            onClick={() => act(i, 'dismiss')}>
                      {t('reviewUnknown')}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </>
    </Modal>
  )
}
