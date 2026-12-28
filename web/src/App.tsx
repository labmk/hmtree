/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ReactFlow, Background, MiniMap, useReactFlow, ReactFlowProvider,
  type Node, type Edge,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { api, primaryName, setOpenTree, Unauthorised, Offline, type Graph, type Person } from './api'
import { addMedia, begin as carryBegin, onOutbox, outbox, realId } from './carry'
import { CarryBar } from './components/Carry'
import { Confirm, Modal } from './components/Dialog'
import { computeLayout, cardBox } from './layout'
import { RoundedEdge, BondEdge } from './components/edges'
import { PersonNode, UnionNode } from './components/PersonNode'
import { PersonPanel } from './components/PersonPanel'
import { Chat } from './components/Chat'
import { MapView } from './components/MapView'
import { TimelineView } from './components/TimelineView'
import { AddPersonDialog } from './components/AddPerson'
import { RelativeDialog } from './components/RelativeDialog'
import { Settings } from './components/Settings'
import { StartNoTree, StartNoPeople } from './components/Start'
import { Bars, Menu, type Entry } from './components/Bars'
import { About } from './components/About'
import { TreesPanel } from './components/Trees'
import { Review } from './components/Review'
import { RadialMenu, personItems, type RadialAt } from './components/RadialMenu'
import { bloodline } from './bloodline'
import { note } from './crashwatch'
import { t, getLang, setLang, detectLang, loadLangList, type Lang } from './i18n'
import { BASE, NAME, migrateKey, ownController } from './base'

/* TWO SIZES, NOT FOUR (2026-08-24). The four grades were 1.14 / 1.3 / 1.48 /
   1.68 and the two in the middle were a tax on everybody: four states to render
   in every screenshot test, four to reason about, and nobody could tell 1.3
   from 1.48 in a list of names. What is left is the two ends — small enough to
   see a generation, large enough to read one.

   NEW KEY, on purpose. The stored step was 0..3 and is now 0..1, so a device
   holding a 2 or a 3 would be out of range; rather than clamp it, the key
   changes and everybody starts at the smallest and picks again once. That is
   the switch-over the operator asked for, and it costs one tap. */
const SCALES = [1.14, 1.68]
const FONT_KEY = NAME + ':fontStep2'
/* The key used to be `hmtree.fontStep2`. Every storage name carries the app's
   `<NAME>:` prefix now (hmkit contract/spec.md §2: one origin is shared with
   every mounted app), so the old one is copied across once and then dropped,
   rather than resetting everybody's card size. Built from parts because
   mount-check flags any quoted storage key without the prefix, migration
   reads included. */
migrateKey(localStorage, 'hmtree' + '.fontStep2', FONT_KEY)

/* What a card shows and who is drawn, kept per device like the text size: a phone and a desk screen want
   different answers from one account. */
const SHOW_KEY = NAME + ':show'
type Show = { living: boolean; photos: boolean; dates: boolean }
type View = 'tree' | 'map' | 'timeline'
const SHOW: Show = { living: false, photos: true, dates: true }

const nodeTypes = { person: PersonNode, union: UnionNode }
const edgeTypes = { rounded: RoundedEdge, bond: BondEdge }

/* The smallest zoom the opening view will use. 0.6 puts the 14px name on a
 * card at 8.4 CSS pixels, which is the point at which a Cyrillic name is still
 * a name rather than a texture; below that the fit is showing you the shape of
 * a family and none of its content. See fitTree. */
const FIT_MIN = 0.6

/* The floor for framing search matches together — and the fix for a crash.
 *
 * Framing every match at once meant zooming out until the furthest two fitted,
 * and in a 200-person tree the matches are usually at opposite ends of it.
 * Measured: «смб» matches three people 12,276px apart and framed them at
 * **zoom 0.023**, which mounted 166 of the 200 cards; «Анна» framed at 0.016
 * and mounted all 200. Then React Flow animated a 450ms transform over a layer
 * seventeen thousand pixels wide. iOS killed the web content process two
 * seconds later — no exception, no error boundary, just the app starting again
 * from cache, which is what the server log showed.
 *
 * So: if the matches cannot be shown together at a scale worth looking at,
 * they are not shown together. Go to the first one and let the stepper walk
 * the rest, which is what find-in-page has always done. The highlight stays on
 * all of them and the badge still says how many there are, so nothing is
 * hidden — the count was always the answer to "how many", and 24 unreadable
 * specks were never the answer to "which ones".
 *
 * 0.35 rather than FIT_MIN: a genuinely clustered set — a couple and their
 * children — is still worth framing, and that fits inside about 1,100px.
 */
const SEARCH_MIN = 0.35

/* The canvas zoom limits. Module-level because two things enforce them now:
 * the ReactFlow props, and the Safari gesture handler below, which drives the
 * viewport directly and would otherwise be able to zoom past them. */
const MIN_ZOOM = 0.15
const MAX_ZOOM = 2.5

/* WHERE THE DETAILS ARE A SIDE PANEL. Must match the `.sheet` breakpoint in
   styles.css: below it the sheet is a bottom sheet over the canvas, and there
   the ring stays the way in. */
const SIDE_SHEET = '(min-width:901px)'
const SHEET_W = 380
/* A click opens the details directly (#84) only with a MOUSE as well as the
   width. An iPad in landscape is wider than 901px, and a finger there still
   wants the ring: it is how a photo gets on a card in two taps. A desktop
   keeps the ring on right-click. */
const DESKTOP = `${SIDE_SHEET} and (hover:hover) and (pointer:fine)`

/* Trackpad pinch in Safari on macOS.
 *
 * Chromium and Gecko report a trackpad pinch as a `wheel` event with
 * `ctrlKey` set, which is what d3-zoom — and therefore React Flow's
 * `zoomOnPinch` — listens for. WebKit does not. On a Mac it reports the pinch
 * through its own `gesturestart`/`gesturechange`/`gestureend` events and sends
 * no usable wheel event at all, so there is nothing for React Flow to act on
 * and the canvas simply did not zoom. iOS was never affected: there the pinch
 * is two touch points, which React Flow handles itself.
 *
 * main.tsx cancels those same gesture events document-wide to stop Safari
 * zooming the page frame. That is still wanted everywhere else, and it does
 * not get in the way here — this listener sits on the canvas, so it runs
 * first on the way up, and preventDefault higher up does not un-run it.
 *
 * `maxTouchPoints` is the discriminator, not the user agent string. iPadOS
 * Safari fires gesture events too, and there they arrive ALONGSIDE the touch
 * events React Flow is already zooming from — acting on both would apply the
 * pinch twice.
 *
 * That test is made at EVENT time, and the listeners are attached
 * unconditionally, rather than feature-detecting `ongesturestart` on window up
 * front. Deliberate: `GestureEvent` is a macOS/iOS-only corner of WebKit — the
 * Linux WebKit build used for testing does not expose it at all — so a
 * load-time probe cannot be verified anywhere outside a real Mac, and if it
 * were ever wrong the fix would be silent dead code, which is the failure mode
 * that produced this bug in the first place. A listener for an event the
 * engine never sends costs nothing; a guess about which engines send it can be
 * wrong.
 */
function useSafariPinch(
  el: React.RefObject<HTMLDivElement | null>,
  getViewport: () => { x: number; y: number; zoom: number },
  setViewport: (v: { x: number; y: number; zoom: number }) => void,
) {
  useEffect(() => {
    const node = el.current
    if (!node) return

    // `scale` on a gesturechange is cumulative from the start of the gesture,
    // not a delta, so the zoom it applies to has to be the one we started at.
    let base = 1
    const stop = (e: Event) => { e.preventDefault(); e.stopPropagation() }
    // Touch present means React Flow is already handling this pinch itself.
    const theirs = () => navigator.maxTouchPoints > 0

    const onStart = (e: any) => {
      if (theirs()) return
      stop(e); base = getViewport().zoom
    }
    const onChange = (e: any) => {
      if (theirs()) return
      stop(e)
      const box = node.getBoundingClientRect()
      const px = e.clientX - box.left, py = e.clientY - box.top
      const vp = getViewport()
      const zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, base * e.scale))
      // Zoom about the pointer: the point of the graph under the cursor has to
      // stay under the cursor, or the tree slides away while you pinch and you
      // spend the whole time panning back.
      setViewport({
        x: px - ((px - vp.x) / vp.zoom) * zoom,
        y: py - ((py - vp.y) / vp.zoom) * zoom,
        zoom,
      })
    }

    const onEnd = (e: Event) => { if (!theirs()) stop(e) }
    node.addEventListener('gesturestart', onStart, { passive: false })
    node.addEventListener('gesturechange', onChange, { passive: false })
    node.addEventListener('gestureend', onEnd, { passive: false })
    return () => {
      node.removeEventListener('gesturestart', onStart)
      node.removeEventListener('gesturechange', onChange)
      node.removeEventListener('gestureend', onEnd)
    }
  }, [el, getViewport, setViewport])
}

/** No death recorded, and not older than anybody gets. */
function isLiving(p: Person) {
  return !p.death_y && !p.death_text && !(p.birth_y && new Date().getFullYear() - p.birth_y > 110)
}

function Tree({ graph, treeId, scale, selected, focus, matches, cursor, kin, broken,
                onSelect, onMenu, onSpread }: {
  graph: Graph; treeId: number
  /** Photo below the name instead of beside it — a card for a tall screen.
   *  It changes the card's DIMENSIONS, so it is an argument to the layout for
   *  the same reason `scale` is: elk reserves the space, CSS draws into it, and
   *  the two disagreeing means overlapping cards. */
  /** Hide the photograph entirely — the card is then just the name block. A
   *  third card size, so it threads exactly where the other two do. */
  /** Text-size step, as a multiplier. The card box scales with it, so a change
   *  is a fresh elk layout — it cannot be done in CSS alone. */
  scale: number
  selected: number | null
  matches: Set<number> | null; cursor: number
  /** Centre the canvas here WITHOUT opening the details panel — how the map
   *  hands a person over to the tree view. `selected` still does both. */
  focus: number | null
  /** Born into the family. Always computed — see the note at the call site. */
  kin: Set<number> | null
  /** In a marriage recorded as ended. */
  broken: Set<number> | null
  /** The tapped person AND where their card is on screen: the radial menu is
   *  placed against the card's rectangle, which only the DOM knows once zoom
   *  has been applied. */
  onSelect: (id: number, rect: DOMRect) => void
  /** Right-click on a card: the ring, on a desktop where a click opens the
   *  details directly and the ring would otherwise be unreachable. */
  onMenu: (id: number, rect: DOMRect) => void
  /** Called when the matches are too far apart to frame together, so the
   *  canvas steps to the first one instead. Only App owns the cursor. */
  onSpread: () => void
}) {
  const [nodes, setNodes] = useState<Node[]>([])
  const [edges, setEdges] = useState<Edge[]>([])
  const [laying, setLaying] = useState(true)
  const wrap = useRef<HTMLDivElement>(null)
  const { fitView, setCenter, getViewport, setViewport, zoomIn, zoomOut } = useReactFlow()

  // React Flow keeps its screen-reader strings in one overridable dictionary.
  // Left alone they are English regardless of the chosen language — invisible
  // on screen, but they are interface text and the rule is that all of it
  // translates. The library merges a partial over its defaults, so only the
  // entries that can surface here are listed.
  //
  // MUST be memoised: ReactFlow compares this prop BY REFERENCE and calls
  // setState when it changes, so a fresh object per render is a render loop.
  const aria = useMemo(() => ({
    'controls.ariaLabel': t('a11yControls'),
    'controls.zoomIn.ariaLabel': t('zoomIn'),
    'controls.zoomOut.ariaLabel': t('zoomOut'),
    'controls.fitView.ariaLabel': t('recenter'),
    'minimap.ariaLabel': t('a11yMinimap'),
    'node.a11yDescription.default': t('a11yNode'),
    'node.a11yDescription.keyboardDisabled': t('a11yNode'),
    'edge.a11yDescription.default': t('a11yEdge'),
  }), [getLang()])
  // Only fit on the FIRST layout of a given tree. Every save re-fetches the
  // graph, and re-fitting on each one threw away the pan/zoom the user had —
  // unusable once the tree is bigger than the screen.
  const fitted = useRef<number | null>(null)
  const { w: CARD_W, h: CARD_H } = cardBox(scale)
  // A size change moves every card, so the old viewport is meaningless: re-fit
  // once per change rather than restoring a framing that no longer applies.
  // Keyed on both: turning the cards through ninety degrees changes the
  // canvas as much as a text-size step does, so it must re-fit too.
  const rescaled = useRef(String(scale))

  useSafariPinch(wrap, getViewport, setViewport)

  /* The opening view: fit the HEIGHT, centre on the root.
   *
   * fitView fits the bounding box, which means the widest generation decides
   * the zoom. A family gets wider much faster than it gets deeper — at 200
   * people this tree is some fifty times wider than it is tall — so fitting
   * both dimensions opened it at 0.03 and every card was an illegible smear.
   * Height is the dimension with a natural limit: it is the number of
   * generations, and it grows by one per lifetime.
   *
   * Horizontally it centres on the topmost generation instead, because that
   * is the one place in a family tree everybody can navigate from. The rest
   * is a pan away, and the minimap shows where you are.
   *
   * FIT_MIN is the other half of the bargain. Fitting the height exactly is
   * only worth having if you can read the result, and past about six
   * generations you cannot: at 0.41 a 14px name renders at six pixels. Below
   * FIT_MIN the fit gives up on showing every generation and shows the top of
   * the tree at a legible size instead — deep trees open on their root and
   * you scroll down, which is how you would read them on paper anyway.
   */
  const fitTree = useCallback((ns?: Node[], duration = 300) => {
    const people = (ns || nodes).filter(n => n.type === 'person')
    if (!people.length) return
    const y0 = Math.min(...people.map(n => n.position.y))
    const y1 = Math.max(...people.map(n => n.position.y + CARD_H))
    // The root generation, not one root: several unconnected ancestors are
    // normal, and centring between them beats picking whichever sorted first.
    const top = people.filter(n => n.position.y <= y0 + 1)
    const rx = (Math.min(...top.map(n => n.position.x))
                + Math.max(...top.map(n => n.position.x + CARD_W))) / 2
    const box = wrap.current?.getBoundingClientRect()
    const vh = box?.height || 600
    // 1.06 keeps the top and bottom rows off the edge. The ceiling matters
    // more than it looks: a two-generation tree would otherwise open at 4x.
    const raw = vh / Math.max(1, (y1 - y0) * 1.06)
    const zoom = Math.min(1.1, Math.max(FIT_MIN, raw))
    // When the floor bites, the whole tree no longer fits, and centring on its
    // middle would push the root off the top — the one thing this view exists
    // to show. Anchor the root near the top edge instead.
    const visible = vh / zoom
    /* CENTRE ON WHAT WILL ACTUALLY BE IN VIEW, not on the root.
     *
     * When the floor bites the whole tree does not fit, and this used to
     * anchor the root near the top edge — which put the one card of the first
     * generation against the ceiling and left the bottom of the field empty.
     * That empty field is what the operator spent an evening reporting as a
     * band of dead space, and it survived four fixes because it was never a
     * bug: the app was painting the whole screen, there was simply nothing
     * down there to see (measured: every box ends at innerHeight, and
     * elementFromPoint at the bottom edge returns the canvas pane).
     *
     * So take the generations that fit in the field and centre on THEM. The
     * root is still the anchor — it is the one place in a family tree everyone
     * can navigate from — but it now sits inside the view rather than on its
     * edge, with the slack shared between top and bottom instead of all of it
     * below.
     */
    let cy: number
    if ((y1 - y0) <= visible) {
      cy = (y0 + y1) / 2
    } else {
      // The bottom of the deepest row that still fits, so a generation is
      // never cut in half to make the arithmetic tidy.
      const rows = [...new Set(people.map(n => Math.round(n.position.y)))]
        .sort((a, b) => a - b)
      let last = y0 + CARD_H
      for (const y of rows) {
        if (y + CARD_H - y0 > visible) break
        last = y + CARD_H
      }
      cy = (y0 + last) / 2
    }
    setCenter(rx, cy, { zoom, duration })
  }, [nodes, setCenter])

  useEffect(() => {
    let dead = false
    setLaying(true)
    const keep = getViewport()
    computeLayout(graph, scale).then(pos => {
      if (dead) return
      const ns: Node[] = []
      for (const p of graph.people) {
        const q = pos.people[p.id]; if (!q) continue
        ns.push({
          id: `p${p.id}`, type: 'person', position: q,
          data: { person: p,
                  /* MARRIED IN *AND* DIVORCED — both, not either.
                     It was `||`, which marked 66 of 207 people: every spouse who
                     ever joined the family, whether the marriage ended or not.
                     The mark then said "not born here", which is already what
                     the tree's shape says, and it drowned the four cases it
                     exists for. `kin` is null only before the first graph
                     lands, and absent kinship must not mark anybody. */
                  marked: !!kin && !kin.has(p.id) && !!broken?.has(p.id) },
          selected: p.id === (focus ?? selected),
          /* THE CARD'S OWN BOX, not one size for everybody. computeLayout has
             measured each person — someone with a photograph gets the wide
             card beside the name, someone without gets the narrow one — and
             handed back a w/h per person; this used the single cardBox()
             value and threw that away.
             What it looked like: every node was 231px wide at that zoom while
             a photoless card PAINTED 150px inside it, so the card sat at the
             left of a box 81px too wide. React Flow anchors the edge handles
             to the NODE, so every line met the card where the middle of a
             184-wide card would have been — the drift the operator saw
             whenever photos sat beside names (2026-08-23). The stacked
             orientation hid it, because there both cards are 116 wide and only
             the height differs. */
          width: q.w ?? CARD_W, height: q.h ?? CARD_H,
        })
      }
      for (const u of graph.unions) {
        const q = pos.unions[u.id]; if (!q) continue
        // The join dot exists so children have something to hang from. A
        // childless marriage has nothing below it, so drawing one leaves a
        // stub ending in a dot attached to nothing.
        if (!u.children.length) continue
        ns.push({ id: `u${u.id}`, type: 'union', position: q,
                  data: { stem: q.stem },
                  selectable: false, width: 12, height: 12 })
      }
      const es: Edge[] = []
      for (const b of pos.bonds) {
        // A bond is one marriage, so it can carry that marriage's state.
        const u = graph.unions.find(x =>
          (x.a_id === b.a && x.b_id === b.b) || (x.a_id === b.b && x.b_id === b.a))
        es.push({ id: `b${b.a}-${b.b}`, source: `p${b.a}`, target: `p${b.b}`,
                  type: 'bond', sourceHandle: 'r', targetHandle: 'l', zIndex: 2,
                  className: u?.divorced ? 'divorced' : undefined })
      }
      for (const u of graph.unions) {
        if (!pos.unions[u.id] || !u.children.length) continue
        // No partner -> dot edges: the dot draws its own vertical stem, which
        // cannot kink. Routing it produced the S shapes.
        for (const c of u.children) {
          es.push({ id: `c${u.id}-${c}`, source: `u${u.id}`, target: `p${c}`,
                    sourceHandle: 'b', targetHandle: 't', type: 'rounded' })
        }
      }
      setNodes(ns); setEdges(es); setLaying(false)
      requestAnimationFrame(() => {
        // `ns`, not the `nodes` state: this runs in the same frame as
        // setNodes, so the state has not landed yet and fitTree would measure
        // the previous tree — or, on first load, nothing at all.
        if (fitted.current !== treeId) { fitted.current = treeId; fitTree(ns) }
        else if (rescaled.current !== String(scale)) {
          rescaled.current = String(scale); fitTree(ns)
        }
        else setViewport(keep)          // preserve pan/zoom across a save
      })
    })
    return () => { dead = true }
  }, [graph, treeId, kin, broken, scale])

  /* `focus` is the map's way in: centre the canvas on somebody without opening
     their details. `selected` keeps doing both, which is what every other
     caller already expects. Whichever is set wins; focus is set last, so it
     wins when both are. */
  const marked = focus ?? selected
  useEffect(() => {
    setNodes(ns => ns.map(n => n.id === `p${marked}` ? { ...n, selected: true }
                                                     : n.selected ? { ...n, selected: false } : n))
    if (marked == null) return
    const n = nodes.find(x => x.id === `p${marked}`)
    /* The details panel covers the right SHEET_W of a wide screen, so centring
       on the full canvas put the card beside the panel's edge — at 1024px its
       right half went underneath. Centre in the part that is still visible.
       Only when the panel is what opened: `focus` opens nothing. */
    const zoom = 0.9
    const covered = focus == null && window.matchMedia(SIDE_SHEET).matches ? SHEET_W : 0
    if (n) setCenter(n.position.x + CARD_W / 2 + covered / 2 / zoom, n.position.y + CARD_H / 2,
                     { zoom, duration: 400 })
  }, [marked])

  /* The matches, in the order the Next button walks them: down the
   * generations, then left to right within one. Sorting by anything else —
   * database id, relevance — makes Next jump about the canvas, and the user
   * loses their place after two presses. */
  const ordered = useMemo(() => {
    if (!matches?.size) return [] as Node[]
    return nodes
      .filter(n => n.type === 'person' && matches.has(Number(n.id.slice(1))))
      .sort((a, b) => (a.position.y - b.position.y) || (a.position.x - b.position.x))
  }, [matches, nodes])

  // Bring one match into view. Shared by the Next button and, below, by the
  // "show me all of them" framing — both have to lift the target clear of the
  // on-screen keyboard, which is open by definition: you got here by typing.
  const focusMatch = useCallback((i: number) => {
    const n = ordered[i]
    if (!n) return
    const vh = wrap.current?.getBoundingClientRect().height || 600
    const zoom = 1.0
    setCenter(n.position.x + CARD_W / 2,
              n.position.y + CARD_H / 2 + Math.min(150, vh * 0.18) / zoom,
              { zoom, duration: 400 })
  }, [ordered, setCenter])

  useEffect(() => {
    if (cursor >= 0) focusMatch(cursor % Math.max(1, ordered.length))
  }, [cursor])

  /* Paint the highlight. Runs for a cursor change too, because stepping has to
     repaint which card is the current one — but it does NOT touch the
     viewport, which is the whole reason it is separate from the framing effect
     below. */
  useEffect(() => {
    const cur = cursor >= 0 && ordered.length
      ? Number(ordered[cursor % ordered.length].id.slice(1)) : -1
    setNodes(ns => ns.map(n => {
      if (n.type !== 'person') return n
      const pid = Number(n.id.slice(1))
      const hit = !!matches?.has(pid)
      const dim = !!matches && matches.size > 0 && !hit
      return (n.data as any).hit === hit && (n.data as any).dim === dim
             && (n.data as any).cur === (pid === cur)
        ? n : { ...n, data: { ...n.data, hit, dim, cur: pid === cur } }
    }))
  }, [matches, cursor])

  /* Decide where to look, ONCE per result set.
   *
   * Deps are `matches` alone, deliberately. With `cursor` in here too, typing
   * a new query ran this twice: once on the cursor reset, while `matches` was
   * still the PREVIOUS query's, and again when the new results landed. The
   * first run judged the old, scattered matches, called onSpread, and set the
   * cursor — so the second run saw cursor >= 0, decided someone else owned the
   * viewport, and never moved to the person you had just searched for. A
   * single match would highlight correctly and stay off screen. */
  useEffect(() => {
    if (!matches?.size) return
    const pts = ordered
    if (!pts.length) return

    // Centring a hit puts it under the on-screen keyboard, which is open by
    // definition — you got here by typing. So frame the matches and then lift
    // them into the upper part of the canvas. Done as one setCenter rather
    // than fitView-then-adjust, because two animations fight each other.
    const x0 = Math.min(...pts.map(n => n.position.x))
    const x1 = Math.max(...pts.map(n => n.position.x + CARD_W))
    const y0 = Math.min(...pts.map(n => n.position.y))
    const y1 = Math.max(...pts.map(n => n.position.y + CARD_H))
    const box = wrap.current?.getBoundingClientRect()
    const vw = box?.width || 800, vh = box?.height || 600
    const pad = pts.length === 1 ? 3.2 : 1.35
    const zoom = Math.min(1.1, vw / ((x1 - x0) * pad), vh / ((y1 - y0) * pad))
    if (zoom < SEARCH_MIN) { onSpread(); return }   // too far apart — step instead
    const lift = Math.min(150, vh * 0.18) / zoom
    setCenter((x0 + x1) / 2, (y0 + y1) / 2 + lift, { zoom, duration: 450 })
  }, [matches])

  return (
    <div className="canvas"
         ref={wrap}>
      {laying && <div className="center"><span className="spin" />{t('layingOut')}</div>}
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
        onNodeClick={(e, n) => {
          if (n.type !== 'person') return
          // currentTarget is the node element itself, so this is the card's
          // rectangle after zoom — which is what the ring is placed against.
          const el = (e.currentTarget as HTMLElement)
            || (e.target as HTMLElement).closest('.react-flow__node')
          if (el) onSelect(Number(n.id.slice(1)), el.getBoundingClientRect())
        }}
        onNodeContextMenu={(e, n) => {
          if (n.type !== 'person') return
          e.preventDefault()
          const el = (e.currentTarget as HTMLElement)
            || (e.target as HTMLElement).closest('.react-flow__node')
          if (el) onMenu(Number(n.id.slice(1)), el.getBoundingClientRect())
        }}
        // Touch and pinch-zoom come from here — the previous build had no touch
        // handlers at all, which is why it was unusable on a phone.
        panOnDrag zoomOnPinch zoomOnScroll panOnScroll={false}
        // minZoom was 0.03, which let a pinch mount all 200 cards by hand —
        // the same thing that killed the process automatically. 0.15 shows
        // about eleven cards across, which is a real overview; anything wider
        // than that is a texture, and the minimap is the tool for it.
        minZoom={MIN_ZOOM} maxZoom={MAX_ZOOM}
        nodesDraggable={false} nodesConnectable={false} elementsSelectable
        onlyRenderVisibleElements                 // 639 -> 2000 nodes stays smooth
        ariaLabelConfig={aria}
        proOptions={{ hideAttribution: true }}
      >
        <Background gap={28} color="#dde3e7" />
        {/* THE ZOOM BUTTONS ARE GONE. Nobody used them: this canvas is
            pinched and dragged, on a phone and on a trackpad, and a pair of
            +/− buttons in the corner is a desktop habit from before that was
            true.

            Recenter survives, because it is the one thing a gesture cannot do:
            it returns to the OPENING view, which is the way home after panning
            across twenty thousand pixels of tree — and it lives in the corner
            of the minimap now, the other control that answers "where am I". */}
        <div className="minimapwrap">
          <MiniMap position="bottom-left" pannable zoomable
            nodeColor={(n: any) => n.type !== 'person' ? '#cfd8dc'
              : n.data.person.sex === 'M' ? '#90caf9'
              : n.data.person.sex === 'F' ? '#a5d6a7' : '#cfd8dc'}
            style={{ width: 130, height: 90 }} />
          <button className="recenter" onClick={() => fitTree(undefined, 400)}
                  title={t('recenter')} aria-label={t('recenter')}>
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"
                    stroke="currentColor" strokeWidth="2.4" strokeLinecap="round"
                    strokeLinejoin="round" fill="none"/>
            </svg>
          </button>
        </div>
      </ReactFlow>
    </div>
  )
}

/** Sends the browser to HMC's sign-in, once (see the note at its call). */
function SignIn() {
  const here = location.pathname + location.search
  const to = '/_hmc/login?next=' + encodeURIComponent(here)
  const last = Number(sessionStorage.getItem(NAME + ':signin') || 0)
  const loop = Date.now() - last < 10000
  useEffect(() => {
    if (loop) return
    sessionStorage.setItem(NAME + ':signin', String(Date.now()))
    location.replace(to)
  }, [])
  if (loop) {
    return (
      <div className="center offlinestart">
        <b>{t('signInFailedTitle')}</b>
        <span className="hint">{t('signInFailedBody')}</span>
        <a className="btn" href={to}>{t('signIn')}</a>
      </div>
    )
  }
  return <div className="center"><span className="spin" />{t('loading')}</div>
}

export default function App() {
  const [authed, setAuthed] = useState<boolean | null>(null)
  /* HMC signs people in (hmtree#163), so there is no sign-in screen here: a 401 sends the
     browser to HMC's, and `denied` is a valid sign-in HMC has not given hmtree to (a 403). */
  const [denied, setDenied] = useState(false)
  /* Two different things, and the banner needs both: the browser's own idea of
     connectivity (instant, but lies on captive portals and "connected" wifi
     with no route) and whether OUR last request actually completed. A request
     that failed is the authoritative signal; navigator.onLine is what clears
     it again without waiting for the user to try something. */
  const [offline, setOffline] = useState(false)
  const [graph, setGraph] = useState<Graph | null>(null)
  const [trees, setTrees] = useState<any[]>([])
  /* MAKE REACT FLOW RE-MEASURE AFTER THE SHELL SETTLES. It sizes its pane and
     its background from a ResizeObserver reading taken when the canvas first
     mounts — and on iOS the top bar wraps to two rows and the toolbar
     retracts a moment later, so that first reading is of a container that no
     longer exists. A stale height leaves the background painting short of the
     pane, which is the band of dead space at the bottom.
     A resize event is the documented way to ask it to look again; it is
     cheap, it is idempotent, and the two extra frames cost nothing. */
  useEffect(() => {
    const nudge = () => window.dispatchEvent(new Event('resize'))
    const t1 = setTimeout(nudge, 60)
    const t2 = setTimeout(nudge, 600)
    const vv = (window as any).visualViewport
    vv?.addEventListener('resize', nudge)
    return () => { clearTimeout(t1); clearTimeout(t2); vv?.removeEventListener('resize', nudge) }
  }, [])
  const [treeId, setTreeId] = useState<number>(0)
  /* The working set: what a tab may be. Archived trees stay in Tools → Trees. */
  const activeTrees = useMemo(() => trees.filter(tr => !tr.archived), [trees])
  const [sel, setSel] = useState<number | null>(null)
  /* Somebody the CANVAS should centre on, without opening their details — set
     by the map's "show in the tree" button and cleared as soon as the view is
     used for anything else, so it cannot keep dragging the canvas back. */
  const [focus, setFocus] = useState<number | null>(null)
  const [matches, setMatches] = useState<Set<number> | null>(null)
  // -1 means "no step taken yet": the canvas frames every match at once. Any
  // other value is an index into the matches, in canvas order, and the views
  // resolve it themselves — App has no idea where anything is on screen.
  const [cursor, setCursor] = useState(-1)
  const [profile, setProfile] = useState<any>(null)
  const [showSettings, setShowSettings] = useState(false)
  /* The build this page LOADED with, recorded once, against which everything
     later is compared — never against the last thing seen, or two deploys a
     minute apart leave the banner flickering. A ref rather than state: it
     must not re-run the effect that sets it. */
  const loadedVersion = useRef<string | null>(null)
  const [stale, setStale] = useState(false)
  const [showChat, setShowChat] = useState(false)
  const [showAbout, setShowAbout] = useState(false)
  const [showTrees, setShowTrees] = useState('')      // the fold the sheet opens on
  // `?review` is how the phone app opens the check.
  const [showReview, setShowReview] = useState(() => new URLSearchParams(location.search).has('review'))
  const [comp, setComp] = useState<{ percent: number; applicable: number } | null>(null)
  /* Which person's ring is open, and where their card is. Tapping a card no
     longer opens the details sheet directly: the ring offers the six things
     you might want, with details as the middle one, so the common actions stop
     being buried three scrolls down inside a form. On a desktop a click opens
     the details after all (#84) and the ring moves to the right button. */
  const [ring, setRing] = useState<RadialAt | null>(null)
  const [addRel, setAddRel] = useState<'parent' | 'spouse' | 'child' | null>(null)
  const [addAnchor, setAddAnchor] = useState<number | null>(null)
  const [upBusy, setUpBusy] = useState('')
  /* Card text size. localStorage, NOT the profile: which size you want is a
     property of the SCREEN you are holding — a phone at arm's length and a
     desktop monitor want different answers from the same account, and this
     family shares accounts across both. */
  const [fontStep, setFontStep] = useState(() => {
    // Read the RAW value first: Number(null) is 0, not NaN, so a browser that
    // had never set this passed the range check and started at the smallest
    // size — every new device opened the app with the text shrunk.
    const raw = localStorage.getItem(FONT_KEY)
    const v = raw === null ? NaN : Number(raw)
    return Number.isInteger(v) && v >= 0 && v < SCALES.length ? v : 0
  })
  const scale = SCALES[fontStep]
  useEffect(() => {
    document.documentElement.style.setProperty('--card-scale', String(scale))
    localStorage.setItem(FONT_KEY, String(fontStep))
  }, [fontStep, scale])
  /* `stacked_cards` and `hide_photos` were read here until 2026-08-24. There
     is one card shape now and the photo takes width only when there is a
     photo, so every account is on the same layout whatever it had stored —
     which is the switch-over, done by ignoring the value rather than by a
     migration that could half-run. backend/auth.py drops the dead keys the
     next time a profile is saved. */
  const [view, setView] = useState<View>('tree')
  const [show, setShowOpt] = useState<Show>(() => {
    try { return { ...SHOW, ...JSON.parse(localStorage.getItem(SHOW_KEY) || '{}') } } catch { return SHOW }
  })
  const flip = (k: keyof Show) => setShowOpt(o => {
    const next = { ...o, [k]: !o[k] }
    localStorage.setItem(SHOW_KEY, JSON.stringify(next))
    return next
  })
  /* Glass for the loose controls over the canvas and the map (bars.css), paper over the timeline. */
  useEffect(() => { document.body.classList.toggle('onmap', view !== 'timeline') }, [view])
  /* Focus is released when something else takes over, NOT on a timer.
     A timer was the first attempt and it was wrong twice: the canvas centres
     from an effect keyed on the value, so a stale focus cannot drag the view
     back on a later render anyway — and clearing it after a second also took
     away the highlight, so arriving from the map you were shown the person and
     then quietly unshown them. Opening anybody's details is what supersedes it. */
  useEffect(() => { if (sel != null) setFocus(null) }, [sel])
  const [adding, setAdding] = useState(false)
  const [, forceRender] = useState(0)
  const [q, setQ] = useState('')
  const timer = useRef<any>(null)

  const load = useCallback(async (tid?: number) => {
    const use = tid ?? treeId
    try { setGraph(await api.graph(use)); setAuthed(true); setOffline(false) }
    catch (e) {
      if (e instanceof Unauthorised) setAuthed(false)
      // Losing the connection is NOT losing the session. Keep whatever is on
      // screen and say so, rather than blanking the tree or, worse, showing a
      // sign-in form that cannot succeed either.
      else if (e instanceof Offline) setOffline(true)
    }
    // Deliberately after the graph and deliberately not awaited by anything
    // that draws: the score is an ornament on a button, and a slow or failing
    // count of it must never hold up — or take down — the tree itself.
    api.completeness(use).then(setComp).catch(() => setComp(null))
  }, [treeId])

  /* Uploading from the ring, so a photograph is two taps from the canvas
     instead of six: tap the card, tap add photo, choose. Declared after load()
     because it calls it — a useCallback body is not hoisted. */
  const upload = useCallback(async (id: number, files: FileList | null, kind: string) => {
    if (!files?.length) return
    setUpBusy(kind)
    try {
      await addMedia(id, Array.from(files), f => api.uploadMedia(id, f))
      await load()
      setRing(null)
    } catch (e: any) { alert(e.message || String(e)) }
    finally { setUpBusy('') }
  }, [load])

  const applyProfile = useCallback(async (p: any) => {
    setProfile(p)
    await setLang(p?.settings?.language || 'auto')
    forceRender(n => n + 1)
  }, [])

  // Everything that has to happen once a session exists: load the tree list,
  // pick a live tree, draw it. Called from BOTH entry points — page load with
  // a cookie, and a fresh sign-in.
  //
  // It exists because those two had drifted: sign-in called only load(), so
  // after logging in the tab strip was EMPTY and stayed empty until the page
  // was reloaded. Every API test passed, because the bug was in which calls
  // the client makes, not in what the server answers.
  const enterApp = useCallback(async () => {
    const ts = await api.trees()
    setTrees(ts)
    const live = ts.filter((x: any) => !x.archived)
    /* `?tree=<id>&person=<id>` is the link HMC's resolve hands out
       (backend/routing.py, contract 1.8): open that tree with that person's
       card. A tree this account cannot read is ignored, never an error. */
    const want = new URLSearchParams(location.search)
    const wantTree = Number(want.get('tree')) || 0
    const wantPerson = Number(want.get('person')) || 0
    const first = ts.some((x: any) => x.id === wantTree) ? wantTree : (live.length ? live[0].id : 0)
    setTreeId(first)
    await load(first)
    if (wantPerson) setSel(wantPerson)
    const at = want.get('view')
    if (at === 'map' || at === 'timeline') setView(at)
    if (want.has('tree') || want.has('person') || want.has('view')) history.replaceState(null, '', BASE + '/')
  }, [])

  /* A session for a known account: carry its tree, or ask first (carry.ts).
     After the tree is drawn, never before: the walk is the background. */
  useEffect(() => {
    if (authed === true && profile?.username) void carryBegin(profile.username)
  }, [authed, profile?.username])

  /* The outbox changed: a write was kept, sent or decided on. Draw again, so
     the tree shows it applied (overlay.ts) or, once sent, the server's own
     version; a card opened on a queued person follows it to its real id. */
  useEffect(() => setOpenTree(treeId), [treeId])
  useEffect(() => onOutbox(() => {
    setSel(s => (s != null && s < 0 ? realId(s) : s))
    void load()
  }), [load])
  const [askLogout, setAskLogout] = useState(false)
  const logout = async () => { await api.logout(); location.reload() }

  useEffect(() => {
    // The no-access message needs translating too, so the language list and strings
    // load before we know who (or whether) anyone is signed in.
    loadLangList().then(() => setLang('auto')).then(() => forceRender(n => n + 1))
    api.me().then(async (p: any) => {
      await applyProfile(p)
      // An invite link is just a URL: accept it on arrival, then clean the bar.
      const inv = location.pathname.slice(BASE.length).match(/^\/invite\/([\w-]+)$/)
      if (inv) {
        try { await api.acceptInvite(inv[1]) } catch (e: any) { alert(e.message) }
        history.replaceState(null, '', BASE + '/')
      }
      await enterApp()
    }).catch(e => {
      if (e instanceof Offline) { setOffline(true); setAuthed(null) }
      else if (e?.status === 403) setDenied(true)
      else setAuthed(false)
    })
  }, [])

  useEffect(() => {
    clearTimeout(timer.current)
    setCursor(-1)                       // a new query starts from "show me all"
    if (!q || q.trim().length < 2) { setMatches(null); return }
    timer.current = setTimeout(async () => {
      try {
        const hits = await api.search(q.trim())
        setMatches(new Set<number>(Array.isArray(hits) ? hits.map((h: any) => h.id) : []))
      } catch (e) {
        // An expired session used to reject here with nothing catching it: the
        // rejection escaped, no error was shown, and every later keystroke did
        // the same. Send them to HMC's sign-in instead of leaving a page that
        // looks fine and answers nothing.
        if (e instanceof Unauthorised) setAuthed(false)
        else setMatches(null)
      }
    }, 250)
    return () => clearTimeout(timer.current)
  }, [q])

  // Walk the matches. Wraps in both directions: with the count next to it, a
  // wrap reads as "back to the start" rather than as a dead end, and a Next
  // button that stops working on the last hit is a Next button people press
  // twice and then distrust.
  // MUST be memoised: Tree lists it in an effect's dependencies, so a fresh
  // arrow per render would re-run that effect on every render, and the effect
  // calls setNodes. That is a render loop, not a slow render.
  const onSpread = useCallback(() => setCursor(c => (c < 0 ? 0 : c)), [])

  /* Reload the tree list after the Trees sheet changed one (it is opened from the Tools menu). */
  const refreshTrees = async () => {
    const ts = await api.trees(); setTrees(ts)
    // Archiving the tree you are looking at leaves treeId
    // pointing at a tab that no longer renders — the canvas
    // would keep showing it with no way back. Fall to "all".
    const cur = ts.find((x: any) => x.id === treeId)
    if (!cur || cur.archived) {
      const live = ts.filter((x: any) => !x.archived)
      const next = live.length ? live[0].id : 0
      setTreeId(next); load(next)
    }
  }
  const step = useCallback((d: number) => {
    const n = matches?.size || 0
    if (!n) return
    setCursor(c => (c < 0 ? (d > 0 ? 0 : n - 1) : (c + d % n + n) % n))
  }, [matches])

  // A breadcrumb for the crash watchdog. iOS kills the web content process
  // without running any of our code, so the only way to learn what the app was
  // doing when it died is to have written it down beforehand.
  useEffect(() => {
    note({ view, query: q, people: graph?.people.length || 0 })
  }, [view, q, graph])

  /* The browser's connectivity events. `offline` is trusted immediately —
     losing the radio is unambiguous. `online` is NOT trusted to mean "working"
     (a captive portal fires it too), so it only triggers a real request; the
     banner clears when that request actually succeeds. */
  useEffect(() => {
    const down = () => setOffline(true)
    const up = () => { load() }
    addEventListener('offline', down)
    addEventListener('online', up)
    return () => { removeEventListener('offline', down); removeEventListener('online', up) }
  }, [load])

  /* THE APP HAS TO BE ABLE TO SAY IT IS OUT OF DATE (hmkit design/webapp.md
     §5b). An installed PWA has no address bar, so it has no reload button: a
     phone that went on the home screen in July runs July's JavaScript against
     September's API, and until 1.9.0 there was nothing on screen that offered
     to fix it. It is worse than a stale look — a frontend and a backend that
     disagree about a response shape produce a blank list or a silent 400, so
     what gets reported is "it stopped working", not "it looks old".

     Three triggers, and the middle one is the one people forget:

       * VISIBILITYCHANGE. A phone app is not closed, it is pocketed. The next
         time somebody looks at it is the moment to ask, and it costs one
         request per return rather than one every thirty seconds forever.
       * a slow timer, for the desktop tab that never loses visibility.
       * CONTROLLERCHANGE, which fires when a new service worker takes over —
         exactly when the shell changed underneath this page.

     The version comes from /api/version (`api.version()`, no-store) and never
     from a <meta> tag: iOS keeps the <head> an installed app was installed
     with, so a baked-in version is the version from the day it went on the
     home screen and can never change — the very mismatch being detected. */
  useEffect(() => {
    let alive = true
    const check = async () => {
      const v = await api.version()
      if (!v || !alive) return
      if (!loadedVersion.current) { loadedVersion.current = v; return }
      if (v !== loadedVersion.current) setStale(true)
    }
    check()
    const onVisible = () => { if (document.visibilityState === 'visible') check() }
    document.addEventListener('visibilitychange', onVisible)
    const timer = setInterval(check, 30 * 60 * 1000)
    // A neighbour's worker taking control of the shared origin is not our
    // deploy: only re-check when OUR worker is the controller.
    const sw = navigator.serviceWorker
    const onController = () => { if (ownController()) check() }
    sw?.addEventListener('controllerchange', onController)
    return () => {
      alive = false
      document.removeEventListener('visibilitychange', onVisible)
      clearInterval(timer)
      sw?.removeEventListener('controllerchange', onController)
    }
  }, [])

  /* WHO MARRIED IN. `bloodline()` survives the removal of the bloodline
     HIGHLIGHT (2026-08-22) because the two were never the same feature: the
     highlight was a reading aid you switched on — red stripes and red descent
     lines — while "married into this family" is a fact about the tree that the
     broken-link mark states either way. Deleting the module with the switch
     would have quietly taken the mark with it. */
  /* The graph as the options ask for it. Dates and photographs are taken off the people rather than hidden in
     CSS, because layout.ts measures a card by whether it has a photograph. Living only leaves a marriage with
     nobody in it out; its children then stand on their own. */
  const shown = useMemo<Graph | null>(() => {
    if (!graph || (!show.living && show.photos && show.dates)) return graph
    const people = graph.people.filter(p => !show.living || isLiving(p)).map(p => ({
      ...p, photo: show.photos ? p.photo : undefined,
      ...(show.dates ? {} : { birth_text: undefined, birth_y: undefined, death_text: undefined, death_y: undefined }),
    }))
    if (!show.living) return { ...graph, people }
    const here = new Set(people.map(p => p.id)), of = (id: number | null) => (id != null && here.has(id) ? id : null)
    return { people, unions: graph.unions.map(u => ({
      ...u, a_id: of(u.a_id) ?? of(u.b_id), b_id: of(u.a_id) == null ? null : of(u.b_id),
      children: u.children.filter(c => here.has(c)),
    })).filter(u => u.a_id != null) }
  }, [graph, show])
  /** Who the map and the timeline are asked to draw; null is everybody. */
  const only = useMemo(() => (show.living && shown ? new Set(shown.people.map(p => p.id)) : null), [show.living, shown])
  const kin = useMemo(() => (graph ? bloodline(graph) : null), [graph])
  /* Everyone whose marriage is recorded as ended. Per person, because the mark
     is on a card: a man with one ended marriage and one standing carries it. */
  const broken = useMemo(() => {
    if (!graph) return null
    const s2 = new Set<number>()
    for (const u of graph.unions) {
      if (!u.divorced) continue
      if (u.a_id) s2.add(u.a_id)
      if (u.b_id) s2.add(u.b_id)
    }
    return s2
  }, [graph])

  /* The line under the name: what is found, what is missing, or what stands here. */
  const people = shown?.people || []
  const years = people.flatMap(p => [p.birth_y, p.death_y]).filter((y): y is number => !!y)
  const fill = (key: string, v: Record<string, string | number>) =>
    Object.entries(v).reduce((a, [k, x]) => a.replace(`{${k}}`, String(x)), t(key))
  const context = (matches?.size ? (cursor < 0 ? fill('barFoundAll', { n: matches.size })
      : fill('barFound', { i: (cursor % matches.size) + 1, n: matches.size }))
    : matches ? t('nobodyFound')
    : view === 'map' ? t('barMap')
    : view === 'timeline' && years.length ? fill('barYears', { a: Math.min(...years),
        b: people.some(isLiving) ? new Date().getFullYear() : Math.max(...years) })
    : `${people.length} ${t('people')}`) + (offline ? `, ${t('netOffline')}` : '')

  // Offline before we ever learned who this is: the session may well be fine,
  // so this is a waiting room with a retry — not a jump to HMC's sign-in, which
  // cannot be reached either.
  if (authed === null && offline) {
    return (
      <div className="center offlinestart">
        <b>{t('offlineTitle')}</b>
        <span className="hint">{t('offlineBody')}</span>
        <button className="btn" onClick={() => { setOffline(false); enterApp().catch(() => setOffline(true)) }}>
          {t('retry')}
        </button>
      </div>
    )
  }
  /* No hmtree for this person: a plain message, no sign-in to offer (the 403 of /api/me). */
  if (denied) {
    return (
      <div className="center offlinestart">
        <b>{t('noAccessTitle')}</b>
        <span className="hint">{t('noAccessBody')}</span>
      </div>
    )
  }
  if (authed === null) return <div className="center"><span className="spin" />{t('loading')}</div>
  /* SIGNED OUT is HMC's to answer (hmkit contract §3): its sign-in comes back to this page with a
     fresh `hm_access`. One bounce per ten seconds: a sign-in that succeeds and still arrives with
     no usable token (HMC's key or audience not matching this app's) would otherwise loop forever
     between the two, and a loop shows no message at all. */
  if (!authed) return <SignIn />
  
  return (
    <div className="app">
      {/* A strip, not a modal. Everything already on screen stays usable when
          the connection drops — the tree is drawn, the cards are drawn, and
          only saving is impossible. Blocking the app would take away more than
          the outage did. */}
      {/* OFFERED, NEVER TAKEN. An app that reloads itself throws away whatever
          was being typed, and it does it at the least predictable moment —
          because the longest anybody has been on a page is halfway through a
          form. So: a strip that blocks nothing, stays until it is used, and
          carries the one control that answers it. `location.reload()` is
          enough because the worker serves navigation network-first; with a
          cache-first worker this button would change nothing, which is worse
          than not offering it. */}
      {stale && (
        <div className="stalebar" role="status">
          {t('staleBar')}
          <button onClick={() => location.reload()}>{t('reload')}</button>
        </div>
      )}
      {profile?.username && !offline &&
        <CarryBar user={profile.username} onRetry={() => load()} onShow={() => setShowSettings(true)} />}
      {askLogout && (
        <Modal title={t('logout')} onClose={() => setAskLogout(false)}>
          <Confirm ask={t('outSignoutAsk')} detail={t('outSignout').replace('{n}', String(outbox().length))}
                   verb={t('logout')} onYes={() => void logout()} onNo={() => setAskLogout(false)} />
        </Modal>
      )}
      {/* The shared bars. The search keeps the canvas: the line under the name counts the matches, and a tap on it, or
          Enter, goes to the next; they run in a circle. With no connection the same line says so, and a tap asks again,
          because `navigator.onLine` cannot be trusted to notice a connection that is back. */}
      <Bars name="HMTree" context={context}
            onContext={matches?.size ? () => step(1) : offline ? () => load() : undefined}
            contextLabel={matches?.size ? t('nextMatch') : t('retry')}
            sections={(['tree', 'map', 'timeline'] as View[]).map(v => ({
              key: v, label: t('view_' + v), href: `${BASE}/?view=${v}&tree=${treeId}`, on: view === v, go: () => setView(v) }))}
            subjects={activeTrees.length < 2 ? [] : [
              ...activeTrees.map(tr => ({ key: String(tr.id), label: tr.name, n: tr.people })),
              { key: '0', label: t('allTrees'), n: activeTrees.reduce((a, tr) => a + tr.people, 0) },
            ].map(x => ({ ...x, href: `${BASE}/?tree=${x.key}`, on: treeId === Number(x.key),
                          go: () => { setSel(null); setTreeId(Number(x.key)); load(Number(x.key)) } }))}
            q={q} onQ={setQ} onEnter={() => step(1)}
            options={<Menu name="options" label={t('barOptions')} dot={show.living || !show.photos || !show.dates} items={[
              { key: 'everyone', label: t('optEveryone'), on: !show.living, run: () => show.living && flip('living') },
              { key: 'living', label: t('optLiving'), on: show.living, run: () => show.living || flip('living') },
              ...(view === 'tree' ? ['rule',
                { key: 'photos', label: t('optPhotos'), on: show.photos, stay: true, run: () => flip('photos') },
                { key: 'dates', label: t('optDates'), on: show.dates, stay: true, run: () => flip('dates') }, 'rule',
                { key: 'textsize', label: `${t('textSize')} ${fontStep + 1}/${SCALES.length}`, stay: true,
                  run: () => setFontStep(s2 => (s2 + 1) % SCALES.length) }] as Entry[] : []),
            ]} />}
            tools={<Menu name="tools" label={t('toolsMenu')} cls="corner" items={[
              { key: 'add', label: t('addPerson'), run: () => setAdding(true) },
              { key: 'import', label: t('importTree'), run: () => setShowTrees('importTree') }, 'rule',
              { key: 'review', label: t('review') + (comp ? ` · ${comp.percent}%` : ''), run: () => setShowReview(true) },
              { key: 'trees', label: t('treesTool'), run: () => setShowTrees('trees') }, 'rule',
              { key: 'ai', label: t('aiSupport'), run: () => setShowChat(true) },
            ]} />}
            account={<Menu name="account" label={t('accountMenu')} cls="acct" items={[
              /* Exactly Account, About, App settings (admins), Reload, Sign out, in that order (hmkit blocks/ui.md). */
              { key: 'account', label: t('account'), run: () => setShowSettings(true) },
              { key: 'about', label: t('about'), run: () => setShowAbout(true) },
              ...(profile?.role === 'admin' ? [{ key: 'app-settings', label: t('appSettings'),
                run: () => { location.href = '/_hmc/registry/' + NAME } }] : []),
              { key: 'reload', label: t('reload'), run: () => location.reload() },
              /* With changes not sent, signing out loses them (the copy and its outbox go with the session): ask first. */
              { key: 'logout', label: t('logout'), run: () => { if (outbox().length) setAskLogout(true); else void logout() } },
            ]} />} />
      {/* THE EMPTY STATE IS A SCREEN, NOT A CAPTION (onboarding.md §3). A fresh
          instance drew the canvas with nothing on it and a `+` in the corner —
          the one view guaranteed to be seen by somebody who has never used
          this app, styled as an absence.

          The bar and the account menu stay: this replaces the VIEW, not the
          app, so settings, administration and sign-out are all still reachable
          from it. And it comes back — archive the last tree and you are here
          again, because nothing invents a tree to answer the question (§2). */}
      {activeTrees.length === 0 ? (
        <StartNoTree archived={trees.filter(tr => tr.archived)} busy={upBusy === 'tree'}
                     onCreate={async name => {
                       setUpBusy('tree')
                       try { await api.createTree(name); await enterApp() }
                       finally { setUpBusy('') }
                     }} />
      ) : treeId !== 0 && graph && graph.people.length === 0 ? (
        <StartNoPeople treeName={activeTrees.find(tr => tr.id === treeId)?.name || ''}
                       onAdd={() => setAdding(true)} />
      ) : (
      <ReactFlowProvider>
        {view === 'tree' && graph && (
        <div className="viewwrap">
          <Tree graph={shown!} treeId={treeId} selected={sel} focus={focus} matches={matches}
                cursor={cursor} kin={kin} broken={broken} scale={scale}
                onSelect={(id, rect) => {
                  // A mouse on a wide screen goes straight to the details (#84);
                  // a finger, or a narrow window, gets the ring.
                  if (window.matchMedia(DESKTOP).matches) { setRing(null); setSel(id) }
                  else setRing({ id, rect })
                }}
                onMenu={(id, rect) => setRing({ id, rect })}
                onSpread={onSpread} />
        </div>
        )}
        {view === 'map' && (
          <MapView treeId={treeId} matches={matches} only={only} graph={graph}
                   onShowInTree={id => { setFocus(id); setView('tree') }} />
        )}
        {view === 'timeline' && <TimelineView treeId={treeId} matches={matches} only={only} onSelect={setSel} />}
        <PersonPanel id={sel} graph={graph} treeId={treeId} onClose={() => setSel(null)}
                     onOpen={setSel} onChanged={load} />

        <Chat treeId={treeId} onChanged={load}
              open={showChat} onOpenChange={setShowChat} />
      </ReactFlowProvider>
      )}
      {ring && (
        <RadialMenu at={ring} onClose={() => setRing(null)}
          items={personItems({
            onDetails: () => { setSel(ring.id); setRing(null) },
            onAdd: rel => { setAddAnchor(ring.id); setAddRel(rel); setAdding(true); setRing(null) },
            onPickPhoto: f => upload(ring.id, f, 'photo'),
            onPickAV: f => upload(ring.id, f, 'av'),
            busy: upBusy,
          })} />
      )}
      {/* THE RING OPENS THE SAME FORM THE DETAILS SHEET DOES.
          It did not: the ring routed to AddPersonDialog, which only ever
          CREATES a person, so whether you could attach somebody already in the
          tree depended on which button you had pressed. RelativeDialog is the
          one with both paths, and it is now reached from both places — the "+"
          button below still uses AddPersonDialog, because that one starts with
          no anchor at all and has to ask who the relative is. */}
      {adding && addRel && addAnchor != null && (
        <RelativeDialog kind={addRel} personId={addAnchor} treeId={treeId}
          onClose={() => { setAdding(false); setAddRel(null); setAddAnchor(null) }}
          onDone={async () => {
            setAdding(false); setAddRel(null); setAddAnchor(null); await load()
          }} />
      )}
      {adding && !(addRel && addAnchor != null) && (
        <AddPersonDialog graph={graph} trees={trees} treeId={treeId}
          anchorId={addAnchor ?? sel} presetRel={addRel}
          onClose={() => { setAdding(false); setAddRel(null); setAddAnchor(null) }}
          onDone={async id => {
            setAdding(false); setAddRel(null); setAddAnchor(null)
            await load(); if (id) setSel(id)
          }} />
      )}
      {showAbout && <About onClose={() => setShowAbout(false)} />}
      {showTrees && (
        <Modal title={t('trees')} onClose={() => setShowTrees('')}>
          <TreesPanel trees={trees} start={showTrees} onChanged={refreshTrees} />
        </Modal>
      )}
      {showReview && (
        <Review treeId={treeId} onClose={() => setShowReview(false)}
                onOpen={setSel} onChanged={load} />
      )}
      {showSettings && profile &&
        <Settings profile={profile}
                  onOpenAssistant={() => { setShowSettings(false); setShowChat(true) }}
                  onClose={() => setShowSettings(false)}
                  onSaved={p => { applyProfile(p); setShowSettings(false) }} />}
    </div>
  )
}
