# I2.1b Metro options table: plan (hub_region, HEAD 699cfb4, 22 Dec 2026)

**Read with these, decided after the plan was written (22 Dec 2026):**
- I2.1 is closed (0301458): the run settings are registered, and an edit the train cannot climb no longer takes 9 to
  20 s. The run fails at once with a sentence (`stalled`, "the train stalls at 26+259 on 310 per mille ..."). The table
  shows that sentence in the run-time cells of the row; the design figures stay. The matching risk in 5.1 is gone.
- Choice 4 (is a shallower station better): **neither**, until Ben says. Depths show their signed difference, uncoloured.
- All other choices in 5.2: as recommended. The thresholds are proposals, shown to Ben with the first table.

Read only. Nothing was built, run or measured for this plan. A figure marked "recorded" comes from the checklist, `i21_plan.md` or a test fixture. A figure marked "estimate" is mine and must be measured before anyone relies on it.

Order: start after I2.1 is settled. Registering the plan section 5 params changes the job keys once, so every result is computed again once; the table's timings only mean something after that.

## 0. In short

- A new pane, **Options**: one line at a time, one row per scenario, one column per figure, base pinned on top.
- Two small new job types only copy members out of results the hub already computes. The app turns them into figures with one module that the line sheet uses too, so the two cannot disagree on a definition.
- One new endpoint answers at once from the cache and hands the planning to the hub's background planner. No plan runs on the request thread. New values arrive over SSE.
- Four things found in the code would break "equal to the line sheet" or "nothing recomputed" if missed:
  1. **The table could make the sheet's run less urgent.** A watch replaces a goal's priority (`goals.upsert`: `if watch: new_priority = priority`). A table asking for `railsim.run` at 4 would lower the open sheet's 2. Hence job types of the table's own, plus a fix for the upstream goals (section 3.3).
  2. **A hit with the same key sends no event.** `_want` emits `result` only when the key moved. A table reopened after its watch ran out would wait for ever on unchanged rows. The new ask must always answer.
  3. **`profiles.station_facts` reads the saved profile, not the design the sheet draws.** For Lines 10, 11, 13 and 2b the sheet lays a design in first, so station depths and station issues would differ. Line 6 is not affected.
  4. **The sheet can miss crossings that the hub's solve has.** Line 6 crosses Lines 10, 11 and 13, which have no saved levels. In a scenario the sheet reads their rails only if already warm in that view, and does not read again when they land. While those lines are not marked "Profile set" this changes only the count listed apart ("crossings with lines not set yet"), not errors, warnings or notes.

## 1. What Ben sees and does

**Rows are scenarios, columns are figures.** Reasons:
- The checklist item says "a row each".
- Reading down a column compares one figure across options, with the base at the top and "less is better" once in the header.
- Columns can be hidden and ordered; adding an option adds a row, not width.
- Cost: about 20 columns. So the name column and the base row stay put while the rest scrolls, and some columns start hidden.
- Exception: the per-station breakdown is turned round (stations down, scenarios across), because Line 6 has 31 stations.

**Step by step**

1. **Open.** On a line sheet, the button "Options" in the bar opens the table on that line. From Ctrl+K, "Options table: compare scenarios of a line" opens it on the sheet's line, or asks for a line. The pane docks below the line sheet, so a click in the table shows its effect above. Shift+F maximises it as for any pane.
2. **Line.** A picker at the left of the pane's bar, the 16 Metro lines, as the sheet's picker orders them. The table keeps its own line: picking another line on the sheet does not change it; pressing "Options" on that sheet does.
3. **Base.** "Compare with: main". Any scenario can be the base. The base row is pinned, marked "base", and shows values only.
4. **Scenarios.** First opening: every open scenario, newest first, up to 8. If there are more: "3 more open scenarios" with an Add list. Each row has a remove cross (from the table only; the scenario stays). Archived ones are only in the Add list, marked. At most 12 rows including the base.
5. **Read a cell.** The value as the line sheet writes it; under it the difference from the base, signed: `50:35` / `-0:41`. The header says which way is better ("less is better") or nothing. A difference past the threshold is coloured better or worse; under it, plain; when it is nil, "same". Colour is never the only sign: the signed number and the header carry the same meaning, and the title says it in words ("41 s shorter than main: better").
6. **Header.** Hover or focus gives the definition, where the figure comes from, and the threshold.
7. **Columns.** A "Columns" menu: a tick per column, up and down to order, "Back to the usual columns". Kept in this browser for every line. A structure type that is zero in every row is left out and named under the table ("none on these options: At grade").
8. **Open on the sheet.** Click a row: the sheet opens that scenario on that line, and the row is marked "on the sheet". Clicking steepest grade, tightest curve or deepest station also puts the sheet's cursor there. Browser Back returns. Enter does the same from the keyboard.
9. **By station.** "By station" opens the station depths: a row per station in chainage order, a column per option, value and difference. A removed station reads "removed".
10. **Export.** "Copy" puts the table as shown on the clipboard (tab separated). "Export CSV" writes `Line_6_options_vs_main_2026-12-22.csv`: a row per scenario; for each shown column its value and its difference as plain numbers, the unit in the header; also line, base, year, timeline and state. "By station" has its own CSV. Rows still updating are marked in the state column.

**No scenarios yet.** The base row shows with its figures, and: "No other scenario to compare with yet. A scenario is a copy of the design to try things in; main stays as it is." with **New scenario** (the same prompt as the Layer list). It then appears as a second row, "same as main on this line".

**A scenario that does not touch this line** says "no difference from main on this line" (its result keys equal the base's), not a row of "same".

**Unsaved edits: not shown as values, but said.** The row reads "unsaved edits, not counted here". Reasons: a draft lives in one tab, so another tab's table would differ; the hub never computed it; the sheet already shows the draft against the saved run. After Save the row updates by itself.

**While something is worked out.** A cell with no value yet reads "working out". A cell whose inputs moved keeps its old value, dimmed, marked "updating". Never blank. A failure reads in plain words in the cells it concerns, with "Try again".

**Year and timeline** follow the top bar for all rows and are named in the pane's bar with the train and era. The Layer choice does not change the table.

**Where the choices live.** Line, base and scenarios in the URL (`opt=<section id>,<base>,<scenario>...`), so a link gives the same table. Columns in local storage.

**Left out of the first version:** sorting rows, dragging headers, charts, a total score (ruled out).

## 2. The figures

### 2.1 Where each comes from

`run` = `railsim.run` meta. `solve` = `profiles.solve_structure` meta (`section.solve@1`). `facts` = `profiles.station_facts` meta (`station.facts@1`). The sheet runs the last two engine methods in the browser on the same records and shows the saved `railsim.run` itself.

| Column | Shown in m / ft | Definition | Source | On the sheet today | Better | Plain under |
|---|---|---|---|---|---|---|
| Stations served | 31 (2 removed) | live platforms; removed in brackets | `facts.stations[].deleted` | Line summary, Stations | neither | any change is shown |
| Trip, forward | m:ss | first departure to last arrival, dwells included | `run.directions[dir=1].trip_s` | Run times, Trip | less | 5 s |
| Trip, back | m:ss | the same, other way | `dir=-1` | same | less | 5 s |
| Running time each way (hidden) | m:ss | trip less dwells | `running_s` | Run times, Running | less | 5 s |
| Average speed, forward and back | km/h / mph, 1 decimal | distance over trip time, dwells included | `average_kmh` | Run times, Average | more | 0.2 km/h |
| Steepest grade | ‰ in both, 1 decimal, with its place | steepest straight between bends; the sign is the direction of rising chainage; compared by size | `solve.summary.maxG`, `maxGc` | Line summary, Steepest grade | less | 0.5 ‰ |
| Tightest curve | m / ft, whole, with its place | smallest radius of the curves the run uses | min of `run.curves[].radius_m` | not shown as a figure (2.3) | more | 5 m |
| Deepest station | m / ft, 1 decimal, with its name | largest ground minus rail at a platform centre | max of `facts.stations[].depth_m`, live only | Stations table, depth column | less | 0.5 m |
| Mean station depth | m / ft, 1 decimal | mean over live stations; at or above ground counts as 0 | same list | derived, not shown (2.3) | less | 0.5 m |
| Deepest rail (hidden) | m / ft, with its place | deepest point of the line, not only stations | `solve.summary.deepest` | Line summary, Deepest rail | neither | 0.5 m |
| Elevated, At grade, Open trough, Cut & cover, Shield tunnel, Deep bore (TBM), Sunk box | km in both, 2 decimals | length whose drawn structure is that type, sampled every 10 m | `solve.summary.len[type]` | type table | neither | 0.05 km |
| Errors | count | every error the line panel lists | `solve.flags` and `facts` flags, folded as the panel does (2.2) | issue counts | less | any change is shown |
| Warnings | count | the same | same | same | less | any change is shown |
| Notes (hidden) | count | the same | same | same | neither | any change is shown |
| Crossings with lines not set yet (hidden) | count | listed apart, as on the sheet | `flags[].pending` | issue counts | neither | any change is shown |

Notes:
- **Differences** are taken on unrounded values and then rounded, as the sheet's Change column does. So a shown difference can be one last digit off the two shown values.
- **"Open issues"** means every finding of the present design. The hub has no "closed" state for an issue.
- The sheet's top bar ("31 stations, 3 errors") counts station flags only. The table matches the line panel's counts, the full list.
- **Kilometres in feet mode:** the sheet writes km in both today. The table does the same.
- **Thresholds are proposals for Ben.** They live in one app table (`core/figures.ts`), are shown in each header, and are not added to `rules/registry.yaml` (ruling 4 allows only the section 5 entries).

### 2.2 One definition, used twice

- The two row jobs **copy, never derive**: directions, curve radii, `summary`, the station list, and a tally of flags by origin, kind, severity, pending and deleted.
- `app/src/core/figures.ts` computes every figure and its text. The table and the sheet's line summary both call it.
- The rule that some station flags are already listed by the whole solve (`SOLVE_LISTS` in `linepanel.ts`) moves into that module. Python never holds a copy.

### 2.3 Three small additions to the line sheet

The gate says every figure equals what the sheet shows, and two are not on it. Add to the line summary: **Tightest curve**, **Deepest station**, **Mean station depth**. Also: read the solve input again when `profiles.solve_structure` lands for this section and view and a crossing line's rail was missing (finding 4).

### 2.4 When the station sets differ

- Each row's figures are for its own stations. The difference is always value less base value, never a hidden recalculation on common stations.
- Such a row is marked beside its name ("2 fewer stations than main"), and the titles of trip, speed and depth differences repeat it, because a shorter trip may only mean fewer stops.
- "By station" matches by platform id, never by name.

### 2.5 Not available, so left out

- Cost and quantities (2.1.16); riders and loads (2.6.1); headway and trains needed (no Metro headway); designed curves (2.1.14).
- Until 2.1.14, "Tightest curve" is labelled "fitted to the drawn line". On the Line 6 test fixture the smallest fitted radius is 37.5 m at 4+513, with three more under 65 m. Ben should know that is the fit, not a design. It is equal in every scenario unless the line's path or the geometry settings change.
- Traction energy exists in the run and could be a column later.

## 3. The API

### 3.1 Two job types and one endpoint (feature `region/ext/options`)

| Job | Scope | Needs | Output | Host, priority |
|---|---|---|---|---|
| `options.times@1` | route | `railsim.run` | directions (summary members), round trip, curves as `[c0, c1, radius]`, year, era, train | thread, 4 |
| `options.design@1` | route | `profiles.solve_structure`, `profiles.station_facts` of its one section | summary, stations, flag tally, design note, ground source | thread, 4 |

Why not the existing routes alone: `POST /compute` and `GET /results?type=` both plan on the request thread. Three types for 11 rows would be 33 plans there, the cause of the 24 November slowdown. Those types' goals also belong to the sheet (finding 1). Why two jobs, not one: the design figures arrive before the run, and a failed run must not hide them.

`POST /api/v1/x/options/routes/{route_id}/rows`

```json
{"layers": ["main", "try-a", "try-b"], "year": null, "month": null, "tl": "canon", "ask": true, "watch_s": 600}
```

```json
{"contract": "options_rows/0", "route_id": "01K...", "section_id": "01K...", "length_m": 29539.6,
 "rows": [{"layer": "main", "view": "main|-|canon",
   "times":  {"state": "ok", "key": "<sha>", "error": null, "data": {"contract": "options_times/0", "...": "3.2"}},
   "design": {"state": "updating", "key": "<sha>", "error": null, "data": {"contract": "options_design/0", "...": "3.2"}}}]}
```

- `state`: `ok` (current), `updating` (the last known value, a new one on its way), `pending` (none yet), `error` (with plain words).
- It reads goal and result rows from the cache and nothing else. With `ask`, goals that are not watched, have run out or failed go to the background planner; the others only get a longer watch.
- `ask: false` only reads, to fetch an error's words without starting the work again.
- 422 for more than 12 layers or an unknown layer; 404 for an unknown route; `Cache-Control: no-store`.

### 3.2 Contract types (frozen between the lanes)

```ts
type OptionsTimes = { contract: "options_times/0"; year: number|null; era: string|null; train: string;
  directions: { dir: 1|-1; label: string; from: string; to: string; stops: number; running_s: number;
    dwell_s: number; trip_s: number; scheduled_s: number|null; average_kmh: number; max_kmh: number }[];
  round_trip_s: number; curves: [c0_m: number, c1_m: number, radius_m: number][] };
type OptionsDesign = { contract: "options_design/0"; section_id: string; length_m: number;
  summary: { len: Record<string, number>; maxG: number; maxGc: number|null;
    deepest: {d: number; c: number}|null; highest: {h: number; c: number}|null; sumps: number };
  stations: { platform_id: string; name: string; c_m: number; depth_m: number|null; type: string|null; deleted: boolean }[];
  flags: { from: "solve"|"station"; kind: string; sev: string; pending: boolean; deleted: boolean; n: number }[];
  design: { source: "saved"|"default"|"partial"; note: string; reframed: boolean };
  ground_source: string|null; stations_note: string|null };
```

`stations_note` says why station figures are missing (finding 3); null otherwise.

### 3.3 The scheduler (small additions)

- `Scheduler.ask(goals, priority, ttl_s)`: marks the goals watched in one cache transaction and queues each that needs it for the background planner; returns without planning. When a plan ends in a hit it **always** sends the goal's `result` event, even with an unchanged key; when it fails it sends `status: "error"`.
- `Scheduler.peek(type, scope, view)`: goal state and newest ok result, never a plan.
- `goals.upsert` with `auto` and `watch`: an upstream goal already watched keeps the more urgent of the two priorities.

Priority: the table asks at 4. Focused sheet 0 and its run chain 2; an open sheet 1 and 3. So the table is always behind, yields to saves and imports (the foreground), and never takes a host's last free slot. On close, `/live/focus` at 9 and the watch runs out.

### 3.4 How cells fill

1. The pane opens: one POST; everything warm draws at once.
2. `result` for `options.times` or `options.design` on this route and a shown view: same key, clear the mark; new key, one `GET /results/{key}` (immutable).
3. `job` failed for those types: one POST with `ask: false` for the words.
4. Reconnect or resync: the POST again. Watch renewed every 300 s. No polling.

### 3.5 What it costs

Recorded: a saved Line 6 edit runs four jobs and its run arrives in about 2 to 2.9 s; one structure-solve plan 0.35 s.

| Case | Jobs that run | Time (estimate) |
|---|---|---|
| A scenario equal to main on this line | none: same content, same keys | planning only |
| 3 scenarios that change the profile, first time | about 7 each (rail, facts, structure, assemble, run, two rows) | 6 to 9 s, one after another |
| 10 such scenarios, first time | the same each | 20 to 30 s, the first rows sooner |
| Reopened within the watch | none, and no plans | the POST only |
| Opening a scenario from the table | hits for its run | faster than cold |

- Line 6 crosses 11 other lines, so one row plans about 18 jobs. With 10 scenarios and the base that is about 200 kept plans, against the planner's memory of 256 (`MEMO`). Measure before raising it.
- **A scenario edited while the table is open:** only that view's chain is planned (the hub already filters by layer); its cells read "updating", then change. Other rows send no request and run no job.
- **A base value changes:** the base row updates and every difference is recalculated in the browser. A scenario with its own copy of the profile keeps its values; one without follows the base through the same keys, so the work runs once. A line under the table says "main changed at 14:02; differences updated". On main this comes from imports, since the old hub owns profiles there.
- **A write to main** plans every shown view again, because all of them read main. This is the case to measure with 10 rows; it runs in the background, behind the sheet.

## 4. Files, lanes, tests

### 4.1 Lane server

Owns:
- `region/ext/options/` (`__init__`, `contract`, `jobs`, `router`), new.
- `region/jobs/scheduler.py`, `region/jobs/goals.py` (3.3 only).
- `region/api/openapi.json`, `app/src/api/gen/*` (the only lane that regenerates).
- `tests/options/` including `fixtures/rows_line6.json` (written first; the app lane reads it), and `tests/jobs/test_ask.py`.

Tests first:
1. `ask` plans nothing on the calling thread (a plan that records its thread), answers while a foreground is held, and sends a `result` event for an unchanged key and for a failed plan.
2. An `ask` at 4 never lowers a goal watched at 0 or 2, own or upstream.
3. Both job types pass `check_contract`. Their members equal the upstream outputs member by member on Line 6; the tally sums to the flag lists.
4. A scenario equal to main has main's keys and runs no job; an edit in scenario A leaves B's and main's jobs alone; a second POST plans nothing.
5. A failing run leaves the design figures; `ask: false` starts nothing; 13 layers, an unknown layer or an unknown route is refused.
6. Lines 10 and 2b: station figures equal `station.facts@1` on the design the sheet draws, or `stations_note` is set. Never the saved profile's numbers.

Step 0, before building on them: on a scratch copy, measure the time to plan one cold Line 6 row, the plan count for 3 and 10 scenarios, and a write to main with 10 rows watched.

### 4.2 Lane app

Owns:
- `app/src/plugins/options/` (`index`, `pane`, `table`, `columns`, `csv`, `state`), new; the pane is loaded only when opened.
- `app/src/core/figures.ts` (definitions, thresholds, formatting, issue counts) and `core/scenario.ts` (the New scenario prompt, shared with the top bar), new.
- `app/src/plugins/line-sheet/linepanel.ts`, `pane.ts` (the button, three summary rows, the second read of the solve input).
- `app/src/api/client.ts`, `core/plugin.ts` (an optional place for a pane to open), `shell/Dock.tsx`, `shell/App.tsx`, `shell/shell.css`.
- `app/test/unit/figures.test.ts`, `options_*.test.ts`, `fake_hub.ts`, `app/e2e/options.spec.ts`.

It starts on the fixture and the types of 3.2, and swaps to the generated types in one import once the server lane has landed.

Tests first:
1. Each figure from the fixture: value, text in m and in ft, difference, better or worse, just under and just over each threshold; "neither" never coloured; two grades of opposite sign compared by size.
2. Issue counts from the tally equal the counts of `issueRows` on the same solve and facts; the line panel's text stays byte for byte.
3. Station sets: a removed and an added station, the mark on the row, "By station" matched by id.
4. The table: base pinned, base changed without a request, a row that is the base's equal, empty case, columns hidden, ordered and kept, scroll and focus kept when a cell changes.
5. Events: same key clears the mark with no GET; a new key makes one GET; reconnect makes one POST; an event for another line or view does nothing.
6. A draft on a scenario marks its row and changes no value.
7. CSV and Copy: names with commas and quotes, units in headers, an updating row marked; a round trip gives the shown numbers.
8. `opt` in the URL reads and writes; an unknown layer in it is said and dropped.

The lead owns `region/README.md`, the checklist, `kpf_ideas.md`, `tests/known_failures.txt` and commits. No file is in two lanes.

### 4.3 The gate (`options.spec.ts`)

On a fresh scratch hub, Line 6 with main and three scenarios made over the API: **A** moves a bend point, **B** removes a station, **C** changes nothing.

1. Open the table from the sheet's button; wait until no cell reads "working out" or "updating".
2. For each of the four rows, click it, wait for the sheet's solves and its saved run, and compare every column's text with the sheet's own (`line-summary`, `type-table`, `station-table`, `run-totals`, `issue-counts`). Once in m, once in ft.
3. **Nothing recomputed:** from the jobs list, `railsim.run` ran three times for the four rows (main, A, B; C shares main's). Reopening the table runs no job.
4. Edit A and Save: only jobs of A's view run, only A's row changes, one GET per changed half, no reload.
5. Make A the base and edit it again: every difference changes, and no job runs in another view.
6. A draft on B: marked, values unchanged. Keyboard: open a row with Enter. Export has the shown values.
7. Idle for 3 s: no request.

### 4.4 Budgets

| What | Budget |
|---|---|
| The rows POST, 11 rows, all warm | under 50 ms, no plan on the request thread |
| Table opened, all warm | under 300 ms to the values |
| 3 changed scenarios, first time | under 15 s |
| 10 changed scenarios, first time | under 60 s |
| A saved edit to its row | the sheet's saved-run time plus 0.5 s |
| Differences redrawn, 11 rows by 20 columns | under 16 ms |
| First chunk of the app | under 400 KB, as now |

With the table open on 10 scenarios, today's budgets must still hold: `live.spec.ts` under 3 s, `sheet.spec.ts` second context under 1 s, `runtime.spec.ts`, and idle CPU as before.

Running the suites: together, `pytest tests/options tests/jobs tests/api`, the app's vitest, `tsc` and Biome; then the other pytest folders and the engine; then e2e and the timing tests alone, with `--trace off`.

## 5. Risks, and choices for the lead

### 5.1 Risks

- **Background planning slows the hub.** The one planner thread shares the interpreter with the requests. Step 0 decides: if a write to main with 10 rows hurts the sheet's budgets, plan only the rows in view, or 6 rows at most.
- **Some edits make the run itself slow.** Recorded: 9 to 20 s at some Line 6 bend points after a large drag. That row stays "updating" longer; the design half still arrives.
- **Browser and Node could differ in a last digit.** Both run the same engine code. The gate compares text, so a rounding edge would show; if it does, fix the source, do not loosen the check.
- **A scenario holds its own copy of the profile.** If main moves on, a difference from main includes main's later changes. The table cannot say which part is Ben's edit. A mark "made from an older main" is worth having, but as a later item.
- **After a restart**, goals still inside their 600 s watch are planned at start.
- **The I2.1 settling work runs near by** (`region/ext/railsim`, `rules`, `tests/railsim`). These lanes own none of those files.

### 5.2 Choices

| # | Choice | Recommendation |
|---|---|---|
| 1 | Rows are scenarios, or figures | scenarios, as the checklist says |
| 2 | Which run time leads | Trip, the band's headline on the sheet; Running in a hidden column |
| 3 | Thresholds in 2.1 | build with them, show them to Ben with the first table; each is one number to change |
| 4 | Is a shallower station "better"? | yes, less climbing for riders; but this is a design opinion, so ask Ben. If unsure, "neither" |
| 5 | Mean depth: how stations above ground count | as 0, said in the header |
| 6 | Three more rows on the sheet's line summary | yes; without them the gate cannot be checked for those columns |
| 7 | Two small job types, or read the big results each time | the job types: small, cached, own goals |
| 8 | Lines 10, 11, 13 and 2b | run `station.facts@1` on the design the sheet draws; if equality cannot be shown in this item, leave the station figures out with the reason. Line 6's gate does not depend on it |
| 9 | Where the pane opens | below the line sheet, about a third of its height; not in the default layout |
| 10 | Kilometres when Ben works in feet | keep km as the sheet does; miles would be one change in both places, his call |
| 11 | Unsaved edits | not counted, said on the row |

For Ben, two questions only: the thresholds (3), and whether a shallower station counts as better (4). Neither stops the build.
