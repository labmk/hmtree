/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useState } from 'react'
import { t } from '../i18n'
import { BASE } from '../base'

/* THE EMPTY STATE IS A SCREEN, NOT A CAPTION (hmkit blocks/onboarding.md §3).
 *
 * A fresh instance used to render the canvas with nothing on it and a `+` in
 * the corner — the one view guaranteed to be seen by somebody who has never
 * used this app, styled as an absence. Two of them, because there are two
 * empty states and they need different actions:
 *
 *   there is no tree      -> make one
 *   there is a tree, empty -> add the first person
 *
 * Three rules from the block, and each of them cost somebody an evening
 * elsewhere:
 *
 * **One button.** hmtrip's empty trip offered the document picker, the AI and
 * the archive; three choices where one can work is how an empty state becomes
 * a puzzle. The tree's name is asked for on the same screen because the server
 * requires one — that is the single action completing itself, not a second
 * choice.
 *
 * **Say what DOES exist.** "You have nothing" is wrong and alarming when four
 * archived trees are sitting in the menu, so they are named.
 *
 * **It must be reachable again.** Nothing here invents state to answer "where
 * do I start?" (§2: hmtrip's trip page created a trip on a GET, and the
 * invented thing then WAS the answer, so the empty state could never be
 * reached a second time). Archive the last tree and this screen comes back.
 */
export function StartNoTree({ archived, busy, onCreate }: {
  archived: { id: number; name: string }[]
  busy: boolean
  onCreate: (name: string) => void
}) {
  const [name, setName] = useState('')
  const [open, setOpen] = useState(false)
  return (
    <div className="start" data-act="start-no-tree">
      <div className="startbox">
        <img className="startmark" src={BASE + '/static/icon.svg'} alt="" />
        <h2>{t('startNoTreeTitle')}</h2>
        <p>{t('startNoTreeSub')}</p>
        {open ? (
          <form onSubmit={e => { e.preventDefault(); if (name.trim()) onCreate(name.trim()) }}>
            <input value={name} onChange={e => setName(e.target.value)} data-act="start-tree-name"
                   placeholder={t('treeName')} autoFocus />
            <button className="btn wide" data-act="start-create-tree-go" disabled={busy || !name.trim()}>
              {busy ? t('saving') : t('startCreateTree')}
            </button>
          </form>
        ) : (
          <button className="btn wide" data-act="start-create-tree" onClick={() => setOpen(true)}>
            {t('startCreateTree')}
          </button>
        )}
        {archived.length > 0 && (
          <div className="hint">
            {t('startArchivedExist')}: {archived.map(a => a.name).join(' · ')}
          </div>
        )}
      </div>
    </div>
  )
}

export function StartNoPeople({ treeName, onAdd }: {
  treeName: string
  onAdd: () => void
}) {
  return (
    <div className="start" data-act="start-no-people">
      <div className="startbox">
        <img className="startmark" src={BASE + '/static/icon.svg'} alt="" />
        <h2>{t('startNoPeopleTitle')}</h2>
        {/* The tree's own name, because the difference between "this app is
            empty" and "this tree is empty" is the whole of what somebody needs
            to know here. */}
        <p>{treeName ? `${t('startNoPeopleSub')} — ${treeName}` : t('startNoPeopleSub')}</p>
        <button className="btn wide" data-act="start-add-person" onClick={onAdd}>{t('startAddPerson')}</button>
        <div className="hint">{t('startNoPeopleHint')}</div>
      </div>
    </div>
  )
}
