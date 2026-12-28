/* The layout rules, asserted over the WHOLE tree.
 *
 * Not through the browser: the canvas sets onlyRenderVisibleElements, so the
 * DOM only ever holds the current viewport and a DOM-based check silently
 * examined five bonds out of seventy-three. This drives the real
 * computeLayout over the real graph instead, so every family is covered.
 */
import { readFileSync } from 'node:fs'
import { computeLayout, SPOUSE_GAP } from '/w/src/layout.ts'

const g = JSON.parse(readFileSync(process.argv[2], 'utf8'))
const name = Object.fromEntries(g.people.map(p => {
  const n = p.names?.[0] || {}
  return [p.id, `${n.given || ''} ${n.surname || ''}`.trim() || `#${p.id}`]
}))
const sp = new Map()
for (const u of g.unions) {
  if (u.a_id && u.b_id) {
    if (!sp.has(u.a_id)) sp.set(u.a_id, new Set()); sp.get(u.a_id).add(u.b_id)
    if (!sp.has(u.b_id)) sp.set(u.b_id, new Set()); sp.get(u.b_id).add(u.a_id)
  }
}

const { people, unions, bonds } = await computeLayout(g)
const bad = []

// 1. a bond means a marriage
for (const b of bonds) {
  if (!sp.get(b.a)?.has(b.b)) bad.push(`bond between non-spouses ${name[b.a]} / ${name[b.b]}`)
}
console.log(`  ${bonds.length} spouse bonds — all between real couples: ${!bad.length}`)

// 2. a remarried person sits between their spouses
let hubs = 0
for (const [hub, ss] of sp) {
  if (ss.size !== 2) continue
  const [a, b] = [...ss]
  if (!people[hub] || !people[a] || !people[b]) continue
  if (people[a].y !== people[hub].y || people[b].y !== people[hub].y) {
    bad.push(`${name[hub]}: a spouse is on a different row`); continue
  }
  hubs++
  const order = [[people[a].x, a], [people[hub].x, hub], [people[b].x, b]].sort((p, q) => p[0] - q[0])
  if (order[1][1] !== hub) bad.push(`${name[hub]} not centred: ${order.map(o => name[o[1]]).join(' | ')}`)
  else console.log(`    ${order.map(o => name[o[1]]).join(' — ')}`)
}
console.log(`  ${hubs} remarried people — hub centred between their spouses`)

// 3. where a descent line starts
//
// EVERY WIDTH HERE IS THE CARD'S OWN. This rule used the CARD_W constant for
// all of them and reported **50 false failures on the live tree** — every
// two-parent descent it could see — because a card is 120px wide without a
// photograph, 184 with one, and 116 stacked, and 205 of 207 people have no
// photograph. A checker that is wrong about nearly every card cannot catch a
// real defect, and this one had been reporting the same 50 for weeks.
// tools/stacked_layout.mjs learned the identical lesson about overlaps; this
// file did not learn it at the same time.
// AND THE ORACLE IS NOT THE FORMULA. This rule used to assert
// `(centre(a) + centre(b)) / 2`, which is the line layout.ts ran — so it was
// checking that the code agreed with itself, and it passed for as long as the
// dot was 16px wrong. The two are equal only while both cards are the same
// width, which is why it survived: it was the arithmetic, not the rule.
// What is asserted now is the thing you can see — the dot sits in the GAP
// between the two cards, and never inside either of them.
// ONE SHAPE NOW. This used to loop over four (beside/stacked x photo/no-photo)
// because the misplacement it hunts needs two cards of DIFFERENT widths in one
// marriage, which happened in exactly one of them. The stacked orientation and
// the hide-photographs switch were removed on 2026-08-24, so there is one card
// and two widths — with a photograph and without — and the condition is present
// whenever anybody in the tree has one.
{
  const { people, unions } = await computeLayout(g)
  let pair = 0, solo = 0
  for (const u of g.unions) {
    const d = unions[u.id]; if (!d || !u.children.length) continue
    const x = d.x + 5
    const a = u.a_id ? people[u.a_id] : null, b = u.b_id ? people[u.b_id] : null
    if (a && b) {
      const [L, R] = a.x <= b.x ? [a, b] : [b, a]
      const adj = L.y === R.y && R.x - (L.x + L.w) <= SPOUSE_GAP + 1
      if (adj) {
        const want = (L.x + L.w + R.x) / 2         // the middle of the gap
        const inside = (c) => x > c.x + 0.5 && x < c.x + c.w - 0.5
        if (Math.abs(x - want) > 2 || inside(L) || inside(R)) {
          bad.push(`union ${u.id} dot at ${Math.round(x)}, want ${Math.round(want)} `
                   + `(${name[u.a_id]} ${a.w}px / ${name[u.b_id]} ${b.w}px)`
                   + (inside(L) || inside(R) ? ' — INSIDE A CARD' : ''))
        } else pair++
      }
    } else {
      const only = a || b
      if (only && !(x >= only.x - 2 && x <= only.x + only.w + 2)) {
        bad.push(`union ${u.id} single-parent line does not leave the parent's card`)
      } else if (only) solo++
    }
  }
  const widths = [...new Set(Object.values(people).map(p => Math.round(p.w)))].sort((a, b) => a - b)
  console.log(`  ${pair} two-parent descents in the gap between the cards, `
            + `${solo} one-parent descents on that parent's own card`)
  console.log(`  card widths in play: ${widths.join(', ')}px`
            + (widths.length < 2 ? '  <-- ONLY ONE WIDTH: nobody in this tree has a '
                                 + 'photograph, so the unequal-width case is UNTESTED' : ''))
}

// 4. a divorced spouse sits to the LEFT of the person they were married to
let dleft = 0
for (const u of g.unions) {
  if (!u.divorced || !u.a_id || !u.b_id) continue
  const a = people[u.a_id], b = people[u.b_id]
  if (!a || !b || a.y !== b.y) continue
  // The anchor is whichever of the pair has OTHER marriages too; with only
  // this one, either reading is fine, so the rule is checked against the
  // person who is in the tree by blood — approximated as the one with parents.
  const aKids = g.unions.some(x => x.id !== u.id && (x.a_id === u.a_id || x.b_id === u.a_id))
  const bKids = g.unions.some(x => x.id !== u.id && (x.a_id === u.b_id || x.b_id === u.b_id))
  if (aKids === bKids) continue          // no clear anchor, nothing to assert
  const anchor = aKids ? u.a_id : u.b_id
  const ex = anchor === u.a_id ? u.b_id : u.a_id
  dleft++
  if (people[ex].x > people[anchor].x) {
    bad.push(`divorced ${name[ex]} is to the RIGHT of ${name[anchor]}`)
  }
}
console.log(`  ${dleft} divorced marriage(s) with a clear anchor — ex-spouse on the left`)

// 5. no dot may sit under a card it has nothing to do with
for (const u of g.unions) {
  const d = unions[u.id]; if (!d) continue
  const x = d.x + 5, y = d.y
  for (const p of g.people) {
    const c = people[p.id]; if (!c) continue
    if (p.id === u.a_id || p.id === u.b_id) continue
    if (Math.abs((c.y + 32) - (y - 20)) > 60) continue
    // c.w, not the constant: same reason as rule 3 above.
    if (x > c.x + 12 && x < c.x + c.w - 12) {
      bad.push(`union ${u.id} (${name[u.a_id] || '—'} + ${name[u.b_id] || '—'}) `
             + `hangs under ${name[p.id]}, who is not in it`)
    }
  }
}

// 6. a generation shares one baseline
//
// The names are what the eye reads across a row, and they sit at the top of
// every card — so the tops must agree. Measured on the live tree before the
// fix, STACKED: generation 4 had 58 cards at four different tops, spread 87px
// (`Стелла +77px`, `Кудрат Атауллаев +77px`, `Елена +58px`). 58 is exactly
// (188 − 72) / 2 — elk was given units of unequal height and distributed the
// slack itself.
//
// Checked in the STACKED orientation, because that is the only one where card
// heights differ at all: beside, a photograph sits to the right and every card
// heights vary. That can no longer happen: the stacked card was the only shape
// whose height depended on whether a person had a photograph, and it was removed
// on 2026-08-24. Every card is CARD_H tall, so elk has no slack to distribute
// and a generation sits on one baseline because it cannot do otherwise. Checked
// anyway — the cost is nothing and it is the assertion that would notice if a
// second card shape ever came back.
{
  const st = await computeLayout(g)
  const rows = []
  for (const [id, p] of Object.entries(st.people)) {
    let row = rows.find(r => p.y < r.bottom - 8 && p.y + p.h > r.top + 8)
    if (!row) { row = { top: p.y, bottom: p.y + p.h, cards: [] }; rows.push(row) }
    row.top = Math.min(row.top, p.y); row.bottom = Math.max(row.bottom, p.y + p.h)
    row.cards.push({ id: +id, y: p.y })
  }
  let ragged = 0
  for (const r of rows) {
    const tops = [...new Set(r.cards.map(c => Math.round(c.y)))].sort((a, b) => a - b)
    if (tops.length > 1) {
      ragged++
      const off = r.cards.filter(c => Math.round(c.y) !== tops[0]).slice(0, 3)
        .map(c => `${name[c.id]} +${Math.round(c.y) - tops[0]}px`)
      bad.push(`generation at y=${Math.round(r.top)}: ${tops.length} different card tops, `
             + `spread ${tops[tops.length - 1] - tops[0]}px — ${off.join(', ')}`)
    }
  }
  console.log(`  ${rows.length} generations, ${rows.length - ragged} on a single baseline`)
}

if (bad.length) {
  console.log(`\n  ${bad.length} PROBLEM(S):`)
  for (const x of [...new Set(bad)].slice(0, 12)) console.log('   -', x)
  process.exit(1)
}
console.log(`\n  every layout rule holds across all ${g.people.length} people`)
