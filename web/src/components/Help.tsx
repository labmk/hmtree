/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* The body of the About sheet (About.tsx; it was the "?" panel until 2026-12-07): how the app
 * works, and how to reach a human.
 *
 * Two different humans, deliberately kept apart. The ADMINISTRATOR runs this
 * installation — accounts, trees, installing a translation. The DEVELOPER
 * maintains the software, and is reached through the public repository, not
 * privately. Sending "please add Georgian" to the wrong one wastes everybody's
 * time, so the panel says which is which.
 *
 * Neither address is published. The admin is reached through a form that posts
 * into their inbox; the developer through a link. An email address rendered on
 * a page is an address that gets scraped, and both belong to private people.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../api'
import { Modal } from './Dialog'
import { t } from '../i18n'
import { saveDiagnostics } from '../diagnostics'

export const REPO = 'https://github.com/labmk/hmtree'

/** The measurements that decide whether a band of dead space is the viewport
 *  or the layout. `innerHeight` is what CSS lengths resolve against,
 *  `visualViewport.height` is what you can actually see, `screen.height` is the
 *  panel, and the safe-area inset is what iOS reserves for the home indicator.
 *  If innerHeight is short of screen.height by about the inset, the shell is
 *  being kept out of that strip; if they agree, the gap is inside the layout. */
/** Installed to the home screen, or a browser tab. Asked by the
 *  viewport line, because half the reports that begin "it does nothing" are
 *  about the installed copy behaving differently from the tab beside it. */
export function isStandalone(): boolean {
  return window.matchMedia('(display-mode: standalone)').matches
    || (window.navigator as any).standalone === true
}

export function viewportLine(): string {
  const vv = (window as any).visualViewport
  const inset = getComputedStyle(document.documentElement)
    .getPropertyValue('--safe-b').trim() || '?'
  const standalone = isStandalone()
  const hitAt = (y: number) => {
    const el = document.elementFromPoint(Math.round(window.innerWidth / 2), y)
    if (!el) return 'nothing'
    const name = (e: Element) =>
      e.tagName.toLowerCase() + (e.className && typeof e.className === 'string'
        ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '')
    return name(el) + (el.parentElement ? ' in ' + name(el.parentElement) : '')
  }
  const bottom = (sel: string) => {
    const el = document.querySelector(sel)
    return el ? Math.round(el.getBoundingClientRect().bottom) : '—'
  }
  return `inner ${window.innerHeight} · visual ${vv ? Math.round(vv.height) : '—'}`
    + ` · screen ${window.screen.height} · safe-b ${inset}`
    + ` · ${standalone ? 'installed' : 'browser'}`
    // WHICH BOX IS SHORT. Every one of these should end at `inner`; the first
    // that does not is the one leaving the band, and it is the only question
    // left. Reading them from the device because the condition — a wrapping
    // top bar and a retracting toolbar — cannot be produced headlessly.
    // WHAT IS PAINTING THE BOTTOM STRIP. Every box measures full height, which
    // means nothing in the flex column is short — so the strip has to be
    // something ON TOP of it, and a fixed overlay changes no box's height.
    // elementFromPoint at the bottom edge names it outright; it is the only
    // API both engines agree about (hmkit blocks/testing.md).
    + `\nat bottom: ${hitAt(window.innerHeight - 6)}`
    + ` · 40 up: ${hitAt(window.innerHeight - 40)}`
    + `\napp ${bottom('.app')} · wrap ${bottom('.viewwrap')}`
    + ` · canvas ${bottom('.canvas')} · flow ${bottom('.react-flow')}`
    + ` · pane ${bottom('.react-flow__pane')} · dots ${bottom('.react-flow__background')}`
}

export function ContactForm({ kind = 'contact', hint }: { kind?: string; hint?: string }) {
  const [body, setBody] = useState('')
  const [reply, setReply] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState(false)
  const [err, setErr] = useState('')
  const pick = useRef<HTMLInputElement>(null)

  async function send() {
    if (busy || (!body.trim() && !files.length)) return
    setBusy(true); setErr('')
    try {
      await api.contact(body.trim(), reply.trim(), files, kind)
      setSent(true); setBody(''); setReply(''); setFiles([])
    } catch (e: any) {
      setErr(e.message || String(e))
    } finally { setBusy(false) }
  }

  if (sent) {
    return (
      <div className="sentbox">
        <b>{t('contactSent')}</b>
        <div className="hint">{t('contactSentHint')}</div>
        <button className="btn sec" onClick={() => setSent(false)}>{t('contactAnother')}</button>
      </div>
    )
  }

  return (
    <>
      {hint && <div className="hint">{hint}</div>}
      <textarea rows={5} value={body} onChange={e => setBody(e.target.value)}
                placeholder={t('contactPlaceholder')} maxLength={5000} />
      {/* Asked for separately from the message because a message with no way
          to answer it is a dead end, and people forget. */}
      <input value={reply} onChange={e => setReply(e.target.value)}
             placeholder={t('contactReplyTo')} autoCapitalize="none" />
      <div className="hint">{t('contactReplyHint')}</div>

      <div className="chips">
        <button className="btn sec" disabled={busy} onClick={() => pick.current?.click()}>
          {t('contactAttach')}
        </button>
        {files.map((f, i) => (
          <span className="chip" key={i}>
            {f.name}
            <button onClick={() => setFiles(fs => fs.filter((_, j) => j !== i))}
                    aria-label={t('remove')}>✕</button>
          </span>
        ))}
      </div>
      <input ref={pick} type="file" hidden multiple
             accept=".txt,.csv,.md,.json,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.odp,image/*"
             onChange={e => {
               setFiles(fs => [...fs, ...Array.from(e.target.files || [])].slice(0, 5))
               e.target.value = ''
             }} />
      <div className="hint">{t('contactAttachHint')}</div>
      {err && <div className="err">{err}</div>}
      <button className="btn wide" disabled={busy || (!body.trim() && !files.length)}
              onClick={send}>
        {busy ? t('contactSending') : t('contactSend')}
      </button>
    </>
  )
}

/** One button, and it says what happened.
 *
 * `saveFile` returns 'shared' | 'cancelled' | 'downloaded', and all three are
 * worth showing: on iOS the share sheet appears over the app and dismissing it
 * is a decision, so a silent button would look broken exactly when somebody
 * chose not to send anything. */
function SaveDiagnostics() {
  const [state, setState] = useState<'' | 'busy' | 'shared' | 'cancelled' | 'downloaded' | 'failed'>('')
  const [version, setVersion] = useState<string | null>(null)
  useEffect(() => { api.version().then(setVersion).catch(() => {}) }, [])
  return (
    <>
      <button className="btn sec" disabled={state === 'busy'} onClick={async () => {
        setState('busy')
        // The share sheet needs the user gesture that is still live here.
        // The version was fetched on mount for exactly that reason: awaiting
        // it inside the handler spends the gesture, and iOS then refuses the
        // sheet with NotAllowedError — the same trap as the photo picker.
        try { setState(await saveDiagnostics(version || undefined) as any) }
        catch { setState('failed') }
      }}>
        {state === 'busy' ? t('diagnosticsSaving') : t('diagnosticsSave')}
      </button>
      {!!state && state !== 'busy' && (
        <span className="hint"> {t('diagnostics_' + state)}</span>
      )}
    </>
  )
}

const GUIDE = ['helpTree', 'helpPerson', 'helpAdd', 'helpSearch', 'helpViews',
               'helpMedia', 'helpTrees', 'helpChat', 'helpLang']

function GuideRows() {
  return <>{GUIDE.map(k => (
    <div className="helprow" key={k}>
      <b>{t(k + 'T')}</b>
      <span>{t(k)}</span>
    </div>
  ))}</>
}

/** Which build, and installed or in a browser: the two facts every report
 *  opens with. Shown at the top of Help. */
function VersionRow() {
  const [version, setVersion] = useState<string | null>(null)
  useEffect(() => { api.version().then(setVersion) }, [])
  return (
    <div className="helprow">
      <b>{t('aboutVersion')}</b>
      <span><span className="mono aboutver">{version ?? '—'}</span>
        {' · '}{isStandalone() ? t('runInstalled') : t('runBrowser')}</span>
    </div>
  )
}

export function Help({ onClose, title = t('help'), head }: {
  onClose: () => void
  /** The sheet's title: About.tsx passes its own, this panel no longer has a button of its own. */
  title?: string
  /** Shown above the tabs (the app's name, in About). */
  head?: ReactNode
}) {
  const [tab, setTab] = useState<'guide' | 'contact'>('guide')
  return (
    <Modal title={title} onClose={onClose}>
      <>
        {head}
        <div className="stabs">
          <button className={tab === 'guide' ? 'on' : ''} onClick={() => setTab('guide')}>
            {t('helpGuide')}
          </button>
          <button className={tab === 'contact' ? 'on' : ''} onClick={() => setTab('contact')}>
            {t('helpContact')}
          </button>
        </div>
        <div className="helpbody">
          {tab === 'guide' ? (
            <>
              <p className="hint">{t('helpIntro')}</p>
              <VersionRow />
              {/* The credit CC BY 4.0 asks for, where a person sees it (THIRD-PARTY.md). */}
              <div className="helprow">
                <b>{t('aboutData')}</b>
                <span>GeoNames (CC BY 4.0), Unicode CLDR</span>
              </div>
              <GuideRows />
              {/* The same source offer as the sign-in screen, addressed to
                  someone already using the app: "what is this, and can I have
                  it". Deliberately NOT the developer-contact link on the other
                  tab — that one asks you to open an issue, which is not what
                  "give me the source" means. */}
              {/* WHAT THIS SCREEN ACTUALLY IS. Put here because an installed
                  app has no address bar to type a diagnostic URL into and no
                  console to open — and the question "is the viewport lying"
                  can only be answered on the device that is lying. Four
                  numbers, plain text, no interpretation: whoever reads them
                  out is not expected to know what they mean. */}
              <div className="helprow">
                <b>{t('thisScreen')}</b>
                <span className="mono">{viewportLine()}</span>
              </div>
              {/* THE SAME NUMBERS, AS A FILE. The line above is five numbers
                  read off a phone and typed into a chat, one round a day; this
                  hands over the whole state at once, through the share sheet,
                  and nothing is transcribed. Since 1.9.6 it also carries what
                  threw — see ringlog.ts, where "nothing the family would mind
                  forwarding" is enforced by what is recordable rather than by
                  a scrubber that has to be right every time.

                  IT STAYS HERE RATHER THAN ON THE ADMINISTRATION SHEET, which
                  is where `blocks/observability.md` puts it, and the deviation
                  is deliberate (hmtree#50). The person who needs to hand this
                  over is the person the app is broken FOR, and on this
                  instance that is one of five accounts of which two are
                  administrators — so the kit's home would ask three of the
                  five to find somebody else before they could report anything.
                  Help is also reachable from every view and from a half-broken
                  app, where a sheet that has to load the user list is not.
                  The CAPTURE is not here and never was: the ring is installed
                  before React in main.tsx, so moving this button later moves
                  only the button. */}
              <div className="helprow">
                <b>{t('diagnostics')}</b>
                <span>
                  <span className="hint">{t('diagnosticsHint')}</span>
                  <SaveDiagnostics />
                </span>
              </div>
              <div className="helprow">
                <b>{t('sourceCode')}</b>
                <span>
                  {t('sourceNote')}{' '}
                  <a href={REPO} target="_blank" rel="noreferrer noopener">
                    {REPO.replace('https://', '')}
                  </a>
                </span>
              </div>
            </>
          ) : (
            <>
              <label className="f">{t('contactAdmin')}</label>
              <ContactForm hint={t('contactAdminHint')} />

              <label className="f" style={{ marginTop: 20 }}>{t('contactDev')}</label>
              <div className="hint">{t('contactDevHint')}</div>
              <a className="btn sec" href={REPO} target="_blank" rel="noreferrer noopener">
                {t('openRepo')}
              </a>
            </>
          )}
        </div>
      </>
    </Modal>
  )
}
