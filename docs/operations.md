# Running HMTree

## Install

From HMC's App Store. HMC writes the manifest from `hm-deploy.json`, mounts `/data` and `/config`,
injects `HMTREE_HMC_URL`, `HMTREE_HMC_APP_KEY`, `HMTREE_HMC_JWKS` and `HMTREE_HMC_AUD`, signs
people in and holds the settings. Without the trust pair the app refuses to start: it would accept
no token and serve nobody.

- `GET /healthz`: `{"ok": true}`, 503 when the database cannot be opened; no household data.
- `GET /api/version` and `/.well-known/hm-app.json`: unauthenticated.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `HMTREE_DB` | `/data/hmtree.sqlite` | database file |
| `HMTREE_MEDIA_DIR`, `_INBOX_DIR` | `/data/media`, `/data/inbox` | media; inbox attachments |
| `HMTREE_I18N_DIR` | `/config/i18n` | extra translations, overriding shipped ones |
| `HMTREE_BACKUP_DIR`, `_BACKUP_KEEP` | `/data/backups`, 3 | snapshots and how many routine ones stay |
| `HMTREE_TRUSTED_PROXIES` | none | who may set `X-Forwarded-For` |
| `HMTREE_LOG_DIR`, `_LOG_LEVEL`, `_LOG_MAX_BYTES`, `_LOG_KEEP`, `_LOG_STDOUT` | `/data/logs`, INFO | structured logs |
| `HMTREE_OTLP_ENDPOINT`, `_OTLP_HEADERS`, `_OTLP_LOGS`, `_OTLP_METRICS`, `_OTLP_TIMEOUT` | none | also push logs and metrics as OTLP/HTTP JSON |
| `HMTREE_METRICS_TOKEN` | none | lets a non-private scraper read `/metrics` |
| `HMTREE_MAP_STYLE` | the OpenFreeMap style | the basemap; empty turns the map off |
| `HMTREE_WEBHOOK_URL`, `_WEBHOOK_SECRET` | none | change notifications and their signing key |
| `HMTREE_APP_NAME` | `HMTree` | what the instance calls itself |
| `HMTREE_DISPLAY_NAME` | `HMTREE_APP_NAME` | the name in the page title and the home screen, set by HMC |
| `HMTREE_BASE_PATH` | `/` | the mount (`/hmtree`), refused unless it matches `^/[a-z][a-z0-9]{1,23}$` |

Settings HMC holds (AI keys, theme, AI purposes, the default for linking) are edited in HMC under
Apps, hmtree. A language file dropped into `/config/i18n/`, or uploaded through the translations
node, appears on the next request.

## Backup and restore

- HMC calls `POST api/admin/hmc/backup`, then backs up the app's directories. The snapshot is the
  database (online backup API) and `/config`, not the media, which are backed up as files. It is
  written aside, fsynced and renamed before the 201; a second at once is 409. A pre-migration
  snapshot is kept outside the routine count.
- By hand: `podman exec hmtree python -m backend.backup snapshot` (prints the entry, exits 1 when
  busy or with no database).
- Never `cp` a live `hmtree.sqlite`: in WAL mode a copy can miss the last transactions and still
  open cleanly.
- Restore: HMC puts `/data` and `/config` back before the first start; there is no restore route.
  Check the people, unions and media against the snapshot's `MANIFEST.txt`. A file restore does
  not lift the sync cursor (`sync_rev` in `app_meta`).

## Upgrade

HMC's Update restarts the pod on the new image; the schema migrates on start. A backup from a newer
version cannot go into an older one, so the snapshot taken before the update is the rollback.

## Logs and metrics

- One JSON object per line in `HMTREE_LOG_DIR`, in the OpenTelemetry log data model, rotated by
  size. `/healthz` and `/metrics` are not logged.
- `/metrics`: `hm_tree_user_count`, `hm_tree_tree_count`, `hm_tree_person_count` and the families
  `observability` names (`OBS_SERIES` in `backend/main.py`); dotted names go out over OTLP.
- OTLP push is additive and non-blocking: files are always written, a down collector costs a
  counter.

## The liveness probe is `exec`

Podman rewrites a kube `httpGet` probe into an in-container `curl`, which `python:slim` lacks: the
probe fails every time and the container restarts every 90 seconds while looking healthy. The
probe runs Python instead. After any change to the image or manifest:

```sh
podman inspect hmtree-app --format '{{.RestartCount}} {{.State.Health.Status}}'
```

`RestartCount` stays 0 and the uptime keeps climbing.

## A crash on someone's phone

When iOS kills the page's process nothing in it runs, so the next session reports it
(`web/src/crashwatch.ts`) to `POST /api/client-error`: unauthenticated, fields whitelisted,
truncated and stripped of newlines, a budget per address.

```sh
podman exec hmtree-app sh -c "grep 'client crash' /data/logs/hmtree.jsonl" \
  | jq -r '.Attributes | "\(.where) \(.view) \(.query) cards=\(.cards_on_canvas) idle=\(.idle_seconds)s"'
```

`where` is `session-killed` for a process kill, else the exception's place. A small
`idle_seconds` means it died mid-action; a large one means a backgrounded tab the phone reclaimed,
which is not a bug. `cards_on_canvas` is what was rendered. Help's **Save diagnostics** gives a
file a person can forward.
