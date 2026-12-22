# Hub rebuild: the living checklist

Started 6 November 2026. This is the working board for the rebuild, kept current by whichever session finishes work.
The roadmap (`Hub_Region_Roadmap_2026-11-06.md`) says why; this says what, in what order, with the ways each thing
could be done. Edit it freely: tick boxes, change leans, add options, strike items. History is in git.

Marks: `[ ]` not started, `[~]` in progress (say who), `[x]` done (commit), `[-]` dropped (say why). Lane A = build
(cloud sessions, branch `hub_region`), lane B = use (Ben, local sessions, chats; branch `main`, merged into
`hub_region` at checkpoints). "Lean" is the option to take unless Ben says otherwise; it is a starting guess, not a
ruling, and for large items the first guess is often not the best one.

## 0. How projects of this scale are laid out (and what we take from it)

Read on 6 November (sources at the end):

- **First slice, then widen** ("walking skeleton"): one thin path through every layer, usable, before any layer is
  built out. We do this as Metro-on-one-line inside slice 1, and again at every slice (one route, one station, one
  trunk first).
- **Decision records**: every significant choice written as context, options, decision, consequences, dated. We keep
  them in section 9 here (short) and in `rules/registry.yaml` where a decision is a rule.
- **One repository, owned paths**: a single repo is right for one person and one product, provided each lane owns
  its paths so merges are mechanical. Ownership is in section 1.
- **Big data outside git, pointers inside**: rasters and scans stay out of git; the repo holds manifests with
  checksums and the scripts that rebuild derived files. Where a derived raster must be in git for the cloud session
  to read it, it is tiled under 25 MiB. Options for the big inputs are in 2.0.6.
- **A spec before a handoff**: whenever work moves between sessions or lanes, the format, grid, ids, limits and
  handshake are written first (`ground/1912/SPEC.md` is the pattern).
- **Definition of done**: tests passing, report with numbers, log row, STATUS updated, pushed. Nothing counts that
  is only on one machine or in one chat.
- **Strangler pattern for the old hub**: the old pages keep running; each is retired only after its replacement has
  done a real task. Nothing is removed before it is replaced.

## 1. Path ownership

| Lane A (build) | Lane B (use) | Shared, by contract only |
|---|---|---|
| `region/`, `engine/`, `app/`, `rules/`, `tests/`, `ground/` (code and derived layers), `claude/Hub_Region_*` | `hub/seed/`, `data/`, `hub/sites/deck/`, `tools/sanborn/`, `data/sanborn/`, `design/`, `ground/1912/` (while the local session runs) | `ground/works_ledger.json` and `ground/zones/` (Ben's rulings, A's reader), `configs/*_paths.json` |

## 2. Lane A: the slices

### Slice 0: foundations and ground

- [x] 2.0.1 `ground/` consolidated; map 3 moved to `ground/2026/`; readers repointed (6 Nov, 0e30d75).
- [x] 2.0.2 `region/ground`: compositor by year, parametric Pad and Corridor, sampling, CLI, tests (251f79e).
- [x] 2.0.3 Dates, layers, zones as data; riverworks split by work; per-zone years (3a29715).
- [x] 2.0.4 Change catalogue and map, 2026 against 1912 outside the works (eec3c86).
- [~] 2.0.5 **The real 1912 surface** (lane B, local session, to `ground/1912/SPEC.md`). Then lane A: swap the base,
  rerun check and catalogue, update tests. Options for the surface itself are in the spec; the open method choice
  is thin-plate (smooth, slow on 270 km²) against TIN with breaklines (fast, faithful to the contours, needs
  breaklines to look right on ridges). Lean: TIN for the surface, thin-plate only to label.
- [ ] 2.0.6 **Big inputs outside git**. Options: (a) manifests with checksums and local paths, nothing in git but
  derived tiles under 25 MiB (what we do now); (b) DVC with a remote on Ben's machine or a cloud bucket, pointer
  files in git, `dvc repro` for the pipelines; (c) GitHub releases as a file store for the raw inputs the cloud
  session needs; (d) git LFS. Lean: (a) now, (c) when the cloud session needs a raw input, (b) only if the number
  of derived rasters grows past what (a) can track by hand. (d) is out: no chunked access, egress cost on history.
- [x] 2.0.7 **Model schema** (done 7 Nov, f1a6383: option (a)) (`region/model`). Options: (a) hand-written numbered SQL migrations on SQLite, WKB
  geometry, R-tree indexes, dataclasses in Python; (b) SQLAlchemy plus Alembic, typed models, migrations
  generated; (c) SQLite with SpatiaLite for real spatial SQL; (d) DuckDB with the spatial extension, columnar, fast
  analytics, weaker for many small writes. Lean: (a): fewest moving parts, every migration readable, and the
  geometry work happens in Shapely anyway. Revisit (d) for the analysis tables in slice 6.
- [x] 2.0.8 **Ids and legacy keys** (done 7 Nov, f1a6383: option (a)). Options: (a) ULIDs everywhere plus a `legacy_key` table; (b) keep the old
  natural keys as ids and add a display name; (c) UUIDv7. Lean: (a) (sortable, no collisions, old keys still
  resolve).
- [x] 2.0.9 **Rule registry** (done 6 Nov, bde8ef2 and 95013d2: option (a), 137 rules, 163 params) (`rules/registry.yaml`). Options for shape: (a) one YAML file, one entry per rule
  with id, text, ruling, status, priority, tests; (b) a table in the model with the YAML as its seed; (c) rules as
  code annotations harvested into a file. Lean: (a) now, (b) when the UI shows "unratified" chips (slice 3).
- [x] 2.0.10 **Baseline capture** (done 6 Nov, 5d40919: 41 routes every 5 m, Metro run times, issues; TRI times 8a40549 as a pre-ground record) under `tests/baseline/`: every route's rail every 5 m and structure types from
  the current page (headless once, the last time a browser is used), every railsim run time, the 3D issues.
  Options: (a) run the old harness once and commit the samples; (b) commit the old snapshot parts from Ben's
  `hub/work`. Lean: (a), with (b) as a cross-check.
- [x] 2.0.11 **Calibration gates as tests** (done 6 Nov, 5d40919: Orange 35.82/35.74, Needham 34.29/33.94 technical) on today's railsim: Orange Line 35.8 against 35 scheduled, Needham 38.0
  against 40; ±1 % regression on the model's own numbers, ±3 % per segment reported. One way: pytest with the
  configs' `reference:` minutes.
- [ ] 2.0.12 **Bridges and the C&O quad-track viaduct as records** from the bridges page and the KMZs; the RER B
  level on the viaduct checked against Ben's export (needs `hub_work.zip` to reproduce the scene). Options for the
  frame: (a) derive the C&O frame from the Bridge Spans KMZ line (origin at the line's midpoint, x along it);
  (b) ask the chat that built the page for its transform. Lean: (a), checked against (b) if available.
- [ ] 2.0.13 **Viaduct fix** (walls below the track). The fault is structural (a line's level and its structure
  are independent records). Options: (a) in the model, a section on a structure takes the structure's rail; a
  track below its structure is an issue; (b) a quick patch in the old 3D page's context build to clamp the arcade
  to the line's level. Lean: (a) in slice 3 with the structures; (b) only if Ben needs the old page right now.
- [ ] 2.0.14 **Corridor and region ground tiers** from Ben's USGS DEMs and LiDAR (lane B local session, to a spec
  like the 1912 one). Options: (a) COGs per tier, read by window; (b) one Zarr store with pyramids; (c) PMTiles
  terrain-RGB for the map plus COGs for sampling. Lean: (a) plus the terrain-RGB PMTiles in slice 3.
- [x] 2.0.15 **App shell and API skeleton** (done 22 Nov, increment 1 below; spec `Hub_Region_Architecture.md`). Options: (a) FastAPI plus Vite/React; (b) Starlette plus Vite/Svelte
  (lighter, smaller ecosystem for map and 3D bindings); (c) a single Python server with HTMX and canvas, no
  front-end build (fewest tools, but the engine must run in the browser for live editing, which rules it out).
  Lean: (a). Decision record 9.3.
- [ ] 2.0.16 `claude/STATUS.md` board and `claude/Hub_Region_Working_Method.md`; project skills in
  `.claude/skills/` (export before build, rebuild and compare, take a handoff); a hook running the ground and
  engine tests on change.

### Increment 1: the hub platform (21 Nov; spec `Hub_Region_Architecture.md` section 10)

The walking skeleton through every layer: from a fresh clone, `crhub setup` then `crhub serve` brings up the map and the
Line 6 sheet; a PVI level edited in scenario `try` re-solves in the page, saves, and the server's result arrives over
SSE; `crhub export` twice gives byte-identical seeds; the old hub untouched; `crhub doctor` passes on Ben's machine.

- [x] I1.0a Contracts and packaging: `region/core`, launchers, locks, workspaces, kind meta-schema, engine contract v0.
- [x] I1.0b Doctor, data tiers (`configs/hub_paths.json`), CI, Ben's runbook (`region/README.md`).
- [x] I1.1 Store v2: migration 0002 (`rec` envelope, layers, changesets, outbox, conflicts, import runs), merge and
  rebase, legacy ids (match before mint), seeds per layer, backups.
- [x] I1.2 Server: FastAPI `/api/v1`, problem+json, If-Match 428/412, SSE from the outbox, files with Range, security.
- [x] I1.3 Jobs and cache: content-hash keys, early cutoff, goals, scheduler with leases, `cache.db`, blobs.
- [x] I1.4 Engine `vertical.rail@1` ported (path, vertices, design, rail grid), the Node sidecar pool, goldens on 41 routes.
- [x] I1.5 Metro import (`profile_lines`, `registry`, `old_hub`), `profiles.solve_section`, golden diff job.
- [x] I1.6 App: shell with dockview and plugins, URL state, SSE worker, map, line sheet, inspector, jobs, review.

Increment 1 landed 21 to 22 Nov (commits d65828e to 51c551e): built in waves with an independent review of every
package, an integration pass that ran the gate from a clean copy, and a six-lens adversarial review (89 findings, 87
confirmed and fixed or ruled). Gate: setup, serve, map, Line 6 sheet, a PVI edit in scenario `try` re-solved in the
page in about 7 ms and confirmed by the server over SSE, export twice byte-identical, old hub untouched, doctor 21 ok.
Tests: pytest 475 with 1 strict xfail (lane B), engine vitest 32, app vitest 67, Playwright 13. The engine port
matches the baseline rail on 41 of 41 routes within 0.5 mm. Still to confirm: Windows CI green, and `crhub doctor` on
Ben's machine.

Increment 2 (next, in order; spec section 11):
- [x] I2.0 **Always live** (22 Nov; decision 9.31, `region/live`). The server watches every source (each importer's
  files, every data tier's root, index, manifest and handshake, Ben's live `hub/hub.db` through `PRAGMA
  data_version`), settles bursts (1.5 s), imports a change from the working tree as one revertible changeset that
  never overrides Ben (what touches his edits waits in Review), and re-solves only what it touched, the pane in
  focus first. A Sources chip and pane (Pause live, Undo this import, Apply, Check now), toasts in plain words, a
  re-solving mark on the sheet. `file:` dependencies invalidate exactly their results (compute-5), list queries by
  parent invalidate only their parent's goals, a `ground_layer` record follows the 1912 handshake. Budgets as tests
  (`tests/live`, `app/e2e/live.spec.ts`): a saved line file in the open sheet in 2.4 to 2.5 s (taken in 2.0 to 2.2 s,
  solved on the server 2.1 to 2.3 s, with the 1.5 s settle), a burst of 50 writes is one import and one solve, one
  line's change re-solves one section, a re-save or a note edit runs nothing, idle watcher 0.42 % of a CPU, slowest
  save during a 16-line import 61 ms (big imports commit in parts of 100), an import over Ben's edit waits in Review.
  Review (22 Nov, `tests/live/test_robust.py`, `test_parts.py`): a file held open (WinError 32) is looked at again
  and taken in; a half-written, deleted or missing source deletes nothing and the all-clear is said; each file is read
  once into a copy that is hashed and imported; a part that fails, or a hub stopped between parts, leaves the written
  parts one changeset with Ben's edits over them in Review; Undo clears the review items its import raised and stays
  offered after a re-save; pause lets go of `hub.db` and a reconnect is no change; the old hub's own log commits read
  nothing; a source that never stops moving is acted on after 60 s.
  Proof on a live hub (22 Nov, a scratch copy of the tree, Playwright on Line 3's sheet): an old-hub station level
  saved reaches the open sheet in 1.8 to 2.0 s and a line file's station in 2.0 to 2.3 s, in place; 50 writes in 1 s
  are one applied import per importer and one solve; a re-save runs nothing; a Line 6 change solves Line 6 only; a
  source change over Ben's scenario edit is a Review item and his value stays; the idle server 0.75 to 0.98 % of a
  CPU. Fixed: a file saved in the folder above the repo (the 3D artifacts tier's root) or beside the line files no
  longer shows in the pane, its history, the chip's count or its time; a folder two sources watch is looked at once
  per round.
- [x] I2.1 Close the loop: `ground.profile` from `region.ground`, the railsim adapter (`route.assemble`, `railsim.run`,
  `railsim.attribution`), the run-time band and table on the sheet. Gate: edit a Line 6 PVI, see the run time change
  within 10 s, Line 6 within 1 % of `tests/baseline/runtimes.json`.
  **Ben's rulings (22 Dec 2026)**, on the four questions left open below: (1) the 1 % check on Line 6 is held on the
  older design the baseline was recorded on; his current design is recorded too, as the reference from here on. (2)
  Curves stay fitted to his drawn line until 2.1.14. (3) Each station's arrival within 1 % of its direction's trip
  time (about 31 s), except Kyles Lane and Fort Mitchell forward, known differences caused by the fitted curves until
  2.1.14. (4) The settings of plan section 5 go into `rules/registry.yaml` at the values used today, with the rule
  names listed there; nothing in the results changes.
  **Closed (22 Dec)** under those rulings:
  - (1) and (3) `tests/railsim/test_parity.py`, on the older design: running -0.75 % / -0.95 %, trip -0.55 % /
    -0.67 %; every station within 31.2 s forward and 31.1 s back (the next worst 28.1 s, South Fort Mitchell forward)
    but Kyles Lane (35.8 s early) and Fort Mitchell (42.2 s early), each held within 1.2 s of that. The test fails if a
    third station goes out, if one of the two drifts, or if one no longer needs its exception.
  - (1) `tests/railsim/reference_2026-12-22.json`: the run times of Ben's design on main, all 16 Metro lines both ways,
    with the files and settings they were made from; `tests/railsim/test_reference.py` holds the hub to them within
    0.2 s (one step of the simulation) and names the files that changed when it fails. Refreshed on purpose with
    `python -m tests.railsim.reference`. Line 6 there: 50.59 min forward, 50.34 min back, 31 stops.
  - (4) 26 params and 11 rule ids (`tests/railsim/test_settings.py`). Before and after, all 460 outputs of 92 Metro runs
    and their chains (16 lines at the present; 15 also in 1910, 1950, 1990, 2010 and 2030, CVG Express in 2030) have
    equal hashes, as have 112 solves and ground samples; every run has a new key. Found on the way: read as the code
    stood, the registered values would have replaced CVG Express's own (124 mph to 55, spirals 60 m to 20 m), so a line
    config's own figure now stands over the registry's, and a param scoped to a line over both. `railsim.stop_short_m`
    (fixed in railsim's code) and `railsim.background` (not built) are registered but nothing reads them yet; each says
    so. The rules are `provisional` (they record the code; Ben ruled on names and values), but
    `run.horizontal.fit_from_drawn_path`, which is ruling (2).
  - The slow drags of the "Open" note below: the train stalls. Dropping a bend point that far makes 219 to 356 per mille
    under the whole train; the Line 6 train can start on at most 157. railsim's `Simulator.run` then steps the train at
    rest a million times (8 s a direction) and sets it down at the next stop, so the run answered late and with a time
    that was too short (24.5 km: 2,179 s running forward against 2,201 s as saved). railsim is unchanged; the adapter
    (`region/ext/railsim/standstill.py`) sees that the train can never move again and answers at once: "the train stalls
    at 26+259 on 310 per mille toward Beechgrove (it can start on at most 157 there)". The four bend points answer in
    0.17 to 0.30 s (90 m drops, the run alone; 7.9 to 15.5 s before), the 72 drags that get through in 0.61 s at most,
    and every run that finishes is railsim's bit for bit (`tests/railsim/test_standstill.py`). A draft is 422 `stalled`;
    a saved run fails with the sentence; the sheet shows it and drops it with the edit. On a live hub
    (`runtime.spec.ts`, a 60 px drag at 26.0 km): 1.0 s from release to the sentence. The gate's 10 s is met there too.
  - Checked a second time, apart from the build (22 Dec): 230 outputs of the 16 lines' chains, at the present and in six
    other years (CVG Express in one), equal to those of the code before; the reference made again is the same file; 1,360 runs with
    random grade edits on seven lines, four years and three rail conditions, both directions, are railsim's bit for
    bit (898) or stall where railsim stands still for good (462). Added: a train that can only just start on a grade
    is never called stalled (the tests passed with a guard 1.5 times too eager), and the engine's golden suites make
    their report folder (four failed on a fresh checkout).
  State (24 Nov, built, not ticked then: the parity half of the gate waited on Ben's rulings, above). Plan
  `claude/hub_maps/i21_plan.md`. Built: `ground.profile@1` (`region/ext/terrain`, the param `ground.source`, default
  `line_file` while unregistered, so every profiles output is as it was); `route.horizontal@1`, `route.assemble@1`,
  `railsim.run@1`, `railsim.attribution@1` and the draft run (`region/ext/railsim`, `POST
  /x/railsim/sections/{id}/draft`); the run-time band and the Run times card on the sheet. The RouteInput and the run
  name the ground the structure types were made on. Live proof (24 Nov, a scratch copy of the tree, its own var,
  Playwright `runtime.spec.ts` on Line 6, five runs in a row on the final code): a bend point drag released to the
  draft's new trip time on the band in 0.5 to 1.8 s, no draft asked between pointer down and up, Ctrl+Z back to the
  saved numbers with no new run, Save to the saved run over SSE in 1.6 to 3.0 s and equal to the draft, an idle page
  makes no requests. Idle server 1.22 to 1.27 % of a CPU, the same as the hub at `0f562c4` beside it on the same
  container (1.25 to 1.33 %; 0.75 to 0.98 % was measured for I2.0 on a quieter machine).
  Fixed at integration, each with a test that failed first: a save in one scenario re-planned the run chains of every
  other scenario (the saved run took 6 s, then 10, 15, 20 and up to 47 s as scenarios piled up): invalidation now
  stops at views whose layer chain holds the write, and an upstream result moves only its own view's downstream
  goals (`tests/jobs/test_invalidate_layers.py`); params resolved through a plan's read-only store skipped the
  per-write cache, so one structure-solve plan took 2.5 to 2.8 s (now 0.35 s) and a cold chain behind another
  scenario timed out the crossing lines' solves (`tests/jobs/test_plan_params.py`); a job waiting on several
  upstreams is planned again once the last lands, not after each (`test_wait_for_all.py`); one slot of each host
  stays free for the panes' jobs (`test_reserved_slot.py`); the run band no longer takes the station names' top
  margin on the default layout (`stations.spec.ts` "plot keeps room"); Ctrl+Z pressed while a save is on its way
  waits for it and reverts it (`sheet_terms.test.ts`).
  Fixed after integration (24 Nov): `live.spec.ts` (a saved line file in the open sheet under 3 s) failed on a fresh
  hub, because the sheet's first run chain was planned and run while the file was imported (2.4 to 3.2 s alone,
  median 2.7 s, 4 of 20 over 3 s; 3.1 s in both full suites). A live import now holds the scheduler's foreground: until
  it and the invalidator are done, background work (priority 2 and up) neither plans nor starts, and no background job
  starts while a pane's job (0 or 1) is queued or running; the invalidator and the job commits hand background work to
  a background planner thread (`Scheduler.foreground`, `Planner.pause`, `tests/jobs/test_foreground.py`,
  `tests/live/test_foreground.py`). The sheet asks for its run once its first solves have landed
  (`sheet_runtime_pane.test.ts`). Now 2.03 to 2.56 s alone (median 2.11 s, 20 runs on fresh hubs) and 1.96 and 2.06 s
  in two full suites, all 50 passing; `0f562c4` on the same container: 1.98 to 2.44 s. `runtime.spec.ts` now looks
  for the change in either direction, on a bend point with a station between its neighbours, dragged 30 px (release
  to the draft's trip time 0.8 to 1.5 s, save to the saved run 2.7 to 2.9 s). Open: a 60 px drag at some bend points
  (Line 6 at 24.5, 26.0, 26.2 and 28.7 km) makes the draft run itself take 9 to 20 s, all of it in railsim's
  `Simulator.run`; the gate's 10 s is not met for those edits (closed 22 Dec, above).
  Review of the foreground (24 Nov, `tests/jobs/test_foreground_bounds.py`, each failing first): the dispatcher no
  longer picks again a queued job it handed to the background planner (it planned and handed it on in a loop until
  the planner got to it); a restore that takes the outbox back no longer leaves the background waiting for a seq that
  may never come; a background plan waits `BACKGROUND_WAIT_S` once in all, not at each step (a plan holding a lock the
  foreground's own work needs could otherwise wait that long many times over). The sheet asks its run at the latest
  10 s after it opens the line, so a whole solve that never lands cannot leave it without one
  (`sheet_runtime_pane.test.ts`). Measured on fresh scratch hubs after these: `live.spec.ts` 2.00 to 2.30 s alone
  (10 runs, median 2.10 s); `runtime.spec.ts` release to draft 1.38 to 1.45 s, save to saved run 2.72 to 2.87 s
  (3 runs); five PVI drags with Save on Line 6: draft 0.77 to 1.29 s after release, saved run 2.07 to 2.48 s, no
  request or job during a drag, each save ran only Line 6's four jobs. Flaky then: `sheet.spec.ts` "second
  context updates within 1 s" (fixed below), and the 16 ms local solve checks on a hub that has just started (as
  before I2.1).
  Fixed (24 Nov): `sheet.spec.ts` "second context updates within 1 s" failed in 2 of 4 full suites on the I2.1 code
  and in 0 of 4 on `0f562c4` (same container, fresh scratch hubs), so I2.1 brought it in. Measured with request logs,
  a thread sampler and the other tab's CPU profile, it had two causes. On the hub, both tabs' asks for the new
  scenario's run (`POST /compute` with a watch) planned the cold chain on request threads, a submit and a watch each,
  for seconds and right through the save, so the save and the other tab's reads shared the hub with them. In the
  other tab, the record cache told the sheet of the refetch the save's event started as well as of the new revision,
  so it re-solved and redrew twice, and its table showed the level 0.4 to 1.0 s after the save. Now a record write
  (records, changesets, revert, promote, conflict resolve) and a sheet's reads of records and of a section's inputs
  hold the scheduler's foreground as a live import does (`region.api.context.foreground`); a watch plans its job
  once and answers as a submit does, and a second ask finds the plan kept while nothing it read has moved
  (`Planner.plan(reuse=True)`); `RecordCache.watch` reports only a change of the record or its error. The test now
  looks every 25 ms within its 1 s (at the poll's default steps of 0, 0.1, 0.35 and 0.85 s, a level shown at 0.9 s
  failed). With the save's work faster, the run band, which took its 110 px only when the run was asked after the
  whole solve, moved every bar under a drag or click the stations checks had aimed just before ("drags and keys"
  then failed in 3 of 3 full suites); the band now keeps its room, as "updating", from the moment the line opens
  (`sheet_runtime_pane.test.ts`). Tests, each failing first: `tests/api/test_foreground_api.py`,
  `tests/jobs/test_plan_once.py`, `tests/profiles/test_router_foreground.py`, `core.test.ts`,
  `sheet_runtime_pane.test.ts`. After, on scratch hubs: the other tab shows the level 0.33 to 0.78 s after the save
  (4 full suites, measured in the page), the test passed in 21 of 22 full suites (8 of 8 since the 25 ms polling,
  4 of them in the checkout) and 3 of 3 runs of `sheet.spec.ts` alone; "drags and keys" passed in 11 of 11 full
  suites since the band change; `live.spec.ts` 1.99 to 2.52 s alone (10 runs, median 2.14 s); `runtime.spec.ts` release to draft 1.38
  to 1.49 s, save to saved run 2.62 to 2.64 s (3 runs); five PVI drags with Save: draft 0.81 to 1.44 s after release,
  saved run 1.98 to 2.28 s, no request or job during a drag. `stations.spec.ts` "a station with no level is a
  dashed bar" (check 9) was a race: the dashed bar is the state before the line's whole solve lands its design
  (S57), and the faster section reads brought that solve in before the test looked (6 of 15 runs alone failed, 1 of
  15 on `b6df7b0`); the test now holds the whole solve's input while it looks at that state, then checks the drawn
  default level once the solve is in (15 of 15 alone, 4 of 4 full suites). Still flaky, as before this fix: the
  16 ms local solve check of a PVI edit (`sheet.spec.ts` alone, alternating fresh hubs: 3 of 8 failed with this fix,
  3 of 8 on `b6df7b0`), "flags ... a click on a triangle selects its station", and once in 22 suites a 53 ms long
  task in `speed.spec.ts`'s idle sheet.
  Parity, Line 6 against `runtimes.json` `cin_line_6`, from the records through the whole job chain
  (`tests/railsim/test_parity.py`): on the baseline's own design (G2, 33 stops) running -0.75 % / -0.95 %, trip
  -0.55 % / -0.67 % (37.24 against 37.52 min, 51.71 against 52.00 min forward); per station, the worst is 42.2 s at
  Fort Mitchell forward and Kyles Lane is also over 1 % of the trip (31.2 s), on the hub's own curves only: with the
  KMZ fit's curves laid on the same RouteInput the worst is 9.1 s, and in the KMZ frame 2.4 s, running +0.01 % /
  +0.08 % (class geometry D3: the drawn path is up to 13 m off the KMZ near Kyles Lane). On Ben's records in main
  (G3) running -2.22 % / -2.41 %, trip -2.72 % / -2.84 %, because his saved profile removes Greenlee and Lytle Park
  (class design D2); with them restored, running -0.52 % / -0.82 %, trip -0.38 % / -0.58 %. All 16 Metro lines are
  classed with nothing unexplained (`test_every_metro_line_is_explained`). Open then, for Ben (ruled 22 Dec,
  above): (1) which design the 1 % is held on (his records cannot meet it while the baseline predates his two removals;
  or refresh the capture on his design); (2) the per-station tolerance (plan: 1 % of the trip, not 1 % of the station's own arrival); (3) whether
  the hub's curves may stay fitted to the drawn path until 2.1.14 (Line 1 is -5.2 % on them, +0.6 % on the KMZ's);
  (4) register `ground.source`, `ground.sample_window_m` and the `railsim.*` params and `run.*` rule ids of plan
  section 5.
- [x] I2.1b **Options table, Metro only** (moved up from 2.6.2 by Ben, 22 Dec; starts once I2.1 is settled). A pinned
  base and two or more scenarios of one line, a row each: run time each way, average speed, steepest grade, tightest
  curve, station depths, length by structure type, open issues; each cell the value and its difference from the base,
  with the better direction stated per column and differences under a threshold left plain; a click opens that scenario
  on the sheet. No total score. Detail: `claude/hub_maps/kpf_ideas.md` feature 1. Riders, flows and the compare pane
  for every other view stay in 2.6.2. Gate: three Line 6 scenarios side by side, every figure equal to what the line
  sheet shows for that scenario, nothing recomputed that has not changed.
  Built (22 Dec; plan `claude/hub_maps/i21b_plan.md`, how to use it in `region/README.md`): a pane under the line
  sheet, by scenario or by station, with columns to pick, Copy and CSV. Two small jobs a row (`options.times`,
  `options.design`) copy members out of results the hub already keeps; the figures are made in one place
  (`app/src/core/figures.ts`) that the sheet's panels use too. The table asks once and then follows the hub's events.
  A save marks every row it may move at once, and no difference is shown while either side of it is being worked out.
  Gate, passed 22 Dec (`app/e2e/options.spec.ts` on a fresh hub, 7 of 7): main and three Line 6 scenarios side by side;
  every figure and every station depth equals the text the sheet shows for that scenario, in metres and in feet; runs
  started: main 1, first 1, second 1, third 0 (it is the same as main on this line); closed and opened again, no job
  at all; an edit works out its own scenario alone.
  Measured on the build container, fresh hub (budget in brackets): main and 3 scenarios from cold 9.7 to 10.8 s (15);
  12 rows from cold about 23.6 s (60, for 11 rows); the table's request with 12 rows 34 ms at the median, 48 at the
  95th percentile (50); opened warm 191 ms, at most 222 (300); redrawn on another base 9.8 ms, at most 11.1 (16); a
  saved edit marks its row 10 to 14 ms after the save's answer (up to 204 ms in a full test run) and has its new
  values in 1.4 to 2.5 s, 9 to 25 ms after its last job (500); hub start with a 12 row table left open 2.4 s; idle,
  no polling and about 2 % of one core.
  Three timing tests fail now and then, on commit 05c7014 as well as here: `sheet.spec.ts` "second context updates
  within 1 s" (2 of 60 on commit 05c7014, 3 of 30 here) and `test_editing_stays_smooth_while_a_background_import_runs`
  (0.2 s; passes alone, can fail when run after other test folders: 278 ms on 05c7014, 260 to 316 ms here),
  and `test_list_10k_resolves_under_200ms` (1 of 12 on 05c7014, 1 of 12 here). The 16 ms solve check in
  `sheet.spec.ts` stays flaky as before.
  Checked again by two independent readers (22 Dec) and corrected, each with a test that failed before
  (`tests/jobs/test_ask_ends.py`, `app/test/unit/options_*.test.ts`, `app/e2e/options.spec.ts`): a save undone while it
  was being worked out could leave a row "updating" for ever, or on the figures of the design taken back; a failed or
  cancelled run told only one of the rows that shared it; a row that could not be planned was planned over and over; the
  sheet could keep solving on an older input when a newer one came at the wrong moment; a CSV made without the hub said
  "current"; on laptop screens the sheet's error count was cut off, its speed band went without a word and its tables
  had no room for a row; a level being typed in the ground or bend point card was lost when a solve landed (since I2.1;
  the ground card's browser test failed 6 of 40 times on f4b906e, 0 of 40 now). A random test of saves, undos,
  cancels and restarts against the scheduler ends right in 210 runs of 210 (it is not in the repository).
  Open, for Ben: the differences that are coloured (trip 5 s, speed 0.2 km/h, grade 0.5 per mille, curve 5 m, any
  error or warning) are proposals; whether a shallower station is better (now neither). Also open: just after a hub
  start the first opening of the table took 1.5 to 2.8 s, and the rows of a table that was open read "updating" for
  about 11 s (12 rows) while the hub checks them, though nothing is worked out again; station figures are left out on
  lines whose sheet draws a design other than the saved one (seen on Lines 10 and 2b).
- [ ] I2.2 Engine ports: `reframeDoc`, `defaultAlign`, the level solver rewritten, the structure solver from the
  registry with rule ids, flags as data; zero unexplained differences on the 16 Metro routes.
- [ ] I2.3 Review-queue actions in the app (resolve, rebase, promote); the three params the
  engine still takes from page defaults registered (`transition_share`, `short_curve_flag_m`, `design_passes`).
- [ ] I2.4 Chronology, eras, operations, rolling stock and services imported (556 segments, partial dates).

Ideas from KPF Urban Interface (22 Dec, **proposed, not ruled**): `claude/hub_maps/kpf_ideas.md` lists twelve features and
the item each one extends (options table 2.6.2, network by year 2.3.3, colour by measure 2.3.12, filter cards 2.3.5,
service through the day 2.4.1 and 2.4.3, floors-only stations 2.5.4; reach from a station, room to move, and frames
and chapters are new). Ben has ruled on one so far: the Metro options table moves up (I2.1b). The rest change nothing until he rules.

Exit for slice 0: migrations apply to empty and seeded databases; the registry lists every rule the page applies;
the baseline and gates are committed and pass; the 1912 surface meets its spec or its misses are listed; the
bridges reproduce the page's facts table from records.

### Slice 1: Metro (engine, railsim, the line sheet, the Deck adapter; Profiles retired for Metro)

- [ ] 2.1.1 **First route end to end** (any line with a saved profile; Line 6 or 1). Import, solve, run, sheet,
  one edit scored in under 10 s. This is the walking skeleton; it is not a milestone of its own.
- [ ] 2.1.2 **The rules engine lifted**. Options: (a) port `solveTypes` (4 Nov) and the geometry to TypeScript as one
  pure function, built for browser and Node; (b) write the engine in Python and run it in the browser through
  Pyodide (one language, but a 10 MB runtime and slow first load); (c) Rust compiled to WASM for both sides
  (fastest, slowest to iterate, two toolchains); (d) Python only with a drag preview that draws straight grades.
  Lean: (a); keep (c) for hot loops later if profiling says so. Decision record 9.2.
- [ ] 2.1.3 **The contract** `SectionInput` / `SolvedSection`: TypeScript types, JSON schema generated, pydantic
  models generated, versioned. One way; the only choice is the schema generator (zod or typebox). Lean: zod.
- [ ] 2.1.4 **Import of every Metro route**: Deck pieces inside the region, Profiles paths outside, the saved doc
  fields (st, pvi, sg, so, del, ovr, stt, tf, shafts, gnd, gapfill), stations as complexes, platforms with era
  standards, chronology as phases. Round-trip test: inputs lossless.
- [ ] 2.1.5 **Baseline diff per route**: every difference classed same / rule fix with id / unexplained; zero
  unexplained before the slice closes. Options for the report: (a) a markdown table per route; (b) a JSON report
  rendered in the issues pane later. Lean: both, JSON as the source.
- [ ] 2.1.6 **railsim reads solved sections**: a route builder from the contract; the KMZ reader kept only for
  import. "Where the time goes": options (a) marginal re-runs with each restriction relaxed; (b) phase attribution
  (accelerating, cruising, braking) per segment; (c) both. Lean: (c), (b) is nearly free.
- [ ] 2.1.7 **The line sheet pane**: plan strip, profile with ground source, structures, platforms, context, roads,
  curvature and speed limit, speed curve, run-time table, where the time goes, issues, both directions. Options
  for the drawing: (a) one canvas with hand-written layers (fast, full control, as the old page); (b) an SVG/D3
  stack (easier to style, slow past a few thousand elements); (c) WebGL via regl or PixiJS (fastest, more code).
  Lean: (a), with (c) if the TRI trunks make it stutter.
- [ ] 2.1.8 **Job graph and cache** keyed by content hash plus engine version; SSE progress. Options: (a) a small
  in-process graph in Python with a SQLite-backed queue; (b) a task library (Prefect, Dagster: heavy for a local
  tool); (c) Make-style file rules. Lean: (a).
- [ ] 2.1.9 **Invariant tests** over every Metro line on Ben's export, one per registry rule.
- [ ] 2.1.10 **The Deck adapter** (two-way for platforms and station cards; every street id survives).
- [ ] 2.1.11 `metro_profile.py` deleted; railsim configs generated from the model; the Profiles page retired for
  Metro (the old hub keeps TRI and the Deck).
- [ ] 2.1.12 Line works as corridor earthworks from the solved section (phase-dated), in the volumes.
- [ ] 2.1.13 **Arrays, not functions** (scrutiny 6 Nov, item 1): every engine quantity a typed array on the 2 m
  grid computed once per edit; drawing, checks and exports index them.
- [ ] 2.1.14 **Horizontal alignment as real geometry** (arcs, spirals, cant, design speed) with the plan strip editable
  by R and spiral length; radii and speed limits derived. Options: (a) write it in the engine (standard formulas,
  a few hundred lines); (b) fit from the polyline first (railsim's `fit_horizontal` ported) and let Ben edit the
  fit; (c) LandXML import of alignments drawn in Civil 3D. Lean: (b) then (a): fit once, edit as geometry.
  Ends the interim of I2.1: the rule `run.horizontal.fit_from_drawn_path` and the two known differences (Kyles Lane
  and Fort Mitchell) in `tests/railsim/test_parity.py`.
- [ ] 2.1.15 **Profile proposer** beside the solver, never overriding Ben. Options: (a) QP with OSQP (smooth, fast,
  needs convex cost); (b) LP/MIP with HiGHS (method choice as integers, slower); (c) dynamic programming over the
  grid (simple, handles any cost, coarse); (d) the current Regrade and Solve-crossings heuristics kept as they are.
  Lean: (a) for levels with (c) for method choice; (d) only as the fallback during slice 1.
- [ ] 2.1.16 **Quantities** (cut, fill, box, bore, lining metres) from the ground model and the structure solve.
- [ ] 2.1.17 **Flags as data** with rule ids; no UI text in any engine (scrutiny item 5).

### Slice 2: TRI, region-wide, offline

- [ ] 2.2.1 Corridor and region tiers in the ground service (2.0.14 landed); no internet in any run (railsim's
  fetchers behind `--online`).
- [ ] 2.2.2 Outer sections from the KMZ; nodes at the Deck-region seams; seam report at 5 m. Options for the
  seam: (a) split at the region edge and join with a node whose level is shared; (b) extend the inner section
  outward and drop the outer overlap; (c) re-draw the seam stretch in Google Earth. Lean: (a), flag where the
  paths differ by more than 5 m.
- [ ] 2.2.3 Shared trunks as nodes with one level (r07); the D/E lettering as data; the 25 lettered routes and 31
  services (plus 24 pre-RER); platforms 670 ft; the RER canon locks as rulings.
- [ ] 2.2.4 Every TRI service runs offline, run times within 1 % of baseline or explained; the Profiles page
  retired entirely.

### Slice 3: the region map, eras, structures, issues, tables

- [ ] 2.3.1 **Map engine and tiles**. Options: (a) MapLibre with PMTiles for the static layers and GeoJSON for the
  live model (hillshade and 3D terrain built in); (b) deck.gl over MapLibre for very large live layers and 3D
  extrusions (more power, more code); (c) CesiumJS for a true 3D globe (heaviest, overkill at 150 km); (d) Leaflet
  (simplest, no terrain, no vector tiles). Lean: (a), with deck.gl layers only if the live layers outgrow it.
- [ ] 2.3.2 Tile build job: tippecanoe for vectors (or the Python `pmtiles` writer if tippecanoe is awkward on
  Windows), terrain-RGB for the region tier; served with HTTP Range by the API.
- [ ] 2.3.3 Era slider; draw and re-path sections; draw earthworks (Pad, Corridor) with the Section pane for
  slopes and the 3D view for the result.
- [ ] 2.3.4 Structures region-wide (viaducts, bridges, embankments, boxes, tubes) with sizes and costs by phase;
  quantities in the tables; the viaduct fix (2.0.13 option a).
- [ ] 2.3.5 Issues pane and tables; Chronology and Access retired; the Deck keeps streets and plots only (decision
  record 9.5).

- [ ] 2.3.6 **The Deck's editor logic ported unchanged into a Web Worker**, rendering on MapLibre, layout saved as
  append-only operations with ids, base files frozen as base v1 with an alias table and a golden replay test
  (scrutiny item 6). One platform id shared by the Deck, the Profiles and the model (item 7).
- [ ] 2.3.8 **The street and plot editor rebuilt as a pane** (Ben, 6 Nov: "fully editable and more powerful";
  replaces the lean in 9.5). Requirements: draw new streets the plate passes missed; edit any street, block or plot;
  additions from the pipeline merge into the hub instead of overwriting it; smoother layers; sidewalks and kerbs;
  a lot model that can later become buildings in 3D. Options for the editor: (a) MapLibre with terra-draw (or
  maplibre-gl-draw) for the drawing tools and the ported `applyOps`/`rebuildPlots` logic in a Web Worker; (b) an
  iD-style editor (OSM's) adapted to the model (the richest editing model, most code); (c) keep the canvas editor
  and only swap its rendering. Lean: (a).
- [ ] 2.3.9 **Base and edits kept apart, merged on read** (Ben, 6 Nov: the hub separate from the importer, so an
  import merges instead of covering). Model: every street, block and plot carries `origin` (plate id and pipeline
  run, or `authored` by Ben) and a stable id; the pipeline writes only `derived` features of its own plate set; Ben's
  edits and authored features are a separate table; the view is derived with edits applied on top. An import
  re-runs for a plate: new derived features appear, unchanged ones stay, changed ones are listed with the edit
  that touches them, and an authored feature is never moved or removed by an import. Options for the merge: (a)
  three-way per feature with the last import as base (as the hub's seed merge does today, per record); (b)
  OSM-style changesets with per-feature versions and a conflict list; (c) CRDT per feature (overkill for one
  user). Lean: (b), which is (a) with history and a reviewable list.
- [ ] 2.3.10 **Street model for sidewalks and kerbs**: a street is a centreline with a carriageway width, sidewalk
  widths and kerb lines derived (options: widths by distance along the line, or per segment); blocks and plots
  snap to the kerb line; the Sanborn plate gives printed widths as the default source.
- [ ] 2.3.11 **Lots that can become buildings**: plots keep their Sanborn attributes (use, storeys, material where
  printed) and an optional footprint and height so the station workspace and the region map can extrude them later
  (3D buildings from lots). Options for the 3D: (a) MapLibre fill-extrusion from the plot layer (free, flat roofs);
  (b) three.js meshes in the station workspace from the same records; (c) both from one record. Lean: (c).
- [ ] 2.3.12 **Layer rendering**: every Deck layer (Sanborn sheets by year, relief, streets, blocks, plots, lots,
  transit, structures) as a MapLibre source with its own visibility, opacity and year range; the heavy static ones
  as PMTiles (2.3.2).
- [ ] 2.3.7 Two old-hub bugs logged: `rer_deck_routes.py:665` `fn.split('/')` never matches on Windows (junction
  points never update); `station_access_report.py` reports on stale repo profiles. Fix the first in the old hub if
  Ben keeps using the tie before slice 3 retires it.

### Slice 4: the network loop

- [ ] 2.4.1 Services, patterns, missions, headways by period; timetables generated.
- [ ] 2.4.2 **Blocking time**. Options: (a) classic blocking-time stairs from the railsim speed profile and the era's
  signalling (approach, occupation, release; CBTC from braking distance); (b) a full event simulation of trains on
  the network (more faithful, much more work, a second simulator); (c) analytic headway formulas per block type
  (cheapest, coarse at junctions). Lean: (a), which is what OpenTrack and RailSys do for capacity.
- [ ] 2.4.3 Minimum headway per section, junction conflicts, fleet and cycle times; the service view (stringlines,
  stairs, loads).

### Slice 5: the station loop

- [ ] 2.5.1 Station elements; Fountain Square imported from `fs_model.py`; walking graph from `fs_reach.py`;
  reachability, step-free, decision points.
- [ ] 2.5.2 **Flows**. Options: (a) static assignment, quickest path with capacity penalties, iterated; (b) a
  time-sliced queueing model per element (captures surges, still no agents); (c) agent simulation (what the games
  do; the most work, the most to tune). Lean: (a) first, (b) if platform surges matter for NFPA 130.
- [ ] 2.5.3 Level of service from Fruin as printed in TCQSM 3rd ed. (looked up and cited), NFPA 130 clearing (4
  and 6 minutes, the standard's rates), the digging index from earthwork volumes and structure costs.
- [ ] 2.5.4 The station workspace: plan per level, section, 3D rebuilt from the model (three.js; Babylon is the
  alternative with no advantage here); the headless sync deleted; the old 3D page retired. Then CUT.

- [ ] 2.5.6 **The look Ben is aiming for** (Ben, 22 Nov: the 3D artifacts in `_Cincinnati Rail\3D_Artifacts` are "the
  end-goal of this hub (so keep that in mind for the vision)", and the 3D view should eventually include them). They
  are the data tier `artifacts_3d` (`configs/hub_paths.json`, read only, doctor reports it). Before 2.5.4 starts:
  inventory the folder (formats, what each shows), make it the visual reference for the station workspace and the
  region 3D, and decide which artifacts load directly (GLB, glTF) and which are rebuilt from the model.
- [ ] 2.5.5 **3D rebuilt from GLBs per section** built server-side once and cached; exaggeration in the vertex
  shader (`y = g + (z − g)·k`); instanced piers, columns and equipment; stencil caps on cutaways; the camera, presets,
  level filter and exports kept from the old page (scrutiny item 8).

### Slice 6: demand and statistics

- [ ] 2.6.1 The ridership model recovered (v17 scripts) or rebuilt from the docs to v17's totals (8,120,167 weekday
  trips, canon), by era and scenario. Options if the scripts are gone: (a) rebuild from the project docs in Python;
  (b) re-implement in SQL over the model's demand tables (DuckDB). Lean: (a), unless (b) is faster for the grid.
- [ ] 2.6.2 Loads to the stringlines, flows to the stations, the statistics tables, the compare pane everywhere (the
  Metro options table comes first, as I2.1b).

### Slice 7: hardening and retirement

- [ ] 2.7.1 Exporters: KMZ with levels and structures, LandXML, CSV, sheets as PDF/PNG, glTF.
- [ ] 2.7.2 Performance budgets as tests; the one-command rebuild; byte-identical seeds and goldens.
- [ ] 2.7.3 The old hub removed; README rewritten; Ben's migration note.

### Usability standards (Ben, 22 Nov: "easy to use, yet very powerful")

A pane or feature counts as done only when it meets these:

- **Edit where you look.** A value is changed where it is shown (the sheet's cells, the station card, the map), not
  in a separate form.
- **See the effect at once.** An edit shows its result in the same view within a frame; the server's answer and any
  import follow by themselves.
- **Ben's terms.** Names, chainage `k+mmm`, metres NAVD 88 and plain sentences; never an id, a key or a stack trace.
- **Undo always.** Every change Ben makes or the hub takes in can be undone in one step (Ctrl+Z, Undo this import).
- **Nothing silent.** What the hub does on its own (an import, a re-solve, a held change) is said in a toast, a mark
  or the Sources pane.
- **Nothing lost.** No reload, no lost selection, zoom, scroll or unsaved edit when data changes underneath.
- **No commands for daily work.** Saving in the old hub, a Deck tie or lane B's handshake reaches the hub without
  PowerShell; commands are for setup, export and repair.
- **Parity with the old page before a pane counts as done.** Everything the old page showed and let Ben do, the pane
  does too.

## 3. Lane B: the tracks that run alongside

### 3.1 The 1912 ground (local session, `ground/1912/SPEC.md`)

- [~] Registration, contours, surface, checks, done (STATUS.json). Scope: whole survey unless Ben says core first.

### 3.2 Sanborn (local session; nothing re-derived)

- [x] 3.2.1 Check `Maps\Topography_Export` and `Maps\MCD_Tiles_Snapshot` exist.
- [x] 3.2.2 Tiles back into `hub/sites/deck/tiles_*` (out of git, checked against the manifest).
- [x] 3.2.3 Pipeline and picks into the repo (section 3 layout of the migration plan), paths repointed, no rebuild.
- [x] 3.2.4 Read-only seam report (and the applied refit: seams 2.88 to 1.57 m median, cd9e23f) over the existing plates.
- [~] 3.2.5 New plates one batch at a time (local session: 25, 28, 39, 40 built; line editor and rail rules on 44), each with its ruling first (Price Hill; Northside and Spring Grove;
  Camp Washington; east and Norwood; basin). Existing streets never move unless the batch's ruling says so.

### 3.3 Bridges and viaducts

- [ ] 3.3.1 Ben's export and `hub_work.zip` for the RER B level on the north viaduct.
- [ ] 3.3.2 The Newport riverfront approach (RER-4 south) still to draw in Google Earth.

### 3.4 Rulings and canon

- [x] 3.4.1 Tunnel-method rules ratified (the eleven, 6 Nov, 95013d2) (the registry shows each as unratified until then).
- [ ] 3.4.2 Fact tracker canon update (r18): the deck dates, the Embankment dates, D/E lettering.
- [ ] 3.4.3 The change catalogue reviewed once the 1912 surface is in: real works dated, errors dropped.

### 3.5 Design work in the tool (once the line sheet exists)

- [ ] RER A dive-under at Union Terminal (r06); Line 14 at Norwood Central (r08); the stacking question at Fountain
  Square (slice 5).

## 4. Checkpoints

A checkpoint when a slice or a lane-B batch lands: Ben exports and pushes `main`; lane A merges `main` into
`hub_region`, reruns every test on the export, reports differences, updates STATUS. Between checkpoints the lanes
do not touch each other's paths.

## 5. Rulings so far

6 November: branch `hub_region`; map 3 to `ground/2026`; ledger years stay `null` where not ruled; the deck done by
1913; Lunken 1937-1941; the interstates about 1940-1965; the kept-works zones fluid with per-zone years; the river at
139.62 m for every year; map 3's river bed is canon; the river bridges page and the C&O/intercity viaduct are part of
the implementation (walls below the track); the 1912 ground re-derived from the sheets as a true 1912 surface;
Sanborn not re-derived; slice order as listed; Line 6 not a milestone of its own; all section 6 leans taken on 6
November (the Deck as street editor now superseded by 9.5); RER B follows the north arch viaduct's deck north of
Northside (the straight grade goes) and leaves it south of Camp Washington on a ramp viaduct of its own, walls below
the track, to the tunnel that meets RER A; the Deck rebuilt as an editor with base and edits kept apart.

## 6. Open rulings (with leans)

- 1912 scope: whole survey (lean) or core first.
- D/E lettering: as the Deck and KMZ have it (lean) or as tracker 2M.
- Region box: TRI extent plus 5 km (lean).
- Fountain Square platforms: 400 ft as the editors (lean) or the model's 500 ft.

## 7. Risks being watched

Engine port drift (baseline diff, goldens); lane B edits during a cutover (checkpoint rule, importers never
overwrite); the Sanborn pipeline's absolute paths (the paths file); rasters outgrowing git (2.0.6); standards figures
from memory (cited before use); the length of the road (each slice usable; order can change at any checkpoint).

## 8. Things deliberately not done

Power-supply load flow and full ETCS braking curves in railsim; animated walkers in the station loop; money in the
digging index; a 3D globe; re-deriving the Sanborn streets; keeping the Python copy of the rules.

- 9.8 **No outside engine** (6 Nov, scrutiny). Context: Ben asked whether to find or code a new engine. Options:
  Civil 3D / OpenRail (geometry only, not scriptable, no canon); OSRD (runs trains, no vertical design); port the
  page; rewrite from the registry. Decision: port the geometry and checks, rewrite the solvers from the registry with
  the 4 Nov code as reference, add what no tool had (horizontal alignment, proposer, quantities). See
  `Code_Scrutiny_2026-11-06.md`.

## 9. Decision records (context, options, decision, consequences)

- 9.1 **Ground as a model, not a raster** (6 Nov). Context: five layers of different ages, two frozen bakes. Options:
  more rasters per era; parametric works composed on a base. Decision: parametric works on the real 1912 base,
  rasters as caches. Consequence: the 1912 surface must be true; the re-derivation.
- 9.2 **Rules engine in TypeScript** (6 Nov, provisional). Options: 2.1.2 a-d. Decision: (a). Consequence: Node in
  the toolchain; Python never re-derives a level.
- 9.3 **FastAPI plus Vite/React** (6 Nov, provisional). Options: 2.0.15 a-c. Decision: (a). Consequence: a
  front-end build step; Range and SSE for free.
- 9.4 **SQLite with hand-written migrations** (6 Nov, provisional). Options: 2.0.7 a-d. Decision: (a).
- 9.5 **The Deck is rebuilt as the street and plot pane in slice 3** (Ben, 6 Nov; replaces the earlier lean to keep
  it). Options: keep as is; fold into the map as a viewer; rebuild as an editor with its data model designed for
  sidewalks and lots. Decision: rebuild, with base and edits kept apart and merged on read (2.3.8 to 2.3.12). The
  old Deck keeps running until the pane has done a real task; the Sanborn pipeline stays a separate importer.
- 9.6 **Dates, layers and zones as data** (6 Nov, Ben). Context: the old hub unravelled on timeline changes.
  Decision: no date, layer, level or geometry in code; ledgers and zone files with per-item years. Consequence: a
  test that a date change is one record edit.
- 9.7 **Sanborn frozen, not re-derived** (6 Nov, Ben). Decision: existing streets, plots and tiles are data; the
  pipeline is kept for new plates only.

- 9.9 to 9.30 (21 Nov): the hub architecture. One record store (`rec` envelope, kinds as YAML schemas); layers as
  one copy-on-write mechanism for imports, the old hub, Ben's main and scenarios; three-way rebase that never
  overrides Ben; kind files and feature folders; whole-record PUT with If-Match and JSON Patch; chainage basis
  declared (grid 26916, for Ben to rule); heights NAVD88 m with the datum per ground layer; the view as layer, year,
  month, timeline; ids matched before minted with an id ledger in git; truth DB and rebuildable cache DB; jobs keyed
  by content hashes with early cutoff; a Node sidecar pool for the engine; TypeScript 6.0 pinned, uv with a pip
  fallback; `crhub` launchers with `var` outside synced folders; the strangler by authority per kind; seeds per
  layer; one owner per rule value; lane-B inputs as data tiers; byte-identical seeds; maps offline. Full text in
  `Hub_Region_Architecture.md` section 2.

## Sources read for section 0

- Walking skeleton and first slice: [hanssamios.com, how to work on the big architectural initiative](https://hanssamios.com/dokuwiki/_export/xhtml/how_do_we_work_on_the_big_architectural_initiative); [Conffab, One does not simply rebuild a product](https://conffab.com/presentation/one-does-not-simply-rebuild-a-product/).
- Decision records: [Docsie, Architectural Decision Record](https://www.docsie.io/blog/glossary/architectural-decision-record/); [OPG Sirius architecture decisions](https://docs.sirius.opg.service.justice.gov.uk/documentation/architecture-decisions).
- Monorepo ownership: [Platzi, monorepos](https://platzi.com/cursos/software-avanzado/monorepos-con-pantsbuild-en-proyectos-re/); [dotclaude decisions wiki](https://github.com/xsyetopz/dotclaude/wiki/Decisions-Architecture).
- Big geospatial data and git: [DVC for geospatial training data](https://geospatialannotation-com.pages.dev/dataset-versioning-spatial-data-sync/implementing-dvc-for-geospatial-training-data/); [versioning large imagery](https://geospatialannotation-com.pages.dev/dataset-versioning-spatial-data-sync/implementing-dvc-for-geospatial-training-data/how-to-version-control-large-satellite-imagery-datasets/); [Hacker News thread](https://example-ecru-phi.vercel.app/item/41888937). These are secondary sources; the practice (manifests, pointers, derived tiles under the size limit) is what we already do.
