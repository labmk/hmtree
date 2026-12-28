# Stage 1 — build the React bundle. Node lives only here; the server never gets it.
#
# `npm ci`, not `npm install`: ci installs exactly what package-lock.json says,
# and refuses to run if the lock and package.json disagree, so two builds of
# the same commit produce the same bundle. install re-resolves the ^ranges on
# every build, and they had already moved — @xyflow/react is declared ^12.3.6,
# resolved to 12.11.2, and six days later resolved to 12.11.3. That package
# draws the canvas and owns pan and zoom, so a silent minor bump lands on the
# one surface nobody would think to re-test.
#
# It also used to not matter, which was worse: `COPY web/ ./` below copied the
# host's node_modules over the top of whatever npm had just installed, so the
# bundle was built from one developer's working directory. .containerignore
# now keeps that directory out of the context entirely.
#
# The lock is copied separately from the rest of web/ so that editing a
# component does not invalidate the dependency layer.
FROM docker.io/library/node:22-slim AS web
WORKDIR /w
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
# TYPECHECK BEFORE THE BUILD, because the build will not do it: `vite build`
# hands the files to esbuild, which strips the types and emits regardless, so
# a type error ships a bundle that only fails in somebody's browser. The bug
# this is for is ours - a loop variable named `t` shadowing the translator,
# invisible to every other check. Same argument as `compileall` in stage 2:
# one line, seconds, and it cannot be forgotten. CI runs it as well
# (.github/workflows/ci.yml); here it also guards a build run by hand.
RUN npm run typecheck
RUN npm run build

# Stage 2 — the app image.
FROM docker.io/library/python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend /app/backend
# A SYNTAX ERROR MUST FAIL THE BUILD, not the pod. Nothing here compiles the
# backend otherwise: an image with a broken `db.py` builds, tags, pushes and
# only falls over when uvicorn imports it — which on a deploy means the pod
# restart-loops and the app is down while the tag says it shipped. Measured
# here on 1.9.3: `:v193` built successfully with an unterminated string
# literal in it. One line, one second, and it cannot be forgotten.
RUN python -m compileall -q /app/backend
# The version travels with the code, not with the build command: obs.py reads
# it, /api/version serves it, the diagnostics export quotes it, and the image
# tag is the same number without the dots (1.2.0 -> :v120). A `--build-arg`
# would let the tag and the string inside the image disagree, which is exactly
# the drift this repo keeps paying for elsewhere.
COPY VERSION /app/VERSION
COPY LICENSE NOTICE THIRD-PARTY.md /app/
# The country and city list (6 MB): 250 countries and 34,107 cities with their
# coordinates and their names in each interface language. Built by hand with
# tools/build_places.py and COMMITTED, never fetched here — hmtrip's build
# assembled its station reference from upstream CSVs on every build until one
# answered HTTP 429 and nothing could ship for a day (`:v55`). Derived data has
# no business being downloaded at build time.
COPY data/places.sqlite /app/data/places.sqlite
# Only seed/sample.ged travels in the image — .containerignore
# keeps every other GEDCOM out. A real tree is mounted over /seed at runtime,
# so the published artefact never carries anybody's relatives.
COPY seed /seed
COPY --from=web /w/dist /app/frontend
RUN mkdir -p /config/i18n
ENV HMTREE_I18N_DIR=/config/i18n HMTREE_MEDIA_DIR=/data/media HMTREE_DB=/data/hmtree.sqlite HMTREE_FRONTEND=/app/frontend PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh","-c","python -m backend.import_gedcom /seed; exec uvicorn backend.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
