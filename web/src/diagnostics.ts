/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* What this screen actually is, as a file you can send.
 *
 * WHY A FILE AND NOT A LINE OF TEXT. The help screen already prints five
 * numbers, and reading five numbers off a phone into a chat is how this
 * investigation has been run for two days: one reading per round, each
 * round a day apart, each one killing exactly one class of theory. Every
 * reading was also transcribed by hand, which is a place for a digit to go
 * missing in the one measurement the diagnosis turns on.
 *
 * So the whole state goes out at once, as JSON, through the share sheet —
 * the same route the GEDCOM takes, for the same reason: an installed PWA has
 * no address bar and no console, and anything that NAVIGATES is a one-way
 * trip out of the app (see download.ts).
 *
 * NO FAMILY DATA IS IN HERE, and that is a rule rather than an oversight. A
 * diagnostics file is made to be sent to somebody — pasted into a chat,
 * mailed, dropped in an issue — so it may contain only geometry and the
 * browser's own description of itself. Not a name, not a photograph, not a
 * tree id, not the number of people. If a future question needs family data
 * to answer, it needs a different mechanism and the family's consent, not an
 * extra key here.
 */
import { saveFile } from './download'
import { getAppName } from './i18n'
import { logEntries } from './ringlog'

/** The chain of boxes between the shell and the canvas dot pattern. Every one
 *  of them should start at 0 and end at `innerHeight`; the first that does not
 *  is the one leaving a band. */
const BOXES = ['html', 'body', '#root', '.app', '.bar', '.viewwrap', '.canvas',
               '.react-flow', '.react-flow__pane', '.react-flow__background']

function describe(el: Element | null): string {
  if (!el) return 'nothing'
  const name = (e: Element) =>
    e.tagName.toLowerCase() + (e.className && typeof e.className === 'string'
      ? '.' + e.className.trim().split(/\s+/).slice(0, 3).join('.') : '')
  const chain: string[] = []
  for (let e: Element | null = el; e && chain.length < 4; e = e.parentElement) chain.push(name(e))
  return chain.join(' in ')
}

export function collect(version?: string) {
  const d = document.documentElement
  const cs = getComputedStyle(d)
  const vv = (window as any).visualViewport
  const mode = ['standalone', 'fullscreen', 'minimal-ui', 'browser']
    .find(m => window.matchMedia(`(display-mode: ${m})`).matches) || 'unknown'
  const inset = (n: string) => cs.getPropertyValue('--safe-' + n).trim() || null

  /* THE QUESTION THIS FILE WAS ADDED FOR.
   *
   * The screen is 932 and the web view is 873, and every box in the app
   * faithfully fills the 873 — so the app is not leaving the band, something
   * is choosing not to give it those 59 pixels. `screenY` says WHERE the 873
   * begins: at the top of the screen, with the shortfall below it, or below a
   * reserved strip, with the shortfall above.
   *
   * 59 is also exactly the top safe-area inset of a Dynamic Island iPhone,
   * which is why the two readings have to be told apart rather than assumed:
   * `above` and `below` are computed here so nobody has to do the subtraction
   * on the way into a chat message. Read `null` as "the browser would not
   * say" — Safari has historically reported screenX/screenY as 0 regardless,
   * and a 0 that means "unknown" must not be read as "at the top". */
  const sy = typeof window.screenY === 'number' ? window.screenY : null
  const placement = {
    /* THE NUMBER THAT TURNED OUT TO MATTER, named rather than left to be
     * subtracted by hand. The first real reading was outer 932 / inner 873 on
     * a 932 screen: the WINDOW is the whole screen and the LAYOUT VIEWPORT is
     * 59px shorter, so those 59px are outside the page entirely — no element
     * can reach them and no stylesheet can paint them. That is what every
     * "all boxes measure full" reading had been saying all along. */
    windowMinusViewport: Math.round(window.outerHeight - window.innerHeight),
    screenMinusViewport: Math.round(window.screen.height - window.innerHeight),
    screenX: typeof window.screenX === 'number' ? window.screenX : null,
    screenY: sy,
    unaccountedAbove: sy,
    unaccountedBelow: sy === null ? null
      : Math.round(window.screen.height - sy - window.innerHeight),
    // Safari reports these as the whole panel; a difference from screen.* is
    // itself the answer, so both are recorded rather than one.
    availHeight: window.screen.availHeight,
    availWidth: window.screen.availWidth,
    availTop: (window.screen as any).availTop ?? null,
    availLeft: (window.screen as any).availLeft ?? null,
  }

  return {
    app: getAppName(),
    version: version || null,
    taken: new Date().toISOString(),
    // No family data: geometry and the browser's own description of itself.
    // See the file header — this is a rule, not an omission.
    contains: 'geometry and browser environment only — no family data',

    displayMode: mode,
    standalone: mode === 'standalone' || (window.navigator as any).standalone === true,

    /* WHAT THE READING WAS TAKEN THROUGH, because the first real one was taken
     * with this very panel open and it cost an hour. The Help modal covers the
     * screen, so all six `elementFromPoint` samples named the modal, and
     * `.react-flow`/`.viewwrap` came back "not present" — which reads exactly
     * like a finding and is an artefact of where the button lives. A file that
     * does not say which view was showing cannot be told apart from one whose
     * canvas is genuinely missing. */
    takenThrough: {
      // The view switcher marks the current tab `.on` and every button carries
      // an aria-label, so this is the same string a screen reader would read.
      view: document.querySelector('.viewicons button.on')?.getAttribute('aria-label') || 'unknown',
      overlay: (() => {
        const m = document.querySelector('.modal-bg')
        if (!m) return null
        const r = m.getBoundingClientRect()
        return { covers: Math.round(r.height) >= window.innerHeight - 2,
                 title: document.querySelector('.modal > header > b')?.textContent?.trim() || null }
      })(),
      canvasMounted: !!document.querySelector('.react-flow'),
    },

    window: {
      innerWidth: window.innerWidth, innerHeight: window.innerHeight,
      outerWidth: window.outerWidth, outerHeight: window.outerHeight,
      devicePixelRatio: window.devicePixelRatio,
    },
    screen: {
      width: window.screen.width, height: window.screen.height,
      orientation: (window.screen as any).orientation?.type ?? null,
      angle: (window.screen as any).orientation?.angle ?? null,
    },
    placement,
    visualViewport: vv ? {
      width: Math.round(vv.width), height: Math.round(vv.height),
      offsetTop: Math.round(vv.offsetTop), offsetLeft: Math.round(vv.offsetLeft),
      pageTop: Math.round(vv.pageTop), pageLeft: Math.round(vv.pageLeft),
      scale: vv.scale,
    } : null,
    safeArea: { top: inset('t'), right: inset('r'), bottom: inset('b'), left: inset('l') },

    document: {
      clientHeight: d.clientHeight, scrollHeight: d.scrollHeight,
      bodyScrollHeight: document.body?.scrollHeight ?? null,
      // A page that scrolls when it should not is a different bug wearing the
      // same clothes, so it is measured rather than assumed away.
      overflowY: d.scrollHeight - d.clientHeight,
      overflowX: d.scrollWidth - d.clientWidth,
    },

    /* Every box, top AND bottom AND height. The one-line readout printed only
     * bottoms, which cannot tell a box that starts late from one that ends
     * early — and those are different faults. */
    boxes: BOXES.map(sel => {
      const el = document.querySelector(sel)
      if (!el) return { sel, present: false }
      const r = el.getBoundingClientRect()
      const s = getComputedStyle(el)
      return { sel, present: true, top: Math.round(r.top), bottom: Math.round(r.bottom),
               height: Math.round(r.height), position: s.position,
               cssHeight: s.height, overflow: s.overflow }
    }),

    /* elementFromPoint is the only visibility API the two engines agree
     * about (hmkit blocks/testing.md). Sampled up the screen, so a strip of
     * any depth is bracketed rather than probed at one guessed height. */
    hitTest: [2, 6, 20, 40, 80, 140].map(up => ({
      fromBottom: up,
      element: describe(document.elementFromPoint(
        Math.round(window.innerWidth / 2), window.innerHeight - up)),
    })),

    /* WHAT THREW, which this file could not say until 1.9.6.
     *
     * It described where every box was and had no way to report that anything
     * had gone wrong — so a fault on a phone still arrived as a sentence in a
     * chat, which is the round trip the whole file exists to remove. The ring
     * is installed before React in main.tsx; by construction it holds no
     * value the family would mind forwarding (ringlog.ts, rule 4), which is
     * what lets it travel in a file made to be sent to somebody.
     *
     * `name` is separate from `message` on purpose: TypeError and
     * SecurityError carry the same sentence routinely, and the engines word
     * the sentence differently anyway. */
    log: logEntries(),

    userAgent: navigator.userAgent,
    language: navigator.language,
    /* The same one line the help screen shows, so a file and a read-out
     * reading cannot disagree about what was on screen. */
    readout: `inner ${window.innerHeight} · visual ${vv ? Math.round(vv.height) : '—'}`
      + ` · screen ${window.screen.height} · safe-b ${inset('b') || '?'}`
      + ` · ${mode}`,
  }
}

/** Build the file and hand it over. Never navigates — see download.ts. */
export async function saveDiagnostics(version?: string) {
  const body = JSON.stringify(collect(version), null, 2)
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
  return saveFile(new Blob([body], { type: 'application/json' }),
                  `hmtree-diagnostics-${stamp}.json`, 'application/json')
}
