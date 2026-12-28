# HMTree architecture

## Context

- **HMC** installs and runs it, issues the sign-in token, holds its settings, people and model
  purposes, backs it up, draws its administration menu and searches it.
- **People** use the web app (React, one bundle for every mount) and HMobile through `views`
  and `sync`.
- **Models** through purposes: `text.ask` (the assistant) and `vision.extract` (a photographed
  chart). Each call goes to HMC's gateway (`POST /_hmc/ai/run`, `hmai.py`): HMC picks the model,
  holds the provider's key, tries the next rung when an answer is unusable and meters the call.
  The app holds no key. Off until HMC chooses a model; `none` turns the feature off.
- **Outside services**: a map tile style (`HMTREE_MAP_STYLE`), optional geocoding, an optional
  webhook receiver and OTLP collector.

## Layers

| Layer | Parts |
|---|---|
| Browser | React, TypeScript, Vite; `@xyflow/react` draws the canvas, elkjs lays it out in a worker, MapLibre draws the map; `src/carry.ts` holds the carried copy and its outbox in IndexedDB; a service worker caches the shell only; `components/Bars.tsx` draws the shared header of hmkit `design/maui.md` with the vendored `bars.css` |
| HTTP | FastAPI, one process (`backend/main.py`): routes, security headers, `/metrics`, `/healthz`, `/api/version` |
| Mount and identity | `mount.py` (base path), `sso.py` (token), `runtime.py` and `hmstate.py` (settings and people from HMC), `hmai.py` (the model gateway), `menu.py` (administration nodes) |
| Rules | `access.py`: who may read or change what, the only place |
| Mutation | `tools.py`: every write to the tree, the only place; the API, the assistant and the importers call it |
| Storage | SQLite in WAL (`db.py`, migrated on start), media beside it |
| Edges | `import_gedcom.py`, `gedcom7.py`, `portability.py`, `readfile.py` (GEDCOM and files in and out), `backup.py`, `llm.py` (every model call, through `hmai.py`) and `purposes.py`, `obs.py` (logs, metrics, OTLP), webhooks, `places.py` (the bundled place list) |
| Contract | `routing.py`, `views.py`, `widgets.py` (family days for HMC's feed), `sync.py`, `stage.py` |

## Data and storage

- `/data`: `hmtree.sqlite` (+ `-wal`, `-shm`), `media/`, `inbox/`, `logs/`, `backups/`.
  `/config`: language files. Nothing durable is in the image.
- A **person** is a record; a **tree** is a named collection; `person_tree` joins them many to
  many, so one record can be in several trees. Each person has an `owner_tree`.
- **A person must belong to a tree, or no view can draw them.** Membership is set by
  `tools.add_person(tree_id=…)`, and `tools.inherit_trees()` puts a new relative into the trees of
  whoever they were attached to. `tree_id: 0` means "the all-trees view, you decide".
- A person's own preferences (language, bloodline) are `person_pref`; internal state is
  `app_meta`. Settings HMC holds are in memory only.
- Person, union and tree ids are AUTOINCREMENT: an `hm://` uri names one record for good.
- Dates keep the wording typed beside the parsed value; `dates.py` writes GEDCOM month names,
  `ABT`, and the wording as a phrase, and reads all three back.

## Access

- **Read is broad, write is narrow.** You read a person in any tree you can reach; you change a
  person only through their `owner_tree`, as its editor or owner. Delete is the home tree's owner
  only; another tree can unlink.
- **Link inside the trust boundary, copy across it.** A link is one record in two trees, offered
  only from a tree `open_to_linking`; a copy is a new record without media.
- **404, not 403**: a record you may not see is missing, so ids cannot be enumerated. Relatives
  you cannot reach come back as counts (`hidden_children`, `hidden_partner`).
- Search is confined to the reader's trees unless they are HMC's `admin` for hmtree; a match only
  on a JSON key is dropped.
- Roles per tree: viewer, editor, owner (`tree_access`). Administrator is HMC's `admin` level,
  for every tree. `archived` is presentation only.
- Rate limits per person on link requests, link and copy, tree create and import, AI reads,
  geocoding, chat images; `/api/client-error` per address.
- Erasure removes the leaving person's own data; trees others use transfer to an administrator;
  relatives' records stay; audit entries are anonymised.

## Identity and HMC

- The token (`Authorization: Bearer`, else the `hm_access` cookie) is verified locally; `sub` is
  the handle, the `apps` claim the level. No token 401, no hmtree entry 403; a second bounce to
  sign-in within seconds shows a message instead of looping.
- HMC's own token is accepted on `api/menu*` and `admin.backup` only; `X-HM-Actor` is logged and
  written to `change.actor`, never authority.
- The signed-out surface: `/api/version`, `/healthz`, the contract document, the translations,
  `/api/client-error`.
- Administration is `hm-menu/1` nodes: status, people and families (delete, merge, detach), tree
  access, the inbox (listed by name), translations, the log.

## Mounting

`HMTREE_BASE_PATH` is `/` or `/<name>`. One `web/dist` serves both: the build is base-relative, and
`index.html` and `sw.js` carry `/__HMTREE_BASE__`, filled per request; `web/src/base.ts` reads it
from the `hm-base` meta.

The mount is also the install's name (`mount.NAME`, `NAME` in `base.ts`): the contract's `app`, the
token's `apps` entry, `hm://` uris, the canvas layout, storage and cache names. A second install at
`/hmtree2` shares nothing with the first. Metric names and export formats keep the product's name.

## Interfaces

- Contract level in `backend/main.py`. Declares `settings`, `menu`, `admin.backup`, `ingest`
  (photo, recording or video, `into` a person only, `into_only`), `search`, `resolve`, `views`,
  `sync` with `stage`, `help`, `observability`, the AI purposes.
- Kinds: `person`, `union`, `tree`, `place` (`hm://hmtree/<kind>/<id>`). Nothing is removed
  through routing.
- `views`: people with relatives as uris and the card's actions; trees as Tools, Trees; layouts
  `custom:hmtree.canvas`, map, timeline.
- `sync`: `person` and `tree` carried whole, with the canvas, map, timeline, card, portrait
  (required), other media (optional) and GEDCOM exports as resources. Every action takes
  `Idempotency-Key` and `If-Match` and answers `ETag`; a non-JSON body is 415. The browser sends a 412
  again over the revision it names, at most three times: the latest change wins. Actions that name
  another item (`attach_*`, `detach`, `place`, `links`, the union's `edit`) call the same `tools`
  functions as the web. Staged files attach all or none.
- `/metrics` for private callers or `HMTREE_METRICS_TOKEN`; names declared once in dotted
  OpenTelemetry form and rendered with underscores.

## Quality rules

- One mutation layer and one authorisation module: a second write path skips the audit log and
  webhooks; an inlined check drifts.
- No real family data in the repository, an image, a fixture or a screenshot.
- No code from Gramps or Gramps Web (GPL/AGPL); reimplement from observable behaviour.
- The card is a name and two dates.
- A download filename goes out as an ASCII `filename` plus an RFC 6266 `filename*`.
- An exporter and an importer are two field lists; a round trip test holds them together.
- On a canvas, framing everything at once is a memory decision: a result set that cannot be
  framed above a minimum zoom is walked one match at a time.
- Translations are `backend/i18n/<code>.json`, `en.json` the key list; a field's description is
  one short sentence.
