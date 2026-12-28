import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

// index.html carries `/__HMTREE_BASE__` (the server fills it per request, so one
// build serves `/` and `/hmtree/`). The dev server has no such server, and left
// alone it would serve `<base href="/__HMTREE_BASE__/">` and break every asset;
// collapse it to the standalone value. `apply: 'serve'` keeps the BUILD
// untouched: the placeholder must survive into dist/index.html.
const devBase = (): Plugin => ({
  name: 'hmtree-dev-base',
  apply: 'serve',
  transformIndexHtml: (html) => html.replaceAll('/__HMTREE_BASE__', ''),
})

export default defineConfig({
  // './', not '/': the JS files are served untouched (no substitution), so
  // nothing in them may name the mount. Asset URLs resolve against index.html's
  // `<base href>` instead.
  base: './',
  plugins: [react(), devBase()],
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 1200 },
  // Dev-only: proxy the API so `npm run dev` talks to the real backend.
  server: { proxy: { '/api': 'http://127.0.0.1:8142', '/healthz': 'http://127.0.0.1:8142' } },
})
