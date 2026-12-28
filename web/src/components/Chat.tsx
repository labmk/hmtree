/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useRef, useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { prepare, MAX_CHAT_IMAGES, type ChatImage } from '../photo'

type Msg = {
  role: 'user' | 'assistant'; content: string
  actions?: any[]; done?: string; pics?: string[]
}

export function Chat({ treeId, onChanged, open, onOpenChange }:
                     { treeId: number; onChanged: () => void
                       open: boolean; onOpenChange: (v: boolean) => void }) {
  /* OPENED FROM SETTINGS, not from a button over the canvas. The floating
     round button sat in the bottom-right corner of every screen — on a phone,
     exactly where the thumb rests — for a panel used rarely. The state is the
     parent's now because the thing that opens it is somewhere else entirely. */
  const setOpen = onOpenChange
  const [msgs, setMsgs] = useState<Msg[]>([{
    role: 'assistant',
    content: t('chatHint') + '\n\n' + t('chatPhotoHint'),
  }])
  const [text, setText] = useState('')
  const [pics, setPics] = useState<ChatImage[]>([])
  const [busy, setBusy] = useState(false)
  const log = useRef<HTMLDivElement>(null)
  const filePick = useRef<HTMLInputElement>(null)

  const scroll = () => requestAnimationFrame(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  })

  const say = (content: string) =>
    setMsgs(m => [...m, { role: 'assistant' as const, content }])

  async function attach(files: FileList | null) {
    if (!files?.length) return
    const room = MAX_CHAT_IMAGES - pics.length
    if (room <= 0) return say(t('chatTooManyPics').replace('{n}', String(MAX_CHAT_IMAGES)))
    setBusy(true)
    try {
      // Sequential, not Promise.all: resizing four camera photographs at once
      // on a phone spikes memory hard enough to have the tab killed, and the
      // user is waiting on a progress bar either way.
      const next: ChatImage[] = []
      for (const f of Array.from(files).slice(0, room)) {
        try { next.push(await prepare(f)) }
        catch { say(t('chatBadPic').replace('{name}', f.name || '?')) }
      }
      if (next.length) setPics(p => [...p, ...next])
    } finally {
      setBusy(false)
      // Clearing the input matters: without it, picking the SAME file twice in
      // a row fires no change event and looks like the app ignored the tap.
      if (filePick.current) filePick.current.value = ''
      scroll()
    }
  }

  async function send() {
    const body = text.trim()
    if ((!body && !pics.length) || busy) return
    const sending = pics
    setText(''); setPics([]); setBusy(true)
    const hist = msgs.filter(m => !m.done).map(m => ({ role: m.role, content: m.content }))
    setMsgs(m => [...m, {
      role: 'user', content: body, pics: sending.map(p => p.preview),
    }]); scroll()
    try {
      const d = await api.chat(body, hist, sending)
      setMsgs(m => [...m, { role: 'assistant', content: d.reply || '…', actions: d.actions }])
    } catch (e: any) {
      say(t('error') + ': ' + e.message)
    } finally { setBusy(false); scroll() }
  }

  async function apply(i: number, actions: any[]) {
    setBusy(true)
    try {
      // The tree on screen. The model is never asked which tree to file a new
      // person under — it cannot see the tabs, and a guessed tree id would put
      // a relative in the wrong family — so the answer travels with the apply.
      const r = await api.chatApply(actions, treeId)
      setMsgs(m => m.map((x, j) => j === i
        ? { ...x, actions: undefined, done: r.ok ? t('applied') : t('error') + ': ' + (r.error || '') }
        : x))
      if (r.ok) onChanged()
    } finally { setBusy(false) }
  }

  return (
    <>
    {open && (
    <div className="chat">
      <header onClick={() => setOpen(false)}>
        <b>{t('aiSupport')}</b><span>✕</span>
      </header>
      <>
          <div className="log" ref={log}>
            {msgs.map((m, i) => (
              <div key={i}>
                {m.pics && m.pics.length > 0 && (
                  <div className="msgpics">
                    {m.pics.map((src, k) => <img key={k} src={src} alt="" />)}
                  </div>
                )}
                {m.content && (
                  <div className={'msg ' + (m.role === 'user' ? 'me' : '')}>{m.content}</div>
                )}
                {m.done && <div className="prop"><b>{m.done}</b></div>}
                {m.actions && m.actions.length > 0 && (
                  <div className="prop">
                    <b>{t('proposed')}</b>
                    <ul>{m.actions.map((a, k) => <li key={k}>{a.summary}</li>)}</ul>
                    <button className="btn" disabled={busy} onClick={() => apply(i, m.actions!)}>
                      {t('apply')}
                    </button>{' '}
                    <button className="btn sec" disabled={busy}
                      onClick={() => setMsgs(x => x.map((y, j) =>
                        j === i ? { ...y, actions: undefined, done: t('cancelled') } : y))}>
                      {t('cancel')}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
          {pics.length > 0 && (
            <div className="tray">
              {pics.map((p, k) => (
                <div className="thumb" key={k}>
                  <img src={p.preview} alt={p.name} />
                  <button onClick={() => setPics(x => x.filter((_, j) => j !== k))}
                          aria-label={t('remove')}>✕</button>
                </div>
              ))}
            </div>
          )}
          <div className="inp">
            {/* accept="image/*" is what makes iOS offer Camera alongside the
                library. Naming specific types instead collapses that menu. */}
            <input ref={filePick} type="file" accept="image/*" multiple hidden
                   onChange={e => attach(e.target.files)} />
            <button className="clipbtn" onClick={() => filePick.current?.click()}
                    disabled={busy || pics.length >= MAX_CHAT_IMAGES}
                    title={t('attachPhoto')} aria-label={t('attachPhoto')}>
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor"
                   strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M21.4 11.05 12.25 20.2a5.5 5.5 0 1 1-7.78-7.78l9.19-9.19a3.67 3.67 0 0 1 5.18 5.18l-9.2 9.2a1.83 1.83 0 1 1-2.59-2.6l8.5-8.49"/>
              </svg>
            </button>
            <input value={text} placeholder={t('message')} enterKeyHint="send"
              onChange={e => setText(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') send() }} />
            <button onClick={send} disabled={busy} aria-label={t('send')}>→</button>
          </div>
      </>
    </div>
    )}
    </>
  )
}
