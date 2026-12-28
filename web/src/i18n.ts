/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { BASE } from './base'

/* Interface language — loaded at runtime, not compiled in.
 *
 * Strings come from `/api/i18n/<code>`, which the backend assembles from JSON
 * files: the ones shipped with the project plus anything dropped into the
 * mounted config directory. Adding a language is adding a file; nothing here
 * changes and nothing is rebuilt.
 *
 * English is the fallback in three places: an unmatched browser language, a
 * language file missing a key, and a failed fetch.
 */
/* WHAT THIS DEPLOYMENT IS CALLED. The default is the product's name; the
 * server can override it (`HMTREE_APP_NAME`), because "which deployment this
 * is" is one of the five decisions somebody makes before the first start
 * (hmkit blocks/deployment.md) and the same image deployed twice in one house
 * needs two names on the home screen.
 *
 * A LET WITH A SETTER, not a fetch in this module: the name arrives with the
 * setup check the app already makes on boot, so it costs no extra round trip
 * — and the browser has the compiled-in default until it does, which is the
 * right thing to show rather than a blank title.
 *
 * It is NOT a translated string. The product's name is the same in every
 * language; the interface around it is not. */
let appName = document.title || 'HMTree'   // the served title is this install's name
export const getAppName = () => appName
export function setAppName(n: string) {
  if (!n) return
  appName = n
  document.title = appName
}

export type Lang = string

let strings: Record<string, string> = {}
let current: Lang = 'en'
let langs: { code: string; label: string; source?: string; coverage?: number }[] = []

export const getLang = () => current
export const getLangs = () => langs
export const LANGS = langs

export function detectLang(): Lang {
  const codes = new Set(langs.map(l => l.code))
  for (const l of navigator.languages || [navigator.language || 'en']) {
    const two = l.slice(0, 2).toLowerCase()
    if (codes.has(two)) return two
  }
  return 'en'
}

export async function loadLangList() {
  try {
    langs = await (await fetch(BASE + '/api/i18n', { credentials: 'same-origin' })).json()
  } catch { langs = [{ code: 'en', label: 'English' }] }
  return langs
}

export async function setLang(code: Lang) {
  const want = code && code !== 'auto' ? code : detectLang()
  try {
    const d = await (await fetch(BASE + '/api/i18n/' + encodeURIComponent(want),
                                 { credentials: 'same-origin' })).json()
    strings = d.strings || {}
    current = want
    document.documentElement.lang = want
    // index.html ships a neutral title because it is rendered before any of
    // this runs; the real one is a translated string like everything else.
    // Not t('appName'): the product name is not translated — see the note in
    // backend/main.py's manifest route. The rest of the interface still is.
    document.title = appName
  } catch {
    // Leave whatever we had; a network blip must not blank the interface.
  }
  return current
}

/** Translate. An unknown key returns the key itself, which makes a missing
 *  string obvious in the UI instead of rendering as empty space. */
export function t(k: string): string {
  return strings[k] ?? k
}
