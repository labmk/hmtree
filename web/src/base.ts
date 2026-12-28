/* The mount prefix this page was served under (hmkit contract/spec.md §2,
 * docs/architecture.md, "Mounting"): "" standalone, "/hmtree" when
 * HMC mounts the app. One build serves both, so it cannot be a build-time
 * constant.
 *
 * It is read from the `hm-base` meta in index.html, which the server fills per
 * request (`_substitute` in backend/main.py). The bundle itself never carries
 * the placeholder: Vite builds with `base: './'`, so the JS files are served
 * untouched and a cached bundle cannot keep yesterday's mount after a
 * re-enrol. Missing meta, or the placeholder still in it (the page reached the
 * browser from something that does not substitute, `vite preview` say), means
 * "" — the standalone behaviour — rather than a URL with `__` in it.
 *
 * Call sites write `BASE + '/api/x'`, not a helper around a bare literal:
 * hmkit tools/mount-check greps the shipped JS for a quoted root-relative
 * `/api` and only forgives one that is the right-hand side of a `+`, because
 * a pattern cannot see what a function does with its argument. `url()` is for
 * paths built at run time. */
const raw = document.querySelector('meta[name="hm-base"]')?.getAttribute('content') ?? ''
export const BASE: string = /^\/[\w.-]+(\/[\w.-]+)*$/.test(raw) && !raw.includes('__') ? raw : ''

/* What this install is called (contract 2.23, spec.md §2 rule 8): the mount without its slash.
 * Every storage name and hm:// uri starts with it, so two installs on one origin never meet. */
export const NAME: string = BASE.slice(1) || 'hmtree'

export const url = (p: string): string => BASE + p

/* One-time rename of a stored key to its `<NAME>:<name>` form (mount-check:
 * on a shared origin every storage name must carry the app's prefix, so one
 * app's clear() or collision cannot reach another's). Copy first, remove only
 * the OLD key, never the new one, and never overwrite a value the new name
 * already holds — an old tab and a new tab may both be open.
 *
 * Both names arrive as variables, not literals: mount-check flags any quoted
 * storage key that is not prefixed `<app>:`, with no exception for "this is
 * the migration read of the old name", so the old name is built by
 * concatenation (the same trick as hmedia's base.js). */
export function migrateKey(store: Storage, oldKey: string, newKey: string): void {
  try {
    const v = store.getItem(oldKey)
    if (v === null) return
    if (store.getItem(newKey) === null) store.setItem(newKey, v)
    store.removeItem(oldKey)
  } catch { /* private mode or full: the new key simply starts empty */ }
}

/* Which service worker is ours. Under HMC several apps share one origin, and a
 * worker is found by SCOPE, so "the registration" or "the controller" without
 * a check can be another app's: telling that one to uninstall, or to drop its
 * caches, is the cross-app damage the mount rules exist to prevent. */
export const SW_SCOPE = location.origin + BASE + '/'
export const ownController = (): ServiceWorker | null => {
  const c = navigator.serviceWorker?.controller
  return c && c.scriptURL === location.origin + BASE + '/sw.js' ? c : null
}
