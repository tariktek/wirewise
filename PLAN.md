# PLAN.md — Wirewise build plan

Phases follow [PROJECT_SPEC.md §14](PROJECT_SPEC.md). Tick items as they land; each phase ends with
`pytest` green. Notes record decisions that are not in the spec.

## Top priority: beat plain ChatGPT and Claude (2026-12-12)

Plain chat answers beat Wirewise on the same prompt. Diagnosis, phases, gates and checkboxes:
[docs/BENCHMARK_PLAN.md](docs/BENCHMARK_PLAN.md). PCB and code design wait for its Gate 3.

## Maker Desk UI — ui-redesign branch

- [x] React 18 + TypeScript + Vite shell and prototype glass panels, status and ornament menu
- [x] Prototype desk geometry, fixed camera, render twice initially and on debounced resize only
- [x] Affine monitor / printer overlay; finite print animation and clickable paper
- [x] Live monitor dashboard with actual agent starts, completion count, elapsed time and logs
- [x] Animated 2D oscilloscope display at 20 fps; paused when hidden, on mobile or with reduced motion
- [x] Opt-in named SSE protocol (`?format=desk`), real plan snapshots and repair feedback
- [x] BOM-driven model registry, generic labeled modules and wires from all connection records
- [x] Existing interactive SVG schematic in the preview; PCB tab reserved for later
- [x] Measured A4 pagination with repeating table headers, error-aware stamp and lazy PDF export
- [x] Dedicated first PDF page with the full schematic; parts and connections follow on later pages
- [x] Local project history, catalog search, board/depth settings and recorded `?demo=1` mode
- [x] Captured desk fallback, stacked mobile cards, reduced motion and modal focus restoration
- [x] Backend regression tests; browser checks for SSE, report overflow, PDF, errors, mobile and demo
- [x] Ask first (default, Settings → Ek sorular): the plan pauses after the spec writer
  (`/api/plan?format=desk`, `approve: ["spec"]`); its questions are answered in the prompt panel and the
  plan resumes (`/resume?format=desk`). A spec without questions goes on by itself.
- [x] Parts approval (Settings → Parça onayı, off by default): the plan pauses at `bom_approval`; the parts
  list dialog removes or swaps parts (catalog alternatives) and resumes with the edited BOM. After a plan,
  "Edit parts" re-plans the wiring through `/api/wiring`. Learned parts show their source and pins and
  can be marked checked or deleted (`/api/learned`).
- [x] The report's "5 · What the agents did": spec (with the user's answers), research features and
  sources, part finder lookups, reviewer verdicts and coverage, alternatives; learned parts are marked
- [x] UI strings in one `en`/`tr` object (`frontend/src/i18n.ts`, EN/TR toggle, saved as `ww-lang`).
  The desk stream sends no UI text: `log` events carry a `key` and data, worded by the page.
- [x] The monitor shows the agent flow (spec → research → parts → wiring → output): the working agent pulses,
  repairs sent back show as ↺n, skipped agents are greyed; desk logs carry their `node`.
- [x] Without WebGL the monitor overlay is placed on the 2D still (`fallbackAnchors`, the still's camera).
- [x] PDF export no longer fades: the html2canvas clone turns off the sheet's fade-in; report greys darkened.

### Before going public (user request 2026-12-10)

- [x] Catalog edits: a request that came through a proxy (X-Forwarded-For, Forwarded, X-Real-IP, …) never
  counts as local; the edit token is compared in constant time.
- [x] Failed generations send a fixed message (`generation_failed`), the exception goes to the log only;
  the page words 429 and 5xx in the user's language.
- [x] `WIREWISE_LEARNED_DIR` keeps learned parts on a persistent volume (seeded from catalog/learned/).
- [x] Security headers (nosniff, frame DENY, same-origin referrer).
- [x] Prompt panel note: plans are made by an AI model and checked by code; the description goes to the
  model and a web search.
- [x] `Dockerfile` (frontend build + one uvicorn worker, proxy headers, `/data` volume, health check),
  `.dockerignore`, GitHub Actions (pytest, mock evals, frontend build, image build).
- [x] The notice shows only before a run; `/?demo=1` replays an English or Turkish recording to match the page.
- [x] README: new screenshot of the desk, the Maker Desk features, the classic page at `/static/index.html`.
- [x] Docs refresh before the move to the `maker-desk-v2` repo (2026-12-12): new desk, landing and report
  screenshots, README counts, graph, API and eval tables, PROJECT_SPEC folders / LLM approach / API,
  UI_SPEC list of what changed.
- [x] New desk background from the user's updated prototype (now `ui-prototype.html`): closer camera, a laptop
  on a stand showing the code folder ("coming soon"), a 3D printer mid-print, the scope, soldering station and
  paper printer moved. The laptop and printer screens are worded in en/tr and redrawn on a language change;
  the 2D still comes in both languages (`desk-fallback.jpg`, `desk-fallback.tr.jpg`).
- [x] The monitor is the prototype's terminal (user's choice; it replaces the agent flow diagram): a
  `maker — workshop` title bar with the running agent and elapsed time, `$ maker run <slug>` kept on top,
  then the run's log lines coloured by level (OK/fixed teal, warnings amber) and a blinking cursor.
- [x] The left panel's agent step list is hidden on desktops (the monitor shows it); phones, which have no
  monitor, keep it.
- [x] Project preview: the schematic is the only view; 3D and PCB tabs are marked "coming soon" (the 3D
  viewer, `ProjectViewer.tsx`, stays in the code, unused). The panel starts closed with only its title and
  view options; the button at its top right opens and closes it. The wire colour legend went with the 3D
  view (the schematic draws every wire in one colour).
- [x] Idle lag fixed: the scope wave, now behind the left glass panel, redrew 20 times a second and made the
  browser redo the panel's blur each time (219–416 ms of CPU per second at idle, mostly GPU). The scope now
  shows one still frame while panels cover 60% of it (`data-covered`), and the monitor's cursor blink clears
  only the monitor and paper area. Idle cost after the fix: about 25 ms per second.
- [x] The monitor's terminal and the printer paper are drawn on all four projected corners (narrow strips,
  clipped; `scene/quad.ts`): the three-corner affine map pushed the terminal's bottom-right corner past
  the bezel. The left panel scrolls without a scrollbar (on Windows the bar took the tilted panel's
  right padding and looked like a cut edge) and is compact on windows under 700px tall.
- [x] Run-time stutter on integrated graphics (measured on Intel UHD 630, demo run): the schematic capture
  encodes with `toBlob` off the main thread at up to 2400px (was a 4096px `toDataURL`, ~260 ms freeze);
  the WebGL still renders at the screen's pixel ratio when MSAA is on (was 1.5×, up to 3×); the scope glow
  no longer uses `shadowBlur`; the paper animation repaints only the paper. Worst frame 367 → 83 ms,
  frames over 25 ms 30 → 11.
- [x] Landing page (user decisions 2026-12-10: shown on every visit; "Try the demo" opens the live desk;
  the boot lines are real; the page always opens in English, Turkish one click away). The 3D camera
  starts on the monitor's screen, which fills the window; the landing page (`Intro.tsx`) sits on it in
  the terminal's colours with faint PCB traces. "Try the demo" fades the words, the camera pulls back to
  the desk in 2.2 s while the terminal boots (`$ maker boot`, catalog and board count, planner model,
  desk mode, `✓ workshop ready`), then the panels come in. Phones and the 2D still skip the move.
  Flight cost on Intel UHD 630: every shader is compiled behind the landing page (one frame of the desk
  view first: 3.3 s of mid-flight compile stalls otherwise), moving frames at 60% resolution, shadow maps
  drawn once, and the drawers and LEDs lost `transmission` (a second scene pass per frame): 8 → ~38 fps.
  The move never skips: each frame advances at most 1/30 s, and a GPU too slow to draw it (software
  WebGL, or under ~10 fps for two frames) shows a copy of the desk view kept at start, zoomed out from the
  screen by the compositor (`#scene[data-flight]` = `3d` or `zoom`); without WebGL the 2D still zooms out.
- [x] Side panels lean 10° instead of 16°, with a wider far-side padding and a brighter edge: at 16° the
  left panel's far side was squeezed and its edge vanished against the dark monitor (looked cut off).

### Go live (user decisions 2026-12-10)

The user hosts the site with their own key for about **2 days to collect data**, then keeps the link
alive at no API cost. Limit: **3 plans a day per visitor**. The user does the last UI updates first.

Cost (measured on the 50 hobby projects, Claude Haiku 5.5, detailed mode): about **$0.019 a plan**
($0.03-0.05 for hard ones); Sonnet 5.5 would be about $0.35. Two days at about 400 plans is about $8;
with `DAILY_BUDGET_USD=5` the worst case is $10. Suggested Console limit: $15. Hosting for 2 days is
under a few dollars; a domain is about $12-15 a year.

Code (Claude):
- [x] Usage limits in `app/usage.py`: `PLANS_PER_VISITOR_PER_DAY=3`, `DAILY_BUDGET_USD`, `MAX_CONCURRENT_PLANS`.
  A plan counts when it starts (`/api/plan`, `/api/recommend*`, `/api/wiring`); resume does not; a
  `generation_failed` plan is given back. Visitor = salted hash of the IP plus a signed cookie (no raw IP
  stored); counters in `/data/usage.json`, reset at midnight (Europe/Istanbul). Over the limit: 429 with
  `code` (`visitor_limit`, `daily_budget`, `busy`), worded in en/tr; the page shows plans left today and
  offers the demo. Tests for each limit.
- [x] Data collection (the point of the 2 days): each plan appended to `/data/runs.jsonl` (description,
  language, settings, the spec answers, parts, wiring, check results, repair rounds, time, cost, hashed
  visitor id); a 👍/👎 + optional comment on the result; a line by the send button saying the text and
  results are kept to improve the project (KVKK); a script that exports the runs to Excel
  (reuse `evals/export_xlsx.py`). Today nothing a visitor types is stored, on purpose.
- [x] `DEMO_ONLY=1`: after the 2 days the site stays up and only replays the demo, with no model calls,
  so the LinkedIn link keeps working.
- Done 2026-12-11 (tests in `tests/test_usage.py`): limits as above, plus `PLANS_PER_IP_PER_DAY` (default
  4 x the visitor limit, so clearing cookies does not reset the day but people behind one router still
  get plans); counters and runs on `DATA_DIR`; `/api/usage` (plans left, demo-only, collecting) and
  `/api/feedback`; runs export `evals/export_runs.py`; privacy page `/privacy` (en/tr) linked under the
  send button with the GitHub repo; favicon and a 1200x630 `og.png` (the desk with the wordmark on the
  monitor); `PUBLIC_URL` fills the share tags. The image no longer runs uvicorn with `--proxy-headers`
  and `FORWARDED_ALLOW_IPS=*`: that took the left of `X-Forwarded-For`, which a visitor can forge. The
  WiFi chip is no longer on by default, and a wireless link from the form now means a board (a plain
  circuit has none).
- [ ] Optional bot check: Cloudflare Turnstile on plan start (`TURNSTILE_SECRET`; off when unset).
- [x] Admin: a catalog token field in Settings (kept in this browser) so the owner can check or delete
  learned parts on the live site; today the page never sends `X-Catalog-Token`.
- [x] Share preview: Open Graph / Twitter tags with absolute URLs on the chosen domain, a 1200×630
  preview image and a favicon (LinkedIn card; check with LinkedIn Post Inspector).
- [x] Privacy note page (what is sent to Anthropic / Tavily, what the 2-day run keeps and for how long,
  no raw IPs) and a footer link to it and the GitHub repo.
- [x] Visitor address behind Cloudflare: read `CF-Connecting-IP` and trust only the platform's proxy and
  Cloudflare's ranges, so the per-visitor limit cannot be dodged with a forged header.
- [ ] Rename if the user picks a new name: wordmark, `<title>`, i18n `pageTitle`, README (the repo
  name can stay; GitHub redirects).

The user:
- [ ] Name and domain: buy it at least a day before the post (DNS can take hours); `.app` / `.dev`
  if the `.com` is taken. Check the name for trademarks first.
- [ ] Anthropic Console: a workspace and API key for the site, with a monthly spending limit ($15).
- [ ] Tavily key. The free tier (~1000 searches a month) covers about 400-500 plans; past that the
  researcher is skipped, which would change the collected data, so take a small paid plan if more is expected.
- [ ] Hosting with a persistent disk and one instance (Render / Railway / Fly.io / a small VPS).
- [ ] License choice (MIT suggested), then push `main` so the platform deploys from GitHub.

Launch:
- [ ] One real-model run of the new desk locally (needs the user's OK; about 8-12 model requests).
- [ ] Deploy with `ANTHROPIC_MODEL=claude-haiku-5-5`, the strong model off, the limits and
  `CATALOG_EDIT_TOKEN` set; smoke test on the live URL (health, demo, one real plan, the 4th plan refused).
- [ ] Uptime check on `/api/health`; read the per-plan cost log and the Console usage during the 2 days.
- [ ] After 2 days: export the runs, switch to `DEMO_ONLY=1`, delete the raw runs once analysed.

Other gaps found on the way:
- [ ] GitHub `main` is at Phase 9: push the merged work before the post, or the repo link shows an old version.
- [ ] Branch `phase-16-part-finder` holds three unpushed Phase 18 commits (firmware code writer) that are
  not in `ui-redesign`: decide whether they ship.
- [ ] The Playwright tests run only locally (Windows paths, Chrome channel); CI runs pytest, the mock
  evals and the builds.
- [ ] Mock eval `lora_remote_sensor` fails (the keyword planner skips the waterproof DS18B20).
- [ ] With the new camera the oscilloscope sits behind the left glass panel and the 3D printer behind the
  right one (as in the prototype), so the scope's animated waves are hidden on a desktop: move the scope
  into view or stop animating it there.

The control statistic counts successful **validator reports** (BOM and wiring, e.g. 2/2), because
the backend does not report individual rule executions. Repair totals are labeled repair rounds,
not claimed pin changes. Fonts are bundled locally to keep offline rendering and PDFs deterministic.
The original node-event SSE protocol is unchanged for existing clients. Run the frontend build before
starting FastAPI to serve Maker Desk at `/`; the earlier static UI remains the pre-build fallback.

## Phase 1 — Skeleton & catalog
- [x] Folder structure, `requirements.txt`, `.gitignore`, `.env.example`
- [x] `app/models.py` — catalog models (Component, Pin, BoardPinout) + BOM / wiring / response models
- [x] `catalog/components.json` — every part from spec §4.3, with pins and pitfalls in `notes`
- [x] `catalog/pinouts/*.json` — 8 boards: ESP32-DevKitC, ESP32-S3-DevKitC-1, ESP32-CAM, Pico W,
      Uno R4 WiFi, Nano, Raspberry Pi 5, Nucleo-F401RE (Arduino headers)
- [x] `app/catalog.py` — load, look up, catalog summary for the prompt
- [x] `tests/test_catalog.py`

## Phase 2 — BOM validator
- [x] `app/validator.py` — 12 rules from spec §6
- [x] `tests/test_validator.py` — positive + negative test per rule

## Phase 3 — Wiring validator & pin allocator
- [x] `app/wiring_validator.py` — 20 rules from spec §7
- [x] `app/pin_allocator.py` — deterministic pin assignment
- [x] `tests/test_wiring_validator.py`, `tests/test_pin_allocator.py`

## Phase 4 — Mock pipeline & API
- [x] `app/mock_llm.py` (EN + TR keywords), `app/pipeline.py`
- [x] `app/main.py` — all endpoints from spec §10, input limits, rate limit
- [x] `tests/test_api.py`

## Phase 5 — Frontend & wiring diagram
- [x] `static/index.html`, `static/styles.css` — form, constraints, progress, 5 result tabs, EN/TR
- [x] `static/diagram.js` — board with real header layout, components, helpers, Manhattan wires,
      hover/click, zoom/pan, legend, SVG/PNG/print export
- [x] Connection table, assembly checklist, firmware pin map (Arduino + MicroPython; Python for the Pi)
- [x] `static/app.js` — page logic, BOM edit + re-plan, rail usage bars, exports

## Phase 6 — Claude integration
- [x] `app/prompts.py` — BOM and wiring system prompts (spec §5.4), strict-ready tool schemas
- [x] `app/llm.py` (replaced by `chat_models.py` + `graph.py` in Phase 9) — tool calls, prompt caching, both repair loops, token/latency/cost meta;
      Anthropic + OpenAI-compatible providers; `tests/test_llm.py` with fakes
- [ ] Live run with a real key (free Gemini key first, Claude later) and prompt tuning from the results

## Phase 7 — Evals
- [x] `evals/cases.json` — 20 scenarios, 7 in Turkish, two ambiguous, one prompt-injection
- [x] `evals/run_evals.py` — `--mode llm|mock|hybrid|all`, summary table, results to `evals/results/`
- [x] (a) mock baseline: 21/22 (the keyword BOM misses DS18B20 for "soil temperature" over LoRa)
- [ ] (b)–(e) need a real key: repair off/on, Haiku vs Sonnet (or two free models), LLM vs hybrid wiring
- [x] Results table in README (mock baseline + a 4-case gemini-2.5-flash smoke run; full runs pending)

## Phase 8 — Wokwi export & polish
- [x] `app/exporters.py` — Wokwi `diagram.json` (Markdown + JSON done in Phase 4); `tests/test_exporters.py`
- [x] README: setup in < 5 steps, architecture diagram, diagram screenshot, eval table, safety disclaimer
- [x] Error handling, logging (one INFO line per plan: sizes, rounds, tokens, cost; never the user's text)

## Agent workflow (LangGraph) — agreed 2026-12-08

| # | Node | Kind | Output | On failure |
|---|---|---|---|---|
| 1 | `spec_writer` | LLM | product spec: type, use, link (USB/BLE/WiFi), power, I/O, assumptions, questions | – |
| ⏸ | approval 1 | human (optional) | approved / edited spec | – |
| 2 | `researcher` | LLM + Tavily | must-have / nice-to-have features with sources | skipped in fast mode |
| 3 | `bom_designer` | LLM | BOM | – |
| 3a | `bom_checks` | Python (13 rules) | issues | back to 3 (max 2 rounds) |
| 4 | `bom_reviewer` | LLM | verdict vs request + spec + features | back to 3 (max 2); skipped in fast mode |
| ⏸ | approval 2 | human (optional) | approved / edited BOM | – |
| 5 | `wiring_designer` | LLM or pin allocator | wiring | – |
| 5a | `wiring_checks` | Python (21 rules) | issues | back to 5 (max 2 rounds) |
| 6 | `wiring_reviewer` | LLM | verdict | back to 5; skipped in fast mode |
| 7 | diagram + layout checks | code (browser) | SVG + layout warnings | shown in log and badges |

Python validators stay as hard gates in front of every LLM reviewer.

## Phase 9 — LangGraph foundation
- [x] `app/graph.py` — StateGraph with designer/checks nodes and repair loops; replan starts at `wiring_designer`
- [x] `app/chat_models.py` — `ChatAnthropic` / `ChatOpenAI` behind `ChatTool` (strict tools, caching, effort,
      refusal fallback, HTTP error messages); `app/llm.py` removed; `app/settings.py`
- [x] `/api/recommend/stream` (SSE, one event per node) and live node lines in the log panel
- [x] `tests/test_graph.py` (fake LangChain chat model), `tests/test_chat_models.py` (real classes, fake HTTP)
- [x] Live smoke run with the user's key (2026-12-08: one plan passed end to end)

## Phase 10 — Spec writer + approval 1
- [x] `spec_writer` node, `ProductSpec` model, prompt; BOM designer reads the spec
- [x] Human-in-the-loop with `interrupt()` + in-memory checkpointer; `/api/plan` start/resume with `thread_id`
- [x] Frontend: "approve step by step" option and a spec review panel
- [x] Live check of the spec writer + BOM-from-spec (2026-12-08, gemini-2.5-flash: every step passed first try)

## Phase 11 — Researcher
- [x] `researcher` node with Tavily (`TAVILY_API_KEY`), feature list with sources, cache per product type
- [x] Web text treated as data (prompt-injection rule); fake search tool in tests
- [x] Live check with Tavily + gemini-2.5-flash (2026-12-08: 7 web results, 7 parts, 10 wires, 0 errors, 14.8 s)

## Phase 12 — Reviewers + approval 2
- [x] `bom_reviewer` (structured verdict, feature coverage) and approval 2
- [x] `wiring_reviewer`
- [ ] Live check of both reviewers and approval 2 (needs OK: about 6–9 LLM requests per plan)

## Phase 13 — Layout checks
- [x] `diagram.js`: every connection drawn, no overlapping boxes, routes inside the frame, label collisions
- [x] Layout fixes the checks found: detours around boxes, two-sided pins, lane order by height
- [x] `tests/test_layout.py` runs the checks in Node over every eval case and every board

## Phase 14 — Modes, evals, docs
- [x] Fast vs detailed mode (`depth` on every plan request; page switch, remembered)
- [x] Evals per mode (`--depth fast|detailed|both`, request count and review verdicts per case)
- [x] README: LangGraph section with the real node graph, depth, API fields
- [ ] Live eval run in both depths (needs OK: about 3 requests per case fast, 6–9 detailed)

## Phase 15 — Agent rail and schematic view (user request, 2026-12-08)
- [x] Agent rail at the top of the result: one station per agent (spec writer, researcher, parts
      designer, parts reviewer, wiring designer, wiring reviewer, diagram check, and "You" for each
      approval), live from the progress events, settled from the response; click opens the station's tab
- [x] Rail redrawn as a flow diagram (user: "the agent flow looks bad"): stages as columns, roles as
      rows aligned across stages (CSS subgrid), wires and loops in one SVG measured from the HTML
      nodes; stacked under 780px of container width
- [x] Schematic style for the diagram (default): KiCad-like sheet with frame, zones and title block,
      symbol bodies with pin stubs and numbers, supply/ground wires to the board as power ports;
      "Colour wires" keeps the PCB look; layout checks and tests run in both styles

## Phase 16 — Part finder: parts beyond the catalog (user request, 2026-12-08)
The user's goal: anyone describes any idea and gets a buildable plan; a part missing from the catalog
is looked up, not refused, and the catalog grows while it stays correct.
- [x] `Bom.part_requests`: the parts designer asks for specific, buyable parts the catalog lacks
      (or whose catalog match cannot do the job); `missing_from_catalog` is left for mechanics and
      for requests that failed
- [x] `parts_finder` node (`app/sourcing.py`): Tavily full-text pages for "<part> pinout" and
      "<part> datasheet pin description"; `submit_part` with an exact quote and page number for every
      pin and for the supply range; strong model when configured
- [x] `check_part` (pure Python, one positive and one negative test per rule): PART_IS_BOARD,
      PART_NO_PINS, PART_PIN_NAME, PART_DUPLICATE_PIN, PART_BAD_SOURCE, PART_QUOTE_NOT_FOUND,
      PART_PIN_NOT_IN_QUOTE, PART_NO_GROUND, PART_SUPPLY_UNSUPPORTED, PART_SUPPLY_NOT_IN_QUOTE;
      errors go back to the model for `MAX_REPAIR_ROUNDS`
- [x] Learned parts: `catalog/learned/components.json` with `source` (request, URLs, date, model,
      verified=false), loaded at start, reused by every later plan, never boards
- [x] The designer gets the new parts as a note (not an error) and places them; the finder runs once
      per plan, at most 4 parts; without a search key requests become missing parts as before
- [x] UI: "Part finder" node in the Parts stage, "from the web · not checked by a person" tag with the
      source link in the Parts tab, a "Parts found on the web" list in the overview
- [x] Live check on the sim-racing wheel (2026-12-08, Gemini, fast mode, 2 runs, 12 model requests):
      mechanics stay out of the finder, BTS7960 reused, 0 check errors. Fixes from the runs:
      - a rating is not a model: "24V high-torque motor" is too vague (`has_model_number`); the prompt
        asks for the bare motor (M+, M-) or an encoder motor with a published pinout
      - duplicates: `known_part` also matches model tokens (BTS7960 "High-Power" = "H-Bridge"); the
        duplicate `bts7960_driver_2` the run learned was removed
      - video and social pages (YouTube, ...) are not sources (`is_unfit_source`)
      - an electrical part parked in `missing_from_catalog` before the finder ran is sent back
        (`PART_NOT_REQUESTED`, graph-only: after the finder that list holds failed lookups)
      - mock: "gaz pedalı" no longer adds an MQ-2 gas sensor, "steering wheel" no longer a robot car;
        pedals/steering = potentiometers, paddles = buttons
- [x] Live check that the FFB motor itself is now requested and learned (user's run from the page,
      detailed mode, 2026-12-08): PART_NOT_REQUESTED and PART_REQUEST_INVALID sent the parts back
      twice, then the finder learned rs775_dc_motor, e6b2_cwz6c_encoder and s_240_24 (BTS7960 known).
      The wiring failed MISSING_POWER through every round: the S-240-24 had learned its mains input
      (AC/L, AC/N 88-264 V) as power_in pins nothing can feed, and Gemini Pro spent its 16k output
      tokens on that impossible task. Fixes: `PART_MAINS_PIN` (no pin or supply above 60 V; a mains
      supply is learned like the adapter, DC side only) and `PART_OUTPUT_CURRENT` (power_out pins
      carry `max_current_ma`, quoted with a unit, so rail checks see a 10 A supply under a 49 A stall).
      The bad s_240_24 was deleted through `DELETE /api/learned` so the next plan learns it again.
- [ ] Gemini prices: `PRICES` lists Claude only, so paid Gemini runs show $0 (user is on a paid key)
- [x] A way to mark a learned part as verified (and to delete a wrong one) from the page:
      `GET /api/learned`, `POST /api/learned/{id}/verify`, `DELETE /api/learned/{id}`; Parts tab shows
      the pins to check, "Mark as checked" / "Delete from catalog"; edits only from localhost or with
      `CATALOG_EDIT_TOKEN`
- [x] Electronics only (user, 2026-12-08: the designer asked the finder for a steering wheel rim and
      "mechanical layers"): `PartRequest.connects` must name 2+ wires, and `screen_request` refuses
      requests that name only mechanical words (EN + TR); refused requests become missing parts with
      no search and no model call
- [x] Fix (user run, 2026-12-08: "Force feedback DC motor" ended as "not found"): a bare motor has
      two unlabelled terminals, so no page quote names "M+" and `check_part` could never pass one.
      Bare two-terminal loads now take M+/M- by convention and must quote their rated voltage and
      stall current instead (unit-aware: 18 A is 18000 mA, not 18; PART_LOAD_PIN_NAME,
      PART_LOAD_NO_RATING, PART_LOAD_NO_CURRENT, PART_CURRENT_NOT_IN_QUOTE); their searches ask for the
      datasheet and stall current, not a pinout. BOM rule 13 `PART_REQUEST_INVALID` sends vague
      requests (no model, size or rating), mechanical ones and ones without wires back to the parts designer;
      the finder keeps the same screen as a last gate. The page splits "looked up but not found" from
      "outside the wiring plan" (mechanics)

## Proposed next (2026-12-08; after Phase 16)
- Phase 17 — EDA export: KiCad first (schematic `.kicad_sch` with global net labels, or a netlist
  `.net`), Altium through a format it imports (Protel/ASCII netlist); needs footprint/symbol mapping
  per catalog part.
- Phase 18 — Coding agent: firmware starter code (Arduino / MicroPython) from the pin map as one more
  designer node, checked by code (compile with `arduino-cli` / `mpy-cross` where available).
- User test feedback goes here first, before either phase.

## Stabilisation before the code writer (branch `pre-code-stable`, user request 2026-12-09)
Branch from `b996451` (Phase 16, before Phase 18): request -> spec -> research -> parts -> wiring ->
diagram, without the code writer. Goal: that pipeline works cleanly, checked on real hobby projects.
- [x] Branch, full suite and mock evals green (426 tests, 21/22); API, SSE stream, plan/resume, exports and
      the page checked in mock mode (headless Chrome)
- [x] `evals/hobby_cases.json`: 50 hobby projects (20 easy, 20 medium, 10 hard; EN + TR) with the expected
      design in `expect`. New checks: `must_include_like` (regex on part id + name, for parts the finder
      learns under its own ids) and `min_count`
- [x] Runner: `--workers`, `--responses DIR` (full response per case, saved first), `--reuse` (score a
      saved response instead of paying for it again), `--tag`; stops on HTTP 401/402/403 and marks the rest
      "not run". `evals/export_xlsx.py` writes the Excel (Summary, Projects, Wiring, System issues)
- [ ] Live run 1 (baseline code `b996451`, detailed): 37 of 50 done. Gemini 2.5 Flash: 21 (all easy +
      m01) until the prepaid credits ran out (HTTP 402); a new free-tier key cannot use 2.5 Flash, so m02 ran
      on gemini-3.5-flash (free tier: 20 requests a day per model); m03-m17 on Claude Haiku 5.5 (no strong
      model, $0.47). By hand: easy 16 correct / 3 partial / 1 wrong; medium so far 5 / 4 / 8 (Haiku: 3 / 4 / 8)
- [x] Fixes from run 1 (each with tests; details in `evals/results/hobby_review.json`, sheet "System issues"):
      relay-switched supply no longer MISSING_POWER; a divider reading a battery rail is not a PIN_CONFLICT;
      new rules SELF_CONNECTION and SHORTED_PART (a bypassed switch); strong model 32k output budget and
      medium thinking on Gemini (it ran out of tokens); prompts against over-design (unrequested battery,
      switch, buzzer, extra LEDs); invented research URLs dropped by code instead of a repair round;
      accessories ("enclosure for the board", "USB cable") no longer PART_NOT_REQUESTED; learned pin names
      with a dash written as "-"; diagram moves a box off a line where two wires overlapped; mock fixes
- [x] Fixes from the Haiku run (I15-I23): Gemini thinking tokens counted (usage); runner waits out HTTP 429
      and stops on a daily quota; power toggle switches followed like relay contacts (no false MISSING_POWER,
      a spare COM-NC wire is not SHORTED_PART, one free SPDT throw is fine); new errors VIA_NOT_HELPER (a
      switch named in `via`) and QUANTITY_NEEDS_INSTANCES (2 motors / 3 buttons on one BOM line); curated
      `keypad_4x4_membrane` and `stepper_28byj48_uln2003`; part finder no longer reads "(for 28BYJ-48)" as the
      part's own model; an answer cut off at the output limit is a repair round (TRUNCATED), not a failed plan
- [x] Haiku on all 50 (this branch, after I15-I23; Claude Haiku 5.5 only, no strong model): 37/50 pass the
      checks (easy 19/20, medium 14/20, hard 4/10), 38/50 correct by hand, final wiring valid in 88%; $1.05
      in all, about $0.02 per project. Merged result: `evals/results/2026-12-09_llm_claude-haiku-5-5_hobby-haiku-all.json`,
      Excel `evals/results/hobby_projects_v3.xlsx` (run 1 next to the Haiku run)
- [x] Fixes from the Haiku run (I25-I32, each with tests): `known_part` no longer reads "4-pin" / "4-wire" /
      "24-bit" / "128x64" / "V3.0" as model numbers and ignores models inside parentheses of a holder
      (shield, kit); curated `hx711`, `pca9685` (16 channels), `led_strip_12v`, `led_strip_rgb_12v`, `fan_12v`,
      `nema17_17hs4401`, `rain_gauge_tipping_bucket`, `adapter_12v_3a`; a bridge sensor fed below its
      recommended excitation is the warning LOW_EXCITATION; antennas are accessories, not looked up; the
      part finder gets a second pass for requests not seen before; the MISSING_POWER hint leaves out what
      the part feeds itself; research and wiring prompts carry a `<language_sample>`; a wrongly shaped
      part answer is a repair round, not a crash; the runner saves the traceback of an exception
- [x] Re-run of the 13 Haiku failures after I25-I32 ($0.34): 47/50 overall (easy 20/20, medium 20/20,
      hard 7/10), final wiring valid in 94%. e06 and m19 were valid designs the checks did not accept (checks
      widened). Final result: `evals/results/2026-12-09_llm_claude-haiku-5-5_hobby-haiku-final.json`
- [x] I33: curated `lm2596_buck`, `vehicle_12v_supply`, `battery_pack_4xaa`, `load_cell_bar` for the three
      left (h06 car tracker, h07 hexapod, h09 beehive scale); these three are not re-run yet
- [x] Second set, `evals/hobby_cases_2.json` (50 new projects, checked by the user), on Haiku: 35/50 pass,
      38/50 after three checks were widened for valid designs (on-board LED, camera motion detection, a
      larger 5V supply); $1.13, about $0.02 per project. Excel `evals/results/hobby2_projects.xlsx`, review
      `evals/results/hobby2_review.json`
- [x] Fixes from the second set (I34-I36, each with tests): curated `reed_switch`, `water_level_sensor`,
      `battery_pack_3xaa`, `battery_pack_2s_18650`, `adapter_6v_5a`, `ptc_heater_12v`, `model_railway_track`;
      the part finder refuses an adjustable output range (PART_OUTPUT_RANGE) and gives the set value; a
      divider watching a rail that also feeds a load is one signal (no PIN_CONFLICT)
- [ ] Next: re-run the 12 failures of the second set and h06/h07/h09 of the first
- [x] Third set, `evals/hobby_cases_3.json`: 50 projects chosen to be hard to get right (5V signals into
      3.3V boards, no ADC on the Pi 5, ADC2 with WiFi, same I2C addresses, ESP32-CAM pin budget, high-current
      and mains loads, 36V/4S/3S batteries, two boards in one project, a vague request, a prompt injection).
      Each case has a `risk` line; Excel for review `evals/results/hobby_cases_3.xlsx`
- [ ] Third set: the user reviews the Excel, then run it on Haiku and fix what it finds

## Plain circuits without a microcontroller (user request 2026-12-11)
Every request came back as a board design, even "make an LED blink". Simple jobs now get a plain circuit
(555, comparator, CMOS logic, transistor); a board stays for anything that needs code. Built from a review
of `Wirewise_RAG_Veri_Rehberi.pdf`: its topology base, real pin data, rule checks, architecture lock and
architecture evals were taken; embeddings, chunked books and a separate architect agent were not (see
the decisions log).
- [x] `catalog/topologies.json`: 30 plain-circuit records in our own words (function, blocks, parts,
      formula, design, constraints, when a board is better, source URL, `review_status`), 8 with a
      reference circuit (BOM + wires) that passes every check
- [x] `app/topology.py`: BM25 search with Turkish letter folding, `architecture_hint` (board / wireless /
      display words → mcu; "without Arduino", 555, LM393 → mcu_less); new first node `topology_search`
- [x] Spec writer is the architect: `architecture`, `topology`, `architecture_why` in the spec, approved
      in the existing spec pause; the form's "No board" and a named board override the model;
      UNKNOWN_TOPOLOGY and ARCHITECTURE_CONFLICT (wireless link without a board) are spec errors
- [x] Catalog: NE555, LM393, LM358, CD4017B, 74HC14, CD4013B, BC547, LDR, 9 V battery, active buzzer,
      parametric `resistor` / `capacitor_*` / `potentiometer` (`value_unit`, value per BOM line,
      `app/units.py`); package pin numbers from the datasheets
- [x] BOM rules: ARCHITECTURE_LOCK (a repair may not add a board to an mcu_less plan), NO_SUPPLY,
      VALUE_MISSING, VALUE_INVALID. Wiring rules: LED_NO_RESISTOR, LED_OVERCURRENT, OUTPUT_OVERLOAD,
      OPEN_COLLECTOR_NO_PULLUP, UNUSED_CMOS_INPUT, FLYBACK_MISSING, FLOATING_GROUND without a board,
      TIMING_555 (frequency / pulse length) and TIMING_555_R1; `analog_in` pin type
- [x] Diagram without a board: the main IC (`layout_hub`) sits in the middle with its DIP pin order
      (`Catalog.hub_pinout`); the research step and the wiring reviewer skip (`mcu_less`, `nothing_to_wire`)
- [x] Mock: plain circuit only when a reference circuit clearly matches; `evals/architecture_cases.json`
      (10 analog, 10 logic, 10 embedded) with `unneeded_mcu_rate`, `missing_mcu_rate`, `wrong_topology`;
      mock 20/30, other sets unchanged (21, 25, 15, 12); `tests/test_plain_circuits.py`
- [ ] The user reviews the 30 topology records (all `draft`) and the new catalog parts' pin numbers
- [ ] Live A/B on `evals/architecture_cases.json` (needs the user's OK for the API cost)

## Decisions log
- 2026-12-12: Separate devices are a `device` field per part, not one BOM per device: the graph, the
  checkpoint, the approval pauses and the API stay one plan. Each device is checked with the unchanged
  one-board rules. In a multi-device plan the board instance is `board_<device>`; code finds boards by
  category. The devices come from the spec writer (the user approves them), not from the parts designer.
- 2026-12-11: No embeddings or vector store for the topology base: 30–50 short records are searched
  with BM25 in pure Python (deterministic, testable, no new dependency). No separate architect agent:
  the spec writer already reads the request first and the user already approves its spec. Records in
  `draft` are still offered; only `rejected` ones are left out. A topology names only curated parts;
  learned ones go in its `part_requests` so a fresh install can still build it.
- 2026-12-12: **Reversed the 2026-12-08 decision** (user: "they can all be in one folder"): `catalog/learned/` is
  committed and copied into the image, so the seeded parts reach the public site. A server with an empty
  `WIREWISE_LEARNED_DIR` starts from it; one whose volume already holds learned parts keeps its own file.
  The parts stay `verified: false`; `tests/test_learn_part.py` checks the committed file.
- 2026-12-08 (reversed 2026-12-12): Learned parts stay out of git (`catalog/learned/` is ignored): they are web-sourced and
  unverified, and change with every plan. Each install learns its own. A part a person has checked
  (marked verified) is promoted by hand into `catalog/components.json`, with pins and notes, so the
  repo catalog stays hand-checked.
- 2026-12-07: Project named **Wirewise**; repo `github.com/tariktek/wirewise`.
- Pin type `passive` added (resistors, diodes, capacitors, buttons, LEDs) — spec §4.1 has no type for them.
- Board caps `power`, `ground`, `control`, `nc`, `camera` added so every header pin can be drawn.
  GND/3V3/5V/RST may repeat on a header; signal pin names are unique.
- Component fields added: `provides` (wifi, level_shift, i2c_mux, external_5v_supply, ...),
  `onboard_pullups`, `capacity_mah`, `value`; pin fields `max_current_ma`, `tie_to`.
- Pinout fields added: `pin_matrix`, `uart_count` (peripheral UARTs, console excluded), pin `alias`
  (MCU port name, e.g. Nucleo D13 = PA5). `layout.pins_per_row` is per row, plus a `connector` row
  for camera connectors (ESP32-CAM, Pi 5 CAM0/CAM1).
- Two-element voltage lists are ranges `[min, max]`; one element is a fixed voltage.
- Extra parts beyond spec §4.3: `dc_motor_tt`, `led_5mm`, `push_button`, `potentiometer_10k`
  (robot car eval scenario and Wokwi export need them), plus `mt3608_boost` (Li-ion -> 5V; nothing
  else in the catalog could power a 5V board from one cell). Catalog: 57 parts, 8 boards.
- `Bom.connectivity` (`wifi`/`ble`/`lora`/`lte`) added to the `submit_bom` output so validators know
  whether WiFi is in use (ADC2 rules); `constraints.wireless` is the fallback.
- BOM validator details: I2C conflicts use bipartite matching over each part's address pool (catches
  overlapping pools like INA219 + SHT31); "external supply" = a part providing `external_5v_supply`,
  `battery` or `regulator_adjustable`; battery runtime assumes 80% usable capacity, no sleep.
- Power rails: `voltage` is optional (input-only pins like VIN/VSYS) and `accepts: [min, max]` says what an
  external supply may feed in. TP4056 IN+/IN- and relay COM/NO are optional pins (module USB input; the
  relay may switch a load that is not in the catalog).
- Wiring validator builds two net types: electrical (copper) for voltage/power/ground/pull-up rules and
  logical (also through divider IN/OUT, level-shifter HVn/LVn, series resistor) for capability, conflict
  and bus rules. A pass-through via annotation (`via: [div1]`) also counts as a level fix.
- Inputs (`digital_in`) may be tied to a rail or GND (e.g. TB6612 STBY, INMP441 L/R): not a type mismatch.
  Same-direction UART pairs are reported as `UART_NOT_CROSSED`, not `SIGNAL_TYPE_MISMATCH`.
- `RAIL_OVERCURRENT` sums *peak* currents, includes loads behind relays and motor drivers, and skips
  rails that an external supply feeds.
- Mock mode is used when `MOCK_LLM=1` **or** no `ANTHROPIC_API_KEY` is set, so the app always runs.
  Generators share one interface (`bom()`, `wiring()`): mock, Claude, and hybrid (Claude BOM +
  allocator wiring) for the eval experiment.
- API details not fixed by the spec: `/api/wiring` body is `{bom, constraints}`; `constraints.board`
  accepts `"auto"`; `/api/export/{fmt}` takes a full recommend response; Wokwi export returns 501 until
  Phase 8; rate limit is configurable via `RATE_LIMIT_PER_MIN` (default 10).
- ESP32-DevKitC pinout uses the real V4 positions (GPIO22 at right 3, GPIO21 at right 6);
  the spec §4.2 snippet was illustrative only.
- Frontend: page logic lives in `static/app.js` next to `diagram.js` (spec §3 lists only index.html,
  styles.css and diagram.js; one inline script would be ~700 lines). Deep links `?q=&board=&tab=&lang=`
  fill and submit the form. In mock mode the first example runs on load.
- Diagram: wires go straight to the board's real power pins instead of drawing breadboard-style
  supply rails (spec §8): it matches what the user physically wires. Two-row headers
  (Pi 2x20, Arduino top/bottom) are drawn rotated as left/right rows; camera connectors sit under the
  right row. The figure height follows the drawing's aspect ratio.
- Rail usage bars are computed in the browser with the same rule as `RAIL_OVERCURRENT` (peak sum,
  loads behind relays/drivers, skip externally fed rails); typical current is shown too.
- LLM providers: `LLM_PROVIDER=anthropic` (Claude, default) or `openai` (any OpenAI-compatible
  endpoint; Gemini AI Studio by default, also Groq/OpenRouter) so development can use a free key.
  The model name for free providers comes only from `.env` (`python -m app.llm models` lists them).
- No forced `tool_choice`: Claude Sonnet/Opus 5.5 reject `tool`/`any` with a 400 (spec §5.1 asked for
  it). Every provider gets `auto` (Claude) or `required`→`auto` fallback (OpenAI-compatible) plus a
  strict schema and an explicit instruction; a turn without the tool call is re-asked and counts as a
  repair round. Claude Sonnet/Opus 5.5 requests carry the server-side refusal fallback (beta, "default").
- Tool schemas are strict-mode friendly: every field required, objects closed, no numeric limits.
  `firmware_pin_map` is sent as `[{name, pin}]` and buses as `pins: [{role, pin}]`; `app/llm.py`
  converts them back to the spec's shapes. `submit_bom` also carries `connectivity`.
- Both system blocks get `cache_control`; the BOM one (rules + catalog, ~22k chars) is the one that
  pays off. `StepMeta.cache_write_tokens` added for the cost estimate. Prices live in `app/llm.py`;
  unknown (free-tier) models cost 0.
- Eval checks beyond spec §12: `board_cap` and `pin` may be lists (any of), `min_questions`,
  `safety_warning`, summary language vs case `lang`, optional per-case `constraints`.
  `wiring_must_have` follows logical nets (through dividers/shifters) and is skipped when the part is
  absent (inclusion is `must_include_any`'s job). Input-only ESP32 pins count for digital inputs.
- "First try" = the case passes and no step's first answer had validator errors
  (`StepMeta.initial_error_codes`, which also feeds the "most frequent error codes" table).
- `tests/conftest.py` forces `MOCK_LLM=1` and removes API keys for every test, so a developer's `.env`
  can never make the suite call a real API.
- Swapping a part in the Parts tab renames its instance id after the new type (e.g. `sht311`); the board
  keeps `board`. Mock alternatives: BME280 → SHT31 and ESP32-DevKitC → Pico W.
- Wokwi export: board and part pin names come from Wokwi's own sources (wokwi-boards `board.json`,
  wokwi-elements `pinInfo`). Unsupported parts/boards are left out and listed in the `X-Wokwi-Skipped`
  header, which the page shows. UNO R4 WiFi is exported as an Uno (same header). ESP32 flash pins
  GPIO6-11 are not mapped. Board GND wires are spread over the GND pins. A resistor named only as
  `via` (never wired itself) is put in series on that wire.
- Joystick (KY-023) added to the catalog. Parts with several analog outputs count one ADC channel per
  required `analog_out` pin in `INSUFFICIENT_ADC`.
- Pin field `needs_pullup` (push button, joystick SW): the allocator keeps those pins off input-only
  pins (ESP32 GPIO34-39 have no internal pull-up), and the new wiring rule `INPUT_ONLY_NO_PULLUP`
  (warning) flags it when no pull-up part is on the net.
- Frontend log panel under the form (open on wide screens): one entry per request with model, repair
  rounds, tokens, timing, check counts, missing parts and errors; built from the response `meta`, so
  no server logs are exposed. A notice above the tabs says when parts are not in the catalog or the
  plan has no wires.
- BOM prompt: design the complete device a beginner means (use, USB/BLE link, power, feedback), record
  each such addition in `assumptions` and ask about the main open choice. `native_usb` added to Pico W
  and UNO R4 WiFi (both can be USB HID). Eval cases `joystick_tr` and `usb_gamepad` cover it.

- Phase 9 (LangGraph): the repair loop became graph edges (designer → checks → designer). Conversations
  are stored in the state as LangChain messages so a checkpointer can pause/resume them. `Generator`
  is now a small config (`bom_llm`, `wiring_llm`; None = offline). Anthropic `strict` is set on the tool
  dict (LangChain drops `bind_tools(strict=True)` for Anthropic-format dicts). The anthropic SDK now ships
  `httpx2`; tests inject `httpx2.MockTransport`. Gemini via `ChatOpenAI` does not echo thought signatures:
  fine for gemini-2.5-flash, Gemini 3 models may need `langchain-google-genai` for repair rounds.

- Phase 10 (spec writer): the graph is now spec → [approval] → BOM → wiring. `ProductSpec` has
  `product_type, summary, use, environment, inputs, outputs, link, power, assumptions,
  clarifying_questions` from the model plus `answers` written only by the user. `link` values:
  `usb_serial, usb_hid, ble, wifi, lora, lte`; `power`: `usb, adapter, battery, battery_solar`.
  The spec reaches the BOM designer in `<product_spec>` tags (data, and it wins over the description).
  The spec fills gaps in the form constraints for the checks (`spec_constraints`: battery from `power`,
  `wireless` when the spec has exactly one wireless link); the form always wins. Every request runs the
  spec writer (one more LLM call); `/api/recommend/stream` never pauses, `/api/plan` pauses when
  `approve` has "spec". Paused threads live in one `InMemorySaver` for an hour (`pipeline.THREADS`),
  and are deleted when the plan finishes or fails. Offline, `mock_spec` reads the spec off the keyword
  BOM, and the mock BOM reads the user's spec edits (added inputs/outputs and answers as keywords,
  power/link as constraints), so the review step can be tried without a key.

- Phase 11 (researcher): three nodes after the spec (and its approval): `research_search` (plain code:
  two Tavily queries from the spec's `product_type`, "<type> must-have features" and "DIY <type>
  electronics build parts", 5 results each, merged to at most 8 by URL, content cut to 700 chars),
  then `research_designer` / `research_checks` (tool `submit_research`: `must_have` and `nice_to_have`
  features with `why` and `sources`). Tavily is called over plain httpx (bearer key, `search_depth: basic`,
  1 credit each) rather than `langchain-tavily`: one small request, testable with `httpx.MockTransport`.
  Results are cached per normalized query for 24 h in-process ("cache per product type").
  Checks: `RESEARCH_UNKNOWN_SOURCE` (cited URL not among the results), `RESEARCH_EMPTY` (results but no
  must-have), `RESEARCH_TOO_MANY` (> 8 per list) are errors fed back for repair; `RESEARCH_NO_SOURCE` is a
  warning (experience-based features are allowed). Without `TAVILY_API_KEY`, with no results, or when the
  search fails, the researcher is skipped (`Research.skipped` says why) and the BOM comes from the spec
  alone: research never blocks a plan. Offline (mock), the spec's inputs/outputs become the must-haves.
  The BOM designer gets the features in `<research>` tags without URLs (it does not need them).
  `RecommendResponse.research.sources` lists the results the researcher saw; the page shows them as
  numbered links (http/https only).

- Phase 12 (reviewers): `bom_reviewer` runs after `bom_checks`, `wiring_reviewer` after `wiring_checks`;
  both use one tool, `submit_review` (`verdict`, `summary`, `issues[severity major|minor]`, `coverage` of
  the must-have features; coverage is cleared for the wiring review). Only `revise` **with a major
  issue** sends the step back (code decides, not the verdict alone), as a tool-error message in the
  designer's own conversation, at most `MAX_REVIEW_ROUNDS` (default 2) times per reviewer; the
  validator repair budget is separate. Validators stay hard gates: a reviewer is skipped
  (`checks_failed`) when its checks still have errors, and also offline, for allocator wiring and
  without a board. A reviewer answer that is not a usable tool call is recorded as `unusable` and
  never stops the plan (no repair loop for reviewers). Each review is a fresh conversation (it sees
  the latest answer only). The BOM reviewer gets the description, spec, must-have features, the BOM,
  validator warnings and a compact catalog list (`id (name)`); the wiring reviewer gets the BOM,
  the wiring and warnings, not the pinouts (the validators own pin rules). `initial_error_codes`
  keep the model's very first answer even after a review round.
  Approval 2: `bom_approval` (stage "bom") pauses after the BOM review; the `interrupt` event carries
  a partial response (`data`: BOM validated, no wiring) so the page reuses the Parts tab: remove/swap,
  then "Approve parts and plan wiring" resumes with `{bom}` (null = unchanged). Responses carry
  `reviews: {bom, wiring}`; the page shows verdicts, issues and coverage in Overview and a badge when
  a reviewer still asks for changes. Evals: `--no-review`.
- Phase 13 (layout checks): `checkLayout(model, layout)` in `diagram.js` is pure (plain data in,
  `{level, code, message, instance_ids}` out, like the validators): `LAYOUT_WIRE_NOT_DRAWN`,
  `LAYOUT_PIN_NOT_SHOWN`, `LAYOUT_BOX_OVERLAP`, `LAYOUT_WIRE_THROUGH_BOX` (wires are drawn under the
  boxes, so a run through a box looks like it ends there), `LAYOUT_OUT_OF_FRAME` (errors),
  `LAYOUT_WIRE_OVERLAP`, `LAYOUT_LABEL_COLLISION` (warnings). Label widths are estimated from the font
  size (0.6 em mono, 0.58 em sans); `draw()` and the checks share one label list, and part ids and names
  are clipped to their box. The first run over the eval cases found 14 wires under boxes and 30 shared
  runs; fixes: a pin wired both toward and away from the board gets its own row with a pad on both
  edges; a same-side wire picks the gap whose runs clear the columns in between, else a detour with two
  lanes and a run between the boxes; lanes in a gap are ordered so that a run joining from the board side
  sits nearer the board than one joining from the far side at the same height. Board-to-board wires are
  now drawn (they were skipped). Tests run `static/diagram.js` in Node (`tests/js/check_layout.js`,
  skipped without Node) and also render each plan into a stub host. The page lists layout issues
  under the diagram; they are drawing problems, not wiring errors, so they do not touch `validation`.
- Phase 14 (depth): `depth: "fast" | "detailed"` (default detailed, so existing clients keep every
  node) on `/api/recommend`, `/api/recommend/stream`, `/api/plan` and `/api/wiring`; stored in the
  graph state, so a paused plan keeps it across resume. Fast keeps the spec writer and every repair
  loop; it skips `research_search` + researcher and both reviewers. They are skipped inside the nodes
  (reason `fast_mode`) rather than routed around, so responses and progress events keep one shape.
  `meta.depth` echoes it; `StepMeta.calls` counts model requests per step (first answer, repairs and
  review rounds), and the eval runner reports `avg_calls`. A wiring re-plan from the Parts tab uses
  the depth of the plan it edits. Mock evals: 21/22 in both depths.
- Phase 15: the schematic is a drawing style, not new data: `buildModel(..., style)` marks every edge
  that touches a board supply/ground pin as a power port (net = board pin name), so those wires get
  no lane; gaps reserve room for port symbols on either side. Colours follow KiCad's default theme
  (paper #f5f4ef, symbols #840000 on #ffffc2, wires #008400, text #006464) in both page themes, as
  a printed sheet would. Pin numbers: header index for the board, catalog pin order for parts.
  The agent rail replaced the form's progress list; it reads the same SSE events as the log panel.
- Fix (2026-12-08): a repair or review round on Gemini failed with HTTP 400. Gemini signs each
  function call (`extra_content.google.thought_signature`) and checks the signature when the call is
  replayed; langchain-openai drops it when it parses the answer. So for `kind="openai"`,
  `ChatTool.feedback` now sends the previous call back as assistant text (`submit_bom({...})`) and
  the errors as a user message. Claude keeps the tool_result turn. Before Phase 9 the raw SDK echoed
  the whole message, and every live run since had passed the checks on the first try.
- Model routing (2026-12-08, user: "keep this model for easy projects, a stronger one for hard
  ones"). Hard is measured, not guessed: after the parts are known, a wiring job with 7+ parts or 24+
  required pins starts with the strong model (eval cases: easy ones need 4-17 required pins, robot car,
  LoRa sensor and sim-racing wheel 24+). Any parts list or wiring plan that still fails after the usual
  repair rounds gets one more round with the strong model, which sees the same errors. Parts are not
  routed by size (nothing to measure before they exist). Gemini defaults to gemini-pro-latest (gemini-2.5-pro answered HTTP 404 to this key although it is listed); if the key
  cannot use it, the usual model answers and `strong_error` says why. Tokens are split per model so
  the cost uses each model's price. Also: a second resume of a running plan is refused (409), and
  the page runs one plan at a time (a double click on "approve" had run the same plan twice).

## Boards for drones, rovers and STM32 (2026-12-11)
User: "drone or car projects get an ESP32; there is no STM32 series or ArduPilot-style board".
- [x] Boards: `blackpill_f411`, `bluepill_f103` (dual_row), `pixhawk_6c` (new layout type `connectors`:
      sockets grouped, pin 1 first; the diagram draws it like two header rows).
- [x] Flight parts (curated): `esc_30a_blheli`, `brushless_2212_920kv`, `lipo_3s_2200`, `holybro_pm02_v3`
      (`provides` inline_power: the validator joins IN+/OUT+ and IN-/OUT- into one net), `holybro_m10_gps`,
      `elrs_receiver`.
- [x] Validator: a dedicated socket pin (UART, motor output, I2C) takes its own signal without being a
      GPIO (`DEDICATED_CAPS`). Battery runtime under an hour is given in minutes.
- [x] Prompts: aircraft and GPS-mission rovers get a flight controller (ArduPilot/PX4), simple robot cars
      keep a microcontroller; "STM32" means Black Pill or Nucleo. Wiring rules for the sockets.
- [x] Mock: drone words pick the Pixhawk and a full quad BOM; `pin_allocator.plan_flight` wires it
      socket by socket (zero errors). "Black Pill" no longer matches the Turkish "pil" (battery).
- [x] `evals/board_choice_cases.json` (8 cases, `--cases`): mock passes 7/8; the GPS rover case needs the
      LLM (the mock has no rover rule). Live run not done yet.
- [ ] A person checks the three new pinouts against the boards (pin 1 end of the Black/Blue Pill
      headers, Pixhawk I2C pull-ups).

## Catalog growth before go-live (2026-12-11)
User: "162 parts will be too few on a public site; grow it so the model does not improvise".
- [x] The parts designer no longer gets the whole catalog in full: `Catalog.prompt_summary(focus)` gives the
      boards, the curated supplies/helpers/ICs and the 60 parts that fit the request (BM25 over names,
      measures and notes, with a Turkish->English glossary) in full, and every other part as one `id: name`
      line. 153 parts: ~22.5k -> ~8-15k tokens; 1000 parts would have been ~150k. `graph._catalog_focus`
      builds the query from the request, form, spec and research.
- [x] Seed list `catalog/seed/parts.json`: 367 common maker parts in 13 groups (environment, motion and
      position, input, health, vision, displays, actuators and drivers, switching, audio, radio and buses,
      power, logic ICs, maker tools). Names only, no pins. Tested: every seed passes the request screen and
      none shadows another by model number (dropped A3144 = KY-003, renamed a few).
- [x] `scripts/seed_catalog.py`: runs the part finder over the list (same quote checks as in a plan),
      resumable (`catalog/seed/progress.json`), `--dry-run` counts requests, stops at the search limit.
      Full run: at most 734 web searches and 367-1101 model requests.
- [x] `scripts/learn_part.py`: the same learning without API cost (user: "do it here, I don't want to pay
      for Haiku"). In a Claude Code session: web search, `fetch` saves the pages as text, `grep` shows the
      pin lines, Claude writes the `submit_part` answers with exact quotes, `learn` runs `check_part` and
      learns only what passes (`source.model` = the session model). Same progress file. Tested in
      `tests/test_learn_part.py`.
- [ ] Learn the seed list in batches with `learn_part.py`. Batch 1 (2026-12-11), all from HTML pin tables:
      AHT20, DHT11, GY-BMP280, LCD1602 I2C, HC-05, L298N, MG996R, nRF24L01+. Batch 2: MG90S, MAX7219
      matrix, HC-06, MAX6675, ADS1115, PAM8403, IRF520 module (15/367). L298N's 5V pin is stored as an
      optional logic supply input: no page rates the 78M05 output current. `tests/test_learn_part.py` also
      checks the committed learned file (sourced, no board, no curated id, ground with a supply, I2C address).
- [ ] Wave of 6 parallel subagents (2026-12-11/12; each one `check`s its answers, then a single `learn`
      run): environment 32/32, switching + maker tools 23/30, displays + audio 30/31, actuators 21/32
      learned, motion 31/32, radio + health + vision 31/34. Left out: parts whose pins or stall current no
      fetchable page gives, contradicting pages, mains-only parts (BTA16 triac; MOC3021 keeps its LED side
      only), pumps with only a working current, the SIM7000G (only an Arduino shield with Uno pin names),
      the FS1000A kit (two boards: learn as two parts). Catalog: 335 parts (102 curated + 233 learned);
      206 of 367 seeds tried. Left for a second wave: input (34), power (39), logic ICs (33), the rest of
      environment and motion and actuators.
- [ ] `known_part` false matches from chip names in a learned part's name: "PCF8574 expander" matched
      the LCD1602 backpack, "Ra-02 SX1278" matched the Ebyte E32. Fixed by renaming those two; a rule is
      needed (e.g. ignore model tokens a part only uses or contains, or require the same category).
- [x] `catalog/learned/` is committed and in the image (2026-12-12 decision): the seeded parts reach the
      public site.
- [ ] At go-live: decide how parts seeded after the first start reach a server whose volume already has
      its own learned file (merge new ids on start, without bringing back parts a person deleted).
- [ ] The live part finder learned a board (Raspberry Pi Zero 2 W, typed `ic`): removed by hand on
      2026-12-12. `check_part` refuses only `category == "board"`; it needs a board check that does not
      also refuse board accessories (a Pi power supply, a Pi camera).
- [ ] Multi-channel boards (4/8-channel relay modules) have one COM/NO/NC per relay, but pages name them
      once ("COM (Common)"), so `COM1`..`COM4` fail the quote check. Needs a rule (e.g. a channel suffix
      allowed when the page states the channel count) before those seeds can be learned.
- [ ] (Optional) the API path `seed_catalog.py` for what is left, with the user's OK (live LLM + Tavily).
- [ ] A person checks the most used learned parts (`/api/learned`, `verified`).

## More than one board (user request 2026-12-12)
The drone + Raspberry Pi plan had 37 errors, ~33 from one cause: Wirewise assumed one board per plan.
The user pointed out that RF projects need two processors too (transmitter + receiver). Two needs, two fixes:
separate devices (no wire between them) first, a second board inside one device (flight controller +
companion computer) second.

**Phase 0 — drone report fixes**
- [x] Dual-role pins: `ComponentPin.alt_types` (TF-Luna `RXD/SDA` is uart_rx or i2c_sda); the wiring
      validator takes the role the wiring gives it (`_pick_role`). `SUBMIT_PART`, `to_component`, the
      learned TF-Luna entry and `WIRING_RULES` know it.
- [x] `BUS_SPLIT` false alarm on boards with several default I2C sockets (Pixhawk GPS1 + I2C).
- [x] Wiring messages name the real board instance, not a hard-coded `board`.

**Phase 1 — separate devices**
- [x] `Device`, `ProductSpec.devices`, `Bom.devices`, `BomComponent.device`; boards `board_<device>`.
- [x] `app/devices.py`: per-device dispatch in `validate_bom` / `validate_wiring` (findings prefixed
      `[device]`), `DEVICE_UNKNOWN`, `CROSS_DEVICE_WIRE`, `RADIO_UNPAIRED`; tests in `tests/test_devices.py`.
- [x] Prompts: spec writer fills `devices`; parts designer one board, power and matching radio per device,
      every part's `device`; wiring rules (every board's pinout under `"boards"`, no wire between devices).
- [x] Graph: `tidy_bom` copies the spec's devices into the BOM; `Catalog.wiring_context` takes several
      boards; `wiring_complexity` skips boards by category; offline wiring per device (`merge_wirings`).
- [x] Offline: `mock_devices` / `mock_multi_bom` (transmitter/receiver, remote + vehicle, node + gateway;
      not for aircraft, whose RC transmitter is bought). Remote on a battery, vehicle gets motors.
- [x] Exports: Markdown Devices section + Device column; Wokwi one device (`?device=`).
- [x] Frontend: device tabs above the schematic (`deviceResult`), one schematic page per device in the
      PDF, device name on each part row; i18n `schematic.devices`.
- [x] `evals/multi_device_cases.json` (6 cases, incl. two one-device controls): mock 6/6 (7/7 with the companion case of Phase 2).
- [ ] Live check with the user's OK (spec writer must fill `devices`; wiring of two devices may hit the
      output limit: measure, then count devices in `wiring_is_hard` if needed).
- [ ] Desk UI: group the parts dialog and the parts approval list by device.

**Phase 2 — a second board inside one device (flight controller + companion)**
- [x] `wiring_validator._Ctx.boards` (each pin checked against its own board's pinout); board-to-board links:
      matching roles, crossed UART, common GND (`FLOATING_GROUND`), 5V board into a 3.3V companion
      (`UNSAFE_LOGIC_LEVEL`); `COMPANION_POWER`; a companion on the main board's rail counts in `RAIL_OVERCURRENT`.
- [x] `validator`: a companion is a board with `provides` `linux` (no new catalog tag needed); no
      `MULTIPLE_BOARDS` for main + one companion; ADC / UART (minus the link) / CSI over both boards.
- [x] Prompt rules (instance "companion", TELEM1 ↔ Pi UART, own 5V BEC, camera on the companion).
- [x] Offline: mock adds a Pi 5 + Pi camera + LM2596 to a drone that sees (camera, vision, Raspberry);
      `pin_allocator._allocate_with_companion` (CSI and SPI parts on the companion, UART link, GND, BEC
      from the power module). `wiring_is_hard` is true with a companion (strong model, when set).
- [x] Diagram: the main board (`layout_hub` = `main_board`) in the middle, the companion as a part box
      (`render(..., boards)`); the page fetches its pinout. Layout tests in both styles.
- [x] Eval `m07_quad_companion_tr`; tests in `tests/test_companion.py` (16).
- [ ] Live check of a drone + Pi plan with the user's OK (the PDF that started this had 37 errors).
- [ ] LM2596 is 3 A; a Pi 5 under load wants 5 A. The curated catalog has no 5 A BEC yet (the learned
      `pololu_d24v50f5_buck_5v_5a` fits): add a curated one or prefer the learned part in the mock.

## Pinout verification (2026-12-07)
Header order of every board was checked against an official source; fixes are already applied.

| Board | Source | Result |
|---|---|---|
| ESP32-DevKitC V4 | Espressif esp-dev-kits user guide (J2/J3 tables) | All 38 match |
| ESP32-S3-DevKitC-1 | Espressif user guide v1.1 (J1/J3 tables) | All 44 match; RGB LED GPIO38 (v1.1) / GPIO48 (v1.0); GPIO35-37 unavailable on octal flash/PSRAM modules |
| ESP32-CAM (AI-Thinker) | RandomNerdTutorials pinout diagram (no official AI-Thinker doc) | All 16 match; GPIO0 = camera MCLK |
| Raspberry Pi Pico W | raspberrypi.com Pico docs | Power/control pins (30, 33, 35-40) match; GP pin order is the standard Pico layout, datasheet PDF too large to fetch |
| Arduino Uno R4 WiFi | ABX00087 datasheet §12 | **Fixed:** power header pin 1 is `BOOT`, not `NC`. Confirmed: SDA/SCL = A4/A5, PWM on D3/5/6/9/10/11, DAC on A0, 8 mA per pin, VIN 6-24V |
| Arduino Nano | A000005 full pinout PDF | All 30 match; 3V3 max 50 mA, 20 mA per I/O, VIN 7-12V, A6/A7 analog only |
| Raspberry Pi 5 | raspberrypi.com GPIO docs + pinout.xyz | All 40 match. Added: 16 mA per pin, 50 mA total; 27W (5.1V 5A) PSU |
| Nucleo-F401RE | ST UM1724 Rev 17, Fig. 17 and §7.5/§7.10 | All Arduino pins match. **Fixed:** CN5 pin 8 is `AVDD` (no AREF). Confirmed: D0/D1 disconnected by default, USB 300 mA, VIN 7-12V |
| WeAct Black Pill F411 (2026-12-11) | stm32-base.org header table (V2.0); stm32duino BLACKPILL_F411CE variant + PeripheralPins (ADC, TIM, I2C, UART) | Pin order sourced; **which end is pin 1 is not stated** (drawn from the USB-C end). LED PC13 (sink), KEY PA0, AP7343 300 mA. FT pins not read (datasheet PDF not extractable): board treated as 3.3V-only |
| Blue Pill F103 (2026-12-11) | stm32-base.org header table; stm32duino PILL_F103Cx variant + PeripheralPins | Same caveat on pin 1. PWM marked only on default (no AFIO remap) timer pins. D+ pull-up 10k/4.7k, 5V pin wired straight to USB |
| Holybro Pixhawk 6C (2026-12-11) | docs.holybro.com Pixhawk 6C pinout tables; ardupilot.org Pixhawk6C page (SERIAL map, BATT_* defaults, DShot) | POWER1, TELEM1/2, GPS1/2, I2C, RC IN, MAIN, AUX drawn connector by connector (layout `connectors`). Not found: total 5V budget beyond the 1.5 A limits, whether the I2C ports have pull-ups (MISSING_PULLUP still warns on the GPS compass) |

Still approximate (no official figure): 3V3 rail limits on ESP32 boards, Pico W, Uno R4 WiFi and Pi 5.
