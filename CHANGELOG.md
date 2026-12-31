# Changelog

One section per release, newest first; majors 3 and earlier are in the `the archive` repo. A line
starting **Operator:** is something an installation has to do on upgrade.

## Native forms (4.10.3)

- Show person, tree and relationship form fields and help in the household language.

## Documentation (4.10.2)

- Explain GEDCOM import, manual entry, older HMTree exports and AI-assisted imports from scans.

## An English example family (4.10.1)

- The README illustrates the tree with a fictional English GEDCOM fixture.

## Linux ARM images (4.10.0)

- Release tags include native amd64 and arm64 images for the HMC App Store.

## What others can do (4.09.6)

- `CONTRIBUTING.md` says what anyone can do with the project and how a change gets in.

## Neutral documentation (4.09.5)

- The documentation says in neutral words what the app is and does.

## The AI declaration (4.09.4)

- `AI-DECLARATION.md` says what a human does and what AI does: requirements, development, testing.
- The notices name the city list, the country names, the map and `cryptography`, and the image carries them.
- About names GeoNames and Unicode CLDR.

## Documents for a first-time reader (4.09.3)

- The README shows a picture and has a Limits section; it tells how to install from HMC's App Store.
- The security note asks for a private report on GitHub and names the newest release as supported.
- House server names and addresses are out of the docs, comments and tests.

## A place from the list counts (4.09.2)

- Check the data counts a place chosen from the list; before, only one typed as text.

## No families of one left behind (4.09.1)

- Two parents entered one by one and then as a couple: their child is in the couple's family.
- A family of one that has lost its last child is removed. One with a marriage or a date stays.

## Families show their children (4.09.0)

- A family's page in the phone app names the family and lists its children.
- Help in the phone app describes the app, not the web page.
- Pages opened inside the phone app no longer ask to keep the tree on the device.
- The phone app shows the labels in German for a German household.

## Check the data has an address (4.08.1)

- The phone app opens Check the data directly.

## The household's bars (4.08.0)

- The header is the same as in the other apps: the way home, HMTree, and one line under it that says what stands here.
- Tree, Map and Timeline are words, at the bottom on a phone. The drawing goes behind them.
- Search counts under the name; a tap there, or Enter, goes to the next match, in a circle.
- The options show living people only, and take photos or dates off the cards. Text size moved there.
- Tools hold Add a person, Import, Check the data, Trees and AI support. The two round buttons over the tree are gone.
- With no connection the line under the name says so, and a tap tries again. The light in the corner is gone.

## Family days on the home screen and the TV (4.07.0)

- A widget card for HMC: birthdays and wedding anniversaries of the next two weeks.

## The latest change wins (4.06.1)

- A change made offline over an older copy is sent without asking; the last to arrive wins.
- Only the fields you changed are replaced; somebody else's other fields stay.

## A second install under its own name (4.06.0)

- HMTree installed twice on one HMC keeps the two apart: links, offline copies and storage.
- Each install shows its own name in the page title and on the home screen.
- Contract 2.23, vendored hmkit 7.39.0.

## The assistant through HMC's gateway (4.05.0)

- The assistant and the chart photo reader call HMC's AI gateway; the app holds no provider key.
- HMC picks the model and tries the next one when an answer is unusable.
- The assistant's tools are described in its prompt and it answers one JSON object.
- Contract 2.20, vendored hmkit 7.29.0.

## A chart photo read by Claude or Gemini (4.04.0)

- The chart photo reader takes an Anthropic or Google model.
- The Claude and Gemini keys are the household's, held by HMC.
- Contract 2.15, vendored hmkit 7.21.0.

## Documentation in the shared structure (4.03.3)

- README, user, architecture, operations, development and agent files written from the code.
- Engineering notes, requirements, access model, offline matrix and folder notes moved to `the archive`.
- The Gramps and icon licensing conclusions are in `THIRD-PARTY.md`.

## Finished plans retired (4.03.2)

- Finished plans moved to the `the archive` repo; routing lines no longer cite them.

## One-off check scripts removed (4.03.1)

- Nine `tools/` peek, shot and verify scripts nothing calls are gone.

## App settings in the account menu (4.03.0)

- Account menu gains App settings for hmtree's admins, to `/_hmc/registry/hmtree`.
- `tools/verify_bar.py` expects the five items for its admin sign-in.
## The account menu, the wrench and the About sheet (4.02.0)

Operator, 2026-12-07 (hmkit 7.03.0, `blocks/ui.md` "Behind the account button" and "Tools go
behind the wrench"; HMC `docs/app-menu-plan.md`). Why: every app had grown its own mix behind the
account button, and tools were scattered across the bar, the canvas and the settings sheet.

- The account button holds exactly **Account, About, Reload, Sign out**. Settings is now **Account**
  (hmbi had both "Account" and "Settings" and two entries for one idea read as one); its first line
  links to HMC's account for name, passkeys and passphrase.
- **About** is new: the app name, the running version (read `no-store` from `/api/version`),
  installed or in a browser, then the Help content. The "?" button in the bar is gone.
- A **wrench** dropdown right of the search field holds **Text size** (the "Aa" overlay button is
  gone; the row shows the step) and **Trees**. The Trees fold (rename, archive, export, invite,
  sizes) left the account sheet for a sheet of its own opened from there.
- The round buttons at the top right of the canvas start one cell higher.
- Declares contract **2.2**: the `status` menu node carries `place: "status"` and the `log` node
  `place: "observability"`, so HMC files them in its Status and Observability sections.
- Vendors hmkit 7.03.0 at 7dd3699 and adopts the shared icon set (`web/src/vendor/icons.js`, the
  `tools` glyph for the wrench only).
- Strings that pointed at Settings now say Account or Tools → Trees (en, de, ru, hy).

## Light and dark only, labels in sentence case (4.01.0)

Operator, 2026-12-06 (hmkit 7.01.0): Tron is dropped to concentrate on a proper light and dark,
after a UI-slop audit that also removed small-caps labels from the kit.

- `styles/tron.css` and the app's tron colour block are gone; `theme` offers auto, light, dark.
- A held `tron` is auto, so the device decides.
- Field labels, fold titles, `.eg`, alignment heads and role pills lose uppercase and letter-spacing.

## Contract 2.0 (4.00.0)

hmkit 7.00.0 (HMC#527, hmkit docs/contract-2.0-plan.md step 2): HMC speaks one contract major,
and 2.0 removes the one-time `app/import` that carried the old settings table to HMC.

- Declares contract 2.0; vendors hmkit 7.00.0 at 145e7ec.
- The hand-over of the old `app_setting` keys to HMC is gone, with its retry hook.
- The old table is no longer read; the sync counters still move to `app_meta`.
- Runs only against an HMC on 2.0: a 1.x HMC refuses it at enrol.
