/* What the current layout actually costs on a phone. */
import { readFileSync } from 'node:fs'
import { computeLayout, CARD_W, CARD_H } from '/w/src/layout.ts'
const g = JSON.parse(readFileSync(process.argv[2], 'utf8'))
const { people, width, height } = await computeLayout(g)

// how many cards carry a photo at all
const withPhoto = g.people.filter(p => p.photo).length
// widest generation
const rows = {}
for (const [, pos] of Object.entries(people)) rows[pos.y] = (rows[pos.y] || 0) + 1
const widest = Math.max(...Object.values(rows))
const gens = Object.keys(rows).length

const PHONE_W = 430, PHONE_H = 932 - 300   // minus the top chrome measured on screen
console.log(`  canvas          ${Math.round(width)} x ${Math.round(height)} px`)
console.log(`  generations     ${gens}, widest row ${widest} cards`)
console.log(`  photos          ${withPhoto} of ${g.people.length} people have one`)
console.log(`  card            ${CARD_W} x ${CARD_H}  (${CARD_H}px of that is the photo square)`)
console.log(`  zoom to fit W   ${(PHONE_W / width).toFixed(3)}   (readable floor is ~0.6)`)
console.log(`  cards visible at zoom 1 on a ${PHONE_W}px phone: `
  + `${Math.floor(PHONE_W / (CARD_W + 8))} across, ${Math.floor(PHONE_H / (CARD_H + 106))} down`)
const narrow = CARD_W - CARD_H          // drop the photo column
console.log(`\n  if the photo square is dropped when there is no photo (${g.people.length - withPhoto} cards):`)
console.log(`    card ${narrow}px wide -> ${Math.floor(PHONE_W / (narrow + 8))} across instead of `
  + `${Math.floor(PHONE_W / (CARD_W + 8))}`)
console.log(`    widest row ${Math.round(widest * (CARD_W + 44))} -> ~${Math.round(widest * (narrow + 44))} px `
  + `(${Math.round(100 - 100 * (narrow + 44) / (CARD_W + 44))}% narrower)`)
