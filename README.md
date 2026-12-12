# Wirewise

Describe an embedded project in plain English or Turkish. Wirewise returns a checked **bill of
materials** and a **pin-by-pin wiring plan** with an interactive wiring diagram.

Claude picks the parts and wires them. Plain Python code then checks every answer against a parts
catalog of real pinouts and sends any errors back to the model to fix.

Not every idea needs a microcontroller. "Make an LED blink" or "a night light that turns on in the dark"
gets a plain circuit (555 timer, comparator, CMOS logic, transistor) from a library of 30 circuit
topologies; a board with code is chosen only when the job needs one (WiFi, a display, an app, patterns).
Bigger ideas work too: a transmitter and its receiver are planned as separate devices, and a drone gets a
flight controller (Pixhawk 6C), with a Raspberry Pi 5 beside it when it has to see.

![Maker Desk after the greenhouse demo: the project panel on the left, the agents' log on the monitor, the schematic preview on the right and the printed report in the printer](docs/screenshot.png)

| The landing page | The printed report |
|---|---|
| ![Landing page: "Describe the idea. The desk wires it."](docs/landing.png) | ![First page of the A4 report: the full schematic, with a PDF download button](docs/report.png) |

## Quick start

Requires Python 3.11+ and Node.js 20+.

```bash
git clone https://github.com/tariktek/wirewise.git && cd wirewise
python -m venv .venv && source .venv/bin/activate      # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt
cp .env.example .env                                    # optional: add an API key (see below)
npm --prefix frontend ci
npm --prefix frontend run build                         # build the Maker Desk UI
uvicorn app.main:app --reload                           # open http://127.0.0.1:8000
```

With no key in `.env`, the app runs in **mock mode**. A keyword-based parts picker and a
deterministic pin allocator stand in for the model, so you can try everything offline and for free.

The Maker Desk interface follows [UI_SPEC.md](UI_SPEC.md) and [ui-prototype.html](ui-prototype.html):
the workbench is rendered once, the monitor is a terminal with the agents' live log, a glass panel shows
the schematic, and the printer opens a paginated A4 report with PDF download. The schematic reuses the
pin-level SVG renderer. The 3D and PCB views and the firmware ("code folder") are marked as coming soon.
The oscilloscope's two demonstration signals animate in a separate 2D layer, without rerendering the
workbench; the animation pauses when a panel covers it, in hidden tabs, on mobile and when reduced
motion is requested.

For frontend development, run `npm --prefix frontend run dev` alongside the Python server and open
`http://127.0.0.1:5173`. Vite proxies API and schematic requests to port 8000. Rebuild after frontend
changes to serve them from FastAPI. Until a frontend build exists, FastAPI serves the earlier static UI.
Open `/?demo=1` for a recorded, offline greenhouse demo; normal mode always uses live backend events.
The last 15 completed projects stay in this browser's local storage. Fonts and the fallback background
are served locally, so the interface and PDFs do not need a font CDN.

### Choosing a model

| Setting in `.env` | Uses |
|---|---|
| `ANTHROPIC_API_KEY=...` | Claude (`ANTHROPIC_MODEL`, default `claude-sonnet-5-5`; `claude-haiku-5-5` is the cheap option) |
| `LLM_PROVIDER=openai` + `LLM_API_KEY=...` + `LLM_MODEL=...` | Any OpenAI-compatible endpoint. With `LLM_BASE_URL` left empty, this is Google Gemini, which has a free key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey). Groq and OpenRouter work too. |
| `MOCK_LLM=1` | Mock mode, even when a key is set |

`python -m app.chat_models models` lists the models your key can use. `LLM_EFFORT` (low / medium / high)
sets the reasoning effort.

## How it works

```mermaid
flowchart LR
  U[Project description<br>+ constraints] --> T[Circuit library search<br>plain circuits without a board]
  T --> S0[Step 0: Claude writes a product spec<br>and picks board or plain circuit<br>tool submit_spec]
  S0 -. optional .-> A[You review and edit it]
  S0 --> W
  A --> W[Web research: Tavily search<br>+ Claude lists must-have features<br>tool submit_research]
  W --> S1[Step 1: Claude picks parts<br>tool submit_bom]
  S1 --> V1{BOM validator<br>19 rules}
  V1 -- errors --> S1
  V1 -. parts the catalog lacks .-> F[Part finder reads pinout pages<br>code checks every quoted pin]
  F --> S1
  V1 -- ok --> RV1[Claude reviews the parts<br>vs request, spec, features]
  RV1 -- major issue --> S1
  RV1 -. optional .-> A2[You approve or edit the parts]
  RV1 --> S2
  A2 --> S2[Step 2: Claude wires them<br>tool submit_wiring<br>+ chosen parts' pinouts]
  S2 --> V2{Wiring validator<br>34 rules}
  V2 -- errors --> S2
  V2 -- ok --> RV2[Claude reviews the wiring]
  RV2 -- major issue --> S2
  RV2 --> R[BOM + wiring + issues]
  R --> UI[Web page: diagram, tables,<br>power budget, exports]
  C[(catalog/<br>102 curated + 234 learned parts<br>11 board pinouts)] -.-> S1 & V1 & S2 & V2
  F -.-> C
```

- **Spec first.** A product spec (what the device is, how it is used and powered, how it connects,
  its inputs and outputs, assumptions and questions) comes before any part. With "Review the product
  spec" ticked, the LangGraph workflow pauses there (`interrupt()` + in-memory checkpointer): you edit
  the spec and answer its questions, and the parts list follows your version.
- **Research.** With a `TAVILY_API_KEY`, two web searches show which features real products of this
  kind have; Claude turns them into must-have and nice-to-have features with source links, and the
  parts list has to cover the must-haves. Cited links are checked against the search results; web
  text is treated as data. Without a key this step is skipped.
- **Reviewers.** After the validators pass, a second Claude call reviews the parts (does every
  must-have feature have a part? does the power plan fit the use?) and later the wiring (can each
  part do its job? are safety warnings there?). A major issue sends the step back, up to
  `MAX_REVIEW_ROUNDS` times. Code checks stay the hard gate: no review runs while errors remain.
- **Fast or detailed.** Fast mode plans the spec, parts and wiring with every code check, in about
  3 model requests. Detailed mode adds the web research and both reviewers: about 6–9 requests and 2
  searches. You pick one on the page, or send `depth` in the API request.
- **The catalog is the ground truth.** Validators reject any part id or pin name that is not in
  `catalog/`. Board pinouts follow the official header layouts. 102 parts are curated by hand; 234 more
  were learned from pinout pages and datasheets, every pin quoted from its source. Learned parts stay
  marked unverified until a person checks them, and none has been checked yet.
- **Missing parts are looked up.** When a plan needs an electrical part the catalog lacks, the part finder
  reads its pinout page, code checks the quotes, and the parts designer can then use it.
- **Separate devices.** A transmitter and receiver, a remote and its car or a node and its gateway are each
  checked as their own plan, plus rules between them (no wire across devices, radios that match). One
  device may also hold a companion computer next to its main board.
- **Repair loop.** Validator errors go back to the model as tool errors, for up to
  `MAX_REPAIR_ROUNDS` (default 2) rounds per step.
- **Validators** check, among other things: missing power or ground, 5V signals on 3.3V pins,
  input-only pins used as outputs or for buttons that need a pull-up, boot-strapping pins, I2C address clashes, shared buses, rail
  current budgets, and missing flyback diodes, pull-ups or level shifters.
- **Prompt caching** keeps the catalog system block cheap on repeated calls.
- **User text is data.** The description is wrapped in tags and the prompt says never to follow
  instructions inside it. One eval case tests this.

Code map: `app/graph.py` (the LangGraph workflow: designer and checks nodes, repair loops),
`app/pipeline.py` (runs the graph, builds the response), `app/chat_models.py` (LangChain chat models),
`app/prompts.py` (prompts and tool schemas), `app/topology.py` (plain-circuit library search),
`app/validator.py`, `app/wiring_validator.py` and `app/devices.py` (rules), `app/pin_allocator.py`
(deterministic wiring), `app/research.py` (Tavily search, cache and checks), `app/sourcing.py` (part
finder), `app/desk_stream.py` (events for the desk), `app/usage.py` (public-site limits),
`app/exporters.py`, `frontend/src/` (React, Three.js, live progress and paginated PDF), and
`static/diagram.js` (the SVG diagram that checks its own layout).
[PROJECT_SPEC.md](PROJECT_SPEC.md) has the backend specification; [UI_SPEC.md](UI_SPEC.md) describes the UI.

### The LangGraph workflow

The workflow is a `StateGraph` built in [app/graph.py](app/graph.py). These are its real node names:

```mermaid
flowchart TD
  START((start)) -->|new plan| topology_search
  topology_search --> spec_designer
  START -->|BOM edited in the page| wiring_designer
  spec_designer --> spec_checks
  spec_checks -->|errors, rounds left| spec_designer
  spec_checks -->|approve has spec| spec_approval[[spec_approval<br>interrupt]]
  spec_checks --> research_search
  spec_approval --> research_search
  research_search --> research_designer --> research_checks
  research_checks -->|errors, rounds left| research_designer
  research_checks --> bom_designer --> bom_checks
  bom_checks -->|errors, rounds left| bom_designer
  bom_checks -->|parts to look up| parts_finder
  parts_finder -->|found or refused| bom_designer
  parts_finder --> bom_reviewer
  bom_checks --> bom_reviewer
  bom_reviewer -->|major issue, rounds left| bom_designer
  bom_reviewer -->|approve has bom| bom_approval[[bom_approval<br>interrupt]]
  bom_reviewer --> wiring_designer
  bom_approval --> wiring_designer
  wiring_designer --> wiring_checks
  wiring_checks -->|errors, rounds left| wiring_designer
  wiring_checks --> wiring_reviewer
  wiring_reviewer -->|major issue, rounds left| wiring_designer
  wiring_reviewer --> END((end))
```

- **Circuit library first.** `topology_search` offers plain circuits that fit the request and reads whether
  the user asked for a board or for none. The spec writer then picks the architecture; the user's choice wins.
- **One step = designer + checks.** Four steps (`spec`, `research`, `bom`, `wiring`) share two node
  factories. A *designer* makes one tool call (`submit_spec`, `submit_research`, `submit_bom`,
  `submit_wiring`); its *checks* node parses the answer into Pydantic models and runs the pure-Python
  validators. Errors set `<step>_feedback`, and a conditional edge sends the step back to its designer
  in the same conversation, as a tool error. This repeats up to `MAX_REPAIR_ROUNDS` times.
- **Reviewers** (`bom_reviewer`, `wiring_reviewer`, tool `submit_review`) run only after the checks
  pass. The model gives a verdict; code decides what happens next. Only `revise` with at least one
  major issue loops back, up to `MAX_REVIEW_ROUNDS` times. If a reviewer gives no usable answer, the
  review is recorded as skipped and the plan goes on.
- **Human in the loop.** `spec_approval` and `bom_approval` call `interrupt()` when the request asks
  for them. The state is saved in an in-memory checkpointer under a `thread_id`.
  `POST /api/plan/{thread_id}/resume` continues the plan with `Command(resume={spec | bom})`.
- **State is plain data:** dicts, lists and LangChain messages. This is why the checkpointer can store
  it, and why one graph serves both the full plan and the wiring-only re-plan, which enters at
  `wiring_designer` when the request already has a BOM.
- **Streaming.** `graph.stream(stream_mode="updates")` yields one update per node. `pipeline.py` turns
  each update into a small progress event (no prompts, no user text). The page reads them from
  Server-Sent Events and shows them live in its log panel.
- **Dependencies are injected** through a `Deps` object: chat models, the searcher and round limits.
  A designer without a model works offline (keyword spec and BOM, pin allocator). The tests drive the
  same graph with fake chat models and a fake searcher, so they need no network and no key.
- **Depth.** `depth: "fast"` skips `research_search`, the researcher and both reviewers (skip reason
  `fast_mode`). That is about 3 model requests per plan. `"detailed"` (the default) runs every node:
  about 6–9 requests plus 2 web searches. The nodes always run and record why they skipped, so a
  response has the same shape in both modes.

## The web page

The Maker Desk (`/`) is a workbench where the agents do the work in front of you:

- **Landing page:** "Try the demo" pulls the camera back from the monitor to the desk and opens the live
  planner. The page opens in English; Turkish is one click away.
- **Ask first:** describe the project (WiFi, battery and low-budget chips add constraints). When the
  spec writer needs more, its questions appear in the panel; answer them or go on with its assumptions.
- **The monitor** is a terminal: the running agent and its elapsed time in the title bar, then one line per
  event, such as checks passed, repairs sent back, skipped agents and parts found on the web.
- **Project preview:** the pin-level schematic with zoom and click-to-trace, one tab per device when the
  project has several. The 3D and PCB views are marked "Soon".
- **The printer** hands out an A4 report: the full schematic, the parts list, the connection table
  with wire colours, warnings and repairs, power plan, assembly order, firmware pin map and what each
  agent did. Download it as a PDF.
- **Parts approval** (Settings, off by default): the plan stops after the parts; remove or swap parts
  from the catalog, then approve. "Edit parts" after a plan re-plans the wiring.
- **My projects** keeps the last 15 plans in the browser; the **parts library** searches the catalog.
- English and Turkish; `/?demo=1` replays a recorded project with no requests. Without WebGL the desk
  falls back to a still image, and it stacks into cards on a phone.

### Classic page (`/static/index.html`)

The earlier single-page UI is still served. It has tabbed views, JSON / Markdown / Wokwi exports and
deep links such as `/static/index.html?q=weather%20station&board=pico_w&lang=en`:

- **Parts beyond the catalog:** when a project needs a part the catalog does not have, the part
  finder looks it up on the web, reads its pinout page or datasheet, and adds it to the catalog
  (`catalog/learned/`) after code checks that every pin is quoted from the page. The part is then
  wired like any other, marked "from the web" with its source, and reused by later plans. In the
  Parts tab you can open its pins, compare them with the datasheet and mark the part as checked, or
  delete a wrong one from the catalog (from this machine, or anywhere with `CATALOG_EDIT_TOKEN`).
  Only electrical parts are looked up: a request must name its wires, and mechanical items (wheel
  rim, housing, gears, printed layers) are listed as "not in the catalog" without a search.
- **Agents:** a flow diagram over the result draws the workflow: one column per stage (spec,
  research, parts, wiring, diagram) with its agent, code checks, reviewer and your approval. The
  running node pulses; the repair loop (checks back to the agent) and the reviewer's send-back loop
  light up with a round count. Skipped steps are dashed; tokens show when done.
- **Diagram tab:** a KiCad / Altium-style schematic (sheet frame, title block, symbols with pin
  numbers, power and ground ports) or the board with colour-coded wires; zoom and pan, and
  click-to-trace for each part. Export to SVG, PNG or print. The drawing checks itself (every wire
  drawn, no wire hidden under a box, no overlapping wires or labels) and lists any problem under it.
- **Spec review** (optional): an editable form for the product spec before parts are picked.
- **Parts approval** (optional): the plan stops after the parts review; remove or swap parts in the
  Parts tab, then approve to plan the wiring.
- **Overview, parts, connections and power tabs:** the product spec, researched features with sources,
  assumptions and open questions; part swaps that
  re-plan the wiring; a step-by-step assembly checklist; a firmware pin map (Arduino, MicroPython,
  Raspberry Pi Python); and rail current bars.
- **Exports:** JSON, Markdown, and a Wokwi `diagram.json`.
- **Log panel** under the form: each request with its model, repair rounds, tokens, timing, check
  results, parts missing from the catalog and errors. You can copy or clear it.
- English and Turkish UI.

### Wokwi export

The Wokwi export only uses parts and pin names that Wokwi itself defines. Anything Wokwi cannot
simulate is left out, and the page lists what was left out.

| Catalog | Wokwi |
|---|---|
| ESP32-DevKitC, ESP32-S3-DevKitC-1, Pico W, Arduino Nano | same board |
| Arduino UNO R4 WiFi | Arduino Uno (same header) |
| LED, push button, resistors, potentiometer, joystick, DHT22, DS18B20, HC-SR04, PIR, SG90 servo, SSD1306, relay, MPU6050, WS2812B strip | matching Wokwi part |

Not exported: ESP32-CAM, Raspberry Pi 5, Nucleo, and parts with no Wokwi model (for example BME280,
power modules and motors). A resistor that the plan only names as `via` on a wire is placed in
series on that wire.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/health` | Mode (mock or live) and model |
| GET | `/api/usage` | Plans left today, demo-only mode, whether plans are kept |
| GET | `/api/catalog?category=` | Catalog parts |
| GET | `/api/pinout/{board_id}` | Board pinout |
| GET | `/api/learned` | Parts learned from the web |
| POST | `/api/learned/{component_id}/verify` | `{verified}`: mark a learned part as checked (this machine, or `CATALOG_EDIT_TOKEN`) |
| DELETE | `/api/learned/{component_id}` | Delete a learned part (same permission) |
| POST | `/api/recommend` | `{description, constraints, depth}` → spec, research, reviews, BOM, wiring, validation, meta. `depth` is `fast` or `detailed` (default) |
| POST | `/api/recommend/stream` | Same, as Server-Sent Events: one `progress` event per graph node, then `result` |
| POST | `/api/plan` | Step by step (SSE): `{description, constraints, depth, approve: ["spec", "bom"]}` pauses at each listed stage with an `interrupt` event carrying `thread_id`, `stage` and the spec (stage `spec`) or the plan so far (`data`, stage `bom`) |
| POST | `/api/plan/{thread_id}/resume` | `{spec}` or `{bom}` (edited, or `null` to keep it) → continues the paused plan (SSE). Paused plans expire after an hour |
| POST | `/api/wiring` | `{bom, constraints, depth}`: re-plan the wiring for an edited BOM |
| POST | `/api/validate` | Validate your own BOM and/or wiring |
| POST | `/api/export/{markdown,json,wokwi}` | Exports of a `/api/recommend` response (`?device=` picks one device for Wokwi) |
| POST | `/api/feedback` | 👍/👎 on a finished plan, when the site collects runs |

Add `?format=desk` to the two streaming endpoints and to the resume for the Maker Desk's named events.

Interactive docs: `/docs`.

## Evals

Seven case files, 217 scenarios in English and Turkish. Each case checks the board or the absence of one,
the required and forbidden parts, the validator errors, key wires (for example "the DHT22 data pin
reaches a GPIO"), the answer language and the safety warnings.

| File in `evals/` | Cases | What it covers |
|---|---|---|
| `cases.json` | 22 | The core set: vague requests, a prompt injection, a board constraint |
| `architecture_cases.json` | 30 | Plain circuit or microcontroller? |
| `board_choice_cases.json` | 8 | Drones, rovers and STM32 |
| `multi_device_cases.json` | 7 | Separate devices, and a drone with a companion computer |
| `hobby_cases.json`, `_2`, `_3` | 50 each | Hobby projects from easy to hard; the third set is hard on purpose |

```bash
python evals/run_evals.py --mode mock                     # baseline, no API calls
python evals/run_evals.py --mode llm                      # model from .env
python evals/run_evals.py --mode llm --no-repair          # repair loop off
python evals/run_evals.py --mode all --delay 5            # mock + llm + hybrid; --delay for free tiers
python evals/run_evals.py --mode llm --depth both         # fast and detailed side by side
python evals/run_evals.py --mode mock --cases evals/architecture_cases.json
```

Each run records the depth, the model requests per case (`calls`) and the reviewers' verdicts.
`--no-research` saves Tavily credits; `--no-review` keeps detailed mode but turns off the reviewers.

Results are saved to `evals/results/`.

**Claude Haiku 5.5** (detailed mode, no strong model, 2026-12-09, about $0.02 a plan):

| Set | Pass | Final wiring valid |
|---|---|---|
| Hobby set 1, first run | 37 / 50 | 88% |
| Hobby set 1, after fixes, failed cases run again | 47 / 50 | 94% |
| Hobby set 2, first run | 35 / 50 | 80% |
| Hobby set 2, same answers, after three checks were widened for valid designs | 38 / 50 | 80% |

The 47 / 50 is a development score: the fixes came from that set's own failures. Set 2, which was new at
the time, is the fairer number. Set 3 and the architecture, board-choice and multi-device sets have not
been run on a live model yet.

**Mock mode** (keyword planner and pin allocator, no model, 2026-12-12). It is the offline baseline, so the
harder sets are expected to fail often:

| Set | Pass | Wiring valid |
|---|---|---|
| Core | 21 / 22 | 100% |
| Architecture | 20 / 30 | 100% |
| Board choice | 7 / 8 | 100% |
| Multi-device | 7 / 7 | 100% |
| Hobby 1 / 2 / 3 | 25 / 15 / 12 of 50 | 98% / 98% / 96% |

These sets measure whether a plan passes Wirewise's own checks, not whether it is the best design. The next
step is a blind comparison with general chat assistants: [docs/BENCHMARK_PLAN.md](docs/BENCHMARK_PLAN.md).

## Tests

```bash
pytest
npm --prefix frontend run build
npm --prefix frontend test                               # Chrome, mock backend on port 8765
```

The 672 Python tests never call a real API: they use mock mode and fake clients, and need no key. Every
validator rule has a positive and a negative test. `tests/test_layout.py` runs the diagram's layout
checks in Node.js over every eval case and every board; it is skipped when Node is not installed.

## Running it as a public site

The image builds the Maker Desk page and serves it with the API from one container:

```bash
docker build -t wirewise .
docker run -p 8000:8000 --env-file .env -v wirewise-data:/data wirewise
```

- **One process, one worker.** Paused plans (the spec writer's questions, the parts approval) live in
  memory for an hour. A second worker or instance would not find them on resume, and a restart drops
  them (the page then asks to send the project again).
- **Learned parts** are kept on the `/data` volume (`WIREWISE_LEARNED_DIR`). Without a volume they are
  lost on every redeploy. They stay marked unverified until a person checks them.
- **Set `CATALOG_EDIT_TOKEN`.** Without it only a browser on the server itself may check or delete
  learned parts, and a request that came through a proxy never counts as local.
- **Visitor address.** The app reads it itself (`app/usage.py`): `TRUST_PROXY=platform` takes the
  address the hosting platform's proxy appended to `X-Forwarded-For` (never the left side, which a
  visitor can write), `TRUST_PROXY=cloudflare` also trusts `CF-Connecting-IP`, but only when the request
  came from a Cloudflare edge address. Empty = the socket's address (no proxy).
- **Limits** (all off unless set): `PLANS_PER_VISITOR_PER_DAY` (signed cookie), `PLANS_PER_IP_PER_DAY`
  (salted, daily-rotating address hash; no raw address is stored), `DAILY_BUDGET_USD` (estimated model
  cost for the whole site), `MAX_CONCURRENT_PLANS`. A plan counts when it starts, a resume does not, a
  failed plan is given back; the day ends at midnight Istanbul time. Over a limit the API answers 429
  with a `code` the page words in English or Turkish, and the page shows the plans left today. Set
  `VISITOR_SECRET` so cookies survive a restart.
- **Collecting plans for a test period.** `COLLECT_RUNS=1` appends each plan (description, settings,
  answers, parts, wiring, checks, time, cost, hashed visitor) and each 👍/👎 to `/data/runs.jsonl`; the
  page says so by the send button and links the privacy page (`/privacy`). Export with
  `python evals/export_runs.py runs.jsonl`. Afterwards `DEMO_ONLY=1` keeps the site up with no model
  calls: the page only replays the recorded demo.
- **Share card.** Set `PUBLIC_URL` (e.g. `https://wirewise.app`) so the Open Graph / X tags carry absolute
  URLs to `/og.png`; check the card with LinkedIn's Post Inspector after deploying.
- **Use a paid key on a public site.** On Google's free Gemini tier the prompts may be used to improve
  Google's models and the quota runs out quickly; set a spending limit in the provider's console.
- Failed generations show visitors a short message; the details go to the server log only.

`.github/workflows/tests.yml` runs pytest, the mock evals, the frontend build and the image build on
every push. The Playwright tests need Chrome and run locally (`npm --prefix frontend test`).

## Safety

Generated wiring is a planning aid, not a verified schematic. Always check part datasheets and
pinouts before powering a circuit. Never work on mains voltage without the right knowledge and
protection. Charge Li-ion cells only with a protected charger.
