/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* AI-assisted import (#39): a spreadsheet, a list, or a photograph of a chart.
 *
 * NOT A SECOND IMPORTER. The GEDCOM path is untouched - it parses exactly, and
 * a model has no business in the middle of a format that does. This is for
 * everything a family actually has instead: the spreadsheet somebody keeps,
 * the printed list, the photographed hand-drawn chart.
 *
 * THREE PROPERTIES, and they are the whole design:
 *
 * 1. The file becomes TEXT on the server (`backend/readfile.py`), not a blob
 *    forwarded to a model. A spreadsheet handed over as a file is one the
 *    model guesses at; handed over as rows it can read.
 *
 * 2. THE PERSON SEES WHAT WAS READ BEFORE THE MODEL DOES. A column read into
 *    the wrong place is obvious in a table and invisible in a list of forty
 *    proposed edits, so the extracted text is shown and nothing is sent until
 *    a second, deliberate press.
 *
 * 3. Nothing is written. Same rule as the chat and it matters MORE here, not
 *    less: one bad sentence is one bad proposal, one bad spreadsheet is two
 *    hundred. The result is the same reviewable list applied by the same
 *    explicit Apply.
 *
 * Chunked, because a 200-row sheet is not one prompt - and the screen says
 * which part it is on, since a long job with no progress is one people reload
 * in the middle of.
 */
import { useRef, useState } from 'react'
import { api } from '../api'
import { t } from '../i18n'
import { prepare, type ChatImage } from '../photo'

/* Rows per request. Small enough that the model is still reading carefully at
   the bottom of the batch - the failure mode of a long table is not an error,
   it is attention quietly running out half way down and nobody being able to
   tell which half. */
const BATCH_ROWS = 40

type Proposal = { actions: any[]; reply: string; part: number }

export function AiImport({ treeId, onChanged }:
                         { treeId: number; onChanged: () => void }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [read, setRead] = useState<{ text: string; rows: number; kind: string
                                     sheets: string[]; note?: string } | null>(null)
  const [pics, setPics] = useState<ChatImage[]>([])
  const [props, setProps] = useState<Proposal[]>([])
  const pick = useRef<HTMLInputElement>(null)

  function reset() { setRead(null); setPics([]); setProps([]); setMsg('') }

  async function choose(f?: File | null) {
    if (!f) return
    reset()
    if (/\.ged$/i.test(f.name)) { setMsg(t('aiImportGedcom')); return }
    setBusy(true)
    try {
      if (/^image\//.test(f.type)) {
        /* A PHOTOGRAPH GOES STRAIGHT TO THE CHAT'S OWN PATH, resized in the
           browser exactly as the chat does. There is nothing to extract and
           nothing to preview beyond the picture itself - the model reads the
           page, and it has been able to do that since the chat could. */
        const im = await prepare(f)
        setPics([im])
        setRead({ text: '', rows: 0, kind: 'image', sheets: [] })
      } else {
        const r = await api.aiImportRead(f)
        setRead(r)
        if (r.note) setMsg(r.note)
      }
    } catch (e: any) { setMsg(e.message || String(e)) }
    finally { setBusy(false) }
  }

  /* One instruction, sent with every batch.
     It repeats the two rules the model has to follow here and that the chat's
     own prompt does not cover: the rows are a TABLE whose columns it has to
     work out, and a row it cannot read is a row to say so about rather than
     to guess at. A wrong ancestor is worse than a missing one. */
  const INSTRUCTION =
    'The following is part of a family list a person is importing. Work out ' +
    'what the columns mean from the content, then propose the edits that add ' +
    'these people and their relationships to the tree. Resolve every name ' +
    'with find_people first - many of them may already exist, and this is a ' +
    'family that reuses given names heavily. If a row is unreadable or ' +
    'ambiguous, say so and propose nothing for it: a wrong ancestor is worse ' +
    'than a missing one. Say briefly what you read before proposing.'

  async function ask() {
    if (!read || busy) return
    setBusy(true); setProps([]); setMsg('')
    try {
      const lines = read.text ? read.text.split('\n') : []
      const batches: string[] = []
      for (let i = 0; i < lines.length; i += BATCH_ROWS) {
        batches.push(lines.slice(i, i + BATCH_ROWS).join('\n'))
      }
      if (!batches.length) batches.push('')

      const got: Proposal[] = []
      let last = ''
      for (let i = 0; i < batches.length; i++) {
        setMsg(t('aiImportBatch').replace('{n}', String(i + 1))
                                 .replace('{total}', String(batches.length)))
        /* NO HISTORY BETWEEN BATCHES, deliberately. Carrying the previous
           batch forward would re-send the whole table on every request and
           grow it quadratically - and each batch is self-contained, because
           `find_people` resolves against the real tree rather than against
           what the model said last time. */
        const d = await api.chat(
          INSTRUCTION + '\n\n' + batches[i], [],
          i === 0 ? pics : [])
        if (d.actions?.length) {
          got.push({ actions: d.actions, reply: d.reply || '', part: i + 1 })
          setProps([...got])
        }
        /* WHY IT PROPOSED NOTHING, kept whatever the batch count is. The
           first version only reported this for a single-batch file, so a
           twelve-batch spreadsheet against an unconfigured model finished in
           silence with nothing on the screen - and "the model is not set up"
           is exactly the sentence somebody needs at that moment. */
        last = d.reply || ''
      }
      if (!got.length) setMsg(last || t('aiImportNothing'))
      if (got.length) {
        setMsg(t('aiImportDone').replace('{rows}', String(read.rows || batches.length))
                                .replace('{batches}', String(batches.length)))
      }
    } catch (e: any) { setMsg(e.message || String(e)) }
    finally { setBusy(false) }
  }

  async function applyOne(i: number) {
    setBusy(true)
    try {
      const r = await api.chatApply(props[i].actions, treeId)
      setProps(p => p.map((x, k) => k === i
        ? { ...x, actions: [], reply: r.ok ? t('applied')
            : t('error') + ': ' + (r.error || '') } : x))
      onChanged()
    } catch (e: any) { setMsg(e.message || String(e)) }
    finally { setBusy(false) }
  }

  return (
    <>
      {/* THE TITLE IS THE FOLD'S (hmtree#71). This panel is wrapped in its own
          subfold in Trees.tsx, so a heading here would repeat it and divide
          the body it sits in. */}
      <div className="hint">{t('aiImportHint')}</div>
      <input ref={pick} type="file" hidden
             accept=".xlsx,.csv,.tsv,.txt,.md,image/*"
             onChange={e => { choose(e.target.files?.[0]); e.target.value = '' }} />
      <button className="btn sec" disabled={busy}
              onClick={() => pick.current?.click()}>{t('chooseFile')}</button>

      {read && (
        <>
          <label className="f" style={{ marginTop: 12 }}>{t('aiImportRead')}</label>
          <div className="hint">{t('aiImportReadHint')}</div>
          {read.kind === 'image'
            ? pics.map((p, i) => <img key={i} src={p.preview} alt=""
                                      style={{ maxWidth: '100%', borderRadius: 8 }} />)
            : <pre style={{ maxHeight: 220, overflow: 'auto', fontSize: 12,
                            whiteSpace: 'pre', background: 'var(--bg-sunken)',
                            padding: 8, borderRadius: 8 }}>{read.text}</pre>}
          <button className="btn" disabled={busy} style={{ marginTop: 8 }}
                  onClick={ask}>{t('aiImportAsk')}</button>
        </>
      )}

      {props.map((p, i) => (
        <div key={i} className="warnbox" style={{ marginTop: 8 }}>
          <div className="hint">{p.reply}</div>
          {p.actions.length > 0 && (
            <>
              <ul>{p.actions.map((a, k) => <li key={k}>{a.summary}</li>)}</ul>
              <button className="btn" disabled={busy}
                      onClick={() => applyOne(i)}>{t('apply')}</button>
            </>
          )}
        </div>
      ))}

      {msg && <div className="hint">{msg}</div>}
    </>
  )
}
