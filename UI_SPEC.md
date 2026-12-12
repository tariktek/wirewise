# Maker Desk UI — Implementation Spec

> Give Claude Code this file together with `ui-prototype.html`.
> Start with: "Read UI_SPEC.md and ui-prototype.html. Implement Phase U1."

> **Changed since this spec was written (state on 2026-12-12).** Where they differ, this list wins; the details
> are in [PLAN.md](PLAN.md), "Maker Desk UI".
> - The page opens on a landing page on the monitor; the camera then pulls back to the desk (`Intro.tsx`).
> - The preview panel shows the schematic. The 3D model (§7) and PCB tabs are marked "coming soon", the panel
>   starts closed, and the wire colour legend is gone.
> - The monitor is a terminal with the agents' log. The left panel's step list shows only on phones.
> - The spec writer's questions and the parts approval pause the run (`/api/plan`), which §6 does not list.
> - The monitor and paper are drawn on all four projected corners (`scene/quad.ts`), not three.
> - The fonts are bundled, and every string is in English and Turkish (`i18n.ts`).

## 0. What this is

`ui-prototype.html` is a **working visual prototype** of the product's front end. It is the
**source of truth for look, layout and motion**. Open it in Edge/Chrome to see it.
Everything in it is hard-coded demo data (one "Sera Sulama" project, timed fake agent steps).

The job: rebuild the same experience as the real front end of the Embedded BOM & Wiring Assistant
(see `PROJECT_SPEC.md`), driven by **real backend data**, with clean, maintainable code.

**Match the prototype visually.** When in doubt, copy its values (colors, radii, blur, sizes,
timings, scene object positions) rather than inventing new ones.

## 1. Experience summary

- Full-screen, first-person view of a maker workbench (3D scene, **rendered once** like a photo).
- Floating frosted-glass windows in a spatial / VR-headset style (visionOS-like):
  - **Left window:** project description, constraint chips, "Masaya gönder" button, agent step list.
  - **Right window:** "Proje önizleme" with an interactive 3D model of the user's project, wire color legend, stats.
  - **Top status pill**, **bottom ornament menu** (Masa / Projelerim / Parça kütüphanesi / Ayarlar).
- Only two things animate on the desk: **monitor text** (agent logs) and **paper coming out of the printer**.
- When printing finishes, a **white A4 sheet** slides up in front of the desk, with a toolbar:
  "PDF olarak indir" and "Masaya dön". Clicking the paper on the desk re-opens the sheet.

## 2. Tech stack

| Area | Choice |
|---|---|
| App | React 18 + Vite + TypeScript |
| Styling | CSS modules or plain CSS with CSS variables (copy tokens from the prototype `:root`) |
| 3D | `three` (same version family as prototype, 0.160+), plain three.js modules (no R3F needed: the scene is rendered once) |
| 3D viewer (right window) | `three` + `OrbitControls`, render **on demand only** |
| PDF | `html2canvas` + `jspdf` (lazy-loaded on first click) |
| Backend comms | Server-Sent Events (SSE) for live agent progress |
| Fonts | Inter, JetBrains Mono (Google Fonts) |

## 3. Folder structure (frontend)

```
frontend/
├── src/
│   ├── main.tsx, App.tsx
│   ├── styles/tokens.css            # colors, glass, radii — copied from prototype :root
│   ├── scene/
│   │   ├── buildDesk.ts             # all static desk objects (from prototype "Room"…"Printer" sections)
│   │   ├── textures.ts              # canvas textures: wood, pegboard, cutting mat, scope, etc.
│   │   ├── renderStill.ts           # one-time render + anchor computation
│   │   ├── overlay.ts               # 2D overlay: monitor text + printer paper (affine-mapped)
│   │   └── projectModel.ts          # builds 3D project model FROM BOM + wiring JSON
│   ├── components/
│   │   ├── GlassWindow.tsx
│   │   ├── PromptPanel.tsx          # left window
│   │   ├── AgentSteps.tsx
│   │   ├── PreviewPanel.tsx         # right window (+ ProjectViewer)
│   │   ├── ProjectViewer.tsx        # on-demand three.js canvas with OrbitControls
│   │   ├── StatusPill.tsx, Ornament.tsx
│   │   ├── PrintSheet.tsx           # A4 sheet (multi-page capable)
│   │   └── SheetToolbar.tsx         # PDF download + close
│   ├── api/
│   │   ├── stream.ts                # SSE client for /api/recommend/stream
│   │   └── types.ts                 # TS types mirroring backend JSON (BOM, wiring, validation)
│   ├── state/useRunStore.ts         # run state machine (see §6)
│   └── pdf/exportPdf.ts
└── index.html
```

Port code from the prototype into these modules. Keep the prototype's numbers.

## 4. The 3D desk (render once)

**Rule: no continuous render loop for the desk.** This is a hard performance requirement.

- Build the scene exactly as in the prototype: desk, pegboard wall, wall drawer cabinet, pliers and
  screwdrivers, wire spools, monitor, keyboard, mouse, mug, LED bowl, screwdriver, cutting mat,
  multimeter with probes, oscilloscope with probe to the breadboard, soldering station, lamp with
  warm spot light, printer.
- Camera is **fixed**: position `(0, 1.4, 1.5)`, lookAt `(0, 0.98, -0.2)`, fov 44 (58 when aspect < 1.3).
  No mouse parallax.
- Render with high quality, **once** (twice on first load so shadows settle): pixel ratio
  `min(devicePixelRatio * 1.5, 3)`, PCF soft shadows, spot shadow map 4096, ACES tone mapping,
  `preserveDrawingBuffer: true`.
- Re-render only on window resize (debounced 200 ms).
- WebGL failure: try the three option sets from the prototype; if all fail, show the
  **2D fallback**: a static background image (`public/desk-fallback.jpg`, captured from a good render)
  with the same glass windows and overlay on top. Never a blank error screen.

### Desk-scene project model
The small breadboard on the desk shows a **generic** project (static decoration). Do not rebuild it per run.

### Future: Blender assets
Keep `buildDesk.ts` behind a small interface so it can later be replaced by a single pre-rendered
image from Blender plus a JSON of anchor points (monitor screen corners, paper slot). See §5.

## 5. The 2D overlay (monitor + paper)

A full-screen `<canvas>` above the desk canvas draws:
- **Monitor:** a terminal image (rendered into an offscreen 1240×720 canvas) mapped with an
  **affine transform** onto 3 projected corners of the monitor screen.
- **Paper:** the paper image mapped onto the projected paper quad that grows out of the printer slot.

Anchors are computed after each still render by projecting 3D points
(`screenMesh.localToWorld`, `paperPivot.localToWorld`) to screen pixels. Store them as:
```ts
type Anchors = { screen: [P, P, P]; paperBase: (x: number, y: number) => P }  // P = [x, y] device px
```
Redraw the overlay only when: a log line arrives, the cursor blinks (530 ms interval), or the paper
tween is running. Animation frames run **only while a tween is active**.

The paper is clickable (point-in-quad hit test) once printing is finished → opens the A4 sheet.

## 6. Run state machine & live data

```
idle → selecting_parts → planning_wiring → validating → printing → ready
                         (any) → error
```

### Backend endpoint (add to backend)
`POST /api/recommend/stream` with the same body as `/api/recommend`. Returns **SSE** events:

| event | data | UI effect |
|---|---|---|
| `step` | `{ "step": "parts" \| "wiring" \| "validate" \| "print", "status": "start" \| "done", "summary": "7 parça seçildi" }` | left window step list, status pill |
| `log` | `{ "key": "retry", "step": "wiring", "codes": ["PIN_CONFLICT"], "level": "info" \| "ok" \| "warn" \| "fix" }` (no UI text: the page words each `key` from its `en`/`tr` i18n object; recorded streams may carry `text`) | monitor line (colors: info #9fb8b3, ok/fix #46e3c8, warn #ffb547) |
| `bom` | BOM JSON (`PROJECT_SPEC.md` §5.2) | right window: parts drop in one by one; stats "parça" |
| `wiring` | wiring JSON (§5.3) | right window: wires draw in; stats "bağlantı" |
| `validation` | `{ bom: {...}, wiring: {...} }` | stats "kontrol" (passed/total), warnings for sheet |
| `done` | full `/api/recommend` response + `meta` | start print animation, then open A4 sheet |
| `error` | `{ "message": "..." }` | pill turns red, monitor shows error line, button re-enabled |

Emit `log` events from the real pipeline (LangChain callbacks / tool calls / repair loop rounds):
e.g. each repair round should appear as a `fix` line ("GPIO2 → GPIO26 düzeltildi").
Never fake timings in production; the prototype's delays are only for the demo.
Keep a **demo mode** (`?demo=1`) that replays a recorded event stream for presentations.

## 7. Right window: project 3D model from real data

`projectModel.ts` builds the model from BOM + wiring:
- A breadboard sized to fit the parts.
- Each BOM component → a 3D part from a **part model registry**: `catalog_id → builder function`
  (start with the prototype's ESP32, sensor, relay builders; add more over time).
  Unknown parts → a generic labeled module box with the right footprint size.
- Simple placement algorithm: board on the left, modules left-to-right by connection count.
- Each wiring connection → a `TubeGeometry` wire between pin positions, color from `wire_color`
  (red 3V3/5V, black GND, purple analog, teal signal, blue I2C, yellow clock…).
- Assembly animation: parts drop (450 ms each, ease-out), then wires draw via `setDrawRange` (700 ms, staggered 220 ms).
- Render on demand only (OrbitControls `change`, tween frames, resize).
- Tabs: 3D (this), Şema (wiring diagram from PROJECT_SPEC §8), PCB (placeholder for later).

## 8. A4 print sheet

Visual: copy the prototype's `.a4` styles exactly (794×1123 px page, scaled to fit the viewport,
white paper, black text, "KONTROL EDİLDİ" stamp only when there are **zero errors**).

Content, all from the `done` payload:
1. Header: "MAKER MASASI", output number, local date (`toLocaleDateString('tr-TR')`)
2. Title (project summary) + user's original description in quotes
3. Status boxes: checks passed, warnings, automatic fixes (count of repair rounds that changed something)
4. **Parts list** table: #, part name, qty, role
5. **Connections** table: from (part · pin), to (part · pin), signal, wire color swatch + name
6. Warnings & fixes boxes
7. Assembly steps (from wiring `wiring_notes` / generated checklist)
8. Footer: planning disclaimer, page X/Y

**Pagination is required**: real projects can have many more rows than the demo.
Measure content and split tables across multiple A4 pages (repeat table headers on each page).
Show pages stacked vertically with scroll in the sheet view.

Safety text (always on the last page): *"Bu çıktı planlama amaçlıdır. Bağlamadan önce parçaların
datasheet'lerini kontrol edin."* Add a mains-voltage warning when the BOM contains a relay
switching an external load.

### PDF export (`pdf/exportPdf.ts`)
- Lazy-load `html2canvas` and `jspdf` on first click.
- Each A4 page → `html2canvas(page, { scale: 2.5 })` with the page's scale transform removed in `onclone`
  → `pdf.addImage(..., 0, 0, 210, 297)`; one PDF page per sheet page.
- Download with a normal Blob link (`URL.createObjectURL` + `<a download>`) on our own site.
  (The prototype uses Claude's download API only because it runs inside claude.ai — do not copy that part.)
- Filename: `<project-slug>-cikti.pdf`.
- Later improvement (not now): server-side PDF with selectable text (e.g. WeasyPrint/Playwright).

## 9. Responsiveness & accessibility

- ≥ 980 px wide: spatial layout as in the prototype.
- < 980 px: windows become normal stacked cards over a static desk image; no rotation; ornament hidden.
- All controls are real `<button>`/`<textarea>` elements with labels; 44 px touch targets.
- `prefers-reduced-motion`: no slide/drop animations (show final states).
- Esc closes the sheet; focus moves into the sheet when it opens and back to the trigger when it closes.

## 10. Phases

**U1 — Port the static experience**
React app shell, tokens, glass windows, ornament, pill; port the desk scene + render-once + overlay
exactly; demo mode replaying the prototype's timeline. Acceptance: side-by-side with the prototype,
visually indistinguishable at 1440×900 and 1920×1080.

**U2 — Live data**
SSE endpoint in the backend; stream client; state machine; monitor logs, steps, stats from real events.
Acceptance: a real request drives the whole UI; errors are shown gracefully.

**U3 — Project model from data**
Part model registry, placement, wires from wiring JSON, assembly animation.
Acceptance: 5 different eval projects render sensible models; unknown parts don't crash.

**U4 — A4 sheet + PDF**
Sheet from real data with pagination; PDF export with multiple pages.
Acceptance: a 25-connection project paginates cleanly; PDF matches the screen.

**U5 — Polish & fallback**
2D fallback image, mobile layout, accessibility pass, performance check
(no `requestAnimationFrame` running while idle — verify in DevTools Performance tab).

## 11. Acceptance checklist

- [ ] Desk looks the same as the prototype; camera fixed; no idle render loop.
- [ ] Monitor text and paper are the only desk animations.
- [ ] Every number in the UI comes from backend data (except demo mode).
- [ ] Right-window model built from BOM + wiring JSON.
- [ ] Printing finishes → A4 sheet opens automatically; paper on desk re-opens it.
- [ ] PDF downloads with correct pages and Turkish characters intact.
- [ ] Works when WebGL is unavailable (fallback image).
- [ ] Mobile layout usable.
