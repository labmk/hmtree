/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useRef, useState } from 'react'
import { api } from '../api'
import { AiImport } from './AiImport'
import { t } from '../i18n'
import { Fold } from './Fold'
import { saveSvg, savePng, printPdf } from '../exportPicture'
import { saveFromUrl } from '../download'
import { BASE } from '../base'

/* Tools → Trees (the sheet App.tsx opens; it was a fold of Settings until 2026-12-07). Everyone
   gets this, admins included. */
export function TreesPanel({ trees, start, onChanged }: {
  /** The fold to open on: Tools leads straight to the import. */
  start?: string; trees: any[]; onChanged: () => void }) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [pic, setPic] = useState<number | null>(null)
  const [msg, setMsg] = useState('')
  const impPick = useRef<HTMLInputElement>(null)

  // Pictures are drawn from the same layout the canvas uses, which means the
  // graph has to be fetched for the tree being exported — not the one on
  // screen, which may be a different tab entirely.
  async function picture(tr: any, how: 'svg' | 'png' | 'pdf') {
    setBusy(true); setMsg('')
    try {
      const g = await api.graph(tr.id)
      if (how === 'svg') await saveSvg(g, tr.name)
      else if (how === 'png') await savePng(g, tr.name)
      else await printPdf(g, tr.name)
      // Leave the row open: wanting the SVG *and* the PNG is normal, and
      // closing it after the first one makes the second a re-hunt.
    } catch (e: any) { setMsg(e.message || String(e)) }
    finally { setBusy(false) }
  }

  const EXT: Record<string, string> = {
    ged: 'ged', ged7: 'v7.ged', gdz: 'gdz', zip: 'hmtree.zip',
  }
  async function dataFile(tr: any, kind: 'ged' | 'ged7' | 'gdz' | 'zip') {
    setBusy(true); setMsg('')
    try {
      await saveFromUrl(BASE + `/api/trees/${tr.id}/export.${kind}`,
                        `${tr.name}.${EXT[kind]}`)
    } catch (e: any) { setMsg(e.message || String(e)) }
    finally { setBusy(false) }
  }

  async function importFile(f?: File | null) {
    if (!f) return
    setBusy(true); setMsg('')
    try {
      const r = await api.importTree(f, f.name.replace(/\.[^.]+$/, ''))
      setMsg(`${t('imported')}: ${r.people} · ${r.format.toUpperCase()}`)
      onChanged()
    } catch (e: any) { setMsg(e.message || String(e)) }
    finally { setBusy(false) }
  }
  const [invite, setInvite] = useState<{ tree: string; url: string } | null>(null)
  const [renaming, setRenaming] = useState<number | null>(null)
  const [draft, setDraft] = useState('')

  async function create() {
    if (!name.trim() || busy) return
    setBusy(true)
    try { await api.createTree(name.trim()); setName(''); onChanged() } finally { setBusy(false) }
  }
  async function rename(id: number) {
    setBusy(true)
    try { await api.patchTree(id, { name: draft }); setRenaming(null); onChanged() }
    finally { setBusy(false) }
  }
  async function toggleLink(tr: any) {
    setBusy(true)
    try { await api.patchTree(tr.id, { open_to_linking: !tr.open_to_linking }); onChanged() }
    finally { setBusy(false) }
  }
  async function toggleArchive(tr: any) {
    setBusy(true)
    try { await api.patchTree(tr.id, { archived: !tr.archived }); onChanged() }
    finally { setBusy(false) }
  }
  async function share(tr: any) {
    setBusy(true)
    try {
      const r = await api.inviteToTree(tr.id)
      setInvite({ tree: tr.name, url: location.origin + r.path })
    } finally { setBusy(false) }
  }

  return (
    <>
      {trees.map(tr => (
        <div className={'treerow' + (tr.archived ? ' arch' : '')} key={tr.id}>
          <div className="th">
            {renaming === tr.id ? (
              <div className="row">
                <input value={draft} onChange={e => setDraft(e.target.value)} autoFocus />
                <button className="btn" disabled={busy} onClick={() => rename(tr.id)}>{t('save')}</button>
              </div>
            ) : (
              <>
                <b>{tr.name}</b>
                <span className="n">{tr.people}</span>
                {tr.my_role === 'owner' && <span className="role">{t('owner')}</span>}
                {!!tr.archived && <span className="role arch">{t('archived')}</span>}
              </>
            )}
          </div>
          {renaming !== tr.id && (
            <div className="chips">
              {tr.my_role === 'owner' && (
                <>
                  <button className="btn sec" disabled={busy}
                          onClick={() => { setRenaming(tr.id); setDraft(tr.name) }}>
                    {t('rename')}
                  </button>
                  <button className="btn sec" disabled={busy} onClick={() => share(tr)}>
                    {t('share')}
                  </button>
                  <button className="btn sec" disabled={busy} onClick={() => toggleArchive(tr)}>
                    {tr.archived ? t('unarchive') : t('archive')}
                  </button>
                </>
              )}
              {/* Export needs read access, not ownership — being able to see a
                  tree and being able to take a copy away are the same right. */}
              {/* One Export button opening one menu — six formats as six
                  peer buttons made the row unreadable. Backup stays separate
                  because it is a different intent: not "give this to another
                  program", but "keep a copy of everything". */}
              <button className="btn sec" disabled={busy}
                      onClick={() => setPic(pic === tr.id ? null : tr.id)}>
                {t('export')}
              </button>
              <button className="btn sec" disabled={busy}
                      onClick={() => dataFile(tr, 'zip')}>{t('backup')}</button>
              {tr.my_role === 'owner' && (
                <>
                </>
              )}
            </div>
          )}
          {pic === tr.id && (
            <div className="exportmenu">
              <div className="eg">{t('egData')}</div>
              <div className="chips">
                <button className="btn sec" disabled={busy}
                        onClick={() => dataFile(tr, 'ged')}>GEDCOM 5.5.1</button>
                <button className="btn sec" disabled={busy}
                        onClick={() => dataFile(tr, 'ged7')}>GEDCOM 7</button>
                <button className="btn sec" disabled={busy}
                        onClick={() => dataFile(tr, 'gdz')}>GEDZIP</button>
              </div>
              <div className="hint">{t('gedHint')}</div>
              <div className="eg">{t('egPicture')}</div>
              <div className="chips">
                <button className="btn sec" disabled={busy}
                        onClick={() => picture(tr, 'svg')}>SVG</button>
                <button className="btn sec" disabled={busy}
                        onClick={() => picture(tr, 'png')}>PNG</button>
                <button className="btn sec" disabled={busy}
                        onClick={() => picture(tr, 'pdf')}>PDF</button>
              </div>
              <div className="hint">{t('pictureHint')}</div>
            </div>
          )}
          {!!tr.archived && <div className="hint">{t('archivedHint')}</div>}
          <label className="switch small">
            <input type="checkbox" checked={!!tr.open_to_linking}
                   disabled={busy || tr.my_role !== 'owner'}
                   onChange={() => toggleLink(tr)} />
            <span>{t('openToLinking')}</span>
          </label>
        </div>
      ))}

      {/* TWO SUBFOLDS, NOT TWO HEADINGS (hmtree#71). These were `label.f`
          dividers, which is the flat list one level down: opening Trees to
          rename one put two whole forms on screen. Each carries a state in
          WORDS, because "what does this do" is the thing a reader wants
          answered before deciding to open it, and a count of nothing would be
          a number that means nothing. */}
      <Fold id="createTree" title={t('createTree')} sub={t('createTreeSub')}>
        <div className="row">
          <input value={name} onChange={e => setName(e.target.value)} placeholder={t('treeName')} />
          <button className="btn" disabled={busy || !name.trim()} onClick={create}>{t('create')}</button>
        </div>
        <div className="hint">{t('createTreeHint')}</div>
      </Fold>

      <Fold id="importTree" open={start === 'importTree'} title={t('importTree')} sub={t('importTreeSub')}>
        <div className="hint">{t('importHint')}</div>
        <input ref={impPick} type="file" hidden accept=".ged,.json,text/plain,application/json"
               onChange={e => { importFile(e.target.files?.[0]); e.target.value = '' }} />
        <button className="btn sec" disabled={busy}
                onClick={() => impPick.current?.click()}>{t('chooseFile')}</button>
        {msg && <div className="hint">{msg}</div>}
      </Fold>

      {/* AI-ASSISTED IMPORT, immediately after the exact one and deliberately
          second (#39). The order is the advice: if the file is a GEDCOM it
          belongs above, where it imports exactly with no model involved -
          this is for everything that cannot. A fold BESIDE the exact import
          rather than a heading inside it: two levels is the depth this sheet
          earns, and the order still carries the advice. */}
      <Fold id="aiImport" title={t('aiImport')} sub={t('aiImportSub')}>
        <AiImport treeId={trees[0]?.id || 0} onChanged={onChanged} />
      </Fold>

      {invite && (
        <div className="warnbox" style={{ background: '#e8f5e9', borderColor: '#a5d6a7' }}>
          <b>{t('inviteFor')} «{invite.tree}»</b>
          <input readOnly value={invite.url} style={{ marginTop: 6 }}
                 onFocus={e => e.currentTarget.select()} />
          <div className="hint">{t('inviteHint')}</div>
        </div>
      )}
    </>
  )
}

