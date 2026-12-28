/* hmkit — the icon set.
 *
 * VENDOR THIS BYTE-IDENTICAL. It is registered in design/vendored.map and
 * checked by tools/design-check; editing a vendored copy is the drift that
 * check exists to make loud.
 *
 * Why a shipped asset and not only a table of names: `blocks/ui.md` has held a
 * glyph VOCABULARY since 2026-08-23 — the same concept gets the same glyph in
 * every app — and it was still only a list of Material Symbols names. So each
 * app went and drew its own, and two of them drew the same concept two ways:
 * hmtree's "needs review" was a shield while hmtrip's was a warning triangle.
 * A name in a table is a promise; a path in a file is a guarantee.
 *
 * THE RULES THIS FILE ENCODES
 *
 * - **Concept names, not picture names.** `random`, not `dice`; `account`, not
 *   `person-circle`. The name says what the control DOES, so an app that later
 *   draws it differently still calls it the same thing, and a reader grepping
 *   for a behaviour finds it.
 * - **`currentColor`, always.** Never a fill from the palette: an icon inherits
 *   its button's colour, so it is correct in both themes and in every state
 *   without a second rule. A glyph with a hard-coded colour is the same bug as
 *   a `color` set against an inherited background.
 * - **24×24 viewBox, drawn to fill it.** Rendered at 20px inside a 44px tap
 *   target (`blocks/ui.md`, "The cell"). A glyph drawn small inside a big box
 *   looks broken beside one that is not.
 * - **Filled, in the Material Symbols idiom** (Apache-2.0 — the shapes people
 *   have already learnt). Outline strokes are a second visual language; hmtree
 *   uses them today and that is the alignment item, not a licence to mix.
 * - **Never a company's mark.** The PDF glyph is a page with PDF written on it,
 *   not Adobe's swash A: a trademark, and at 18px a red squiggle.
 *
 * A concept this set lacks: add the row here, do not draw it locally.
 */

export const ICONS = {
  /* ---- views ---------------------------------------------------------- */

  // random: a die. Five pips, because five is instantly a die and three is a
  // domino. The pips are holes in the face, not dots on top of it, so it stays
  // legible when the button is filled with an accent.
  // THE PIPS ARE HOLES, not white dots. A white fill is only correct on a
  // light background: on a dark button, or an accent-filled one, it paints
  // five white spots on the glyph. `fill-rule: evenodd` on one path with the
  // circles as subpaths punches through to whatever is actually behind, in
  // any theme and any button state. Same for the robot's eyes below.
  random: '<path fill-rule="evenodd" d="M7 3h10a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V7a4 4 0 0 1 4-4zM6.4 8a1.6 1.6 0 1 0 3.2 0a1.6 1.6 0 1 0 -3.2 0zM14.4 8a1.6 1.6 0 1 0 3.2 0a1.6 1.6 0 1 0 -3.2 0zM10.4 12a1.6 1.6 0 1 0 3.2 0a1.6 1.6 0 1 0 -3.2 0zM6.4 16a1.6 1.6 0 1 0 3.2 0a1.6 1.6 0 1 0 -3.2 0zM14.4 16a1.6 1.6 0 1 0 3.2 0a1.6 1.6 0 1 0 -3.2 0z"/>',

  // feed: ONE post - a picture with two lines of text under it - not a stack
  // of bars. Three bars at 20px is a hamburger and reads as "menu"; that was
  // the first attempt here and it was caught by looking at the render, which is
  // the same mistake hmtree made and caught the same way. A block plus two
  // unequal lines is the shape of a post, and a post is what a feed is made of.
  feed: '<rect x="3" y="3" width="18" height="10" rx="2.2"/>' +
    '<rect x="3" y="15.5" width="18" height="2.6" rx="1.3"/>' +
    '<rect x="3" y="19.4" width="11" height="2.6" rx="1.3"/>',

  // timeline: an axis with lifespans hanging off it - a Gantt, which is what
  // such a view actually draws. Same reasoning as `feed`: without the axis this
  // is three staggered lines, i.e. a hamburger again.
  timeline: '<rect x="3" y="3" width="2" height="18" rx="1"/>' +
    '<rect x="7" y="5" width="11" height="3" rx="1.5"/>' +
    '<rect x="10" y="10.5" width="11" height="3" rx="1.5"/>' +
    '<rect x="7" y="16" width="7" height="3" rx="1.5"/>',

  // map / where things are: a circle, the equator, one meridian. Anything more
  // at 20px is mud.
  // A RING, not a filled disc. The first version was Material's solid
  // `public`, and rendered at 24px it read as a bold letter O - the
  // meridian and the land masses merged into one blob. Three separate
  // strokes, each punched with evenodd, is what makes it a globe.
  map: '<path fill-rule="evenodd" d="M2.4000000000000004 12a9.6 9.6 0 1 0 19.2 0a9.6 9.6 0 1 0 -19.2 0zM4.4 12a7.6 7.6 0 1 0 15.2 0a7.6 7.6 0 1 0 -15.2 0zM2.6 11h18.8v2H2.6zM7.4 12a4.6 9.6 0 1 0 9.2 0a4.6 9.6 0 1 0 -9.2 0zM9.4 12a2.6 7.6 0 1 0 5.2 0a2.6 7.6 0 1 0 -5.2 0z"/>',

  /* ---- actions -------------------------------------------------------- */

  // upload: an arrow OUT of a tray. The tray is what separates it from a plain
  // "up" chevron, which reads as "scroll to top".
  upload: '<path d="M12 3 6.5 8.5 7.9 9.9l3.1-3.1V16h2V6.8l3.1 3.1 1.4-1.4z"/>' +
    '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2h-2v2H6v-2z"/>',

  // download / it comes to you: the same arrow, reversed. The pair has to be
  // mirror images or the two are told apart by memory rather than by shape.
  download: '<path d="M13 3h-2v9.2L7.9 9.1 6.5 10.5 12 16l5.5-5.5-1.4-1.4-3.1 3.1z"/>' +
    '<path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2h-2v2H6v-2z"/>',

  // ai: a robot head. Antenna, a rounded face, two eyes. The antenna is
  // load-bearing - without it a rounded square with two dots is a game
  // controller or a toaster.
  ai: '<rect x="11.1" y="2" width="1.8" height="4" rx=".9"/>' +
    '<circle cx="12" cy="2.2" r="1.7"/>' +
    '<path fill-rule="evenodd" d="M6 5.5h12a2.5 2.5 0 0 1 2.5 2.5v9a2.5 2.5 0 0 1-2.5 2.5h-3l-3 3-3-3H6A2.5 2.5 0 0 1 3.5 17V8A2.5 2.5 0 0 1 6 5.5zM7.3 11.5a1.7 1.7 0 1 0 3.4 0a1.7 1.7 0 1 0 -3.4 0zM13.3 11.5a1.7 1.7 0 1 0 3.4 0a1.7 1.7 0 1 0 -3.4 0z"/>',

  // add
  add: '<path d="M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z"/>',

  // search
  search: '<path d="M10.5 3a7.5 7.5 0 1 0 4.55 13.46l4.24 4.25 1.42-1.42-4.25-4.24A7.5 7.5 0 0 0 10.5 3zm0 2a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11z"/>',

  // delete: a bin. Not an ✕ - an ✕ is "close" everywhere else in the app, and
  // two concepts on one glyph is how a delete gets pressed by accident.
  del: '<path d="M9 2h6l1 2h4v2H4V4h4zM6 7h12l-.9 13.1A2 2 0 0 1 15.1 22H8.9a2 2 0 0 1-2-1.9zm4 3v8h1.5v-8zm4 0v8H15.5v-8z"/>',

  // close
  close: '<path d="M18.3 5.7 12 12l6.3 6.3-1.4 1.4L10.6 13.4 4.3 19.7 2.9 18.3 9.2 12 2.9 5.7l1.4-1.4L10.6 10.6l6.3-6.3z" transform="translate(1.4 0)"/>',

  // hidden / hide: an eye with a stroke through it.
  hide: '<path d="M2.8 3.5 21.2 21.9l-1.4 1.4-3-3A11 11 0 0 1 12 21c-5 0-9.3-3.1-11-7.5a12 12 0 0 1 4-5.3L1.4 4.9zm4.7 5.6a10 10 0 0 0-3.1 4.4A9.2 9.2 0 0 0 12 19c1.1 0 2.2-.2 3.2-.6l-1.8-1.8a4 4 0 0 1-5-5zM12 6c5 0 9.3 3.1 11 7.5a12 12 0 0 1-3.2 4.6l-1.5-1.5a10 10 0 0 0 2.4-3.1A9.2 9.2 0 0 0 12 8c-.6 0-1.2.1-1.8.2L8.6 6.6C9.7 6.2 10.8 6 12 6z"/>',

  // visible / unhide
  show: '<path d="M12 5c-5 0-9.3 3.1-11 7.5C2.7 16.9 7 20 12 20s9.3-3.1 11-7.5C21.3 8.1 17 5 12 5zm0 13a9.2 9.2 0 0 1-8.3-5.5A9.2 9.2 0 0 1 12 7a9.2 9.2 0 0 1 8.3 5.5A9.2 9.2 0 0 1 12 18zm0-9a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z"/>',

  /* ---- account and administration -------------------------------------- */

  // account: head and shoulders. The one glyph that must never be an avatar
  // photo in the vocabulary - a photo is a person, this is "your account".
  account: '<path d="M12 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10zm0 2c-4.4 0-8 2.5-8 5.5V22h16v-2.5c0-3-3.6-5.5-8-5.5z"/>',

  // people: two heads and shoulders. Everybody the household's photographs
  // show (hmfoto's People menu, docs/faces-plan.md in hmedia), so never
  // `account`, which is one sign-in. Material Icons `people`.
  people: '<path d="M16 11c1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3 1.34 3 3 3zm-8 0c1.66 0 3-1.34 3-3S9.66 5 8 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z"/>',

  // deal: a price tag with a percent sign cut out of it. A sale somebody might
  // take (hmtrip's Deals page, hmtrip#128), so not `favorite` and not a coin:
  // the % says "cheaper than usual", which is the whole concept. Material Icons
  // `local_offer`, the % added as evenodd holes so it stays one colour.
  deal: '<path fill-rule="evenodd" d="M21.41 11.58l-9-9C12.05 2.22 11.55 2 11 2H4c-1.1 0-2 .9-2 2v7c0 .55.22 1.05.59 1.42l9 9c.36.36.86.58 1.41.58.55 0 1.05-.22 1.41-.59l7-7c.37-.36.59-.86.59-1.41 0-.55-.23-1.06-.59-1.42zM5.5 7C4.67 7 4 6.33 4 5.5S4.67 4 5.5 4 7 4.67 7 5.5 6.33 7 5.5 7zM9.1 10.5a1.4 1.4 0 1 0 2.8 0a1.4 1.4 0 1 0 -2.8 0zM14.1 15.5a1.4 1.4 0 1 0 2.8 0a1.4 1.4 0 1 0 -2.8 0zM9.7 15.3l5.6-5.6 1 1-5.6 5.6z"/>',

  // logout: a door with an arrow leaving it. The arrow points OUT of the door,
  // and `login` is the same drawing with the arrow reversed.
  logout: '<path d="M5 3h7v2H6v14h6v2H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/>' +
    '<path d="m16.5 7.5-1.4 1.4 2.1 2.1H9v2h8.2l-2.1 2.1 1.4 1.4L21 12z"/>',

  // key: reset somebody's passphrase. A key, not a padlock - a padlock is
  // "this is locked", which is a state, and this is an action performed on
  // somebody else's credential.
  key: '<path fill-rule="evenodd" d="M14.5 3a6.5 6.5 0 0 0-6.2 8.5L2 17.8V22h4.2v-2.2h2.2v-2.2h2.2l1.9-1.9A6.5 6.5 0 1 0 14.5 3zm2.2 3.1a1.9 1.9 0 1 1 0 3.8 1.9 1.9 0 0 1 0-3.8z"/>',

  // block: an account that may not sign in. The circle-with-a-bar is the
  // learnt "not allowed" shape; a crossed-out person reads as "delete this
  // person", which is the button next to it.
  block: '<path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2c1.8 0 3.5.6 4.9 1.7L5.7 16.9A8 8 0 0 1 12 4zm0 16c-1.8 0-3.5-.6-4.9-1.7L18.3 7.1A8 8 0 0 1 12 20z"/>',

  // administration: sliders. NOT a shield and NOT a cog - a shield says
  // "security" and a cog says "settings", and administration is neither: it is
  // the place where the instance's levers are.
  admin: '<path d="M3 6h9.2a3.5 3.5 0 0 1 6.6 0H21v2h-2.2a3.5 3.5 0 0 1-6.6 0H3zm0 10h2.2a3.5 3.5 0 0 1 6.6 0H21v2h-9.2a3.5 3.5 0 0 1-6.6 0H3z"/>',

  // settings: a cog.
  settings: '<path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zm0 6a2 2 0 1 1 0-4 2 2 0 0 1 0 4z"/>' +
    '<path d="m19.4 13-.1-1 .1-1 2-1.5-2-3.5-2.4 1a7.6 7.6 0 0 0-1.7-1l-.4-2.5h-4l-.4 2.5c-.6.2-1.2.6-1.7 1l-2.4-1-2 3.5L4.7 11l-.1 1 .1 1-2 1.5 2 3.5 2.4-1c.5.4 1.1.8 1.7 1l.4 2.5h4l.4-2.5c.6-.2 1.2-.6 1.7-1l2.4 1 2-3.5z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>',

  // more: the overflow menu, three dots. Vertical, because horizontal is a
  // "loading" pattern in too many other places.
  more: '<circle cx="12" cy="5" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="12" cy="19" r="2"/>',

  /* ---- state ----------------------------------------------------------- */

  // something needs you (usually with a count beside it)
  warning: '<path d="M12 2 1 21h22zm0 5 7.5 12.9h-15zM11 10h2v5h-2zm0 6.5h2v2h-2z"/>',

  // put it away, reversibly
  archive: '<path d="M3 3h18v4H3zm1 6h16v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zm5 3v2h6v-2z"/>',

  // bring it back: the SAME box with the arrow OUT. Two controls that differ
  // only in tint are one control, which is why this is a different shape.
  unarchive: '<path d="M3 3h18v4H3zm1 6h16v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zm8 2-4 4h2.5v3h3v-3H16z"/>',

  // MAKE a thing, as distinct from `add` (put an existing thing in) and
  // `upload` (send a file). hmeme needed all three in one row - upload a
  // meme, and compose one - and `add` beside `upload` reads as the same
  // control twice: both mean "a meme goes in", and the difference is that one
  // of them did not exist until you drew it.
  //
  // A BRUSH, not a pencil (changed 2026-08-31 on the operator's word). A
  // pencil is the glyph for EDITING something that exists - it is what every
  // list uses beside a row - so on a control that makes a new thing it points
  // at the wrong half of the meaning. A brush is unambiguously composition,
  // and neither is confusable with an arrow or a plus.
  // A REFERENCE somebody consults, as distinct from `feed` (what is new) and
  // `search` (the act of looking). An open book: hmeme's Memology is a
  // curated wiki of the memes worth remembering, and neither a magnifying
  // glass nor a list says "this is the reference copy".
  wiki: '<path d="M12 6.2C10.3 4.8 8.1 4.2 5.6 4.2c-.9 0-1.8.1-2.6.3v13.9c.8-.2 1.7-.3 2.6-.3 2.5 0 4.7.6 6.4 2 1.7-1.4 3.9-2 6.4-2 .9 0 1.8.1 2.6.3V4.5c-.8-.2-1.7-.3-2.6-.3-2.5 0-4.7.6-6.4 2zm-.9 12.1c-1.5-.9-3.4-1.3-5.5-1.3-.4 0-.8 0-1.2.1V5.9c.4 0 .8-.1 1.2-.1 2.3 0 4.1.5 5.5 1.5zm1.8 0V7.3c1.4-1 3.2-1.5 5.5-1.5.4 0 .8 0 1.2.1v11.2c-.4 0-.8-.1-1.2-.1-2.1 0-4 .4-5.5 1.3z"/>',

  create: '<path d="M17.8 2.6a2 2 0 0 1 3.1 2.5l-5.4 7.4a4 4 0 0 0-1.6-1.6zM12.6 12a2.6 2.6 0 0 1 1.2 3.5c-.9 1.9-3.4 2.9-6.6 2.9-1 0-1.8.5-2.3 1.3-.3.5-1 .6-1.4.2-.4-.4-.4-1 0-1.4.6-.6 1-1.3 1.1-2.3.3-2.9 1.6-5 3.6-5.6a2.6 2.6 0 0 1 2.6.7z"/>',

  // edit: a pencil, for CORRECTING something that already exists.
  //
  // Deliberately not `create`, which is also a pencil-ish mark in this set and
  // means "make a new one" (hmeme's meme editor). One glyph carrying both
  // meanings is how a control gets pressed by accident - the same argument
  // that keeps `del` a bin rather than an ✕. A pencil over a LINE, so the two
  // read apart at 20px: this one writes on something.
  edit: '<path d="M3 17.2V21h3.8L17.9 9.9l-3.8-3.8zM20.7 7.1a1 1 0 0 0 0-1.4l-2.4-2.4a1 1 0 0 0-1.4 0l-1.8 1.8 3.8 3.8z"/>',

  // favourite: somebody thought this one was good.
  //
  // A heart, because that is what a reaction is in every chat app the family
  // already uses - hmeme's hearts arrive from Telegram reactions, so a star
  // here would be a second vocabulary for the thing they just pressed. It is
  // a TOGGLE, so it must read differently in its two states: drawn filled for
  // on, and the app draws it at reduced opacity with a hairline for off
  // (`blocks/ui.md`, "a toggle shows which way it points").
  favorite: '<path d="M12 21.1 10.6 19.8C5.4 15.1 2 12 2 8.2 2 5.1 4.4 2.7 7.5 2.7c1.7 0 3.4.8 4.5 2.1 1.1-1.3 2.8-2.1 4.5-2.1C19.6 2.7 22 5.1 22 8.2c0 3.8-3.4 6.9-8.6 11.6z"/>',

  // play: this meme is a VIDEO.
  //
  // A triangle in a circle rather than a bare triangle: it sits over a
  // thumbnail, where a bare triangle is a shape in the picture and a disc is a
  // control on top of one. hmeme draws it on a video's poster in the grid,
  // which is how a clip is told from a still before you tap it.
  play: '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1.8 14.5v-9l7 4.5z"/>',

  // select: TURN CHOOSING ON, over what is already on the screen.
  //
  // A radio target, on the operator's call, because the control that opened
  // hmedia's multi-select was drawing `add` - a plus - and a plus on a screen
  // full of items reads as "put another one in", which is the opposite of
  // what it does. A ring with a dot is the shape people have learnt for
  // "choose", and it is the same shape the cards then wear.
  //
  // Deliberately NOT a tick: a tick is the RESULT of choosing, and it is
  // `check` below. Two concepts, two glyphs (`blocks/ui.md`).
  select: '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zm0 3.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9z"/>',

  // headings: GROUP WHAT IS ON THE SCREEN UNDER HEADINGS (by day, by month).
  //
  // Two short heading bars, each over a row of tiles: the result the control
  // produces, drawn at the size of the heart and the select ring beside it.
  // It was a WORD on hmedia's timeline ("day", "month"), on the argument that
  // nobody has learnt a shape for it; HMfoto's bar became four equal icons
  // (hmedia#217, hmobile#151) and a word among three glyphs is the one control
  // that reads as a different kind of thing. The current choice still goes in
  // the accessible name and the title. Not `timeline`, which is lifespans on
  // an axis and a VIEW; this changes how a view is laid out.
  headings: '<path d="M3 3h10v2.5H3zm0 4h5v4H3zm6.5 0h5v4h-5zM16 7h5v4h-5zM3 13h10v2.5H3zm0 4.5h5v4H3zm6.5 0h5v4h-5zm6.5 0h5v4h-5z"/>',

  // check: THIS IS TRUE OF THIS ITEM.
  //
  // A bare tick, for a one-bit fact a person sets by hand - hmedia's "my own
  // work" beside the heart. The box around it is the control's own, drawn by
  // the app, so the glyph does not carry a frame that would fight the button
  // it sits in.
  check: '<path d="M9.6 18.2 3.4 12l1.8-1.8 4.4 4.4L18.8 5.4l1.8 1.8z"/>',

  // art: this item is a picture of a work of art (a label, contract 1.48).
  //
  // hmart's own mark, the tilted triangle, because hmart is what this label
  // replaced (hmedia 6.44.0): the people who used that app already know the
  // shape. Tilted and uneven on purpose, so it is never read as `play` or as
  // the `warning` triangle beside it.
  art: '<path d="M16.6 2 22 18.2 2 22z"/>',

  // food: this item is a dish or a recipe (a label, contract 1.48).
  //
  // hmfood's steaming bowl, without its chopsticks: at 20px they were two
  // hairlines that read as a scratch on the glyph. The steam is three bars,
  // not waves, for the same reason.
  food: '<path d="M2 11h20c0 3.7-2.4 6.8-6 8.1V20h1.5v2h-11v-2H8v-.9C4.4 17.8 2 14.7 2 11z"/>' +
        '<rect x="6.6" y="3" width="1.8" height="6" rx=".9"/>' +
        '<rect x="11.1" y="2" width="1.8" height="7" rx=".9"/>' +
        '<rect x="15.6" y="3" width="1.8" height="6" rx=".9"/>',

  // info: EVERYTHING ELSE ABOUT THIS ONE.
  //
  // The learnt "i" in a ring, and a ring rather than a disc so it sits beside
  // the heart on a card bar at the same weight. hmedia draws it on each card's
  // bottom bar (hmedia#116): the picture no longer opens its details on a tap,
  // because a tap on a clip now plays it, so the details needed a control of
  // their own. Not `more`: three dots mean "other actions", and this opens a
  // page of facts, not a menu.
  info: '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zm0 2.2a1.3 1.3 0 1 0 0 2.6 1.3 1.3 0 0 0 0-2.6zM11 10.5h2V17h-2z"/>',

  // share: HAND THIS ONE TO SOMETHING ELSE.
  //
  // Material's three joined nodes, not iOS's box with an arrow: that one is
  // `upload` here (an arrow out of a tray), and two controls on one card bar
  // must not differ only by memory. hmedia draws it between the heart and the
  // details (hmedia#131); it opens the OS share sheet, or HMC's send table
  // (blocks/mobile.md, "Sharing a file from a page").
  share: '<path d="M18 16.1c-.8 0-1.4.3-2 .8l-7.1-4.2c.1-.2.1-.5.1-.7s0-.5-.1-.7l7-4.1c.5.5 1.2.8 2.1.8 1.7 0 3-1.3 3-3s-1.3-3-3-3-3 1.3-3 3c0 .2 0 .5.1.7L8 9.8C7.5 9.3 6.8 9 6 9c-1.7 0-3 1.3-3 3s1.3 3 3 3c.8 0 1.5-.3 2-.8l7.1 4.2c-.1.2-.1.4-.1.6 0 1.6 1.3 2.9 2.9 2.9s2.9-1.3 2.9-2.9-1.3-2.9-2.9-2.9z"/>',
  // tools: THE TOOLS FOR WHAT IS ON THE SCREEN, behind one button.
  //
  // A wrench, Material's `build`. It opens a dropdown right of the search
  // field with everything that acts on or narrows the shown content: describe,
  // remove dust, favourites and other filters, grouping, order, select
  // (design/webapp.md, "The app's own menu, and the wrench"). Not `settings`:
  // the cog is settings, and an app's settings live in HMC, not behind a cog
  // in the app. Not `more`: three dots are other actions on one item.
  tools: '<path d="M22.7 19l-9.1-9.1c.9-2.3.4-5-1.5-6.9-2-2-5-2.4-7.4-1.3L9 6 6 9 1.6 4.7C.4 7.1.9 10.1 2.9 12.1c1.9 1.9 4.6 2.4 6.9 1.5l9.1 9.1c.4.4 1 .4 1.4 0l2.3-2.3c.5-.4.5-1.1.1-1.4z"/>',

  // options: HOW THE CONTENT IS SHOWN, behind one button (design/maui.md, P3).
  //
  // Three bars that shorten: narrow it down, put it in order. Not `settings`
  // (a cog, kept for good) and not `tools` (a wrench, which changes things).
  options: '<path d="M3 6h18v2.4H3zM6.5 11h11v2.4h-11zM10 16h4v2.4h-4z"/>',

  // back: to where the person was, in the place of the mark (design/maui.md, P1).
  // A bare chevron: an arrow with a shaft is `logout`'s and `download`'s.
  back: '<path d="M15.5 3.5 7 12l8.5 8.5 1.9-1.9L10.800 12l6.600-6.600z"/>',

  // fit: the whole of it on the screen. Four corners of a frame; for a map, a
  // tree or a trip. Not `search`: a magnifier is finding, never zoom.
  fit: '<path d="M3 3h7v2.4H5.4V10H3zM14 3h7v7h-2.4V5.4H14zM3 14h2.4v4.6H10V21H3zM18.6 14H21v7h-7v-2.4h4.6z"/>',

  // calendar: a calendar, or a file for one. Not `timeline`: that is a view.
  calendar: '<path d="M7 2v2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2V2h-2v2H9V2zM5 9h14v11H5z"/>',
};

/* Build one `<svg>` as a string.
 *
 * `aria-hidden` on the glyph and the NAME ON THE BUTTON: a screen reader does
 * not read a row of pictures left to right, and an icon-only control that says
 * nothing is not a shorter label, it is no label. See `blocks/ui.md`.
 */
export function icon(name, { size = 20, cls = '' } = {}) {
  const body = ICONS[name];
  if (!body) return '';
  return `<svg class="ic ${cls}" viewBox="0 0 24 24" width="${size}" height="${size}"` +
    ` fill="currentColor" aria-hidden="true" focusable="false">${body}</svg>`;
}

export function has(name) {
  return Object.prototype.hasOwnProperty.call(ICONS, name);
}
