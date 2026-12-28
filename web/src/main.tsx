/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import { Boundary } from './components/Boundary'
import { start as watchForCrashes } from './crashwatch'
import { installLog } from './ringlog'
import { BASE, SW_SCOPE } from './base'
import './styles.css'
// <hm-bar>: the app switcher, and under HMC the ONLY thing that renews the
// hm_access cookie (15 min). Standalone it hides itself (hmkit ui/hm-bar.js).
// Imported into the bundle rather than linked, so it is served from this app's
// own origin path and passes the same script-src 'self' it asks of the app.
import './vendor/hm-bar.css'
import './vendor/hm-bar.js'

/* FIRST, BEFORE EVERYTHING. An installed app has no console, so the only
 * record of an exception is the one the app keeps itself — and a log that
 * starts after the thing that broke is a log of the recovery. That includes
 * starting before React, before the service-worker registration and before
 * crashwatch, because any of those three can be what fails. It wraps the
 * console rather than replacing it, so a developer at a desk still sees
 * everything they saw before. See ringlog.ts. */
installLog()

/* Stop Safari zooming the frame.
 *
 * `user-scalable=no` in the viewport meta has been ignored by iOS Safari since
 * iOS 10, on purpose — Apple treats page zoom as an accessibility guarantee.
 * The only thing that still works is refusing its proprietary gesture events,
 * which fire for a two-finger pinch on the page.
 *
 * This is a deliberate accessibility trade-off, and it is defensible only
 * because the thing worth zooming — the tree — has its own pinch, its own
 * +/− buttons and its own fit-to-screen. Page zoom did not magnify that; it
 * scaled the chrome and slid the top bar off screen, leaving no way back
 * except reloading. Text elsewhere stays at the system size because
 * `-webkit-text-size-adjust: 100%` leaves Dynamic Type alone.
 *
 * The canvas is unaffected on iOS: React Flow drives pan and zoom from touch
 * events, which this does not touch.
 *
 * On macOS Safari it very much was affected, and for two years nobody could
 * pinch the tree there. A trackpad has no touch events, and WebKit sends no
 * ctrl+wheel either, so these gesture events are the ONLY report of a desktop
 * pinch — cancelling them here left React Flow with nothing to zoom from.
 * useSafariPinch in App.tsx claims them on the canvas before they reach this
 * listener and drives the viewport itself; everywhere else they still die
 * here, which is what keeps the page frame from zooming.
 */
for (const ev of ['gesturestart', 'gesturechange', 'gestureend']) {
  document.addEventListener(ev, e => e.preventDefault(), { passive: false })
}

// Double-tap-to-zoom is the other half of it. `touch-action: manipulation` on
// the shell disables it without costing us single taps or scrolling.
document.addEventListener('dblclick', e => e.preventDefault(), { passive: false })

/* Before React, so a crash during the very first render is still reported as
   a killed session next time round. */
watchForCrashes((kind, detail) =>
  Boundary.report({ message: detail.message }, kind, detail))

createRoot(document.getElementById('root')!).render(<StrictMode><Boundary><App /></Boundary></StrictMode>)

/* Register the offline shell — AFTER the first render, on purpose.
 *
 * Registration competes with the app's own first requests for the connection,
 * and the one thing an offline feature must never do is make the online case
 * slower. Nothing here is awaited and nothing here can throw into the app: if
 * the browser has no service workers, or the page is on plain http where they
 * are refused, the app is exactly what it was before.
 *
 * `?sw=off` unregisters instead. That is the lever to pull from a phone if a
 * future worker ever misbehaves, without waiting for a deploy to reach it. */
if ('serviceWorker' in navigator) {
  addEventListener('load', () => {
    if (new URLSearchParams(location.search).get('sw') === 'off') {
      // Only OUR registration: on a shared origin getRegistrations() returns
      // every app's, and uninstalling a neighbour's worker is its outage.
      navigator.serviceWorker.getRegistrations().then(rs => {
        rs.filter(r => r.scope === SW_SCOPE)
          .forEach(r => r.active?.postMessage('hmtree-sw-uninstall'))
      })
      return
    }
    navigator.serviceWorker.register(BASE + '/sw.js', { scope: BASE + '/' }).catch(() => { /* offline is optional */ })
  })
}
