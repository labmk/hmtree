/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Catch a render crash and say so.
 *
 * Without this, a thrown error unmounts the whole tree and React leaves an
 * EMPTY BODY behind — a white page with nothing in it and nothing in the UI to
 * report. That is indistinguishable from a browser tab being killed, which
 * makes "the page crashed" impossible to act on: you cannot tell a React
 * exception from an out-of-memory kill from a network stall.
 *
 * So: show what happened, offer a reload, and keep the text selectable so it
 * can be pasted into a report. Unhandled promise rejections are caught too —
 * those do not reach an error boundary on their own.
 *
 * Two things were added after a crash was reported twice and reproduced
 * neither time, across 84 searches in Chromium and WebKit:
 *
 * 1. **It reports itself.** A crash nobody can reproduce is a crash nobody can
 *    fix, and the person who hit it is on a phone with no console. The error
 *    and where it came from go to the server log, so the next one leaves a
 *    trace whether or not anyone thinks to describe it.
 * 2. **A stale asset reloads instead of dying.** When the operator redeploys,
 *    the running page keeps asking for chunk filenames the new image no longer
 *    has, and the lazy imports (the map, mainly) reject. That is not a bug in
 *    the app, it is an app that is now out of date — so it reloads itself,
 *    once, rather than presenting a dead end. Once: a reload loop would be a
 *    worse failure than the one being handled.
 */
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { t } from '../i18n'
import { BASE, NAME } from '../base'

type S = { err: Error | null; where: string }

const RELOADED = NAME + ':reloaded-for-stale-assets'

/** Did this fail because the page is older than the server it is talking to?
 *  Every engine words it differently and none of them give a code. */
function isStaleAsset(e: any) {
  const m = String(e?.message || e || '')
  return /dynamically imported module|Importing a module script failed|error loading dynamically imported|Failed to fetch dynamically/i.test(m)
}

/** A dropped connection is not a crash. The app is still fine; the network
 *  was not, for a moment. Reporting these as crashes would bury the real ones. */
function isNetwork(e: any) {
  const m = String(e?.message || e || '')
  return /Load failed|Failed to fetch|NetworkError|The network connection was lost|cancelled/i.test(m)
}

export class Boundary extends Component<{ children: ReactNode }, S> {
  state: S = { err: null, where: '' }

  static getDerivedStateFromError(err: Error): Partial<S> {
    return { err }
  }

  /** Tell the server. Best effort and deliberately silent: a failure to
   *  report a crash must never become a second crash. */
  static report(err: any, where: string, extra?: Record<string, unknown>) {
    try {
      const body = JSON.stringify({
        message: String(err?.message || err).slice(0, 500),
        stack: String(err?.stack || '').slice(0, 2000),
        where: where.slice(0, 200),
        url: location.pathname + location.search,
        ua: navigator.userAgent.slice(0, 200),
        ...extra,
      })
      // keepalive so it still goes out if the page is being torn down, which
      // is exactly the case we most want to hear about.
      fetch(BASE + '/api/client-error', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body, keepalive: true,
      }).catch(() => {})
    } catch { /* nothing here is worth throwing over */ }
  }

  componentDidCatch(err: Error, info: ErrorInfo) {
    const where = (info.componentStack || '').trim().split('\n')[1] || ''
    this.setState({ where })
    // eslint-disable-next-line no-console
    console.error('hmtree crashed:', err, info.componentStack)
    Boundary.report(err, where)
  }

  componentDidMount() {
    window.addEventListener('unhandledrejection', this.onReject)
    // Ten seconds up and running means the reload worked, so arm it again:
    // without this, only the FIRST redeploy of a tab's lifetime self-heals.
    setTimeout(() => sessionStorage.removeItem(RELOADED), 10000)
  }

  componentWillUnmount() {
    window.removeEventListener('unhandledrejection', this.onReject)
  }

  onReject = (e: PromiseRejectionEvent) => {
    const r: any = e.reason
    // A dropped session is a normal event, not a crash — App already sends
    // those back to the login screen.
    if (r && (r.name === 'Unauthorised' || r.status === 401)) return

    if (isStaleAsset(r)) {
      if (!sessionStorage.getItem(RELOADED)) {
        sessionStorage.setItem(RELOADED, '1')
        location.reload()
        return
      }
      // Reloaded once already and it is still broken, so this is not a stale
      // asset after all. Fall through and show it.
    }
    if (isNetwork(r)) {
      // eslint-disable-next-line no-console
      console.warn('hmtree: request failed, not treating as a crash:', r)
      return
    }
    Boundary.report(r, 'promise')
    this.setState({ err: r instanceof Error ? r : new Error(String(r)), where: 'promise' })
  }

  render() {
    const { err, where } = this.state
    if (!err) return this.props.children
    return (
      <div className="crash">
        <div className="box">
          <h2>{t('crashTitle')}</h2>
          <p>{t('crashBody')}</p>
          <pre>{String(err.message || err)}{where ? `\n${where}` : ''}</pre>
          <button className="btn wide" onClick={() => location.reload()}>
            {t('crashReload')}
          </button>
        </div>
      </div>
    )
  }
}
