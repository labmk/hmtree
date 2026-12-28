/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useRef, useState } from 'react'
import { t } from '../i18n'
import { Confirm } from './Dialog'
import { api, type Media } from '../api'
import { addMedia, queuedMedia } from '../carry'
import { useOutbox } from './Carry'

const human = (b: number) =>
  b > 1 << 20 ? (b / (1 << 20)).toFixed(1) + ' ' + t('mb')
  : b > 1024 ? Math.round(b / 1024) + ' ' + t('kb') : b + ' ' + t('bytes')

/* Photos, audio and video for one person.
 *
 * Audio and video deliberately live only here, in the opened card — putting a
 * player on the tree canvas would mean hundreds of media elements competing
 * for bandwidth and decoder slots while you are just panning around. */
export function MediaPanel({ personId, media, onChanged }: {
  personId: number; media: Media[]; onChanged: () => void
}) {
  const [busy, setBusy] = useState<string | null>(null)
  const [ask, setAsk] = useState<number | null>(null)
  const [pct, setPct] = useState(0)
  const [err, setErr] = useState('')
  const photoIn = useRef<HTMLInputElement>(null)
  const avIn = useRef<HTMLInputElement>(null)
  useOutbox()
  const waiting = queuedMedia(personId)

  async function upload(files: FileList | null, label: string) {
    if (!files?.length) return
    setErr(''); setBusy(label)
    try {
      // Without a connection the files are kept on the device and sent with
      // the outbox (contract 1.33 staged files, hmtree#139).
      await addMedia(personId, Array.from(files), f => { setPct(0); return api.uploadMedia(personId, f, setPct) })
      onChanged()
    } catch (e: any) {
      setErr(e.message || t('uploadFailed'))
    } finally { setBusy(null); setPct(0) }
  }

  /* The last `confirm()` outside the administration sheet. Same reason as the
     others (components/Dialog.tsx): a system dialog on a destructive verb is
     the one place unfamiliarity costs something. The box is drawn under the
     row of thumbnails rather than over the picture, so what is about to be
     deleted is still on screen while the question is being read. */
  async function remove(m: Media) {
    setBusy('del'); setAsk(null)
    try { await api.deleteMedia(m.id); onChanged() } finally { setBusy(null) }
  }

  const asking = ask !== null ? media.find(m => m.id === ask) : undefined
  const photos = media.filter(m => m.kind === 'photo')
  const audio  = media.filter(m => m.kind === 'audio')
  const video  = media.filter(m => m.kind === 'video')

  return (
    <>
      <label className="f" style={{ marginTop: 18 }}>{t('photos')}</label>
      <div className="thumbs">
        {photos.map((m, i) => (
          <div className={'thumb' + (i === 0 ? ' first' : '')} key={m.id}>
            <img src={api.mediaUrl(m.id)} alt={m.filename || ''} loading="lazy" />
            {i === 0 && <span className="badge">{t('onCard')}</span>}
            <button className="x" onClick={() => setAsk(m.id)}
                    title={t('delete')} aria-label={`${t('delete')}: ${m.filename || m.kind}`}>✕</button>
          </div>
        ))}
        <button className="thumb add" onClick={() => photoIn.current?.click()}
                disabled={!!busy}>＋</button>
      </div>
      {waiting > 0 && <div className="hint queued">{t('mediaQueued').replace('{n}', String(waiting))}</div>}
      <div className="hint">{t('firstPhotoHint')}</div>
      <input ref={photoIn} type="file" accept="image/*" multiple hidden
             onChange={e => { upload(e.target.files, 'photo'); e.target.value = '' }} />

      <label className="f" style={{ marginTop: 16 }}>{t('audioVideo')}</label>
      {audio.length === 0 && video.length === 0 &&
        <div className="hint" style={{ marginTop: 0 }}>{t('nothingUploaded')}</div>}
      {audio.map(m => (
        <div className="mrow" key={m.id}>
          <div className="mhead">
            <b>{m.filename || t('audioVideo')}</b><span>{human(m.size)}</span>
            <button className="x" onClick={() => setAsk(m.id)}
                    title={t('delete')} aria-label={`${t('delete')}: ${m.filename || m.kind}`}>✕</button>
          </div>
          <audio controls preload="none" src={api.mediaUrl(m.id)} />
        </div>
      ))}
      {video.map(m => (
        <div className="mrow" key={m.id}>
          <div className="mhead">
            <b>{m.filename || t('audioVideo')}</b><span>{human(m.size)}</span>
            <button className="x" onClick={() => setAsk(m.id)}
                    title={t('delete')} aria-label={`${t('delete')}: ${m.filename || m.kind}`}>✕</button>
          </div>
          <video controls preload="none" playsInline src={api.mediaUrl(m.id)} />
        </div>
      ))}
      <div className="chips">
        <button className="btn sec" disabled={!!busy} onClick={() => avIn.current?.click()}>
          {t('addAV')}
        </button>
      </div>
      <input ref={avIn} type="file" accept="audio/*,video/*" multiple hidden
             onChange={e => { upload(e.target.files, 'av'); e.target.value = '' }} />

      {asking && (
        <Confirm ask={`${t('deleteQ')} «${asking.filename || asking.kind}»?`}
                 detail={asking.kind === 'photo' && photos[0]?.id === asking.id
                           ? t('firstPhotoHint') : undefined}
                 verb={t('delete')} busy={busy === 'del'}
                 onYes={() => remove(asking)} onNo={() => setAsk(null)} />
      )}
      {busy && busy !== 'del' && (
        <div className="prog"><div style={{ width: pct + '%' }} /><span>{pct}%</span></div>
      )}
      {err && <div className="warnbox" style={{ borderColor: '#ef9a9a', background: '#ffebee' }}>{err}</div>}
    </>
  )
}
