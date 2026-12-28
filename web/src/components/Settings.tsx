/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useState } from 'react'
import { saveFromUrl } from '../download'
import { api } from '../api'
import { getLangs, t, type Lang } from '../i18n'
import { Modal } from './Dialog'
import { Fold } from './Fold'
import { CarryFold } from './Carry'
import { BASE } from '../base'

/* THIS IS THE ACCOUNT SHEET: what is particular to this person in this app (hmkit
 * blocks/ui.md, "Behind the account button"; the file keeps its old name). It was
 * called Settings until 2026-12-07: hmbi had both "Account" (HMC's) and "Settings" (its own
 * per-person page) and two entries for one idea read as one, so the menu says Account and the
 * first line here links to HMC's account for name, passkeys and passphrase.
 *
 * ADMINISTRATION IS HMC'S (hmkit blocks/admin.md, hmtree#163).
 *
 * What is here is a single stack of folds with no tabs at all: tabs inside a
 * sheet were two navigations for one screen. The instance's own administration
 * (people, families, access, inbox, translations, logs) is the HMC menu
 * nodes under Settings > Apps > hmtree, never a screen of this app.
 *
 * TREES ARE NOT HERE ANY MORE (2026-12-07). Renaming, archiving, exporting and inviting
 * somebody to a tree act on what is on the screen, and hmkit's rule is that those are
 * tools behind the wrench, right of the search field (blocks/ui.md, "Tools go behind the
 * wrench"): App.tsx opens them in a sheet of their own from the Tools menu.
 *
 * Reached from the account menu at the far right of the bar. */
export function Settings({ profile, onClose, onSaved, onOpenAssistant }: {
  profile: any; onClose: () => void
  onSaved: (p: any) => void
  /** Closes this panel and opens the assistant — it cannot sit inside a modal
   *  that is itself a scrolling sheet. */
  onOpenAssistant: () => void
}) {
  const st = profile?.settings || {}
  const [lang, setLangSel] = useState<Lang>(st.language || 'auto')
  const [gdprBusy, setGdprBusy] = useState(false)
  const [gdprMsg, setGdprMsg] = useState('')
  const [plan, setPlan] = useState<any>(null)
  const [delWord, setDelWord] = useState('')
  const [msg, setMsg] = useState(''), [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  /* Preferences only: who you are (name, email, sign-in) is HMC's (hmtree#163). */
  async function saveProfile() {
    setBusy(true); setErr(''); setMsg('')
    try {
      const p = await api.patchMe({ settings: { ...st, language: lang } })
      onSaved(p)
      setMsg(t('saved'))
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  /* THE EXPORT AND THE ERASURE. Neither asks for a passphrase: the sign-in is HMC's and fresh
     (its token lives 15 minutes), and the erasure keeps one check, the confirmation word. */
  const dataBody = (
    <>
      <div className="chips">
        <button className="btn sec" data-act="export" disabled={gdprBusy}
                onClick={async () => {
                  setGdprBusy(true); setGdprMsg('')
                  try {
                    await saveFromUrl(BASE + '/api/me/export.zip', 'hmtree-my-data.zip', {
                      method: 'POST',
                    })
                  }
                  catch (e: any) { setGdprMsg(e.message) } finally { setGdprBusy(false) }
                }}>{t('downloadMyData')}</button>
        {/* Erases what hmtree holds about you; the HMC account is HMC's and stays. */}
        <button className="btn sec danger" data-act="erase" disabled={gdprBusy}
                onClick={async () => {
                  setGdprBusy(true)
                  try { setPlan(await api.erasurePreview()) }
                  catch (e: any) { setGdprMsg(e.message) } finally { setGdprBusy(false) }
                }}>{t('deleteMyData')}</button>
      </div>
      {gdprMsg && <div className="err">{gdprMsg}</div>}
      {plan && (
        <div className="warnbox">
          <b>{t('erasureTitle')}</b>
          <ul className="plan">
            <li>{t('erasureAccount')}</li>
            <li>{t('inbox')}: {plan.messages}</li>
            {plan.trees_deleted.map((x: any) => (
              <li key={'d' + x.id} className="bad">
                {t('erasureTreeDeleted')}: <b>{x.name}</b> ({x.people})
              </li>
            ))}
            {plan.trees_transferred.map((x: any) => (
              <li key={'t' + x.id}>
                {t('erasureTreeMoved')}: <b>{x.name}</b> ({x.people}, {x.others})
              </li>
            ))}
            <li>{t('erasureKept')}</li>
          </ul>
          <input style={{ marginTop: 6 }} value={delWord}
                 onChange={e => setDelWord(e.target.value)}
                 placeholder={t('erasureType')} autoCapitalize="none" />
          <div className="chips" style={{ marginTop: 8 }}>
            <button className="btn danger" disabled={gdprBusy || !delWord}
                    onClick={async () => {
                      setGdprBusy(true); setGdprMsg('')
                      try {
                        await api.deleteMe(delWord)
                        location.reload()
                      } catch (e: any) { setGdprMsg(e.message) }
                      finally { setGdprBusy(false) }
                    }}>{t('erasureConfirm')}</button>
            <button className="btn sec" onClick={() => { setPlan(null); setGdprMsg('') }}>
              {t('cancel')}
            </button>
          </div>
        </div>
      )}
    </>
  )

  return (
    <Modal title={t('account')} onClose={onClose}>
      {/* Canonical section order (hmkit ui/settings.html): identity,
          language, security, then what is particular to this app. Every one
          folds — see components/Fold.tsx — and only ACCOUNT starts open,
          because nothing on this page is ever waiting on you and that is
          simply where reading begins. Each closed summary states its current
          value, so the shut page still answers "what is this set to". */}
      {/* NAME AND EMAIL ARE HMC'S (`app/state` people): told, not drawn as fields. A read-only
          input is a control nobody can use (hmkit blocks/ui.md "Every element is a step in a
          journey", hmtree#162). */}
      <Fold id="account" title={t('account')} sub={profile?.display_name || profile?.username} open>
              {/* Name, passkeys and passphrase are HMC's. Root-relative on purpose: `/_hmc/` is
                  the one path an app may link to without its own base (api.ts, logout). */}
              <a className="btn sec" href="/_hmc/account" data-act="hmc-account"
                 style={{ marginBottom: 8 }}>
                {t('hmcAccountLink')}
              </a>
              <div>{profile?.display_name || profile?.username}</div>
              {profile?.email && <div>{profile.email}</div>}
      </Fold>

      <Fold id="language" title={t('language')} sub={getLangs().find(l => l.code === lang)?.label || t('autoDetect')}>
              <select value={lang} onChange={e => setLangSel(e.target.value as Lang)}>
                <option value="auto">{t('autoDetect')}</option>
                {getLangs().map(l => (
                  <option key={l.code} value={l.code}>
                    {l.label}{l.source === 'config' ? ' *' : ''}
                  </option>
                ))}
              </select>

              {/* The translator-facing half of the language settings: what exists, how
                  complete each one is, and the file to start a new one from. Coverage
                  is the backend's count of keys actually present in that file — a
                  language below 100% still works, the gaps fall back to English.

                  A SUBFOLD RATHER THAN A HEADING (hmtree#71). It was a
                  `label.f` dividing this body in two, which is the flat list
                  one level down: everything below it was on screen the moment
                  anybody opened Language to change their own. The count is the
                  fact that used to be inside — how many languages exist — so
                  the shut line answers and the table stays out of the way. */}
              <Fold id="i18n" title={t('i18nSection')} n={getLangs().length}>
              <div className="langtable">
                {getLangs().map(l => (
                  <div className="langrow" key={l.code}>
                    <b>{l.label}</b>
                    <span className="code">{l.code}</span>
                    {l.source === 'config' && <span className="role">config</span>}
                    <span className="n">{l.coverage ?? 0} {t('coverage')}</span>
                  </div>
                ))}
              </div>
              <button className="btn sec" onClick={() => saveFromUrl(BASE + '/api/i18n/template.json', 'hmtree-translation-template.json')}>
                {t('downloadTemplate')}
              </button>
              </Fold>
      </Fold>

      {/* MY DATA: what this instance holds about me, and taking it or ending it without asking
          anybody (hmkit blocks/settings.md). The passphrase, second factor and passkeys that used
          to share this section are HMC's now. `data-act` on the buttons: the check that they are in
          one section has to find them in every interface language. */}
      <Fold id="security" title={t('yourData')} sub={t('downloadMyData')}>
              <div className="hint">{t('yourDataHint')}</div>
              {dataBody}
      </Fold>

      {profile?.username && <CarryFold user={profile.username} />}

      {/* THE CANVAS SECTION IS GONE (2026-08-24), with both switches in it.
         There was a stacked-vs-beside card choice and a hide-photographs
         choice, which between them made four layouts: four things to reason
         about, four to render-check, and a defect that lived in exactly one of
         them survived a release. There is one card now and the photograph
         takes width only when there is a photograph, so there is nothing to
         choose — and a fold with nothing in it is a control that does nothing,
         which is the variability this change was about. */}
      {/* The assistant, reached from here rather than from a button floating
          over the canvas. It is used rarely and it was permanently in the way:
          a round button in the bottom-right corner of every screen, which on a
          phone is where the thumb rests. "AI support" rather than "Assistant"
          because it says what it is — the model is not a person and the panel
          proposes changes for you to confirm. */}
      <Fold id="aiSupport" title={t('aiSupport')} sub={t('aiSupportSub')}>
              <div className="hint">{t('aiSupportHint')}</div>
              <div className="chips">
                <button className="btn" onClick={onOpenAssistant}>{t('aiSupportOpen')}</button>
              </div>
      </Fold>

      {msg && <div className="warnbox" style={{ background: '#e8f5e9', borderColor: '#a5d6a7' }}>{msg}</div>}
      {err && <div className="warnbox" style={{ background: '#ffebee', borderColor: '#ef9a9a' }}>{err}</div>}
      {/* SAVE AT THE BOTTOM OF ALL THE FOLDS, and sticky, so it is where the
          eye ends up whichever fold was open.
          It also fixes a mismatch that was there all along: this one button
          has always written the LANGUAGE, the canvas orientation and the
          hide-photos switch as well as the username and email — it simply
          lived inside the Account fold, so the setting you had just changed
          two folds down was saved by a button you could not see. */}
      <div className="savebar">
        <button className="btn" disabled={busy} onClick={saveProfile}>{t('save')}</button>
      </div>
    </Modal>
  )
}
