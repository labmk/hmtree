/* The carried copy on screen (src/carry.ts): the question, the bar, and the
 * Settings section. hmkit blocks/sync.md: "show what is true", each in words,
 * and on a shared device ask before carrying. */
import { useEffect, useState } from 'react'
import { formatDateTime } from '../vendor/datetime.js'
import { carryState, choice, choose, dependents, discard, onCarry, onOutbox, outbox, recreate,
         type CarryState, type Op } from '../carry'
import { getLang, t } from '../i18n'
import { Confirm } from './Dialog'
import { Fold } from './Fold'

export function useCarry(): CarryState {
  const [s, setS] = useState(carryState())
  useEffect(() => onCarry(setS), [])
  return s
}

/** The outbox, re-read whenever an operation is kept, sent or decided on. */
export function useOutbox(): Op[] {
  const [, bump] = useState(0)
  useEffect(() => onOutbox(() => bump(n => n + 1)), [])
  return outbox()
}
export const unsent = (ops: Op[]) => ({
  waiting: ops.filter(o => o.state === 'waiting').length,
  failed: ops.filter(o => o.state === 'failed').length,
})

const when = (ms?: number) => (ms ? formatDateTime(new Date(ms), getLang()) : '')
const fill = (k: string, v: Record<string, string | number>) =>
  Object.entries(v).reduce((s, [n, x]) => s.replace('{' + n + '}', String(x)), t(k))

/** The state in words, or '' when there is nothing to say. */
export function carryText(s: CarryState): string {
  switch (s.kind) {
    case 'never': return t('carryNever')
    case 'syncing': return fill('carrySyncing', { n: s.n })
    case 'files': return fill('carryFiles', { n: s.n })
    case 'missing': return fill('carryMissing', { n: s.n })
    case 'synced': return fill('carrySynced', { t: when(s.at) })
    case 'copy': return fill('carryCopy', { t: when(s.at) })
    case 'signin': return t('carrySignin')
    case 'storage': return fill('carryStorage', { e: s.e })
    default: return ''
  }
}

/** Above the canvas: the question, or what needs saying now. Progress and
 *  "synced at" stay in Settings: a bar every five minutes is noise. */
export function CarryBar({ user, onRetry, onShow }: { user: string; onRetry: () => void; onShow: () => void }) {
  const s = useCarry()
  const n = unsent(useOutbox())
  // Nothing in the outbox stays there without the person being told.
  const out = (n.failed || n.waiting) ? (
    <>
      {n.failed ? ' ' + fill('outFailed', { n: n.failed }) + '.' : ''}
      {n.waiting ? ' ' + fill('outWaiting', { n: n.waiting }) + '.' : ''}
      <button className="lnk" onClick={onShow}>{t('outShow')}</button>
    </>
  ) : null
  if (s.kind === 'ask') {
    return (
      <div className="offlinebar" role="status">
        {t('carryAsk')}
        <button className="lnk" onClick={() => void choose(user, true)}>{t('carryKeep')}</button>
        <button className="lnk" onClick={() => void choose(user, false)}>{t('carryNot')}</button>
      </div>
    )
  }
  if (s.kind === 'copy') {
    return (
      <div className="offlinebar" role="status">
        {carryText(s)}{out}
        <button className="lnk" onClick={onRetry}>{t('retry')}</button>
      </div>
    )
  }
  if (s.kind === 'signin' || s.kind === 'storage' || s.kind === 'missing') {
    return <div className="offlinebar" role="status">{carryText(s)}{out}</div>
  }
  if (out) return <div className="offlinebar" role="status">{out}</div>
  return null
}

const OP_WORD: Record<Op['what'], string> = {
  edit: 'opEdit', delete: 'opDelete', new: 'opNew', child: 'opChild', parent: 'opParent',
  spouse: 'opSpouse', 'tree-new': 'opTreeNew', 'tree-edit': 'opTreeEdit',
  archive: 'opArchive', unarchive: 'opUnarchive', media: 'opMedia',
  'attach-child': 'opAttachChild', 'attach-parent': 'opAttachParent', 'attach-spouse': 'opAttachSpouse',
  detach: 'opDetach', place: 'opPlace', links: 'opLinks', 'union-edit': 'opUnion',
}
function opName(o: Op) {
  const v = { ...(o.was || {}), ...o.form }
  return (o.what.startsWith('tree') || o.what.endsWith('archive') ? v.name
    : [v.given, v.surname].filter(Boolean).join(' ') || v.name) || '…'
}

/** Every operation not sent yet, in words, and what can be done with a refusal. */
function OutboxList({ ops }: { ops: Op[] }) {
  if (!ops.length) return <div className="hint">{t('outEmpty')}</div>
  return (
    <div className="outbox">
      {ops.map(o => {
        const e = o.error, deps = dependents(o).length
        return (
          <div className="outop" key={o.key}>
            <div>{fill(OP_WORD[o.what], { name: opName(o) })}{o.state === 'waiting' && <span className="hint"> · {t('outTitle')}</span>}</div>
            {e && <div className="err">{fill('outRefused', { e: e.body?.error || 'HTTP ' + e.status })}</div>}
            {e?.status === 410 && <div className="hint">{t('outGone')}</div>}
            {e && (
              <div className="outact">
                {e.status === 410 && o.what === 'edit' &&
                  <button className="btn" onClick={() => void recreate(o.key!)}>{t('outRecreate')}</button>}
                <button className="btn" onClick={() => void discard(o.key!)}>
                  {deps ? fill('outDiscardWith', { n: deps }) : t('outDiscard')}
                </button>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

/** Settings: the same decision, changeable, with the copy's state. */
export function CarryFold({ user }: { user: string }) {
  const s = useCarry()
  const ops = useOutbox()
  const n = unsent(ops)
  const [on, setOn] = useState(choice(user) === 'yes')
  const [asking, setAsking] = useState(false)
  const flip = async (v: boolean) => {
    // Turning it off deletes the copy and its outbox: ask first, as sign-out does.
    if (!v && ops.length && !asking) { setAsking(true); return }
    setAsking(false); setOn(v); await choose(user, v)
  }
  return (
    <Fold id="carry" title={t('carryTitle')} open={n.failed > 0 || undefined}
          sub={on ? (ops.length ? fill('outWaiting', { n: ops.length }) : carryText(s) || t('carryOn')) : t('carryOff')}>
      <label className="chk">
        <input type="checkbox" checked={on} onChange={e => void flip(e.target.checked)} />
        {t('carryKeepHere')}
      </label>
      <div className="hint">{t('carryHint')}</div>
      {on && carryText(s) && <div className="hint">{carryText(s)}</div>}
      {asking && (
        <Confirm ask={fill('outSignout', { n: ops.length })} verb={t('carryNot')}
                 onYes={() => void flip(false)} onNo={() => setAsking(false)} />
      )}
      {on && (ops.length > 0 || n.failed > 0) && <OutboxList ops={ops} />}
    </Fold>
  )
}
