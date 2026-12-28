/* The copy with the outbox applied (docs/architecture.md, "Interfaces").
 *
 * The app draws what it reads; with operations waiting, what it reads is the
 * carried copy (or, once a connection is back but before the send, the server)
 * plus those operations. Nothing here is written anywhere: the walk after the
 * send brings the server's own version, and the overlay has nothing left to
 * apply. Each person or tree touched is marked `pending`, which the card says
 * in words ("Not sent yet").
 *
 * The relatives follow the server's rules (tools.add_child, add_parent,
 * add_union), so the tree on the device looks the way it will once sent: a
 * child joins the parent's one marriage or a new single-parent family, a
 * parent fills the family's empty slot or starts one. */
import type { Graph, Person, Union } from './api'
import { outbox, type Op } from './carry'

const idOf = (u: string) => u.slice(u.lastIndexOf('/') + 1)
const yearOf = (s?: string) => { const m = /(\d{3,4})(?!.*\d)/.exec(s || ''); return m ? Number(m[1]) : undefined }

/** The ops that still change what is drawn: waiting ones, in send order. */
export function waiting(): Op[] { return outbox().filter(o => o.state === 'waiting') }

/** The app's id of an operation's target: the number, or the negative one a
 *  queued create stands for. */
function appId(op: Op, uri = op.target): number | null {
  const id = idOf(uri)
  if (/^\d+$/.test(id)) return Number(id)
  if (uri === op.target && op.local != null) return op.local
  const maker = outbox().find(o => o.create && o.target === uri)
  return maker?.local ?? null
}

function newPerson(op: Op): Person {
  const f = op.form
  return { id: op.local!, sex: (f.sex as Person['sex']) || 'U',
           birth_text: f.birth || undefined, birth_y: yearOf(f.birth),
           names: [{ given: f.given || '', surname: f.surname || '', kind: 'birth', primary: true }],
           pending: true } as Person
}

function edited(p: Person, f: Record<string, any>): Person {
  const n = p.names?.[0] || { given: '', surname: '', kind: 'birth', primary: true }
  const names = [{ ...n, ...(f.given != null ? { given: f.given } : {}),
                   ...(f.surname != null ? { surname: f.surname } : {}) }, ...(p.names || []).slice(1)]
  return { ...p, names,
           ...(f.sex != null ? { sex: f.sex } : {}),
           ...(f.birth != null ? { birth_text: f.birth, birth_y: yearOf(f.birth) } : {}),
           ...(f.death != null ? { death_text: f.death, death_y: yearOf(f.death) } : {}),
           pending: true } as Person
}

const PERSON = new Set(['edit', 'delete', 'new', 'child', 'parent', 'spouse',
                        'attach-child', 'attach-parent', 'attach-spouse', 'detach', 'place', 'links', 'union-edit'])
/** The ops that make or change a person's name, dates or existence. */
const NAMED = new Set(['edit', 'delete', 'new', 'child', 'parent', 'spouse'])
const RELATIONAL = ['delete', 'child', 'parent', 'spouse', 'attach-child', 'attach-parent', 'attach-spouse',
                    'detach', 'union-edit']

/* tools.add_child: the parent's one family, else the one they are alone in,
 * else a new single-parent family. */
function childOf(unions: Union[], anchor: number, kid: number, union: (a: number | null, b: number | null, c: number[]) => Union) {
  const mine = unions.filter(u => u.a_id === anchor || u.b_id === anchor)
  const alone = unions.find(u => (u.a_id === anchor && u.b_id == null) || (u.b_id === anchor && u.a_id == null))
  const u = mine.length === 1 ? mine[0] : alone
  if (u) { if (!u.children.includes(kid)) u.children.push(kid) } else unions.push(union(anchor, null, [kid]))
}
/* tools.add_parent: the family's empty slot, else a new one. */
function parentOf(unions: Union[], kid: number, parent: number, union: (a: number | null, b: number | null, c: number[]) => Union) {
  const u = unions.find(x => x.children.includes(kid) && (x.a_id == null || x.b_id == null))
  if (u) { if (u.a_id == null) u.a_id = parent; else u.b_id = parent }
  else if (!unions.some(x => x.children.includes(kid))) unions.push(union(parent, null, [kid]))
  // Two parents already: the server refuses it, and the 400 says so.
}

/** A graph (one tree's, or All when `tree` is 0) as it will be once sent. */
export function overGraph(g: Graph, tree: number): Graph {
  const ops = waiting().filter(o => PERSON.has(o.what))
  if (!ops.length) return g
  let people = g.people.slice(), unions = g.unions.map(u => ({ ...u, children: u.children.slice() }))
  const has = (id: number | null) => id != null && people.some(p => p.id === id)
  let fresh = 0
  const union = (a: number | null, b: number | null, children: number[]): Union =>
    ({ id: -(++fresh), a_id: a, b_id: b, kind: 'marriage', children })
  for (const op of ops) {
    if (op.what === 'union-edit') {
      const uid = Number(idOf(op.target))
      unions = unions.map(u => (u.id === uid ? { ...u, ...(op.form.divorced != null ? { divorced: op.form.divorced } : {}),
                                                 ...(op.form.date != null ? { date_text: op.form.date, date_y: yearOf(op.form.date) } : {}) } : u))
      continue
    }
    const id = appId(op)
    if (id == null) continue
    const other = op.refs?.person ? appId(op, op.refs.person) : null
    if (op.what === 'place' || op.what === 'links') continue
    if (op.what.startsWith('attach-') || op.what === 'detach') {
      if (other == null || !has(id) || !has(other)) continue
      if (op.what === 'attach-child') childOf(unions, id, other, union)
      else if (op.what === 'attach-parent') parentOf(unions, id, other, union)
      else if (op.what === 'attach-spouse') {
        if (!unions.some(u => (u.a_id === id && u.b_id === other) || (u.a_id === other && u.b_id === id)))
          unions.push(union(id, other, []))
      } else if (op.form.rel === 'spouse') {
        // tools.detach: the partner leaves, the family stays for the children.
        unions = unions.map(u => (u.a_id === id && u.b_id === other) ? { ...u, b_id: null }
          : (u.a_id === other && u.b_id === id) ? { ...u, a_id: null } : u)
          .filter(u => u.a_id != null || u.b_id != null)
      } else {
        // The child moves to a family of the parent who remains.
        const [kid, adult] = op.form.rel === 'parent' ? [id, other] : [other, id]
        for (const u of unions.filter(x => x.children.includes(kid) && (x.a_id === adult || x.b_id === adult))) {
          u.children = u.children.filter(c => c !== kid)
          const keep = u.a_id === adult ? u.b_id : u.a_id
          if (keep == null) continue
          const solo = unions.find(x => (x.a_id === keep && x.b_id == null) || (x.b_id === keep && x.a_id == null))
          if (solo) { if (!solo.children.includes(kid)) solo.children.push(kid) } else unions.push(union(keep, null, [kid]))
        }
      }
      continue
    }
    if (op.what === 'edit') {
      people = people.map(p => (p.id === id ? edited(p, op.form) : p))
    } else if (op.what === 'delete') {
      people = people.filter(p => p.id !== id)
      unions = unions.map(u => ({ ...u, a_id: u.a_id === id ? null : u.a_id, b_id: u.b_id === id ? null : u.b_id,
                                  children: u.children.filter(c => c !== id) }))
        .filter(u => u.a_id != null || u.b_id != null)
    } else if (op.what === 'new') {
      const t = op.on ? appId(op, op.on) : op.tree
      if (!tree || t === tree) people.push(newPerson(op))
    } else {
      const anchor = op.on ? appId(op, op.on) : null
      if (anchor == null || !has(anchor)) continue
      people.push(newPerson(op))
      if (op.what === 'spouse') unions.push(union(anchor, id, []))
      else if (op.what === 'child') childOf(unions, anchor, id, union)
      else parentOf(unions, anchor, id, union)
    }
  }
  return { ...g, people, unions }
}

/** Whether any waiting operation changes who is related to whom. */
export const relational = () => waiting().some(o => RELATIONAL.includes(o.what))

/** A person's card over the overlaid graph: their own fields from the edits,
 *  their families from the graph (`g` is All, overlaid). */
export function overPerson(card: any, g: Graph | null): any {
  const ops = waiting().filter(o => PERSON.has(o.what))
  if (!ops.length) return card
  let out = card
  for (const op of ops) {
    if (appId(op) !== card.id) continue
    if (op.what === 'edit') out = edited(out, op.form)
    else if (op.what === 'place') out = { ...out, ...op.show, pending: true }
    else if (op.what === 'links') {
      const links = { ...(out.links || {}) }
      for (const [k, v] of Object.entries(op.form)) { if (v) links[k] = v; else delete links[k] }
      out = { ...out, links, pending: true }
    }
  }
  if (g && relational()) {
    const mine = g.unions.filter(u => u.a_id === card.id || u.b_id === card.id)
    const before = new Map<number, any>((card.unions || []).map((u: any) => [u.id, u]))
    out = { ...out,
            unions: mine.map(u => ({ ...(before.get(u.id) || {}), ...u })),
            parent_unions: g.unions.filter(u => u.children.includes(card.id)).map(u => u.id) }
  }
  return out
}

/** The card of a person who exists only in the outbox. */
export function localCard(id: number, g: Graph | null): any | null {
  const op = waiting().find(o => o.create && o.local === id && PERSON.has(o.what))
  if (!op) return null
  const p = g?.people.find(x => x.id === id) || newPerson(op)
  return overPerson({ ...p, unions: [], parent_unions: [], links: {}, media: [],
                      hidden_relations: 0, divergence: null, pending: true }, g)
}

/** The tree list with the tree operations applied. */
export function overTrees(list: any[], me?: string): any[] {
  const ops = waiting().filter(o => o.what.startsWith('tree') || o.what.endsWith('archive'))
  if (!ops.length) return list
  let out = list.slice()
  for (const op of ops) {
    const id = appId(op)
    if (id == null) continue
    if (op.what === 'tree-new') {
      out.push({ id, key: '', name: op.form.name, sort: 0, owner: me, open_to_linking: 0,
                 archived: 0, people: 0, my_role: 'owner', pending: true })
    } else {
      const patch = op.what === 'archive' ? { archived: 1 } : op.what === 'unarchive' ? { archived: 0 }
        : { ...op.form, ...(op.form.open_to_linking != null ? { open_to_linking: op.form.open_to_linking ? 1 : 0 } : {}) }
      out = out.map(t => (t.id === id ? { ...t, ...patch, pending: true } : t))
    }
  }
  return out
}

/** Search with the outbox applied: a queued person whose name or dates hold
 *  every word is found, a queued delete is not. */
export function overSearch(q: string, hits: any[]): any[] {
  const ops = waiting().filter(o => NAMED.has(o.what))
  if (!ops.length) return hits
  const words = q.toLocaleLowerCase().split(/\s+/).filter(Boolean)
  let out = hits.slice()
  for (const op of ops) {
    const id = appId(op)
    if (id == null) continue
    if (op.what === 'delete') { out = out.filter(h => h.id !== id); continue }
    const v = { ...(op.was || {}), ...op.form }
    const name = [v.given, v.surname].filter(Boolean).join(' ')
    const hay = [name, v.birth, v.death].filter(Boolean).join(' ').toLocaleLowerCase()
    if (words.every(w => hay.includes(w)) && !out.some(h => h.id === id)) {
      out.push({ id, name, birth_text: v.birth || undefined, pending: true })
    }
  }
  return out
}
