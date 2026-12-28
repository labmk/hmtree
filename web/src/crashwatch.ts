/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Report the crashes that no error handler can see.
 *
 * The reported crash was not an exception. The server log shows the app
 * booting again two seconds after a search, with a manifest fetch and no
 * `GET /` — the browser reloading the page from cache after iOS killed the
 * web content process. Nothing in the page runs when that happens: no
 * `onerror`, no `unhandledrejection`, no error boundary, and no chance for the
 * page to report anything. It is also why it never reproduced on a desktop,
 * where memory is not scarce.
 *
 * So the report has to come from the NEXT session. A record is written to
 * localStorage while the app runs and cleared on a clean unload; if it is
 * still there at startup, the previous session died without one, and it is
 * sent with whatever the app was doing at the time.
 *
 * It cannot say why the process died — that is the operating system's
 * business, not ours — but it says exactly which view, which query and how
 * much was on the canvas, which is what turns "it crashed sometimes" into
 * something reproducible.
 */
import { NAME } from './base'

const KEY = NAME + ':session'

type Crumb = {
  started: number
  at: number
  view: string
  query: string
  cards: number
  zoom: number
  people: number
  /** Chromium only. Undefined on the phone where this actually matters, but
   *  free to collect and decisive when it is present. */
  heapMB?: number
}

let crumb: Crumb = {
  started: Date.now(), at: Date.now(), view: '', query: '',
  cards: 0, zoom: 0, people: 0,
}
let armed = false

function save() {
  try { localStorage.setItem(KEY, JSON.stringify(crumb)) } catch { /* full or blocked */ }
}

/** Record what the app is doing. Cheap enough to call on every view change and
 *  every search; deliberately NOT called per frame or per keystroke, because a
 *  synchronous localStorage write in an animation is its own performance bug. */
export function note(patch: Partial<Crumb>) {
  if (!armed) return
  crumb = { ...crumb, ...patch, at: Date.now() }
  const m = (performance as any).memory
  if (m?.usedJSHeapSize) crumb.heapMB = Math.round(m.usedJSHeapSize / 1048576)
  // Count what is really on the canvas: React Flow culls off-screen nodes, so
  // the node array is not the load and the DOM is.
  try { crumb.cards = document.querySelectorAll('.pcard').length } catch { /* pre-mount */ }
  save()
}

export function start(report: (kind: string, detail: Record<string, unknown>) => void) {
  let previous: Crumb | null = null
  try {
    const raw = localStorage.getItem(KEY)
    if (raw) previous = JSON.parse(raw)
  } catch { /* unparseable is the same as absent */ }

  armed = true
  save()

  // A clean exit clears the record. pagehide, not beforeunload: Safari does
  // not reliably fire beforeunload on iOS, which would make every ordinary
  // app-switch look like a crash and bury the real ones.
  const clear = () => { try { localStorage.removeItem(KEY) } catch { /* ignore */ } }
  addEventListener('pagehide', clear)
  addEventListener('freeze', clear)      // Chromium's page-lifecycle equivalent

  if (previous?.started) {
    const lived = Math.round((previous.at - previous.started) / 1000)
    report('session-killed', {
      message: `previous session ended without unloading after ${lived}s`
             + (previous.view ? ` in ${previous.view}` : '')
             + (previous.query ? ` searching “${previous.query}”` : ''),
      view: previous.view,
      query: previous.query,
      cards_on_canvas: previous.cards,
      zoom: previous.zoom,
      people: previous.people,
      heap_mb: previous.heapMB ?? null,
      lived_seconds: lived,
      // How long between the last thing the app did and now. A small gap means
      // it died mid-action; a large one means it was killed while backgrounded,
      // which is normal and not a bug.
      idle_seconds: Math.round((Date.now() - previous.at) / 1000),
    })
  }
}
