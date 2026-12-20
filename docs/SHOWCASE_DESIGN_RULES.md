# CentriForge explorer: design rules

These rules keep the showcase page looking and behaving like the CentriForge desktop app. Follow them for every change to the page, the 3D models and the texts.

## 1. Purpose and tone

- The page shows how compressors and their auxiliaries are built. It is a model viewer first, not a document.
- The 3D model fills most of the screen from the first second. Controls sit around it; text is short.
- One short caption per view (one line). A part card is a name plus one or two lines. No paragraphs, no long guides.
- Plain engineering English, in our own words. Sentence case everywhere ("Oil console", not "OIL CONSOLE"), except the small mono group labels (section 4).
- Models are generic and for explanation. They are not any vendor's design and not fabrication drawings.

## 2. Colours (the app's own tokens)

Define them as CSS variables on `:root` and use only these. Light mode is the default; dark mode follows the computer setting (`prefers-color-scheme`) and can be forced with `:root[data-theme="dark"]` / `[data-theme="light"]`.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#F2F3EF` | `#0B1119` | page background |
| `--bg2` | `#FFFFFF` | `#101823` | title bar, ribbon, cards, inputs |
| `--panel` | `#F8F8F5` | `#0D141E` | side panels, check rows |
| `--panel2` | `#ECEDE8` | `#16212E` | tracks, pressed backgrounds |
| `--line` | `#D3D7D6` | `#223041` | borders |
| `--line2` | `#E6E8E5` | `#1A2533` | inner dividers |
| `--text` | `#0C1A2B` | `#E6EDF5` | main text (navy) |
| `--text2` | `#3B4859` | `#B8C4D2` | secondary text |
| `--muted` | `#5B6878` | `#8D9AAB` | hints, units, labels |
| `--blue` | `#0B5CAD` | `#4C9BEA` | primary buttons, selected tab, links |
| `--blue2` | `#0A4F96` | `#6AAEF0` | primary hover |
| `--accent2` | `#22B8E6` | `#22B8E6` | focus ring, highlights |
| `--pale` | `#E8F0FA` | `#15263A` | info backgrounds |
| `--sel` | `#DCE8F7` | `#17304D` | selected/pressed control |
| `--sel2` | `#B9D2F0` | `#24476E` | selected border, fills in drawings |
| `--amber` | `#B7791F` | `#F0B450` | attention |
| `--crit` | `#C0392B` | `#F2766B` | fail, limits, trips, E-stops |
| `--green` | `#1F7A4D` | `#4CC38A` | pass |
| `--ok-bg` / `--ok-fg` | `#DDF2E5` / `#1F7A4D` | `#12301F` / `#4CC38A` | pass chips |
| `--warn-bg` / `--warn-fg` | `#FBEFD5` / `#8A5A00` | `#3A2C10` / `#F0B450` | attention chips |
| `--err-bg` / `--err-fg` | `#FBE3E0` / `#9B2C2C` | `#3A1716` / `#F2766B` | fail chips |
| logo amber | `#F2B233` | `#F2B233` | logo diamond, coupling guards, the one warm accent |

Rules:
- Green, amber and red are for status only (pass / attention / fail, alarms, trips, E-stops). Never decorate with them.
- One warm accent only: logo amber `#F2B233` (guards, operating points).
- No gradients except the soft radial background of the 3D view (`--view2` centre to `--view` edge: light `#F7F8F6` → `#E9ECEA`, dark `#18222F` → `#121B26`).

## 3. Type

- Text: **IBM Plex Sans** 400/500/600 (fallback "Segoe UI", system-ui, sans-serif).
- Numbers, tags, units, status bar, small group labels: **IBM Plex Mono** 400/500 (fallback Consolas, ui-monospace, monospace).
- Sizes: body 14–15 px, captions 13 px, small labels 11 px, page title 18–20 px, home title 28–40 px. Nothing below 11 px.
- Load from Google Fonts only.

## 4. Layout (same structure as the app)

From top to bottom:

1. **Title bar** (about 34 px, `--panel`, bottom border `--line`): logo + "CentriForge" + small mono "EXPLORER"; centre: current machine name; right: small outlined buttons (Sources, Theme).
2. **Tab row**: blue filled **HOME** button on the left (like the app's FILE button), then text tabs **Model | Systems | View | Present | Help**; on the right a quick search box "Search equipment, tags…" (Ctrl+K) that finds tree items, tags and lines. The row has no empty gaps. Selected tab: `--blue` text with a 2 px `--blue` underline.
3. **Ribbon** (one per tab, `--panel`): groups of large icon buttons (24–30 px line icon above a 12.5 px label) and small controls, separated by thin vertical `--line` dividers. Each group has its name underneath in 9.5 px mono uppercase, `--muted`, letter-spacing 0.12em. The last group stretches (an "About" note) so the ribbon is always filled. Pressed button: `--sel` background, `--sel2` border, 3 px radius.
   - Model: Machine, Layout, Driver, Show (Auxiliaries, Model tree), Details, Run, About.
   - Systems: Focus areas, Lube oil (oil cooler type), Seal gas mode, Oil & panel (duty pump, cabinet doors), Show (flow paths, routing and tag checks).
   - View: View (Assembly, Section, Open, Rotor), Camera (Iso, Front, Right, Top, Fit), Show (flow paths, part labels & tags, edges), Panels (model tree, bottom panel, view cube & tools), Theme (Auto, Light, Dark).
   - Present: Present button, tour step list with Back/Next, About.
   - Help: Controls guide, Sources, mouse and key summary, About.
   - No stage/impeller selector: each machine opens at its fixed default (showcase, not a sizing tool).
4. **Main area** (row): left **nav rail**, left **tree panel**, then the work column.
   - **Nav rail** (70 px, `--panel`, right border): small mono caps heading "AREAS", then icon (22 px line icon) above an 8.5 px mono caps label: Home, Package, Compressor, Lube oil, Seal gas, Vents & flare, Controls, Safety, Tour; "Tree" toggle at the bottom. Selected item: `--sel` fill, `--blue` text and a 3 px `--blue` left bar. Items without content for the current machine are disabled.
   - **Tree panel** (300 px, resizable 220–520 px, collapsible with ‹ or the rail's Tree button): tab pair **Model | Tags & lines**, a filter box, then the tree. Model tree: system → unit → group → item, each item with its tag number in mono `--blue`, a count on groups, an eye icon to show/hide (shown on hover, always when hidden; hidden rows are struck through and muted). Click a node to frame it and show its card; hovering an item shows its tag on the model. Tags & lines: flat, sorted list Tag | Item | Service (service colour chip) plus all utility lines.
5. **Page header strip** (in the work column): breadcrumb in 10 px mono uppercase, machine title with the designation in brackets in `--blue`, one-line caption to the right after a vertical divider.
6. **3D view**:
   - **View cube** top right (50 px cube, faces FRONT/BACK/LEFT/RIGHT/TOP/BOTTOM in 8 px mono caps, click a face to set the view; small home button = iso).
   - **View toolbar** below it: vertical floating card with Fit, Iso, Front, Top, Right, Section, Edges (17 px icon above 8.5 px mono label; pressed = `--sel`).
   - **Axis triad** bottom left (X `#C8553D`, Y `#1F7A4D`, Z `#0B5CAD`, mono 9 px labels).
   - Service legend top left as a small white card; part card bottom left, to the right of the triad; hint text bottom right in 11 px `--muted`.
   - **Tags on the model** appear only for the hovered or selected item (60 % larger); all tags only with "Part labels & tags" on.
7. **Bottom panel**: tab strip (Messages, Tag list, Clash check — each with a small mono count chip) collapsed by default; clicking a tab opens a 190 px panel (mono 11.5 px table); ▴/▾ toggles it.
8. **Status bar** (26 px, `--panel`, top border): "Ready" in `--blue`, machine · stages · driver · view separated by thin dividers, then **status chips** (mono 10 px, 1 px border, caps key + value): MODEL Ready/Running (green), CLASH n (green when 0, red otherwise), TAGS found/expected (green when complete), VIEW camera distance; then camera buttons ISO · FRONT · END · TOP · FIT.

Phone (≤ 760 px): the rail becomes a horizontal bottom bar (3 px top bar for the selected item), the tree becomes a drawer over the view, the view toolbar, triad, search box, ribbon About notes and status chips are hidden; no sideways page scroll (the ribbon and the bottom bar may scroll sideways).

Home page: logo, title (one line), one or two sentences, four machine tiles (picture, small mono category label, name with designation, one or two lines, "OPEN IN 3D ›" in mono `--blue`), and one primary button "Open the explorer".

## 5. Controls

- Buttons: 4 px radius, 1 px `--line` border, `--bg2` fill; hover border `--blue`. Primary: `--blue` fill, `--on-blue` text. Minimum touch target 36–44 px.
- Segmented controls: equal cells in one bordered box, pressed cell `--sel` fill and `--blue` text (stage counts, speed ½× 1× 2×, pump A/B).
- Checkboxes: 16–18 px, `accent-color: var(--blue)`; the checked row gets a `--sel` background.
- Focus: 2 px `--accent2` outline with 2 px offset.
- Disabled: 50–60 % opacity, no hover.
- Part card: white card, 4 px radius, name 15 px 600, one or two lines 13 px `--text2`, optional mono tag in `--blue`.
- Check rows (when values are shown): mono chip CHECK (green) / REVIEW (blue) / FAIL (red), label, value in mono on the right.

## 6. Icons and drawings

- Line icons only: 1.5 px stroke, `currentColor`, rounded joins, 24 px grid. No emoji, no filled clip-art.
- Machine pictures (home tiles): inline SVG drawn by us; flat fills in `--sel2`/`--pale`, outlines in `--blue`, section hatching for cut walls, dashed centre line in `--muted`; consistent 1.5–2 px line weights; must redraw correctly in dark mode (use CSS variables in `fill`/`stroke`).

## 7. 3D model rules

### Materials
- Casings and covers: blue-steel greys (`#9FB3C6`, `#A9B6C1`, `#8E9AA6`).
- Rotating steel: light steel (`#C4CCD3`); impellers a CentriForge blue tint.
- Motor: CentriForge blue family; frame and base: dark steel greys (`#56697A`, `#3B434B`).
- Coupling guards and safety yellow: `#F2B233` / `#E8C547`. E-stop: red mushroom `#D0342C` on a yellow plate.
- Floors and concrete: neutral light grey; shadows soft; no coloured horizon in dark mode.

### Utility services: one fixed colour each, always with a legend

| Service | Colour |
|---|---|
| Oil supply | `#E0A526` |
| Oil return | `#8C5A3C` |
| Seal gas | `#2F8FB5` |
| Nitrogen | `#7D5FC0` |
| Vent to flare | `#C8553D` |
| Vent to atmosphere | `#8E9AA6` |
| Cooling water | `#2E9A5E` |
| Process gas (balance line only) | `#9FB3C6` |

### Piping and tubing
- Every line runs between defined connection points (nozzle or port objects), never free-floating.
- Orthogonal runs only, grouped in corridors, on drawn supports (posts, sleepers, pipe bridge); flanged breaks at skid edges.
- No line passes through equipment or across a walkway; no two lines overlap. Keep an automatic clash check and keep it at 0.
- Oil returns slope continuously down to the reservoir (at least 1:50) and enter above the maximum oil level, away from the pump suction.
- Seal gas and nitrogen as small tubing; oil as pipe.
- Process suction and discharge piping is not drawn: nozzles end at a blind flange with the tag "to process".

### Content (what a model must have)
- Sizes from CentriForge results for the example project (impeller diameter, stages, shaft, bearing span, nozzle sizes, lube console sizes). Where no size exists, use typical proportions, consistently.
- Compressor skid: casing with end closures and bolting, nozzles, balance line, drains, bearing housings with X/Y probes at ±45°, keyphasor, axial probes at the thrust end, RTDs, junction boxes, thrust bearing at the correct end, guarded couplings, gearbox, driver, base frame with drip rim, walkway and handrails.
- Lube oil console (API 614) in flow order: reservoir → duty/standby pumps with individual relief valves → pressure control spill-back → twin coolers with transfer valve and temperature control valve → twin filters with transfer valve and dP → (accumulator if sized) → supply header with an orifice and gauge per consumer → elevated rundown tank (if sized) → gravity return.
- Seal gas system (API 692): tandem dry gas seals; panel in flow order: filters → heater → booster/bypass → flow or dP control → A to each seal; B primary vent to flare via orifice and flow transmitter; C secondary nitrogen; S secondary vent; D separation nitrogen. Letters A/B/C/S/D at the panel and at each seal port.
- Safety: guards, relief valves, E-stops at skid and console, gas detectors at seal vents and panel, handrails, ladders and stairs to anything elevated.

## 8. Names and references

- Generic name first, industry designation in brackets: "Barrel, radially split (BCL)", "Horizontally split (MCL)", "Reciprocating (opposed)", "Axial (multistage)".
- **No manufacturer, vendor or brand names anywhere in the page** — not in part names, captions, cards, tags, models, textures or the Sources dialog. Reference photos are for shape only.
- The Sources dialog holds only: the statement that all geometry is original and illustrative, the standards list by number, and the keys.
- Standards by number only (API 617, 614, 692, 670, 671, 613, 618, 661); never copy their text.
- No personal names, emails, private project data or links to other tools anywhere in the page.
- The build fails if any brand/vendor or personal name is found in the output file (no exceptions).

## 9. Technical

- One self-contained HTML file. External resources: Three.js pinned to an exact version (currently `three@0.159.0/build/three.min.js` from cdn.jsdelivr.net) and Google Fonts only. No other fetches, remote images or pop-ups.
- Works at 1440 px and at 400 px phone width with no sideways page scroll (the ribbon may scroll sideways).
- Light and dark both checked before release; no console errors.
- `localStorage` only for small conveniences (theme), always inside try/catch.
- Keep the file small (currently about 260 KB).
