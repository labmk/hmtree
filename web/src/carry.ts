/* The carried copy (docs/architecture.md, "Interfaces", hmkit blocks/sync.md, contract
 * 1.29 §16): the whole tree the person may see, in IndexedDB, so the app opens
 * and draws with no connection.
 *
 * ONE DATABASE PER ACCOUNT, never a URL cache. hmkit design/webapp.md §4 keeps
 * personal data out of Cache Storage: it outlives sign-out and is keyed by URL,
 * so on a shared iPad one person's tree would be answered to the next. Here the
 * name carries the account, sign-out deletes it, and a second account opens its
 * own or nothing.
 *
 * COMPLETE OR THE PREVIOUS ONE. A walk lands in `next`; only its last page plus
 * every required file (sha256 checked) commits it into `items` and `files`, in
 * one transaction. A walk cut off on a train resumes from its stored cursor on
 * the next try, and until it finishes the previous complete copy is the one the
 * app reads. hmtrip's `app/static/carry.js` is the same design, hand-ported.
 *
 * NOTHING HERE ANSWERS THE APP'S READS. The worker does (public/sw.js): the
 * reads the app makes are resources at their own paths, so a failed GET is
 * answered from `files` by path, and api.ts only notices the header saying so.
 * The pointer database names the account whose copy the worker may read; it
 * holds a username and nothing else.
 *
 * THE OUTBOX (step 4c). A write the app makes while it reads the copy is an
 * operation in `outbox`, stored before the dialog says "saved", and sent over
 * the §13 action it stands for (`/api/hm/…`, Idempotency-Key, If-Match) before
 * every walk. The private routes the app uses online have no idempotency key,
 * so they are never what the outbox sends: a create whose answer was lost on
 * a train would land twice. overlay.ts draws the copy with the outbox applied;
 * nothing queued is written into `items`, the walk after the send brings the
 * server's version. hmtrip's `flush` is the same design. */
import { BASE, NAME } from './base'

const NS = NAME + ':' + BASE + ':carry'
const EVERY = 5 * 60 * 1000
const FRESH = 60 * 1000          // a page load within a minute of a sync does not walk again

export type CarryState =
  | { kind: 'off' } | { kind: 'ask' } | { kind: 'never' }
  | { kind: 'syncing'; n: number } | { kind: 'files'; n: number }
  | { kind: 'missing'; n: number; at?: number }
  | { kind: 'synced'; at: number } | { kind: 'copy'; at: number }
  | { kind: 'signin'; at?: number } | { kind: 'storage'; e: string }

let state: CarryState = { kind: 'off' }
const listeners = new Set<(s: CarryState) => void>()
function set(s: CarryState) { state = s; listeners.forEach(f => f(s)) }
export function carryState() { return state }
export function onCarry(f: (s: CarryState) => void) { listeners.add(f); return () => { listeners.delete(f) } }

// --- the decision, per account per browser ----------------------------------
const choiceKey = (user: string) => NS + ':choice:' + user
export function choice(user: string): 'yes' | 'no' | null {
  try { const v = localStorage.getItem(choiceKey(user)); return v === 'yes' || v === 'no' ? v : null }
  catch { return null }
}

// --- IndexedDB, promised ---------------------------------------------------
const dbName = (user: string) => NS + ':' + user
const STORES = ['meta', 'items', 'next', 'files']
const RETRY = 10 * 1000, RETRY_MAX = 10 * 60 * 1000

function opened(r: IDBOpenDBRequest): Promise<IDBDatabase> {
  return new Promise((ok, fail) => {
    r.onsuccess = () => {
      const db = r.result
      // Sign-out's delete, or another tab's upgrade, must not wait on this one.
      db.onversionchange = () => db.close()
      ok(db)
    }
    r.onerror = () => fail(r.error)
    r.onblocked = () => fail(new Error('blocked'))
  })
}
function open(user: string) {
  // Version 2 (step 4c) adds the outbox; a version 1 copy keeps its items.
  const r = indexedDB.open(dbName(user), 2)
  r.onupgradeneeded = () => {
    for (const s of STORES) if (!r.result.objectStoreNames.contains(s)) r.result.createObjectStore(s)
    if (!r.result.objectStoreNames.contains('outbox')) r.result.createObjectStore('outbox', { autoIncrement: true })
  }
  return opened(r)
}
function pointer() {
  const r = indexedDB.open(NS, 1)
  r.onupgradeneeded = () => { r.result.createObjectStore('meta') }
  return opened(r)
}
function done(tx: IDBTransaction): Promise<void> {
  return new Promise((ok, fail) => {
    tx.oncomplete = () => ok()
    tx.onerror = tx.onabort = () => fail(tx.error || new Error('aborted'))
  })
}
function ask<T>(r: IDBRequest<T>): Promise<T> {
  return new Promise((ok, fail) => { r.onsuccess = () => ok(r.result); r.onerror = () => fail(r.error) })
}
const get = (db: IDBDatabase, s: string, k: string) => ask<any>(db.transaction(s).objectStore(s).get(k))
function all(db: IDBDatabase, s: string): Promise<Record<string, any>> {
  return new Promise((ok, fail) => {
    const out: Record<string, any> = {}
    const r = db.transaction(s).objectStore(s).openCursor()
    r.onsuccess = () => {
      const c = r.result
      if (!c) return ok(out)
      out[String(c.key)] = c.value; c.continue()
    }
    r.onerror = () => fail(r.error)
  })
}
function put(db: IDBDatabase, s: string, k: string, v: any) {
  const tx = db.transaction(s, 'readwrite'); tx.objectStore(s).put(v, k); return done(tx)
}
function wipe(user: string): Promise<void> {
  return new Promise(ok => {
    const r = indexedDB.deleteDatabase(dbName(user))
    r.onsuccess = r.onerror = r.onblocked = () => ok()
  })
}
async function setCurrent(user: string | null) {
  try {
    const db = await pointer()
    const tx = db.transaction('meta', 'readwrite')
    if (user) tx.objectStore('meta').put(user, 'current'); else tx.objectStore('meta').delete('current')
    await done(tx); db.close()
  } catch { /* no IndexedDB: nothing is carried, nothing to point at */ }
}

// --- the walk --------------------------------------------------------------
class Stop { constructor(public kind: 'signin' | 'snapshot' | 'offline') {} }
type Walk = { since?: string; base?: string; scope?: string; as_of?: string; after?: string | null; seen?: number }

async function getJSON(path: string) {
  let r: Response
  try {
    r = await fetch(BASE + '/' + path, { credentials: 'same-origin', cache: 'no-store',
                                         headers: { Accept: 'application/json' } })
  } catch { throw new Stop('offline') }
  // A copy answered by the worker is not the server: never walk from it.
  if (r.headers.has('X-Hmtree-Carried')) throw new Stop('offline')
  return { status: r.status, body: await r.json().catch(() => null) }
}
const hex = (b: ArrayBuffer) => Array.from(new Uint8Array(b), x => x.toString(16).padStart(2, '0')).join('')
async function sha256(blob: Blob) {
  if (!crypto?.subtle) return null           // http on a LAN address: no subtle, no check
  return hex(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer()))
}

async function walkPages(db: IDBDatabase, walk: Walk): Promise<Walk> {
  for (;;) {
    const q = new URLSearchParams()
    if (walk.since) q.set('since', walk.since)
    if (walk.after) q.set('after', walk.after)
    const qs = q.toString()       // not `q.size`: Safari before 17 has no such property
    const r = await getJSON('api/hm/sync' + (qs ? '?' + qs : ''))
    if (r.status === 401) throw new Stop('signin')
    if (r.status === 410 || r.status === 403 || r.status === 404) throw new Stop('snapshot')
    if (r.status !== 200 || !r.body) throw new Stop('offline')
    const page = r.body
    if ((walk.scope && page.scope !== walk.scope) || (walk.since && walk.base && page.scope !== walk.base)) {
      throw new Stop('snapshot')
    }
    const tx = db.transaction(['next', 'meta'], 'readwrite')
    for (const ch of page.changes) tx.objectStore('next').put(ch, ch.uri)
    walk.scope = page.scope; walk.as_of = page.as_of; walk.after = page.next
    walk.seen = (walk.seen || 0) + page.changes.length
    tx.objectStore('meta').put(walk, 'walk')
    await done(tx)
    set({ kind: 'syncing', n: walk.seen })
    if (!page.next) return walk
  }
}

async function fetchFiles(db: IDBDatabase, items: Record<string, any>) {
  // Every resource of the copy as it will be after the commit.
  const want: Record<string, any> = {}
  for (const u of Object.keys(items)) for (const r of items[u].resources || []) want[r.path] = r
  const have = await all(db, 'files')
  const todo = Object.keys(want).filter(p => !(have[p] && have[p].sha256 === want[p].sha256))
  let missing = 0, left = todo.length
  for (const path of todo) {
    set({ kind: 'files', n: left })
    try {
      let r: Response
      try { r = await fetch(BASE + '/' + path, { credentials: 'same-origin', cache: 'no-store' }) }
      catch { throw new Stop('offline') }
      if (r.status === 401) throw new Stop('signin')
      if (!r.ok || r.headers.has('X-Hmtree-Carried')) throw new Error(String(r.status))
      const blob = await r.blob()
      const sum = await sha256(blob)
      if (sum && want[path].sha256 && sum !== want[path].sha256) throw new Error('sha256')
      await put(db, 'files', path, { sha256: want[path].sha256, mime: want[path].mime, blob })
    } catch (e) {
      if (e instanceof Stop && e.kind === 'signin') throw e
      // An original that did not come is not a reason to keep the old copy.
      if (!want[path].optional) missing++
    }
    left--
  }
  return { missing, want }
}

// A snapshot replaces the copy; a `since` walk applies its changes on top.
function commit(db: IDBDatabase, walk: Walk, changes: Record<string, any>, me: any,
                want: Record<string, any>) {
  const tx = db.transaction(['items', 'next', 'meta', 'files'], 'readwrite')
  const items = tx.objectStore('items'), meta = tx.objectStore('meta'), files = tx.objectStore('files')
  if (!walk.since) items.clear()
  for (const u of Object.keys(changes)) {
    if (changes[u].deleted) items.delete(u); else items.put(changes[u], u)
  }
  tx.objectStore('next').clear()
  meta.delete('walk')
  meta.put(me, 'me')
  const at = Date.now()
  meta.put({ as_of: walk.as_of, scope: walk.scope, at }, 'complete')
  // Files nothing references any more go with the commit, optional ones included.
  const r = files.getAllKeys()
  r.onsuccess = () => { for (const p of r.result) if (!want[String(p)]) files.delete(p) }
  return done(tx).then(() => at)
}

// --- the outbox ------------------------------------------------------------
export type OpWhat = 'edit' | 'delete' | 'new' | 'child' | 'parent' | 'spouse'
  | 'tree-new' | 'tree-edit' | 'archive' | 'unarchive' | 'media'
  | 'attach-child' | 'attach-parent' | 'attach-spouse' | 'detach' | 'place' | 'links' | 'union-edit'
/** A picked file held with its operation until the server has it (contract
 *  1.33 staged files): the same UUID and bytes again are the same stage. */
export type Stage = { id: string; name: string; mime: string; sha256: string | null; data: ArrayBuffer; sent?: boolean }
export type Op = {
  key?: number
  op_id: string
  what: OpWhat
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  /** `{id}` is the target's id, `{on}` the id of the item the path names. */
  path: string
  /** The item the operation changes; a create's is its own `local:` uri. */
  target: string
  /** The anchor of a relative, or the tree a person is created in. */
  on?: string
  create: boolean
  base_rev: number | null
  /** Made over an earlier queued write on the same item: its ETag is the base. */
  after_own?: boolean
  /** How often a 412 was sent again over the revision it named. */
  rebased?: number
  /** Was made over its own earlier writes: every one of them sent moves the
   *  base, a photo's too, or the edit queued after an edit and a photo is 412. */
  chain?: boolean
  form: Record<string, any>
  /** The app's id of the item a create makes: negative until it is sent. */
  local?: number
  /** The tree open when it was made, for "Add as a new person" after a 410. */
  tree?: number
  /** The carried item when the draft was made, the "before" of a refusal. */
  was?: any
  /** Adds to the item rather than replacing it, so it carries no If-Match. */
  attach?: boolean
  /** The files staged before the operation is sent. */
  stages?: Stage[]
  /** Form keys whose value is another item (an `item` input): its uri here,
   *  its server id written into the form when sent, so a person created in
   *  the outbox can be picked before their create has answered. */
  refs?: Record<string, string>
  /** What the card draws until it is sent, for a value the form cannot hold
   *  (a place's label). */
  show?: Record<string, any>
  state: 'waiting' | 'failed'
  error?: { status: number; body: any }
  tries?: number
  next_at?: number
  at: number
}

const APP = 'hm://' + NAME + '/'
const isLocal = (u?: string) => !!u && u.startsWith(APP) && u.slice(u.lastIndexOf('/') + 1).startsWith('local:')
const idOf = (u: string) => u.slice(u.lastIndexOf('/') + 1)
function uuid() {
  if (crypto?.randomUUID) return crypto.randomUUID()
  // http on a LAN address has no randomUUID; getRandomValues is still there.
  const b = crypto.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128
  const h = hex(b.buffer)
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}
const etagRev = (v: string | null) => { const m = /^(?:W\/)?"(\d+)"$/.exec(v || ''); return m ? Number(m[1]) : null }

/* The outbox as last read, so overlay.ts applies it without waiting on
 * IndexedDB, plus the two maps: `ids` a sent create's `local:` uri to the
 * server's, `nums` the app's negative id to the `local:` uri. */
let queued: Op[] = []
let ids: Record<string, string> = {}
let nums: Record<string, string> = {}
const outListeners = new Set<() => void>()
export function outbox() { return queued }
export function onOutbox(f: () => void) { outListeners.add(f); return () => { outListeners.delete(f) } }

function ops(db: IDBDatabase): Promise<Op[]> {
  return new Promise((ok, fail) => {
    const out: Op[] = []
    const r = db.transaction('outbox').objectStore('outbox').openCursor()
    r.onsuccess = () => {
      const c = r.result
      if (!c) return ok(out)
      out.push({ ...c.value, key: Number(c.key) }); c.continue()
    }
    r.onerror = () => fail(r.error)
  })
}
async function reload(db: IDBDatabase) {
  ;[queued, ids, nums] = await Promise.all([ops(db), get(db, 'meta', 'ids'), get(db, 'meta', 'nums')])
  ids = ids || {}; nums = nums || {}
  outListeners.forEach(f => f())
}
function putOp(db: IDBDatabase, op: Op) {
  const v = { ...op }; delete v.key
  return put(db, 'outbox', op.key as any, v)
}

/** The server uri an app id stands for, `local:` while its create waits. */
export function uriOf(kind: 'person' | 'tree' | 'union', n: number) {
  if (n < 0) { const l = nums[String(n)]; return l ? ids[l] || l : null }
  return APP + kind + '/' + n
}
/** …and back: a negative id whose create was sent reads as the server's. */
export function realId(n: number) {
  if (n >= 0) return n
  const l = nums[String(n)], r = l && ids[l]
  return r ? Number(idOf(r)) : n
}

/** Whether a write now goes to the outbox: this account carries a copy and
 *  the copy is what the app is reading. */
export function queueing() {
  return !!who && choice(who) === 'yes' && 'indexedDB' in window &&
    (state.kind === 'copy' || navigator.onLine === false)
}

export type Draft = Pick<Op, 'what' | 'method' | 'path' | 'form' | 'attach' | 'stages' | 'show'> & {
  kind: 'person' | 'tree' | 'union'
  /** Form keys naming a person by app id (Op.refs). */
  refs?: Record<string, number>
  /** The app's id of the item changed; absent for a create. */
  id?: number
  /** The app's id of the anchor or tree the path names. */
  onId?: number
  onKind?: 'person' | 'tree'
  tree?: number
}

/** Keep a write on the device; answers the app id a create stands for. */
export async function enqueue(d: Draft): Promise<number | undefined> {
  if (!who) throw new Error('not signed in')
  const db = await open(who)
  try {
    await reload(db)
    const create = d.id == null
    let local: number | undefined, target: string
    if (create) {
      local = Math.min(0, ...Object.keys(nums).map(Number)) - 1
      target = APP + d.kind + '/local:' + uuid()
      nums[String(local)] = target
    } else {
      const u = uriOf(d.kind, d.id!)
      if (!u) throw new Error('no such item on this device')
      target = u
    }
    const on = d.onId != null ? uriOf(d.onKind || 'person', d.onId) || undefined : undefined
    let refs: Record<string, string> | undefined
    for (const [k, n] of Object.entries(d.refs || {})) {
      const u = uriOf('person', n)
      if (!u) throw new Error('no such item on this device')
      ;(refs ||= {})[k] = u
    }
    const op: Op = { op_id: uuid(), what: d.what, method: d.method, path: d.path, target, on,
                     create, base_rev: null, form: d.form, local, tree: d.tree, refs, show: d.show,
                     attach: d.attach, stages: d.stages, state: 'waiting', at: Date.now() }
    if (d.attach) op.was = (await get(db, 'items', ids[target] || target))?.item
    else if (!create) {
      const real = ids[target] || target
      const mine = queued.filter(o => (ids[o.target] || o.target) === real)
      const c = isLocal(real) ? null : await get(db, 'items', real)
      if (mine.length || isLocal(real)) op.after_own = true
      else {
        const etags = await get(db, 'meta', 'etags')
        op.base_rev = Math.max(c?.rev || 0, (etags || {})[real] || 0) || null
        op.was = c?.item
      }
    }
    const tx = db.transaction(['outbox', 'meta'], 'readwrite')
    const v = { ...op }; delete v.key
    tx.objectStore('outbox').add(v)
    tx.objectStore('meta').put(nums, 'nums')
    await done(tx)
    await reload(db)
    return local
  } finally {
    db.close()
    // A connection may be there after all: the send needs no other trigger.
    void sync(who)
  }
}

async function sendOne(op: Op): Promise<{ status: number; body?: any; etag?: number | null; location?: string | null }> {
  const real = (u?: string) => (u && ids[u]) || u
  const headers: Record<string, string> = { Accept: 'application/json', 'Idempotency-Key': op.op_id }
  let body: string | undefined
  const form = { ...(op.form || {}) }
  for (const [k, u] of Object.entries(op.refs || {})) form[k] = idOf(real(u)!)
  if (op.method !== 'DELETE') { headers['Content-Type'] = 'application/json'; body = JSON.stringify(form) }
  if (!op.create && !op.attach && op.base_rev != null) headers['If-Match'] = `"${op.base_rev}"`
  const path = op.path.replace('{id}', encodeURIComponent(idOf(real(op.target)!)))
    .replace('{on}', op.on ? encodeURIComponent(idOf(real(op.on)!)) : '')
  const ctl = new AbortController()
  const timer = setTimeout(() => ctl.abort(), 15000)
  try {
    const r = await fetch(BASE + '/' + path, { method: op.method, credentials: 'same-origin',
                                               headers, body, signal: ctl.signal })
    const text = await r.text()
    let b: any = null
    try { b = JSON.parse(text) } catch { /* 204 */ }
    return { status: r.status, body: b, etag: etagRev(r.headers.get('ETag')), location: r.headers.get('Location') }
  } catch { return { status: 0 } } finally { clearTimeout(timer) }
}

/** One staged file. A lost answer is harmless: the same PUT again is the same
 *  stage. Two minutes, not fifteen seconds: a video over a weak link is slow. */
async function stageOne(st: Stage): Promise<number> {
  const f = new FormData()
  f.append('file', new Blob([st.data], { type: st.mime }), st.name)
  f.append('filename', st.name)
  if (st.sha256) f.append('sha256', st.sha256)
  const ctl = new AbortController()
  const timer = setTimeout(() => ctl.abort(), 120000)
  try {
    const r = await fetch(BASE + '/api/hm/stage/' + st.id, { method: 'PUT', credentials: 'same-origin',
                                                             headers: { Accept: 'application/json' }, body: f, signal: ctl.signal })
    return r.status
  } catch { return 0 } finally { clearTimeout(timer) }
}
/** Every file of the operation staged, in order; the first refusal is the
 *  operation's answer and the action is not sent. */
async function stageAll(db: IDBDatabase, op: Op): Promise<Awaited<ReturnType<typeof sendOne>> | null> {
  for (const st of op.stages || []) {
    if (st.sent) continue
    const s = await stageOne(st)
    if (s !== 200 && s !== 201) return { status: s, body: { error: 'the file was not taken', stage: st.id } }
    st.sent = true
    await putOp(db, op)
  }
  return null
}
function unstage(op: Op) {
  for (const st of op.stages || [])
    if (st.sent) void fetch(BASE + '/api/hm/stage/' + st.id, { method: 'DELETE', credentials: 'same-origin' }).catch(() => {})
}

/** Photos, audio or video for a person, kept on the device until they are
 *  sent: the bytes are read now, while the picked file can still be read. */
export async function enqueueMedia(id: number, files: File[]) {
  const stages: Stage[] = []
  for (const f of files) {
    const data = await f.arrayBuffer()
    stages.push({ id: uuid(), name: f.name || 'photo.jpg', mime: f.type || 'application/octet-stream',
                  sha256: crypto?.subtle ? hex(await crypto.subtle.digest('SHA-256', data)) : null, data })
  }
  return enqueue({ kind: 'person', id, what: 'media', method: 'POST', path: 'api/hm/people/{id}/media',
                   form: { files: stages.map(s => s.id) }, attach: true, stages })
}

/** Files for a person from the app's own dialogs: sent now when the server
 *  answers, otherwise, from the first that cannot go, kept with the outbox.
 *  Answers whether anything was kept. */
export async function addMedia(id: number, files: File[], send: (f: File) => Promise<unknown>) {
  const carrying = () => !!who && choice(who) === 'yes' && 'indexedDB' in window
  let i = 0
  if (!queueing() && id > 0) {
    try { for (; i < files.length; i++) await send(files[i]) }
    catch (e: any) { if (!carrying() || e?.message !== 'network error') throw e }
  }
  if (i === files.length) return false
  if (!carrying()) throw new Error('network error')
  await enqueueMedia(id, files.slice(i))
  return true
}
/** How many files wait on the device for this person. */
export function queuedMedia(id: number) {
  const u = uriOf('person', id)
  return queued.filter(o => o.what === 'media' && (o.target === u || ids[o.target] === u))
    .reduce((n, o) => n + (o.stages?.length || 0), 0)
}

let retry: any = null
/* In key order. One behind a refused operation on the same item, or naming a
 * `local:` item whose create has not answered, waits; a repeat after a lost
 * answer is answered from the server's idempotency store (sync_ops). */
async function flush(db: IDBDatabase) {
  await reload(db)
  const list = queued, etags: Record<string, number> = (await get(db, 'meta', 'etags')) || {}
  const stuck = new Set<string>(), now = Date.now()
  const real = (u?: string) => (u && ids[u]) || u
  try {
    for (let i = 0; i < list.length; i++) {
      const op = list[i], t = op.target
      // Kept by an earlier release for the person to choose: sent again as any other.
      if (op.state === 'failed' && op.error?.status === 412) {
        op.state = 'waiting'; op.op_id = uuid(); op.rebased = 0; delete op.error
      }
      if (op.state === 'failed' || stuck.has(t) || (op.on && stuck.has(op.on)) ||
          isLocal(real(op.on)) || (!op.create && isLocal(real(t))) ||
          Object.values(op.refs || {}).some(u => stuck.has(u) || isLocal(real(u)))) { stuck.add(t); continue }
      if (op.next_at && op.next_at > now) break
      if (!op.create && !op.attach && op.base_rev == null && !op.after_own) {
        // Queued behind its own earlier write that was discarded: it bases on
        // the copy, never on nothing.
        const c = await get(db, 'items', real(t)!)
        op.base_rev = Math.max(c?.rev || 0, etags[real(t)!] || 0) || null
      }
      if (op.after_own && op.base_rev == null) op.base_rev = etags[real(t)!] ?? null
      const r = (await stageAll(db, op)) || await sendOne(op)
      const s = r.status
      if (s >= 200 && s < 300) {
        const tx = db.transaction(['outbox', 'meta'], 'readwrite')
        tx.objectStore('outbox').delete(op.key!)
        if (op.create && r.location) { ids[t] = r.location; tx.objectStore('meta').put(ids, 'ids') }
        if (r.etag != null) {
          const u = real(t)!
          etags[u] = r.etag; tx.objectStore('meta').put(etags, 'etags')
          // The next operation on this item was made over this one.
          for (const o of list.slice(i + 1)) {
            if (real(o.target) === u && (o.after_own || o.chain) && !o.create) {
              o.base_rev = r.etag; o.after_own = false; o.chain = true
              const v = { ...o }; delete v.key
              tx.objectStore('outbox').put(v, o.key!)
            }
          }
        }
        await done(tx)
        continue
      }
      if (s === 401) throw new Stop('signin')
      if (s === 0) throw new Stop('offline')
      if (s === 429 || s >= 500) {
        op.tries = (op.tries || 0) + 1
        op.next_at = Date.now() + Math.min(RETRY * 2 ** (op.tries - 1), RETRY_MAX)
        await putOp(db, op)
        break
      }
      // The latest change wins: whoever moved the revision (this device's own
      // writes move a relative's too), a 412 wrote nothing, so the same form
      // goes again over the revision it names, under a new Idempotency-Key:
      // the server keeps the 412 as the old key's answer.
      if (s === 412 && (op.rebased || 0) < 3 && typeof r.body?.rev === 'number') {
        op.base_rev = r.body.rev; op.rebased = (op.rebased || 0) + 1; op.after_own = false; op.chain = true
        op.op_id = uuid()
        await putOp(db, op)
        i--
        continue
      }
      // 400, 403, 404, 409, 410, or a 412 three times over: the person decides.
      op.state = 'failed'; op.error = { status: s, body: r.body }; stuck.add(t)
      await putOp(db, op)
    }
  } finally {
    await reload(db)
    clearTimeout(retry); retry = null
    const next = Math.min(...queued.filter(o => o.state === 'waiting' && o.next_at).map(o => o.next_at!))
    if (Number.isFinite(next) && who) {
      const u = who
      retry = setTimeout(() => void sync(u), Math.max(1000, next - Date.now()))
    }
  }
}

function forget() {
  clearTimeout(retry); retry = null
  queued = []; ids = {}; nums = {}
  outListeners.forEach(f => f())
}

/** Change an operation the person decided on, and send again. */
async function change(key: number, f: (db: IDBDatabase, op: Op) => Promise<void>) {
  if (!who) return
  const db = await open(who)
  try {
    await reload(db)
    const op = queued.find(o => o.key === key)
    if (op) await f(db, op)
    await reload(db)
  } finally { db.close() }
  void sync(who)
}
/** The operations that wait on this one's create: they go with it. */
export function dependents(op: Op) {
  return op.create ? queued.filter(o => o !== op && (o.target === op.target || o.on === op.target)) : []
}
export function discard(key: number) {
  return change(key, async (db, op) => {
    const tx = db.transaction('outbox', 'readwrite')
    for (const o of [op, ...dependents(op)]) tx.objectStore('outbox').delete(o.key!)
    await done(tx)
    for (const o of [op, ...dependents(op)]) unstage(o)
  })
}
/** 410 on a person's edit: the draft, with what was known, as a new person. */
export function recreate(key: number) {
  return change(key, async (db, op) => {
    const base = { ...(op.was || {}), ...op.form }
    const form: Record<string, string> = {}
    for (const k of ['given', 'surname', 'sex', 'birth']) if (typeof base[k] === 'string' && base[k]) form[k] = base[k]
    op.what = 'new'; op.method = 'POST'; op.create = true; op.base_rev = null
    op.path = 'api/hm/people' + (op.tree ? '?tree=' + op.tree : '')
    op.target = APP + 'person/local:' + uuid(); op.on = undefined
    op.form = form; op.op_id = uuid(); op.state = 'waiting'; delete op.error
    const n = Math.min(0, ...Object.keys(nums).map(Number)) - 1
    op.local = n; nums[String(n)] = op.target
    await put(db, 'meta', 'nums', nums)
    await putOp(db, op)
  })
}

let running: Promise<void> | null = null
async function syncOnce(user: string) {
  let db: IDBDatabase
  try { db = await open(user) } catch (e: any) { set({ kind: 'storage', e: e?.message || String(e) }); return }
  let complete: any = null
  try {
    complete = await get(db, 'meta', 'complete')
    // The outbox first: the walk after it brings back what the writes made.
    await flush(db)
    let walk: Walk = (await get(db, 'meta', 'walk')) ||
      (complete ? { since: complete.as_of, base: complete.scope } : {})
    const me = await getJSON('api/me')
    if (me.status === 401) throw new Stop('signin')
    if (me.status !== 200 || !me.body?.username) throw new Stop('offline')
    // The session changed hands under this tab: never fill one account's copy as another.
    if (me.body.username !== user) throw new Stop('signin')
    if (!(walk.as_of && !walk.after)) {
      try { walk = await walkPages(db, walk) }
      catch (e) {
        if (!(e instanceof Stop && e.kind === 'snapshot')) throw e
        const tx = db.transaction(['next', 'meta'], 'readwrite')
        tx.objectStore('next').clear(); tx.objectStore('meta').delete('walk')
        await done(tx)
        walk = await walkPages(db, {})
      }
    }
    const [items, next] = await Promise.all([all(db, 'items'), all(db, 'next')])
    const merged = walk.since ? items : {}
    for (const u of Object.keys(next)) { if (next[u].deleted) delete merged[u]; else merged[u] = next[u] }
    const f = await fetchFiles(db, merged)
    if (f.missing) { set({ kind: 'missing', n: f.missing, at: complete?.at }); return }
    const at = await commit(db, walk, walk.since ? next : merged, me.body, f.want)
    // The list of link fields is UI text the worker keeps (sw.js isI18n), but
    // only once read: a card first opened offline would offer no field.
    void fetch(BASE + '/api/social-fields', { credentials: 'same-origin' }).catch(() => {})
    set({ kind: 'synced', at })
  } catch (e) {
    if (e instanceof Stop && e.kind === 'signin') set({ kind: 'signin', at: complete?.at })
    else if (e instanceof Stop) set(complete ? { kind: 'copy', at: complete.at } : { kind: 'never' })
    else set({ kind: 'storage', e: (e as any)?.message || String(e) })
  } finally { db.close() }
}

/* A sync asked for while one runs gets exactly one more after it: the running
 * one may have flushed already, and a queued photo then
 * waited for the next trigger (found in hmtrip#137, same shape here). */
let again: Promise<void> | null = null
export function sync(user: string): Promise<void> {
  if (choice(user) !== 'yes' || !('indexedDB' in window)) return Promise.resolve()
  if (running) {
    if (!again) again = running.then(() => { again = null; return sync(user) })
    return again
  }
  running = syncOnce(user).finally(() => { running = null })
  return running
}

// --- the page's side -------------------------------------------------------
let who: string | null = null
let timer: any = null
const onOnline = () => { if (who) void sync(who) }
const onVisible = () => {
  if (who && document.visibilityState === 'visible' && Date.now() - lastAt() > EVERY) void sync(who)
}
function lastAt() { return state.kind === 'synced' ? state.at : 0 }

/** A session exists for `user`: start carrying, or ask, or stay off. */
export async function begin(user: string) {
  who = user
  if (!('indexedDB' in window)) { set({ kind: 'off' }); return }
  const c = choice(user)
  // Inside the phone app the app keeps its own copy: a second one here is not asked for (hmobile#523).
  if (c === null && /\bHMobile\//.test(navigator.userAgent)) return
  if (c === null) { set({ kind: 'ask' }); return }
  if (c === 'no') { set({ kind: 'off' }); return }
  await setCurrent(user)
  if (!timer) {
    timer = setInterval(() => { if (document.visibilityState === 'visible') onOnline() }, EVERY)
    addEventListener('online', onOnline)
    document.addEventListener('visibilitychange', onVisible)
  }
  // The last complete copy's age first, so the status is true before the walk.
  try {
    const db = await open(user)
    const complete = await get(db, 'meta', 'complete')
    await reload(db); db.close()
    // Unless a read was already answered from the copy: that is truer.
    if (complete && state.kind !== 'copy') set({ kind: 'synced', at: complete.at })
    // Fresh, and nothing waiting to be sent: no walk.
    if (complete && Date.now() - complete.at < FRESH && !queued.some(o => o.state === 'waiting')) return
  } catch { /* the walk below reports storage trouble in words */ }
  await sync(user)
}

/** The person answered the question, here or in Settings. */
export async function choose(user: string, yes: boolean) {
  try { localStorage.setItem(choiceKey(user), yes ? 'yes' : 'no') } catch { /* asked again next time */ }
  if (yes) return begin(user)
  await setCurrent(null)
  await wipe(user)
  forget()
  set({ kind: 'off' })
}

/** Signing out: the copy goes with the session, before the worker's caches. */
export async function end(user: string | null = who) {
  who = null
  clearInterval(timer); timer = null
  removeEventListener('online', onOnline)
  document.removeEventListener('visibilitychange', onVisible)
  await setCurrent(null)
  if (user) await wipe(user)
  forget()
  set({ kind: 'off' })
}

/** api.ts saw a read the worker answered from the copy. */
export function noteCarried(at: number) {
  if (state.kind !== 'copy' || state.at !== at) set({ kind: 'copy', at })
}
/** …and a read the server answered, after a copy was showing. */
export function noteLive() {
  if (state.kind === 'copy') {
    set({ kind: 'synced', at: state.at })
    // Back online: what was kept goes now, not at the next five-minute walk.
    if (who && queued.some(o => o.state === 'waiting')) void sync(who)
  }
}

/** Search with no connection: the carried people whose names or dates hold
 *  every word, answered in the shape `api.search` gives the list filter. */
/** The search answer's shape (id, name, birth_text), so a dialog's pick list
 *  reads the same offline as online. */
export async function search(q: string): Promise<{ id: number; name: string; birth_text?: string }[] | null> {
  if (!who || choice(who) !== 'yes') return null
  try {
    const db = await open(who)
    const items = await all(db, 'items'); db.close()
    const words = q.toLocaleLowerCase().split(/\s+/).filter(Boolean)
    const out: { id: number; name: string; birth_text?: string }[] = []
    for (const u of Object.keys(items)) {
      const m = /\/person\/(\d+)$/.exec(u)
      if (!m) continue
      const it = items[u].item || {}
      const hay = [it.given, it.surname, it.birth, it.death].filter(Boolean).join(' ').toLocaleLowerCase()
      if (words.every(w => hay.includes(w)))
        out.push({ id: Number(m[1]), name: [it.given, it.surname].filter(Boolean).join(' '), birth_text: it.birth || undefined })
    }
    return out
  } catch { return null }
}
