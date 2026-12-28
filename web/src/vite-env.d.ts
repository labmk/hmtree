/* Vite's ambient types: `?url` imports, `import.meta.env`, and — the one this
 * file was added for — importing a .css from a package for its side effect,
 * which MapView does for maplibre-gl.
 *
 * Without it `npx tsc --noEmit` reports an error that is not one, and a
 * typecheck that always fails is a typecheck nobody runs. It is worth keeping
 * at zero: it is what caught AddSpouseForm shadowing the translator with a
 * timer ref, which crashed that dialog every time it opened.
 */
/// <reference types="vite/client" />
