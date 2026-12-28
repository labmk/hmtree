# Contributing

## What you can do

- **Use it**: run, change, share and sell it under the [MIT licence](LICENSE). Keep the licence text with it.
- **Report a problem or ask for a feature**: open an issue. Remove names, addresses and keys from logs first.
- **Send a change**: fork the repository and open a pull request. For a larger change open an issue first.
- **Report a security problem**: privately, as [SECURITY.md](SECURITY.md) describes, never in an issue.

Only the maintainers merge. The checks of a first pull request start after a maintainer allows them; a pull
request is merged when they are green and the change fits the project, or closed with the reason. What you
send is published under the same licence.

## Translations — the easiest way in, and the most useful

Every string in the interface comes from a JSON file. Adding a language does
not require a build, a rebuild, or touching any code.

1. Fetch the template: `GET /api/i18n/template.json`, or copy
   `backend/i18n/en.json`, which is the canonical key list.
2. Save it as `<code>.json` using the ISO 639-1 code (`de`, `pl`, `ka`) and
   drop it into the deployment's `config/i18n/` directory (mounted at
   `/config`), or upload it through the translations node of hmtree's menu in
   HMC. It appears on the next request, no restart. Browser language detection matches on that code.
3. Set `_meta.label` to the language's own name — "Deutsch", not "German".
4. Translate the values under `"strings"`. Leave `"_source_en"` or delete it;
   the loader ignores it.

Rules:

* **Never invent keys.** A key not in the template is dead weight — nothing
  renders it. If a string is missing from the UI, that is a code change first.
* **Partial is fine.** Missing keys fall back to English, so ship what you have.
* **Keep placeholders and punctuation.** `«…»` versus `"…"` matters; so does a
  trailing ellipsis in a placeholder.
* To contribute the language back, open a PR adding it to
  `backend/i18n/`. Files in `config/i18n/` are for a deployment's own use
  and override bundled ones of the same code.
* A bundled language must carry every key: CI runs `tools/check_i18n.py`,
  which fails on a gap, an orphan or a lost placeholder.

## Code

* Every change moves `VERSION` by one position (`x.yy.z`: technology,
  feature, fix; the middle always two digits), resetting the ones below it.
  The image tag is that number without the dots: 2.08.4 ships as `:v2084`.
* Backend: Python 3.13, FastAPI, SQLite. No ORM — the queries are short and the
  schema is in one file.
* Frontend: React + TypeScript + Vite. React Flow for the canvas, ELK for
  layout. No component library.
* `backend/tools.py` is the **only** place that mutates the tree. The REST
  API, the chat assistant and (later) the MCP server all call it. If you add a
  write path, add it there — otherwise the audit trail and webhooks get two
  places to forget.
* `backend/access.py` is the **only** place that decides who may see or
  change what. Every endpoint calls it. Do not inline a permission check.

## The icon

`web/public/icon.svg` and every PNG beside it are **generated**. The source
is `tools/make_icon.py`; the path data in the SVG is machine-written and a
hand-edit will be lost on the next run.

```sh
pip install cairosvg pillow      # build-time only, not a runtime dependency
python3 tools/make_icon.py
```

The script refuses to emit an icon whose artwork reaches past the maskable crop
radius, so if it exits non-zero, move something inward rather than raising the
limit. Details: `docs/development.md`, "The icon".

## Things that will get a PR sent back

* **A new endpoint with no authorization check.** There is one helper; use it.
* **Normalising a partial date.** `1910` is a year, not 1 January 1910, and
  `ABT 1906` stays approximate. `backend/dates.py` holds the rules.
* **Real family data in a fixture, a screenshot or an issue.** Tests build
  their trees with `tools/make_test_tree.py` or use `seed/sample.ged`.
* **Putting contact details or media on the tree card.** The card is a name and
  two dates. Everything else belongs on the person page.
* **Copying code from Gramps, gramps.js or the Gramps Web API.** They are
  GPL/AGPL and this project is not a derivative of them — see
  `THIRD-PARTY.md`. Reimplement from observable behaviour instead.
