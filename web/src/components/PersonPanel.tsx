/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useEffect, useState } from 'react'
import { api, primaryName, type Graph } from '../api'
import { t } from '../i18n'
import { Modal } from './Dialog'
import { RelativeDialog, type RelKind } from './RelativeDialog'
import { RadialMenu, relativeItems, type RadialAt } from './RadialMenu'
import { MediaPanel } from './MediaPanel'
import { DivergenceBadge } from './Divergence'
import { SocialPanel, PlacePanel } from './Social'

/* Side sheet on desktop, bottom sheet on mobile — CSS decides which; this
   component does not care. The old build hard-coded 380px and pinned it over
   the tree in portrait. */
export function PersonPanel({ id, graph, treeId, onClose, onChanged, onOpen }: {
  id: number | null
  graph: Graph | null
  /** The tab currently on screen, 0 on "all trees". Forwarded to the add
   *  forms so a new relative is filed in the tree you are looking at; the
   *  server falls back to the anchor's trees when it is 0. */
  treeId: number
  onClose: () => void
  onChanged: () => void
  onOpen: (id: number) => void
}) {
  const [p, setP] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [dlg, setDlg] = useState<null | { kind: 'child'; union: number | null }
                                 | { kind: 'spouse' } | { kind: 'parent' }>(null)
  const [f, setF] = useState({ given: '', surname: '', sex: 'U', birth: '', death: '' })
  /* A tapped relative gets the same ring the canvas uses, with the two things
     you can do to a RELATIONSHIP: walk to it, or take it apart. Deleting the
     person is deliberately not here — it lives on that person's own card, so
     you cannot erase somebody from a list where you can only see their name. */
  const [relRing, setRelRing] = useState<
    (RadialAt & { rel: RelKind; union?: number; divorced?: boolean }) | null>(null)
  // Two confirmations, as asked. `del` counts how many have been given.
  const [del, setDel] = useState(0)
  const [delErr, setDelErr] = useState('')

  const reloadPerson = () => { if (id != null) api.person(id).then(setP).catch(() => {}) }

  /* EVERY TRANSIENT PIECE OF THIS SHEET IS RESET WHEN THE PERSON CHANGES.
   *
   * None of it was, and the sheet is reused rather than remounted, so its state
   * outlived the person it belonged to. Two consequences, one annoying and one
   * frightening:
   *
   *   An add form left open followed you. Open a card, tap "+ spouse", close
   *   the SHEET rather than the form, and the next person you opened arrived
   *   with the form already up — the app appearing to resume an action you had
   *   abandoned, on somebody else.
   *
   *   The delete confirmation followed you TOO. Reaching "are you really sure"
   *   for one person and then opening another put that second person's card at
   *   stage two of a destructive flow, one tap from deleting the wrong human
   *   being. Two confirmations are worthless if they can be inherited.
   */
  useEffect(() => {
    setDlg(null); setDel(0); setDelErr(''); setRelRing(null)
  }, [id])

  useEffect(() => {
    if (id == null) { setP(null); return }
    api.person(id).then(d => {
      setP(d)
      const n = d.names?.[0] || { given: '', surname: '' }
      setF({ given: n.given || '', surname: n.surname || '', sex: d.sex || 'U',
             birth: d.birth_text || '', death: d.death_text || '' })
    // Someone the copy does not hold, with no connection: the sheet stays
    // closed rather than an unhandled rejection stopping the app.
    }).catch(() => setP(null))
  }, [id])

  const byId = (x: number | null) => (x ? graph?.people.find(q => q.id === x) : undefined)

  /* The three levels, derived once. `p.unions` is the person's marriages, each
     already carrying its own children — this flattens that into "my spouses"
     and "my children", which is how the sheet now reads. */
  const spouseRows: { union: number; other: number | null; date?: string;
                      divorced?: boolean }[] =
    (p?.unions || [])
      .map((u: any) => ({ union: u.id, other: u.a_id === p.id ? u.b_id : u.a_id,
                          date: u.date_text, divorced: !!u.divorced }))
      .filter((r: any) => r.other != null)
  const childRows: { id: number; other: number | null }[] = []
  for (const u of (p?.unions || [])) {
    const other = u.a_id === p?.id ? u.b_id : u.a_id
    for (const c of (u.children || [])) childRows.push({ id: c, other })
  }
  /* Where a new child can go. Every marriage is a target, plus "this person
     alone" whenever there is not exactly one marriage — which is the same rule
     the server applies when no second parent is named. */
  const childTargets: { union: number | null; label: string }[] =
    spouseRows.map(sp => ({
      union: sp.union,
      label: spouseRows.length > 1
        ? `${t('addChild')} · ${primaryName(byId(sp.other))}`
        : t('addChild'),
    }))
  if (spouseRows.length !== 1) {
    childTargets.push({ union: null,
                        label: spouseRows.length ? t('addChildAlone') : t('addChild') })
  }

  const link = (x: number | null) =>
    x ? <span className="lnk" onClick={() => onOpen(x)}>{primaryName(byId(x))}</span> : <i>{t('unknown')}</i>
  /** A relative's name, which opens the ring on its own rectangle. */
  const relLink = (x: number | null, rel: RelKind,
                   extra?: { union?: number; divorced?: boolean }) =>
    x ? (
      <button className="lnk" onClick={e =>
        setRelRing({ id: x, rel, ...extra,
                     rect: (e.currentTarget as HTMLElement).getBoundingClientRect() })}>
        {primaryName(byId(x))}
        {extra?.divorced && <span className="divorced"> ({t('divorced')})</span>}
      </button>
    ) : <i>{t('unknown')}</i>

  async function save() {
    setBusy(true)
    try { await api.updatePerson(id!, f); onChanged() } finally { setBusy(false) }
  }

  const open = id != null
  const parents: number[] = []
  if (p && graph) {
    for (const uid of p.parent_unions || []) {
      const u = graph.unions.find(x => x.id === uid)
      if (u) { if (u.a_id) parents.push(u.a_id); if (u.b_id) parents.push(u.b_id) }
    }
  }

  // Escape closes the sheet. Modal already did this, the sheet did not, so
  // the same key worked in one dialog and did nothing in the other. Found by
  // the browser harness, which could not get past an open sheet.
  useEffect(() => {
    if (!open) return
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [open, onClose])

  return (
    <div className={`sheet${open ? ' open' : ''}`} role="dialog" aria-hidden={!open}>
      <div className="grip" />
      <header>
        <b>{p ? primaryName(p) : t('person')}</b>
        <button className="btn sec" onClick={onClose} aria-label={t('close')}>✕</button>
      </header>
      {p && (
        <div className="body">
          {p.pending && <div className="hint pendingnote">{t('outTitle')}</div>}
          <label className="f">{t('name')}</label>
          <div className="row">
            <input value={f.given} placeholder={t('name')}
                   onChange={e => setF({ ...f, given: e.target.value })} />
            <input value={f.surname} placeholder={t('surname')}
                   onChange={e => setF({ ...f, surname: e.target.value })} />
          </div>

          <label className="f">{t('sex')}</label>
          <select value={f.sex} onChange={e => setF({ ...f, sex: e.target.value })}>
            <option value="M">{t('male')}</option>
            <option value="F">{t('female')}</option>
            <option value="U">{t('unknownSex')}</option>
          </select>
          {!!p.sex_guessed && (
            <div className="warnbox">
              {t('sexGuessed')}
            </div>
          )}

          <label className="f">{t('birth')}</label>
          <input value={f.birth} placeholder={t('datePlaceholder')}
                 onChange={e => setF({ ...f, birth: e.target.value })} />
          <label className="f">{t('death')}</label>
          <input value={f.death} placeholder={t('deathPlaceholder')}
                 onChange={e => setF({ ...f, death: e.target.value })} />
          <div className="hint">{t('partialDates')}</div>

          <div style={{ marginTop: 14 }}>
            <button className="btn wide" disabled={busy} onClick={save}>
              {busy ? t('saving') : t('save')}
            </button>
          </div>

          <PlacePanel personId={id!} place={p.place} address={p.address}
                      onChanged={() => { reloadPerson(); onChanged() }} />

          <SocialPanel personId={id!} links={p.links || {}}
                       onChanged={() => { reloadPerson(); onChanged() }} />

          <DivergenceBadge personId={id!} div={p.divergence}
                           onChanged={() => { reloadPerson(); onChanged() }} />

          <MediaPanel personId={id!} media={p.media || []}
                      onChanged={() => { reloadPerson(); onChanged() }} />

          <label className="f" style={{ marginTop: 18 }}>{t('parents')}</label>
          {parents.length
            ? parents.map((x, i) => <div className="rel" key={i}>{relLink(x, 'parent')}</div>)
            : <div className="rel muted">{t('notSet')}</div>}
          {parents.length < 2 && (
            <div className="chips">
              <button className="btn sec" disabled={busy}
                      onClick={() => setDlg({ kind: 'parent' })}>{t('addParent')}</button>
            </div>
          )}

          {/* Three generations, three blocks, in the order they sit on the
              canvas: above, beside, below. They used to be two — parents, then
              a combined "spouses and children" in which the children were
              nested inside whichever marriage produced them. That mirrors the
              database, not the question being asked. "Who are this person's
              children" was a list you had to assemble yourself out of two or
              three sub-lists, and a child of a second marriage read as a
              property of the second WIFE. */}
          <label className="f" style={{ marginTop: 16 }}>{t('spouses')}</label>
          {spouseRows.length
            ? spouseRows.map(sp => (
                <div className={'rel' + (sp.divorced ? ' isdivorced' : '')} key={sp.union}>
                  {relLink(sp.other, 'spouse', { union: sp.union, divorced: sp.divorced })}
                  {sp.date ? ' · ' + sp.date : ''}
                </div>
              ))
            : <div className="rel muted">{t('none')}</div>}
          <div className="chips">
            <button className="btn sec" disabled={busy}
                    onClick={() => setDlg({ kind: 'spouse' })}>{t('addSpouse')}</button>
          </div>

          <label className="f" style={{ marginTop: 16 }}>{t('children')}</label>
          {childRows.length
            ? childRows.map(c => (
                <div className="rel" key={c.id}>
                  {relLink(c.id, 'child')}
                  {/* Which marriage this child belongs to, said once per child
                      rather than by nesting. Only shown when there is more
                      than one possibility — with a single family it is noise. */}
                  {spouseRows.length > 1 && (
                    <span className="relwith">
                      {c.other ? `${t('with')} ` : ''}
                      {c.other ? link(c.other) : t('secondParentUnknown')}
                    </span>
                  )}
                </div>
              ))
            : <div className="rel muted">{t('none')}</div>}
          <div className="chips">
            {/* One button per family, because "add a child" cannot be answered
                without knowing which one. With a single family there is only
                one answer, so it is not asked. */}
            {childTargets.map(tg => (
              <button className="btn sec" key={tg.union ?? 'solo'} disabled={busy}
                      onClick={() => setDlg({ kind: 'child', union: tg.union })}>
                {tg.label}
              </button>
            ))}
          </div>

          {/* Deleting a person, last on the card and twice-asked.
              Two confirmations is not theatre here: this is the only control in
              the app that destroys a human being's record — their photographs,
              their dates, and their place in everyone else's family — and the
              tree is a shared document where the mistake would be found by
              somebody who did not make it. The second question is worded to be
              read rather than tapped through, and it names the person. */}
          <div className="dangerzone">
            <label className="f">{t('dangerZone')}</label>
            {del === 0 && (
              <button className="btn sec danger" disabled={busy}
                      onClick={() => { setDel(1); setDelErr('') }}>
                {t('deletePerson')}
              </button>
            )}
            {del === 1 && (
              <div className="confirmbox">
                <b>{t('deleteAsk1')}</b>
                <div className="hint">{t('deleteWhat')
                  .replace('{name}', primaryName(p))
                  .replace('{media}', String((p.media || []).length))}</div>
                <div className="chips">
                  <button className="btn sec" onClick={() => setDel(0)}>{t('cancel')}</button>
                  <button className="btn danger" onClick={() => setDel(2)}>
                    {t('deleteYes1')}
                  </button>
                </div>
              </div>
            )}
            {del === 2 && (
              <div className="confirmbox hard">
                <b>{t('deleteAsk2').replace('{name}', primaryName(p))}</b>
                <div className="hint">{t('deleteFinal')}</div>
                <div className="chips">
                  <button className="btn sec" onClick={() => setDel(0)}>{t('keep')}</button>
                  <button className="btn danger" disabled={busy} onClick={async () => {
                    setBusy(true); setDelErr('')
                    try {
                      await api.deletePerson(id!)
                      setDel(0); onClose(); onChanged()
                    } catch (e: any) {
                      setDelErr(e.message || String(e)); setDel(0)
                    } finally { setBusy(false) }
                  }}>{t('deleteYes2')}</button>
                </div>
              </div>
            )}
            {delErr && <div className="err">{delErr}</div>}
          </div>
        </div>
      )}

      {dlg && id != null && (
        <RelativeDialog kind={dlg.kind as RelKind} personId={id} treeId={treeId}
          unionId={dlg.kind === 'child' ? (dlg as any).union : undefined}
          onClose={() => setDlg(null)}
          onDone={() => { setDlg(null); reloadPerson(); onChanged() }} />
      )}

      {/* The ring on a relative. Two actions, and a third for a marriage. */}
      {relRing && id != null && (
        <RadialMenu at={relRing} onClose={() => setRelRing(null)}
          items={relativeItems(relRing, id, {
            onGo: () => { setRelRing(null); onOpen(relRing.id) },
            onDetach: async () => {
              try {
                await api.detach(id, relRing.rel, relRing.id)
                setRelRing(null); reloadPerson(); onChanged()
              } catch (e: any) { alert(e.message || String(e)) }
            },
            onDivorce: async () => {
              try {
                await api.patchUnion(relRing.union!, { divorced: !relRing.divorced })
                setRelRing(null); reloadPerson(); onChanged()
              } catch (e: any) { alert(e.message || String(e)) }
            },
          })} />
      )}
    </div>
  )
}
