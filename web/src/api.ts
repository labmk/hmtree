import { t } from './i18n'
import { BASE, ownController } from './base'
import { end as carryEnd, enqueue, noteCarried, noteLive, queueing, realId,
         search as carrySearch, type Draft } from './carry'
import { localCard, overGraph, overPerson, overSearch, overTrees, relational, waiting } from './overlay'
import type { ChatImage } from './photo'
/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* The REST API is the contract.
 *
 * Deliberately the only place that talks to the server. A Capacitor build or a
 * separate native iOS client is then an additional consumer of the same
 * endpoints rather than a fork of the app — that was the condition attached to
 * the "PWA first, native later" decision.
 */
export type Name = { given: string; surname: string; kind: string; primary: boolean }
export type Place = {
  key: string; kind: 'country' | 'city'; cc: string
  name: string; country?: string | null; label: string
  lat?: number | null; lon?: number | null
}
export type Person = {
  id: number; sex: 'M' | 'F' | 'U'; sex_guessed?: number
  birth_text?: string; birth_y?: number; death_text?: string; death_y?: number
  names: Name[]
  photo?: number            // media id of the card photo, if any
  /* Where they are from. `place_key` is what is STORED; `place` is resolved by
     the server in the reader's own language, so the same person reads `Ереван`
     in Russian and `Երևան` in Armenian. `address` is the free-text fallback
     for somewhere the list does not have, and never carries coordinates. */
  place_key?: string | null
  place?: Place | null
  address?: string | null
  /** Changed or made on this device and not sent yet (overlay.ts). */
  pending?: boolean
}
export type Media = {
  id: number; kind: 'photo' | 'audio' | 'video'; mime: string
  filename?: string; size: number; caption?: string; created_at: number; created_by?: string
}
export type Union = {
  id: number; a_id: number | null; b_id: number | null
  kind: string; date_text?: string; date_y?: number; children: number[]
  /** A fact about the marriage, not about either partner. */
  divorced?: number | boolean
}
export type Graph = { people: Person[]; unions: Union[] }

export class Unauthorised extends Error {}

/* The connection failed, as opposed to the server saying no.
 *
 * These were indistinguishable until the offline shell existed, and the app
 * drew the wrong conclusion: a failed /api/me on a train put people on the
 * SIGN-IN screen, where their password did not work either — because nothing
 * was wrong with their session. Telling the two apart is what lets the app say
 * "you are offline" and keep the session it already has. */
export class Offline extends Error {}

/* A NETWORK THAT DROPS PACKETS NEVER REJECTS — no RST, no ICMP, no DNS failure
 * — so `fetch` never settles and the `catch` below never runs. The comment
 * there used to claim it covered "the request never completing"; it did not,
 * and that is why a blackholed link left this app on "Loading…" for as long as
 * anybody was willing to watch. `navigator.onLine` is no help: it stays TRUE
 * throughout, because the wifi is associated and the route exists.
 *
 * With a deadline the abort makes `fetch` reject, which throws Offline, which
 * is the signal the app already knows how to draw. Nothing downstream changed.
 *
 * 8s: every read here answers in well under a second on a working link, and the
 * shell is already on screen by then, so the cost of being wrong is a retry
 * button rather than a lost page.
 *
 * BUT AN UPLOAD IS NOT A READ. A GEDCOM import or a message with attachments
 * legitimately takes minutes on a phone, and cutting those off at 8s would
 * break the one operation the deadline was never about. FormData is exactly
 * that set, so it decides — no call site has to remember. */
const DEADLINE = 8000
const UPLOAD_DEADLINE = 300000

async function req(url: string, init?: RequestInit) {
  let r: Response
  const ms = init?.body instanceof FormData ? UPLOAD_DEADLINE : DEADLINE
  const ctl = new AbortController()
  const timer = setTimeout(() => ctl.abort(), ms)
  try {
    // `signal` last: it must not be overridable by a caller's init, or the one
    // request that hangs is the one that opted out.
    r = await fetch(url, { credentials: 'same-origin', ...init, signal: ctl.signal })
  } catch {
    // fetch rejects on a network-layer failure — no route, DNS — and now also
    // when the deadline aborts it. An HTTP error status is a RESOLVED promise.
    throw new Offline('no connection')
  } finally {
    clearTimeout(timer)
  }
  if (r.status === 401) {
    // Release the body nobody reads: relayed by the worker (the carried
    // reads, public/sw.js) an unread one keeps the request open, and every
    // harness waiting for the network to settle waited forever.
    try { await r.body?.cancel() } catch { /* already gone */ }
    throw new Unauthorised('not signed in')
  }
  // The worker answered from the carried copy (public/sw.js): the app draws it
  // as it would the server's, and the bar says how old it is.
  const at = r.headers.get('X-Hmtree-Carried')
  if (at) noteCarried(Number(at))
  else if (r.ok && !init?.method) noteLive()
  if (!r.ok) {
    let d: any = null
    try { d = await r.json() } catch {}
    const e: any = new Error(d?.message || d?.error || `HTTP ${r.status}`)
    e.status = r.status; e.data = d
    throw e
  }
  return r
}

const json = (body: any) => ({
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

/* WRITES WITH NO CONNECTION (docs/architecture.md, "Interfaces"). While the app reads
 * the carried copy, the writes whose form is a §13 form key for key are kept
 * in the outbox (carry.ts) and sent over the §13 action later; the answer the
 * dialog gets is the one it would have had, with a negative id for what it
 * made. Everything else still says it needs a connection. A write that fails
 * ONLINE is never queued: the private route has no idempotency key, and a
 * create whose answer was lost would land twice. */
const FORM = ['given', 'surname', 'sex', 'birth', 'death']
const NEW = ['given', 'surname', 'sex', 'birth']
/** The form's keys of a dialog's body: an edit sends every one (blank clears
 *  it, as online), a create only those filled in. */
function form(p: any, keys: string[]) {
  const out: Record<string, string> = {}
  for (const k of keys) if (typeof p?.[k] === 'string' && (keys === FORM || p[k] || k === 'given')) out[k] = p[k]
  return out
}
function shaped(p: any, keys: string[], also: string[] = []) {
  return Object.keys(p || {}).every(k => keys.includes(k) || also.includes(k) || p[k] == null) &&
    keys.every(k => p?.[k] == null || typeof p[k] === 'string')
}
const offlineOnly = () => new Offline(t('needsConnection'))
/** A queued item's id once its create was sent, else the negative one. */
const resolved = (id: number) => (id < 0 ? realId(id) : id)
/** The write goes to the outbox: the copy is being read, or it names an item
 *  that exists only in the outbox. */
const queue = (...ids: (number | null | undefined)[]) =>
  queueing() || ids.some(i => i != null && i < 0 && resolved(i) < 0)
const keep = (d: Draft) => enqueue({ ...d, tree: d.tree ?? openTree })

let openTree = 0
/** The tree on screen: a 410'd edit is offered back as a new person in it. */
export function setOpenTree(id: number) { openTree = id }

export const api = {
  async me() { return (await req(BASE + '/api/me')).json() },

  /* Plain fetch, not `req`: this is asked for by the diagnostics export, which
     has to work when nothing else does — including when the session is the
     thing that is broken. `req` would throw Unauthorised and the file would
     lose the one field that identifies the build it describes.

     `cache: 'no-store'`, and it is load-bearing rather than careful: this is
     the route the stale-build check compares against, and a version endpoint
     answered from a cache can never report a change. Everywhere else in this
     file a stale answer is merely old; here it defeats the whole mechanism.
     The service worker never touches /api/*, so this is about the browser's
     own HTTP cache. */
  async version(): Promise<string | null> {
    try {
      const r = await fetch(BASE + '/api/version',
                            { credentials: 'same-origin', cache: 'no-store' })
      return r.ok ? ((await r.json()).version ?? null) : null
    } catch { return null }
  },

  async patchMe(body: any) {
    return (await req(BASE + '/api/me', {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })).json()
  },
  async logout() {
    // HMC owns the session: its API clears both cookies (hmkit contract §4, `POST logout`).
    // Absolute on purpose, `/_hmc/` is the one root-relative path an app may use.
    try { await fetch('/_hmc/api/logout', { method: 'POST', credentials: 'same-origin' }) }
    catch { /* offline: the cookie stays, the device's copy still goes */ }
    // The carried copy goes with the session (hmkit blocks/sync.md), even when
    // the request above never reached the server.
    await carryEnd()
    // Tell the worker to forget too. Its caches are keyed by URL, not by
    // session, so they would otherwise outlive the sign-out on a shared iPad.
    try { ownController()?.postMessage('hmtree-sw-signout') } catch {}
  },

  async trees() {
    const list = await (await req(BASE + '/api/trees')).json()
    return waiting().length ? overTrees(list) : list
  },
  async createTree(name: string) {
    if (queue()) {
      const id = await keep({ kind: 'tree', what: 'tree-new', method: 'POST', path: 'api/hm/manage/trees',
                              form: { name } })
      return { id }
    }
    return (await req(BASE + '/api/trees', json({ name }))).json()
  },
  async patchTree(id: number, body: any) {
    id = resolved(id)
    if (queue(id)) {
      const keys = Object.keys(body || {})
      if (keys.length !== 1) throw offlineOnly()
      if (keys[0] === 'archived') {
        await keep({ kind: 'tree', id, what: body.archived ? 'archive' : 'unarchive', method: 'POST',
                     path: 'api/hm/manage/trees/{id}/' + (body.archived ? 'archive' : 'unarchive'), form: {} })
      } else if (keys[0] === 'name' || keys[0] === 'open_to_linking') {
        await keep({ kind: 'tree', id, what: 'tree-edit', method: 'PATCH', path: 'api/hm/manage/trees/{id}',
                     form: { [keys[0]]: keys[0] === 'name' ? String(body.name) : !!body.open_to_linking } })
      } else throw offlineOnly()
      return { ok: true }
    }
    return (await req(BASE + '/api/trees/' + id, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body) })).json()
  },
  async inviteToTree(id: number) { return (await req(BASE + `/api/trees/${id}/invite`, json({}))).json() },
  async acceptInvite(token: string) { return (await req(BASE + '/api/invite/' + token, json({}))).json() },

  async graph(tree = 0): Promise<Graph> {
    tree = resolved(tree)
    if (tree < 0) return overGraph({ people: [], unions: [] }, tree)
    const g = await (await req(BASE + '/api/graph' + (tree ? `?tree=${tree}` : ''))).json()
    return waiting().length ? overGraph(g, tree) : g
  },
  async person(id: number) {
    id = resolved(id)
    const all = async () => (relational() || id < 0 ? api.graph(0).catch(() => null) : null)
    if (id < 0) {
      const c = localCard(id, await all())
      if (!c) throw new Error(t('notFound'))
      return c
    }
    const card = await (await req(BASE + '/api/person/' + id)).json()
    return waiting().length ? overPerson(card, await all()) : card
  },
  async search(q: string) {
    let hits: any[]
    try { hits = await (await req(BASE + '/api/search?q=' + encodeURIComponent(q))).json() }
    catch (e) {
      // No connection: the carried people, by name and dates (carry.ts).
      const carried = e instanceof Offline ? await carrySearch(q) : null
      if (!carried) throw e
      hits = carried
    }
    return overSearch(q, hits)
  },

  // multipart, so no Content-Type header — the browser must set the boundary
  async contact(body: string, replyTo: string, files: File[], kind = 'contact') {
    const fd = new FormData()
    fd.append('body', body); fd.append('reply_to', replyTo); fd.append('kind', kind)
    for (const f of files) fd.append('files', f)
    return (await req(BASE + '/api/contact', { method: 'POST', body: fd })).json()
  },
  async importTree(f: File, name: string) {
    const fd = new FormData(); fd.append('file', f); fd.append('name', name)
    return (await req(BASE + '/api/trees/import', { method: 'POST', body: fd })).json()
  },
  async erasurePreview() { return (await req(BASE + '/api/me/erasure')).json() },
  async deleteMe(confirm: string) {
    return (await req(BASE + '/api/me/delete', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm }),
    })).json()
  },
  async review(tree: number) {
    return (await req(BASE + '/api/review?tree=' + (tree || 0))).json()
  },
  async completeness(tree: number) {
    return (await req(BASE + '/api/completeness?tree=' + (tree || 0))).json()
  },
  async reviewResolve(person_id: number, kind: string, action: string, value?: string) {
    return (await req(BASE + '/api/review/resolve', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ person_id, kind, action, value }),
    })).json()
  },
  async updatePerson(id: number, patch: any) {
    id = resolved(id)
    if (queue(id)) {
      if (!shaped(patch, FORM)) throw offlineOnly()
      await keep({ kind: 'person', id, what: 'edit', method: 'PATCH', path: 'api/hm/people/{id}',
                   form: form(patch, FORM) })
      return { ok: true }
    }
    return (await req(BASE + '/api/person/' + id, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch),
    })).json()
  },
  async createPerson(p: any) {
    const tree = resolved(p?.tree_id || 0)
    if (queue(tree)) {
      if (!shaped(p, NEW, ['tree_id'])) throw offlineOnly()
      const id = await keep({ kind: 'person', what: 'new', method: 'POST', form: form(p, NEW),
                              path: 'api/hm/people' + (tree ? '?tree={on}' : ''),
                              ...(tree ? { onId: tree, onKind: 'tree' as const } : {}), tree })
      return { id }
    }
    return (await req(BASE + '/api/person', json(p))).json()
  },
  /** A child. `anchor` is the parent the card was opened on: offline, a new
   *  child is the §13 "add child" of that parent, which takes the server's
   *  rule for the family (tools.add_child), so a dialog naming another family
   *  needs the connection. */
  async addChild(p: any, anchor?: number) {
    const parent = resolved(anchor ?? p?.parent_id ?? 0)
    if (queue(parent, p?.union_id, p?.child_id)) {
      if (!parent) throw offlineOnly()
      const existing = p?.child_id != null
      if (existing ? !shaped(p, [], ['child_id', 'union_id', 'parent_id']) : !shaped(p, NEW, ['tree_id', 'union_id', 'parent_id'])) throw offlineOnly()
      if (p.union_id != null) {
        // The family the server's rule picks: the parent's one, else theirs alone.
        const g = await api.graph(0).catch(() => null)
        const mine = g?.unions.filter(u => u.a_id === parent || u.b_id === parent) || []
        const picks = mine.length === 1 ? mine[0]
          : mine.find(u => (u.a_id === parent && u.b_id == null) || (u.b_id === parent && u.a_id == null))
        if (picks?.id !== p.union_id) throw offlineOnly()
      }
      if (existing) {
        await keep({ kind: 'person', id: parent, what: 'attach-child', method: 'POST',
                     path: 'api/hm/people/{id}/attach/child', form: {}, refs: { person: resolved(p.child_id) } })
        return { id: p.child_id, union_id: null }
      }
      const id = await keep({ kind: 'person', what: 'child', method: 'POST', form: form(p, NEW),
                              path: 'api/hm/people/{on}/child', onId: parent })
      return { id, union_id: null }
    }
    return (await req(BASE + '/api/child', json(p))).json()
  },
  async addUnion(p: any) {
    const a = resolved(p?.a_id ?? 0), b = resolved(p?.b_id ?? 0)
    if (queue(a, b)) {
      if (!a || !b || !shaped(p, [], ['a_id', 'b_id'])) throw offlineOnly()
      await keep({ kind: 'person', id: a, what: 'attach-spouse', method: 'POST',
                   path: 'api/hm/people/{id}/attach/spouse', form: {}, refs: { person: b } })
      return { ok: true }
    }
    return (await req(BASE + '/api/union', json(p))).json()
  },
  /** A new person as someone's spouse: two calls online, one §13 action
   *  (`add spouse`) offline. */
  async addSpouse(anchor: number, p: any) {
    anchor = resolved(anchor)
    if (queue(anchor)) {
      if (!shaped(p, NEW, ['tree_id'])) throw offlineOnly()
      const id = await keep({ kind: 'person', what: 'spouse', method: 'POST', form: form(p, NEW),
                              path: 'api/hm/people/{on}/spouse', onId: anchor })
      return { id }
    }
    const made = await api.createPerson(p)
    await api.addUnion({ a_id: anchor, b_id: made.id })
    return made
  },
  async addParent(id: number, body: any) {
    id = resolved(id)
    if (queue(id, body?.parent_id)) {
      if (body?.parent_id != null) {
        if (!shaped(body, [], ['parent_id'])) throw offlineOnly()
        await keep({ kind: 'person', id, what: 'attach-parent', method: 'POST',
                     path: 'api/hm/people/{id}/attach/parent', form: {}, refs: { person: resolved(body.parent_id) } })
        return { parent_id: body.parent_id }
      }
      if (!shaped(body, NEW, ['tree_id'])) throw offlineOnly()
      const pid = await keep({ kind: 'person', what: 'parent', method: 'POST', form: form(body, NEW),
                               path: 'api/hm/people/{on}/parent', onId: id })
      return { parent_id: pid }
    }
    return (await req(BASE + `/api/person/${id}/parent`, json(body))).json()
  },
  async setParents(id: number, p: any) { return (await req(BASE + `/api/person/${id}/parents`, json(p))).json() },

  mediaUrl: (id: number) => BASE + `/api/media/${id}`,

  async uploadMedia(personId: number, file: File, onProgress?: (pct: number) => void) {
    // XHR rather than fetch: fetch still has no upload progress, and a video
    // upload with no feedback looks like a hang.
    return new Promise<Media>((resolve, reject) => {
      const fd = new FormData()
      fd.append('file', file)
      const x = new XMLHttpRequest()
      x.open('POST', BASE + `/api/person/${personId}/media`)
      x.withCredentials = true
      x.upload.onprogress = e => {
        if (e.lengthComputable && onProgress) onProgress(Math.round(100 * e.loaded / e.total))
      }
      x.onload = () => x.status < 300
        ? resolve(JSON.parse(x.responseText))
        : reject(new Error(JSON.parse(x.responseText || '{}').detail || `HTTP ${x.status}`))
      x.onerror = () => reject(new Error('network error'))
      x.send(fd)
    })
  },

  async deleteMedia(id: number) {
    return (await req(BASE + '/api/media/' + id, { method: 'DELETE' })).json()
  },

  async mapConfig() { return (await req(BASE + '/api/map/config')).json() },
  async mapPoints(tree = 0) {
    return (await req(BASE + '/api/map' + (tree ? `?tree=${tree}` : ''))).json()
  },
  async timeline(tree = 0) {
    return (await req(BASE + '/api/timeline' + (tree ? `?tree=${tree}` : ''))).json()
  },
  async events(tree = 0, guess = true) {
    const q = new URLSearchParams()
    if (tree) q.set('tree', String(tree))
    q.set('guess', guess ? '1' : '0')
    return (await req(BASE + '/api/events?' + q)).json()
  },
  /** Online the web's route; queued, the `place` action, whose `place` is the
   *  list's entity id (`c:12` reads `c.12`). A place picked from the list
   *  needed the list, so offline it is an address in words or a clear. */
  async setPlace(id: number, body: any, label?: string) {
    id = resolved(id)
    if (queue(id)) {
      if (!shaped(body, ['place_key', 'address'])) throw offlineOnly()
      const key = (body.place_key || '').trim()
      const form: Record<string, string> = key ? { place: key.replace(':', '.') } : { place: '', address: body.address || '' }
      await keep({ kind: 'person', id, what: 'place', method: 'PUT', path: 'api/hm/people/{id}/place', form,
                   show: { place: key ? { key, label: label || key } : null, address: key ? null : body.address || null } })
      return { ok: true }
    }
    return (await req(BASE + `/api/person/${id}/place`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body) })).json()
  },

  async socialFields() { return (await req(BASE + '/api/social-fields')).json() },
  async setLinks(id: number, links: Record<string, string>) {
    id = resolved(id)
    if (queue(id)) {
      if (!shaped(links, Object.keys(links || {}))) throw offlineOnly()
      await keep({ kind: 'person', id, what: 'links', method: 'PUT', path: 'api/hm/people/{id}/links', form: { ...links } })
      return { ok: true }
    }
    return (await req(BASE + `/api/person/${id}/links`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ links }) })).json()
  },

  /** A family's date or divorce; queued, the `union` item's edit. */
  async patchUnion(uid: number, body: any) {
    if (queue(uid)) {
      const keys = Object.keys(body || {})
      if (uid < 0 || !keys.length || keys.some(k => !['date', 'divorced'].includes(k)) ||
          (body.date != null && typeof body.date !== 'string') ||
          (body.divorced != null && typeof body.divorced !== 'boolean')) throw offlineOnly()
      await keep({ kind: 'union', id: uid, what: 'union-edit', method: 'PATCH', path: 'api/hm/unions/{id}', form: { ...body } })
      return { ok: true }
    }
    return (await req(BASE + '/api/union/' + uid, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body) })).json()
  },
  /** Remove a RELATIONSHIP. Both people stay; only the link goes. */
  async detach(id: number, rel: 'parent' | 'spouse' | 'child', other: number) {
    id = resolved(id); other = resolved(other)
    if (queue(id, other)) {
      await keep({ kind: 'person', id, what: 'detach', method: 'POST', path: 'api/hm/people/{id}/detach',
                   form: { rel }, refs: { person: other } })
      return { ok: true }
    }
    return (await req(BASE + `/api/person/${id}/detach`, json({ rel, other }))).json()
  },
  async deletePerson(id: number) {
    id = resolved(id)
    if (queue(id)) {
      await keep({ kind: 'person', id, what: 'delete', method: 'DELETE', path: 'api/hm/people/{id}', form: {} })
      return { ok: true }
    }
    return (await req(BASE + '/api/person/' + id, { method: 'DELETE' })).json()
  },
  /* Autocomplete over the BUNDLED country and city list — a local file on our
     own server, not a third-party geocoder. That is the difference that
     matters: the old version forwarded what somebody was typing about where a
     living relative lives, once per pause, to a stranger. */
  async places(q: string) {
    return (await req(BASE + '/api/places?q=' + encodeURIComponent(q))).json()
  },

  async divergence(id: number) { return (await req(BASE + `/api/person/${id}/divergence`)).json() },
  async adopt(id: number, fields: string[]) {
    return (await req(BASE + `/api/person/${id}/adopt`, json({ fields }))).json()
  },

  async chat(message: string, history: any[], images?: ChatImage[]) {
    // Only mime and data go up. A ChatImage also carries `preview`, which is
    // the SAME picture again as a data: URL for the thumbnail — sending the
    // whole object doubled the upload of every photograph for nothing.
    const pics = (images || []).map(({ mime, data }) => ({ mime, data }))
    return (await req(BASE + '/api/chat', json({ message, history, images: pics }))).json()
  },
  async chatApply(actions: any[], tree_id = 0) {
    return (await req(BASE + '/api/chat/apply', json({ actions, tree_id }))).json()
  },
  /* Read a file the tree importer cannot (#39). Talks to no model and writes
     nothing: it hands back the text so the PERSON can check it first. */
  async aiImportRead(f: File) {
    const fd = new FormData(); fd.append('file', f)
    return (await req(BASE + '/api/trees/ai-import/read', { method: 'POST', body: fd })).json()
  },
}

export const primaryName = (p?: Person) => {
  if (!p?.names?.length) return '—'
  const n = p.names[0]
  return `${n.given} ${n.surname}`.trim() || '—'
}
export const otherNames = (p?: Person) =>
  (p?.names || []).slice(1).map(n => `${n.given} ${n.surname}`.trim()).filter(Boolean)

const yr = (t?: string) => (t ? (String(t).match(/(\d{4})/)?.[1] ?? String(t)) : '')
export const lifespan = (p?: Person) => {
  const b = yr(p?.birth_text), d = yr(p?.death_text)
  if (!b && !d) return ''
  if (b && d) return `${b} – ${d}`
  return d ? `† ${d}` : `${t('bornShort')} ${b}`
}
