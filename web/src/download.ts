/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Hand a file to the user without leaving the app.
 *
 * THE TRAP: installed to the home screen, the app runs in `display:
 * standalone` — no address bar, no back button, no tabs. Anything that
 * NAVIGATES is therefore a one-way trip. An `<a href="/api/…/export.ged">`
 * points the only window at a download, and `window.open(…)` opens a second
 * chromeless view; in both cases the way back is force-quitting the app. That
 * is what happened with the GEDCOM, JSON and PDF buttons.
 *
 * So nothing here navigates. The bytes are fetched in the background and
 * handed over by one of two routes:
 *
 *   1. The Web Share sheet, when the platform will take a file. This is the
 *      native path on iOS — "Save to Files", AirDrop, mail — and the app
 *      stays exactly where it was underneath.
 *   2. A blob URL and a synthetic <a download>, everywhere else.
 *
 * Share has to be tried FIRST rather than as a fallback, because on iOS the
 * download attribute is honoured inconsistently and a blob that opens inline
 * puts us right back in the trap.
 */

/** True when the app is running as an installed PWA rather than in a tab. */
export const standalone = () =>
  window.matchMedia('(display-mode: standalone)').matches ||
  (navigator as any).standalone === true

function anchorSave(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.rel = 'noopener'
  document.body.appendChild(a)
  a.click()
  a.remove()
  // Safari cancels an in-flight download if the object URL is revoked at once.
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

export async function saveFile(blob: Blob, filename: string, mime?: string) {
  const file = new File([blob], filename, { type: mime || blob.type || 'application/octet-stream' })
  const nav = navigator as any
  if (nav.canShare?.({ files: [file] }) && typeof nav.share === 'function') {
    try {
      await nav.share({ files: [file], title: filename })
      return 'shared'
    } catch (e: any) {
      // AbortError = the user dismissed the sheet. That is a decision, not a
      // failure, and must not then dump the file via a second route.
      if (e?.name === 'AbortError') return 'cancelled'
      // Anything else (NotAllowedError when the gesture has expired, an
      // unsupported type) falls through to the anchor.
    }
  }
  anchorSave(blob, filename)
  return 'downloaded'
}

/** Fetch an endpoint and hand the result over, without navigating.
 *
 *  `init` exists because a download can need a REQUEST BODY: the personal
 *  data export asks for the current passphrase, and a GET cannot carry one.
 *  The error carries the server's own sentence where there is one — "HTTP 403"
 *  in front of somebody who has just mistyped their passphrase says nothing
 *  about which of the two things went wrong. */
export async function saveFromUrl(url: string, fallbackName: string, init?: RequestInit) {
  const r = await fetch(url, { credentials: 'same-origin', ...(init || {}) })
  if (!r.ok) {
    const said = await r.json().then((d: any) => d?.detail || d?.message).catch(() => null)
    throw new Error(said || `HTTP ${r.status}`)
  }
  const cd = r.headers.get('content-disposition') || ''
  const m = /filename="?([^";]+)"?/.exec(cd)
  const blob = await r.blob()
  return saveFile(blob, m ? m[1] : fallbackName, r.headers.get('content-type') || undefined)
}
