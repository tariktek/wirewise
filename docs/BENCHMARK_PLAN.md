# Emergency plan: beat plain ChatGPT and Claude

Written 2026-12-12. Trigger: the same prompt (autonomous structural-damage drone) went to ChatGPT, Claude and
Wirewise, and both chat answers were clearly better. Moving Wirewise to Sonnet raised its score, not its rank.

**Goal:** in a blind comparison on the same prompt, Wirewise beats each chat product on at least 20 of 30
projects. PCB design and code design do not start before that (Gate 3): both would inherit a design that is
worse than a free chat answer.

## 1. Short answer

Wirewise loses because it spends its effort on a narrow question (which catalog parts, which pins) and the
user judges a broad one (is this a good engineering design?). Three things make it worse:

1. **We leave the engineering out.** No step computes or explains the design, and no output field holds it.
2. **Our own code damaged this design.** It blocked the right camera, matched a 5000 mAh battery to a 2200 mAh
   one, and reported 37 false errors while missing the one real one.
3. **We never measured against chat.** 672 tests pass and the evals reach 47/50, but they only ask whether
   Wirewise agrees with its own checks.

A better model alone does not fix this, because chat gets the same better model. The way to win is to start
from an answer as good as chat's, then add what chat cannot do: computed numbers, sourced pins, a checked
netlist, and later files that pass KiCad's checks and firmware that compiles.

## 2. Evidence

From the drone PDF in the repo root (2026-12-12 00:42), the code, and a rebuild of that design run through
today's validators.

| # | Finding | Evidence | Status |
|---|---|---|---|
| E1 | None of the 37 errors holds up | Rebuilt the plan (64 signal + 18 power wires) with Pi header numbers, which the old code did not know, mapped to GPIO names: today's code reports none of them | Fixed in `00b77bd` |
| E2 | The one real error was missed | `FLOATING_GROUND`: the Pi's ground is never tied to the Pixhawk's. It is not among the PDF's 37; today's code reports it | Detected now |
| E3 | Our validator forced a worse camera | The old `MISSING_INTERFACE` rule looked for CSI only on the first board (the Pixhawk), so the 12 MP Pi camera was an error. The plan took a 2 MP camera for 1 cm cracks and blamed a "CSI mismatch" | Fixed in `00b77bd` |
| E4 | A bigger battery cannot be requested | `known_part` reads the connector name `XT60` as a model number. "3S 5000 mAh XT60" **and** "4S 5200 mAh XT60" both return `lipo_3s_2200`, the only LiPo in the curated catalog | **Open bug** |
| E5 | The flight time is wrong, and our code had a better number | The PDF says 12-18 min per pack. `BATTERY_RUNTIME` gives about 12 min for **both packs together**, so about 6 each. It is `info` level: the designer, the reviewer and the PDF never see it | **Open** |
| E6 | The 30-minute requirement was missed and shipped | The reviewer flagged battery and camera as major, used up its 2 rounds, and the plan went out unchanged. Its own advice (about 5000 mAh) also falls short | **Open** |
| E7 | Requirements are not data | `ProductSpec` has no field for "30 min", "1-2 km" or "1 cm", so no check can compare the design with them | **Open** |
| E8 | Essential items are missing from the BOM | Frame, propellers and power distribution appear only as "not in catalog" text; no charger, no prices (the catalog has only low/medium/high) | **Open** |
| E9 | The wiring table cannot be followed | Rows use part names, not instances: "30A ESC · A → 2212 Motor · A" appears four times with no way to tell which motor | **Open** |
| E10 | The PDF reads like a debug log | About 3 of 16 pages are raw error boxes, then repair rounds and agent notes. Headings are English in a Turkish plan. The Pi 5 is missing from the diagram (fixed since) | **Open** |
| E11 | The PDF has no text | Every page is a JPEG (`exportPdf.ts`): no search, no copy, 11 MB, and a model grading it must read pictures | **Open** |
| E12 | Answers are cut off, then told to shrink | The first wiring answer was `TRUNCATED` at 16k tokens, thinking included. The retry asks for "brief notes". Sonnet 5.5 allows 128k | **Open** |
| E13 | Research is shallow | Two generic queries, 700 characters per page. Cited sources include YouTube, Instagram and Facebook; `is_unfit_source` exists but only the part finder uses it | **Open** |
| E14 | The strong model is off for Claude | `.env` sets `LLM_MODEL_STRONG` (the Gemini path) but not `ANTHROPIC_MODEL_STRONG` | **Open** |

**Check on E5.** Hover-power estimate with 10-inch props, 1.3-1.7 kg take-off weight, 45-55% total efficiency
and 80% usable charge: 2200 mAh gives 5-9 min, 5000 mAh gives 12-20 min before its extra weight. The weight and
efficiency are assumptions. Even so, 30 minutes needs a different airframe and battery class, and Wirewise
should have said so on page 1.

### Is JSON output to blame?

Probably not by itself. Work on open-weight models shows that format rules hurt reasoning
([Tam et al. 2024](https://arxiv.org/abs/2408.02442)). A newer preprint finds little or no loss in most recent
closed models, and recommends free reasoning before formatting
([The Format Tax](https://arxiv.org/abs/2604.03616)). Our problem is more what the schema has **no room for**
than that it is JSON. Phase 3 tests this instead of assuming it.

### Not known yet

- The ChatGPT and Claude PDFs, the scores and the scoring method are not in the repo. Why chat won is inferred
  from what our output lacks. Phase 0 checks it.
- One project is one sample. The drone must not become the only thing we tune for.

## 3. Target design

```
request
  -> requirements     typed: quantity, limit, unit, quote from the user
  -> engineer (new)   strong model, free text, web search, calculators: a full design, as chat would write it
  -> feasibility      code: each requirement met / not met / cannot check; a conflict goes to the user first
  -> parts            extracted from the design, then catalog + part finder
  -> wiring           as today, checked by code
  -> review           against requirements and calculations; open major issues are shown as decisions
  -> report           an engineering document; logs stay in the app
```

Two rules keep it honest:

- **Never below the draft.** The engineer's draft is scored as its own arm. If the finished plan loses to its
  own draft, the later steps are removing value and get cut.
- **The model proposes, code calculates.** Numbers such as flight time, rail load or range come from tested
  Python, with their inputs and assumptions shown.

## 4. Phases

Durations are working-day estimates. Phases 0 and 1 run in parallel.

### Phase 0: measure against chat (days 1-2)

- [ ] Collect the original prompt, both chat PDFs, the Sonnet PDF, the scores and how they were given.
- [ ] `evals/arena/`: 12 development projects (4 easy, 4 medium, 4 hard; Turkish and English; the drone is
      one) and 30 separate release projects that are never used for tuning.
- [ ] Chat baselines: paste each prompt once into the real ChatGPT and Claude apps and save the answers with
      date and model. An API call is not the same product.
- [ ] Judging: same plain format, brand names removed, both orders, two judge models from different vendors.
      The user grades 6 pairs blind; if the judges disagree with the user, fix the rubric first.
- [ ] Rubric: correct and safe 30, requirements answered 25, engineering depth 20, buildable 15, clear 10.
      A dangerous error loses the pair. Length earns nothing.
- [ ] Counted by code or by hand for all three systems: requirements answered, wrong numbers, missing essential
      items, unsafe or impossible connections. Also cost and time per plan.
- [ ] Score the PDF as a document separately, so layout and engineering do not mix.

### Phase 1: stop the self-inflicted damage (days 1-4)

Order = value for effort. Validator and matching fixes get one positive and one negative test.

- [ ] **Part matching (E4):** connector names (XT30, XT60, JST, ...) are not model numbers; a request whose
      capacity, cell count, voltage or current differs from the catalog part is not "known".
- [ ] **Runtime (E5):** spare packs do not add up; show the number to designer, reviewer and report.
- [ ] **Output budget (E12):** stream, raise the limit to 64k, raise the 180 s timeout, drop "keep it shorter".
- [ ] **Open major issues (E6):** one strong-model round; if still open, show a decision for the user on
      page 1, never silently ship.
- [ ] **Strong model (E14):** set `ANTHROPIC_MODEL_STRONG=claude-opus-5-5` with an explicit effort (its default
      is medium), for hard plans only.
- [ ] **Wiring table (E9):** instance names ("ESC 2 · A → Motor 2 · A"), grouped by module.
- [ ] **Report (E10, E11):** real text PDF, one language, no repair rounds or agent log. Errors stay visible,
      grouped by cause, and a plan with open errors is labelled a draft.
- [ ] **Sources (E13):** use `is_unfit_source` in research too.
- [ ] **Regression test:** store the drone plan as a fixture; the only error must be the missing Pi ground.

**Gate 1:** the drone plan has no false error, answers 30 min / 1-2 km / 1 cm explicitly, and its PDF has
selectable text.

### Phase 2: requirements and calculations (days 4-9)

- [ ] `Requirement` model: id, quantity, operator, value, unit, user quote, `must` or `wish`. The spec writer
      fills it, the user approves it in the existing pause.
- [ ] `app/calc/`, pure Python, each function tested against a published example:
  - [ ] power tree: load per rail, regulator margin and heat, fuse and wire size
  - [ ] battery runtime by mode (sleep, idle, active, peak)
  - [ ] multirotor: weight, thrust-to-weight, hover power, flight time
  - [ ] camera: ground resolution from distance, sensor and lens (the 1 cm crack)
  - [ ] radio link budget and data rate; motor torque and speed for rovers and arms
- [ ] Catalog fields the calculators need (mass, current by mode, thrust data, lens), each with a source. An
      unknown value is reported as unknown, never guessed.
- [ ] Status per requirement: met, not met, cannot check. Not met goes back to the designer with the numbers.
- [ ] **Say no early:** when requirements conflict (30 min, this weight, 3S), ask before choosing parts and
      give 2-3 options with numbers. Nothing guarantees this step in a chat.

**Gate 2:** every numeric requirement in the 12 development projects has a status, with no invented number.

### Phase 3: engineer first (days 9-14)

- [ ] `engineer` node: strong model, free text, high effort, web search, the calculators as tools. Covers
      architecture and options rejected, power, mechanics, software, test plan, risks, cost.
- [ ] Parts and wiring steps read that design. Remove prompt lines that shrink the answer for everyone
      ("most users are beginners", "prefer the simplest working solution"); level comes from the request.
- [ ] `Bom.other_items`: things you buy but do not wire (frame, propellers, charger, SD card, antenna), with
      price and source. No pins and no catalog id, so the catalog rule stays intact.
- [ ] Prices with date and source, and a total.
- [ ] Research queries built from the requirements, full pages for the best sources.
- [ ] Report: 1) decision summary and requirement table, 2) block diagram and why, 3) calculations, 4) parts
      and cost, 5) wiring by module, 6) software and settings, 7) build and test steps, 8) risks and open
      decisions. Sources in an appendix.
- [ ] Ablation on the 12 projects: current pipeline, + Phase 1, + Phase 2, engineer draft alone, full pipeline.
      A step that does not raise the score is removed, existing agents included.

**Gate 3 (release):** on the 30 unseen projects, at least 20 wins against ChatGPT **and** at least 20 against
Claude (by chance alone: about 5% each), and no dangerous error. 12 projects only show direction.

### Phase 4: what chat cannot hand over (after Gate 3)

This is the reason to pay, and the bridge to PCB and code.

- [ ] One netlist as the single source for diagram, tables, PCB and firmware pin map.
- [ ] KiCad schematic export checked with [`kicad-cli sch erc`](https://docs.kicad.org/9.0/en/cli/cli.html);
      later PCB with `pcb drc`. Needs a symbol and footprint per part.
- [ ] Firmware that compiles: three commits wait on `phase-16-part-finder`. Review, then merge.
- [ ] Outside benchmark: [PCBSchemaGen](https://arxiv.org/abs/2602.00510) publishes 227 real-IC schematic tasks
      and a checker. Its 31B open model passes 81.3% of PCBBench with a checker in the loop, which supports our
      "model proposes, code checks" direction.

## 5. Do not do now

- Add more agents, or more catalog parts beyond what the 12 projects need.
- Work on the desk scene or landing page.
- Switch models and call it solved.
- Tune prompts on the drone alone, or hide real errors to make the PDF look better.

## 6. Cost (estimates, nothing has been run)

| Item | Basis | Estimate |
|---|---|---|
| One plan today on Sonnet 5.5 | figure in PLAN.md | $0.35 |
| Engineer step on Sonnet 5.5 | 60k tokens in, 15k out | + $0.27 |
| Same step on Opus 5.5 | twice the Sonnet price | + $0.54 |
| One pass over the 12 projects, with judging | 12 plans, 96 judge calls | $12 today, $15 with the engineer step |
| Release run over 30 projects, with judging | 30 plans with the engineer step, 240 judge calls | about $38 |

Judge calls = projects x 2 opponents x 2 orders x 2 judges, at about $0.08 each. Every live run needs the
user's OK first.

## 7. Decisions for the user

1. **Delay the public launch until Gate 1 at least, better Gate 3.** PLAN.md launches on Haiku, so visitors
   would make this same comparison with a weaker model than the one that already lost.
2. **Let the BOM list non-electronic items** (`other_items`). This loosens the "electronics only" decision of
   2026-12-08 for the list only; the part finder stays electronics only.
3. **Budget** for the development runs ($12-15 per pass; the ablation in Phase 3 is several passes).

## 8. Risks

- **Chat products keep improving.** Re-run the baselines before each release; lean on calculations and files.
- **Judges prefer long or polished text.** Both orders, two vendors, the user's blind grades, counted facts.
- **Calculators look exact on bad inputs.** Show assumptions and a range, not one number.
- **Slower plans.** The hobby evals averaged about 2 minutes on Haiku. Show the design draft as soon as it is
  ready; keep fast mode.
