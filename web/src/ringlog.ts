/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* The console an installed app does not have.
 *
 * `crashwatch.ts` reports a session iOS killed and `diagnostics.ts` photographs
 * the geometry; between them there was nothing at all that caught an
 * exception. An installed PWA has no address bar, no console and no way to
 * open one, so a fault on a phone arrives as a sentence in a chat — and every
 * round trip after that costs a day. The bottom band took five rounds and two
 * wrong fixes for exactly this reason: the app could describe where its boxes
 * were and could not say that anything had thrown.
 *
 * So the app keeps its own log and the diagnostics file carries it.
 *
 * FIVE THINGS HERE ARE LOAD-BEARING.
 *
 * 1. **It is installed first, before anything else in `main.tsx`.** A log that
 *    starts after the thing that broke is a log of the recovery. That includes
 *    starting before React, before the service-worker registration and before
 *    crashwatch — all three of which can themselves be what fails.
 *
 * 2. **The handlers are WRAPPED, not replaced.** `console.error = mine` loses
 *    every message for anybody who does have a console — a developer at a
 *    desk, the operator with a laptop — which would trade the case this exists
 *    for against the case that already worked. The real function is called
 *    afterwards, and the recording is wrapped in its own try so that a fault
 *    in the logger cannot swallow the message it was logging.
 *
 * 3. **`name` is recorded apart from the message.** `TypeError` and
 *    `SecurityError` and `QuotaExceededError` are different diagnoses that
 *    routinely carry the same sentence, and the engines word those sentences
 *    differently anyway. Flattening the two into one string throws away the
 *    half that does not vary by browser.
 *
 * 4. **NOTHING GOES IN HERE THAT THE FAMILY WOULD MIND FORWARDING**, and that
 *    is enforced by what is recordable rather than by a scrubber that has to
 *    be right every time. A string is kept; an Error is kept; ANYTHING ELSE IS
 *    RECORDED AS ITS TYPE AND NOT ITS VALUE, so `console.error('bad', person)`
 *    writes `bad [object]` and the person stays where they are. A URL keeps
 *    its path and loses its query string — `?q=` in a failed search request is
 *    the one place a relative's name reliably turns up in an error. Both are
 *    structural: there is no code path that reads a field off a value and
 *    decides whether it is safe.
 *
 * 5. **It is bounded and it drops the OLDEST.** 300 entries — enough to cover
 *    the run-up to a fault, small enough that the file is still something you
 *    can send over a phone connection. A ring that drops the newest would
 *    discard the entry somebody is asking about.
 */

/** Enough to cover the run-up to a fault without making the file unsendable. */
const MAX = 300
/** A single entry is capped too: one enormous message must not push 299 useful
 *  ones out of a file that has a size budget of its own. */
const MAX_CHARS = 300

export type LogEntry = {
  /** Milliseconds since the log was installed, not a wall clock: what matters
   *  is the gap between two entries, and a relative number is also one less
   *  thing in a file that goes to other people. */
  at: number
  level: 'error' | 'warn' | 'event' | 'rejection'
  /** The exception's constructor name, where there was an exception. */
  name?: string
  message: string
  /** Where it came from, with any query string removed. */
  source?: string
}

const ring: LogEntry[] = []
let t0 = Date.now()
let installed = false

/** A URL with its query string removed. `?q=<a relative's name>` on a failed
 *  search is the one place family data reliably turns up in an error. */
function scrub(url: unknown): string | undefined {
  if (typeof url !== 'string' || !url) return undefined
  return url.split('?')[0].split('#')[0].slice(0, MAX_CHARS)
}

/** What may be written down, decided by TYPE rather than by inspection.
 *  A string is itself; an Error is its message; everything else is the shape
 *  it is and never the value it holds. */
function say(v: unknown): string {
  if (typeof v === 'string') return v
  if (v instanceof Error) return v.message
  if (v === null) return '[null]'
  if (v === undefined) return '[undefined]'
  if (Array.isArray(v)) return `[array(${v.length})]`
  const k = typeof v
  if (k === 'number' || k === 'boolean') return String(v)
  return `[${k}]`
}

function push(level: LogEntry['level'], parts: unknown[], source?: unknown) {
  try {
    const err = parts.find(p => p instanceof Error) as Error | undefined
    const e: LogEntry = {
      at: Date.now() - t0,
      level,
      message: parts.map(say).join(' ').slice(0, MAX_CHARS),
    }
    if (err?.name) e.name = err.name
    const s = scrub(source)
    if (s) e.source = s
    ring.push(e)
    // Oldest out. The run-up to a fault is what is being kept; the entry
    // somebody is asking about is the last one, and it must survive.
    while (ring.length > MAX) ring.shift()
  } catch { /* a logger that can throw is a second fault on top of the first */ }
}

/** Install the handlers. Idempotent, because React's StrictMode runs effects
 *  twice in development and double-wrapping `console.error` would record every
 *  message twice — which reads as the app repeating itself. */
export function installLog() {
  if (installed) return
  installed = true
  t0 = Date.now()

  for (const level of ['error', 'warn'] as const) {
    const real = (console as any)[level]
    if (typeof real !== 'function') continue
    ;(console as any)[level] = (...args: unknown[]) => {
      push(level, args)
      // AFTERWARDS AND ALWAYS: anybody who does have a console still gets
      // every message, unchanged, in the order it was written.
      real.apply(console, args)
    }
  }

  // addEventListener, not `window.onerror = …`: the assignment form is a
  // single slot, so it both replaces whatever was there and is replaced by
  // whatever comes next. A listener composes.
  addEventListener('error', (ev: any) => {
    // A failed <img> or <script> also fires `error` on the window, with no
    // message and the element as the target. Worth recording — a missing
    // hashed asset is exactly the stale-shell fault — but it is a different
    // sentence from an exception.
    if (ev?.error || ev?.message) {
      push('event', [ev.error || ev.message], ev.filename)
    } else if (ev?.target && (ev.target as any).tagName) {
      push('event', [`failed to load <${(ev.target as any).tagName.toLowerCase()}>`],
           (ev.target as any).src || (ev.target as any).href)
    }
  }, true)

  addEventListener('unhandledrejection', (ev: any) => {
    push('rejection', [ev?.reason])
  })
}

/** A copy, oldest first. A copy rather than the array itself, so that building
 *  the diagnostics file cannot be what truncates the log it is reporting. */
export function logEntries(): LogEntry[] {
  return ring.slice()
}
