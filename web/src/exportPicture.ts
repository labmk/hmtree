/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Export the drawing: SVG, PNG, and PDF-by-printing.
 *
 * All of it happens in the browser, on purpose. The layout is produced by
 * elkjs, which is JavaScript and runs here; doing this server-side would mean
 * either shipping a headless browser in the app image or reimplementing the
 * layout in Python and watching the two drift. The server stays at three
 * dependencies.
 *
 * SVG is written from the same numbers React Flow renders, not scraped out of
 * the DOM — a DOM scrape picks up virtualised nodes only, so anything scrolled
 * out of view would be missing from the file.
 */
import { computeLayout } from './layout'
import { primaryName, lifespan, type Graph, type Person } from './api'
import { t, getLang } from './i18n'
import { formatDate } from './vendor/datetime.js'
import { saveFile } from './download'

const PAD = 40
const COL = {
  M: { bg: '#e3f2fd', br: '#1565c0' },
  F: { bg: '#e8f5e9', br: '#2e7d32' },
  U: { bg: '#eceff1', br: '#90a4ae' },
}
const LINE = '#b0bec5'
/* LITERALS ON PURPOSE, unlike components/edges.tsx, which reads --edge from
 * the theme. An exported picture is a file: it is opened in a viewer that has
 * no idea what theme this app was in, and printed on white. It is always the
 * light palette, so it must not follow the screen. Do not "fix" these to
 * var(--edge) — the export runs outside any element that has the variable. */
const BOND = '#78909c'

const esc = (s: string) =>
  String(s ?? '').replace(/[<>&"']/g, c =>
    ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&apos;' }[c]!))

/** Elbow with rounded corners, matching RoundedEdge on the canvas — including
 *  its straight-line snap, because two 12px radii cannot fit in a 2px dx. */
function elbow(x1: number, y1: number, x2: number, y2: number) {
  const dx = Math.abs(x2 - x1)
  if (dx < 2) return `M${x1},${y1} L${x1},${y2}`
  const my = (y1 + y2) / 2
  const r = Math.max(2, Math.min(12, dx / 2, Math.abs(y2 - y1) / 2))
  const s = x2 > x1 ? 1 : -1
  return `M${x1},${y1} L${x1},${my - r} Q${x1},${my} ${x1 + s * r},${my} `
       + `L${x2 - s * r},${my} Q${x2},${my} ${x2},${my + r} L${x2},${y2}`
}

export async function treeToSvg(g: Graph, title: string): Promise<string> {
  const L = await computeLayout(g)
  const byId = new Map<number, Person>(g.people.map(p => [p.id, p]))
  const footer = `${title} — ${g.people.length} ${t('people')} · ${formatDate(new Date(), getLang())}`
  // A narrow (or empty) tree can be narrower than its complete footer.
  const font = '-apple-system,Segoe UI,Roboto,Helvetica Neue,Arial,sans-serif'
  await document.fonts.ready
  const measure = document.createElement('canvas').getContext('2d')!
  measure.font = `11px ${font}`
  const W = Math.ceil(Math.max(L.width, measure.measureText(footer).width) + PAD * 2)
  const H = Math.ceil(L.height + PAD * 2 + 34)
  const o: string[] = []

  o.push(`<?xml version="1.0" encoding="UTF-8"?>`)
  o.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" `
       + `viewBox="0 0 ${W} ${H}" font-family="-apple-system,Segoe UI,Roboto,`
       + `Helvetica Neue,Arial,sans-serif">`)
  o.push(`<title>${esc(title)}</title>`)
  o.push(`<rect width="${W}" height="${H}" fill="#ffffff"/>`)
  o.push(`<g transform="translate(${PAD},${PAD})">`)

  // ---- connectors first, so cards sit on top ------------------------------
  for (const b of L.bonds) {
    const a = L.people[b.a], c = L.people[b.b]
    if (!a || !c) continue
    o.push(`<line x1="${a.x + a.w}" y1="${a.y + a.h / 2}" `
         + `x2="${c.x}" y2="${c.y + c.h / 2}" stroke="${BOND}" stroke-width="3"/>`)
  }
  for (const u of g.unions) {
    const up = L.unions[u.id]
    if (!up) continue
    const jx = up.x + 5, jy = up.y
    o.push(`<line x1="${jx}" y1="${jy - up.stem}" x2="${jx}" y2="${jy}" `
         + `stroke="#9fb0b8" stroke-width="1.6"/>`)
    // A childless union has nothing to join, and drawing the dot anyway is
    // what produced the dangling connectors.
    if (u.children?.length) {
      o.push(`<circle cx="${jx}" cy="${jy}" r="4" fill="${BOND}"/>`)
      for (const cid of u.children) {
        const cp = L.people[cid]
        if (!cp) continue
        o.push(`<path d="${elbow(jx, jy, cp.x + cp.w / 2, cp.y)}" `
             + `fill="none" stroke="${LINE}" stroke-width="1.6"/>`)
      }
    }
  }

  // ---- cards ---------------------------------------------------------------
  for (const p of g.people) {
    const pos = L.people[p.id]
    if (!pos) continue
    const col = COL[(p.sex as 'M' | 'F' | 'U')] || COL.U
    const name = primaryName(p)
    const n = p.names?.[0]
    const given = (n?.given || name).trim()
    const surname = (n?.surname || '').trim()
    const life = lifespan(p)
    o.push(`<g transform="translate(${pos.x},${pos.y})">`)
    o.push(`<rect width="${pos.w}" height="${pos.h}" rx="8" fill="${col.bg}" `
         + `stroke="${col.br}" stroke-width="1.5"/>`)
    o.push(`<rect width="5" height="${pos.h}" rx="2" fill="${col.br}"/>`)
    o.push(`<clipPath id="card-text-${p.id}"><rect x="10" width="${pos.w - 20}" height="${pos.h}"/></clipPath>`)
    o.push(`<g clip-path="url(#card-text-${p.id})">`)
    o.push(`<text x="14" y="24" font-size="13.5" font-weight="600" `
         + `fill="#263238">${esc(given)}</text>`)
    if (surname) {
      o.push(`<text x="14" y="41" font-size="12.5" font-weight="600" `
           + `fill="#37474f">${esc(surname)}</text>`)
    }
    if (life) {
      o.push(`<text x="14" y="${surname ? 56 : 44}" font-size="11.5" `
           + `fill="#78909c">${esc(life)}</text>`)
    }
    o.push(`</g></g>`)
  }

  o.push(`</g>`)
  o.push(`<text x="${PAD}" y="${H - 14}" font-size="11" fill="#90a4ae">`
       + `${esc(footer)}</text>`)
  o.push(`</svg>`)
  return o.join('\n')
}

const safe = (s: string) =>
  (s.replace(/[^\p{L}\p{N}\-_]+/gu, '_').replace(/^_+|_+$/g, '') || 'tree')

export async function saveSvg(g: Graph, title: string) {
  const svg = await treeToSvg(g, title)
  await saveFile(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }),
                 `${safe(title)}.svg`, 'image/svg+xml')
}

export async function savePng(g: Graph, title: string, scale = 2) {
  const svg = await treeToSvg(g, title)
  const m = svg.match(/width="(\d+)" height="(\d+)"/)!
  const w = Number(m[1]), h = Number(m[2])
  // Canvas has a hard ceiling — Safari refuses somewhere around 16k on a side
  // and returns a blank bitmap rather than an error, which would look like the
  // export "worked" and produced nothing.
  const cap = 8000
  const s = Math.min(scale, cap / w, cap / h)
  const img = new Image()
  const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }))
  try {
    await new Promise<void>((res, rej) => {
      img.onload = () => res()
      img.onerror = () => rej(new Error('could not rasterise the drawing'))
      img.src = url
    })
    const cv = document.createElement('canvas')
    cv.width = Math.round(w * s)
    cv.height = Math.round(h * s)
    const ctx = cv.getContext('2d')!
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, cv.width, cv.height)
    ctx.drawImage(img, 0, 0, cv.width, cv.height)
    const blob = await new Promise<Blob | null>(r => cv.toBlob(r, 'image/png'))
    if (!blob) throw new Error('could not rasterise the drawing')
    await saveFile(blob, `${safe(title)}.png`, 'image/png')
  } finally { URL.revokeObjectURL(url) }
}

/** PDF via the browser's own print pipeline — from a hidden iframe.
 *
 *  The first version called window.open(). Installed to the home screen that
 *  opens a second chromeless view with no back button and no tab bar: the
 *  print dialog is reachable, but once it is dismissed the app is stranded on
 *  a blank page and the only way out is force-quitting it.
 *
 *  An iframe keeps everything inside the one window. Printing an iframe prints
 *  its content, and both Safari and Chrome expose "Save as PDF" / "Save to
 *  Files" from there — a real vector PDF, at the page size the user picks,
 *  without bundling a PDF writer for one button.
 */
export async function printPdf(g: Graph, title: string) {
  const svg = await treeToSvg(g, title)
  const frame = document.createElement('iframe')
  // Not display:none — a hidden iframe is not laid out, and printing it
  // yields an empty page.
  frame.setAttribute('aria-hidden', 'true')
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:1px;height:1px;' +
                        'opacity:0;border:0;pointer-events:none;'
  document.body.appendChild(frame)

  const doc = frame.contentDocument!
  doc.open()
  doc.write(
    `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title><style>
      @page { size: A3 landscape; margin: 10mm; }
      html,body { margin:0; padding:0; }
      svg { width:100%; height:auto; }
     </style></head><body>${svg.replace(/<\?xml[^>]*\?>/, '')}</body></html>`)
  doc.close()

  await new Promise(r => setTimeout(r, 500))   // let it lay the SVG out
  try {
    frame.contentWindow!.focus()
    frame.contentWindow!.print()
  } finally {
    // Removing it immediately kills the dialog in Safari; this is long enough
    // for the user to finish, and leaving one behind would leak on every use.
    setTimeout(() => frame.remove(), 60000)
  }
}
