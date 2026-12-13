# Status, 12 December 2026 (evening): retraining and Claude's own checks

## Ben's requests (12 Dec)
1. "plates 5, 7, and 51 are done. Can you try retraining the models for the other plates that we are trying to use as the
   basis for the full retraining? 53 is in progress, so you can edit that as well (as long as you don't remove my set lines)."
2. "while that's running, can you try your own hand at a few plates like 3, 4, 8A, 10, 54A, etc." up to **93% weekly usage**
   (all models; Fable was already at 93%, so no Fable agents). Usage at the start: 70%; resets 13 Dec 08:00.

## 1. Retraining (done)
- tools/sanborn/unet/train_v3.py: area_ng1 / lines_ng1 fine-tuned (--init, --lr 3e-4, 2000 its) on 43 45 80 82A + Ben's
  1A 5 7 51 whole (make_labels_v2.py map --no-val; data/sanborn/train_v3/, frozen copies train_v3_src/frozen_2026-12-12/).
- Result (data/sanborn/train_v3_runs/summary.md), plate 44, 6 grids, baseline 0.511 PQ:
  E1 0.741 (+0.230, 6/6), E2 0.726 (+0.215, 6/6), E3 0.743 (+0.232, 6/6, merges 7.3 vs 12.2), E4 0.734 (+0.223, 6/6).
  All qualify under the rule written before the run; pick E3 = area_ft_s1 + lines_ft_s1.
- Shipped only to the training set's unchecked plates: copied as unet_data/models/area_v3.pt, lines_v3.pt (area_ng1 /
  lines_ng1 untouched); pinned per plate by unet_data/N_nets.json (blocks_noguide.nets_of; run_plates honours it) on
  54A 79 53 66 68 76 58 89; backups of their files in data/sanborn/_backup_refresh_2026-12-12/.
- run_plates.py on the 8 plates under the GPU lock (bench_2026-11-28/text_f5/common/gpu_run.py); log
  train_v3_runs/refresh_run_plates.log. 53 is protected (Ben's edges_ben.json: 8 lines, all added, so they survive new
  lines): its new outlines go to unet_data/53_new/ and must be installed by hand, then run_plates 53 again for its bins.
- Code changes (uncommitted): unet.py, edgenet.py (--init, --lr), make_labels_v2.py (--no-val), blocks_noguide.py
  (--area/--lines, nets_of), run_plates.py (pins), train_v3.py. Backups: _backup_code_2026-12-12/finetune/ (+ second copy
  _second_copy_finetune_2026-12-12/; refresh the second copy after the blocks_noguide/run_plates edits).

## 2. Claude's checks (running)
- claude_check/: render.py (tiles with numbered found lines), apply.py (verdicts -> joined, ink-snapped, cornered lines ->
  N/edges_claude.json, never edges_ben.json), score.py / diff.py (against Ben's lines on a checked plate), BRIEF.md (for
  checking agents).
- Blind test on plate 7 (3 tiles, one agent, 125k tokens): recall 0.953 / precision 0.961 within 4 px of Ben's final
  lines, vs 0.775 / 0.913 for the found lines alone.
- Plates: 3 (west done: 89 wrong, 44 added; east running), 4 (two agents running), 8A and 10 next, then 54A (after the
  refresh, re-render), then the training-set plates 58 66 68 76 79 89 (not 53: Ben is doing it).
- About 250k tokens per half plate, about 1% of weekly usage per plate (71% after plate 3 west).
- Open question for Ben: how he wants to see Claude's checks (editor layer, or "start from Claude's check" that becomes
  his edges_ben.json once he reviews it). Nothing of Claude's is in edges_ben.json.

## Update 18:20
- Refresh DONE on all 8 (run_plates log train_v3_runs/refresh_run_plates.log). Blocks before -> after: 54A 56->93, 53 63->95,
  58 56->89, 66 106->109, 68 57->58, 76 98->104, 79 94->87, 89 56->50 (uncut sheets fewer: merges or fewer false blocks,
  unknown). 53_new installed by hand (old files in _backup_refresh_2026-12-12/53/), run_plates 53 redid its bins; Ben's
  53 edges_ben.json / rail_ben.json sha unchanged (3a26d9ca / 97e6f71f). Ben must reload the editor tab.
- Claude checks: 3 DONE (both halves; doubts on railroad ground, see agent notes below), 4 east DONE (west running),
  8A and 10 running (2 agents each). Tiles rendered for 54A 58 66 68 76 79 89 (refreshed lines).
- Queue: 54A, 58 (launched 18:20), then 66, 68, 76, 79, 89; two agents per plate (west cols 0-3 / east cols 4-6, grid 5x7).
  Check usage between launches; stop at 93% (all models). 72% at 18:20.
- At the end: run `python apply.py N --review` once per plate (both verdict files), copy claude_check to the second-copy
  folder, refresh the second copy of the code, write the report for Ben (counts per plate, doubts), and ask him how he
  wants to see Claude's checks in the editor. Nothing committed yet (code changes listed above + claude_check + editor
  show boxes from 11 Dec are uncommitted).
- Agent notes worth passing on: found lines take dimension/building lines 15-20 px inside the heavy line, pipe lines in
  streets, rail tracks and bridge edges; they miss alleys and whole street sides. Plate 3 doubts: C.N.O.&T.P. railroad
  strip r0_c0 (both edges kept), railroad-owned ground r1_c0-r2_c1, Sloo St dead end; plate 4: Bernard Alley and a 12'
  strip added on both sides, a ~4 ft gap between two blocks r2_c3.

## Update 18:45
- 4 DONE (both halves; west: 55 wrong / 79 added; east: 29 / 45; final 229 lines). Doubts on 4 west: rail-ground edges
  added in r2_c0, r2_c1, r3_c1 (Ben may want none along rail ground); r0_c2 lines 179/184 (narrow passage, kept);
  r3_c1 line 301 marked wrong as the 10" W.P. pipe in Baymiller; Toledo St east side gap left open; W. Sixth south side
  in two pieces (final 152, 216).
- 66 and 68 launched 18:45 (Agent, two halves each). Queue left: 76, 79, 89. Usage 72%.
- A Workflow (check + independent reviewer + fixer per plate, also re-reviewing 3 and 4) was DENIED by the auto-mode
  classifier. Do not redo it by other means; ask Ben whether he wants the review/fix pass.
- 58 east DONE (41 wrong / 31 added; west still running; rerun apply.py 58 --review after west). Doubts: r1_c6 392/397
  (13' strip lot lines, marked wrong), r3_c5 323/355 (10' strip off Francisco read as a lot), r3_c6 414/400 (pipes),
  no sides along washed grey/blue/orange boundaries (judged subdivision lines).

## Update 19:00 — Ben: "Yes, review and fix"
- Workflow wf_f7d553d5-387 (task w9pvzi0gr) running: review+fix on 3 and 4; check+review+fix on 79 and 89.
  Script: C:\Users\peckb\.claude\projects\C--Users-peckb-Documents--Personal--Cincinnati-Rail\83c1cab4-4c08-4988-89ae-6585d7b5fa57\workflows\scripts\sanborn-claude-check-wf_f7d553d5-387.js
  args: [{n, rows, cols, check}] ; check:false = review+fix only. Reviewer writes nothing; fixer writes N/verdicts_fix.json
  and may delete a bad checker add.
- When the Agent checkers on 8A, 10, 54A, 58 (west left), 66, 68, 76 finish: run the same script with check:false for
  those plates (grids: 8A 5x7, 10 5x6, others 5x7). Stop at 93% weekly (TaskStop the workflow).
- 8A east DONE (44 wrong / 117 added; west still running). Doubts: park boundary r1_c4/r1_c5 (side added between
  Longworth lots and Washington Park; remove if one block); many thin-line alleys added (Wetsel, Adrian, Shute/Emerson,
  Britt, Ira, Baldwin, Elkins, Doerr, block 35/37 alleys); enclosed 10' strips not reaching a street skipped.
- 68 east DONE (21 wrong / 20 added; west still running). Doubts: six dead-end streets closed with an end line
  (Rosedale Pl r1_c4, Van Antwerp Pl r1_c5, Lee south end r1_c5, Blair Ave and Stewart west ends r3_c4, Lee Pl
  turnaround r1_c6 unsnapped); r3_c5 PL south side / Reading Rd corner ~14 px high; 5' city foot walk not a street.
- 10 west DONE (54 wrong / 54 added; east still running). Doubts: Floyd and Fern alleys (r0_c2, r1_c2) treated as
  streets (block line breaks at their mouths); 15' alley r2_c2 (121,158,310,308) and 10.71' strip r3_c2 (91,228) marked
  wrong as private; dead-end closures kept: Findlay 282 (dashed), alley end 241 r2_c1, Kelly 316. Kelly sides stop at the
  c2/c3 edge: told the east checker to carry them on in r2_c3.
- 10 DONE both halves (final run: wrong 106, added 164, final 233). East doubts: big block York/Hulbert r1_c4/r2_c4
  strips closed at both ends -> 178,243,189,195 wrong; Kirby Alley as dead-end L kept (217), east side add unsnapped;
  TS block r1_c3 east side on outer line (92 wrong). Kelly sides carried through r2_c3.
- 19:15 review+fix workflow for 10 launched (wf_d95fb5d7-528, task w2j4f6gu0). Usage 76%.
- 66 east DONE (41 wrong / 15 added; west still running). Doubts: railroad strip Omaha St-viaduct r1_c4/r2_c4 both
  edges kept (98, 468), 98 runs under the viaduct deck; 446 (pink band at lot rears, no street) wrong; lane east of
  Bates St and 10' strip lot 99 not added (thin lines); Locust split across Hemlock/Melrose with unsnapped adds (~7 px off).
- 54A east DONE (39 wrong / 59 added; run with both files: wrong 119, added 204, final 516; west agent not reported yet).
  Doubts: r1_c4 ~5 ft strip between lots 47-49 and 76 (both edges added; may be a gap between blocks); Thomson Alley top
  line read as lot line; CORPORATION strip kept as street; DECKER read as lot; r2_c6 lot 1 top along a 10' alley with
  12" pipe; line 22 wrong, its replacement reaches into r0_c3. apply.py joins sides across narrow alley mouths (Alley 14).
- 58 DONE both halves (wrong 92, added 188, final 480). West doubts: coloured-band diagonals added as sides where
  streets dead-end at them (teal r1_c0/r2_c0 + block P, pink r3_c0/r3_c1, teal branch r3_c0) and block 20 top y~800
  r1_c0 - delete if bands are not sides; 10'+10' strip r3_c2/r4_c2 closed at both ends (206, 212 wrong); block 49 strip
  open = dead-end alley; Smith's Sub north side and Kenton St east side r3_c3 not added.
- apply.py faults reported by checkers (fix later, not now): ink-join bridges street/alley mouths when a short duplicate
  piece covers 75% of the gap; corners can extend a line to where a sheet-outline line would reach.
- 66 DONE both halves (wrong 80, added 93, final 572). West doubts: hospital-ground drive lines kept r0_c1 (99, 100,
  115, 495, 546; may be private drives); unnumbered strips as dead-end alleys (30' r1_c3, 40' off Reading Rd r2_c3,
  15' off Highland r3_c2); closing ends added for Malin, Maxwell, Edmunds, Gerard. apply.py: final 186 joined across two
  streets (r2_c1 x524 -> r2_c2 x256).
- 19:30 review+fix workflow for 58 and 66 launched. Usage 78%. Still to launch review+fix: 8A, 54A, 68, 76 (after
  their west/other halves report). Rough budget: should land ~91%; stop at 93%.
- 8A DONE both halves (wrong 101, added 256, final 365). West doubts: Central Parkway lines labelled 4" W. PIPE kept as
  found (9/172 r0_c3, 13/235/230 r1_c3, 184/75/204/262 r2_c3) - may not be sides; 163 r2_c3 subdivision boundary kept;
  368 r2_c3 diagonal corner cut kept; Smith alley block 18 added unsnapped on faint ink; dead-end alleys Grange (r0_c3)
  and private alley block 19 (r2_c2). 316 follows the paper crease r3_c3 (wrong).
- 8A review+fix launched (wf_0785e5a2-b33). 68 DONE both halves (wrong 57, added 57, final 374); review+fix launched.
  68 west doubts: 160 r0_c1 rear lot line behind lots 18-30 kept; thin curved road r0_c1 may be a private drive; inner
  Baxter curve r0_c2 up to ~18 px off ink. apply.py: corners() spikes on curves when joints turn < 25 deg (ends jump to
  a crossing two segments away).
- 68 review+fix launched (wf_318b592c-452). 76 east DONE (83 wrong / 33 added; with west file: wrong 118, added 71,
  final 499; west agent not reported yet). Doubts: r1_c4 diagonal Ave dead-ends at a thin line (only street end added);
  r3_c6/r3_c5 204/338/360 kept on lot fronts, heavier line ~20 px outside past teal band may be the real side or sewer;
  kept but unsure 45/55/271 (strip r3_c6), 395/513 (Stagge land edge r2_c4), 476/484/550 + 382/545 (corner by sheet
  edge r0_c6/r1_c6), 162/237 (labelled pipes r4_c6). Creek banks and the KEY box marked wrong.
- 76 DONE both halves (wrong 118, added 71, final 499). West doubts: r1_c3 block 49 NE side wobbly pieces round a big
  printed "R" (463, 560, 612, 505); r3_c3/r4_c3 creek and Besuden open land lines kept (572, 548, 482, 611, 415, 554;
  427/435/335/453 right-of-way above the track); r4_c1/r4_c2 lot strips south of Lexington no bottom along the track;
  r2_c0 triangle lot not added, block 45 crossed by track no sides.
- 76 review+fix launched ~19:50. Usage 81%. Left to launch: 54A review+fix (after 54A west reports). Watch usage: stop new work at ~91%, TaskStop workflows at 93%.
- 54A DONE both halves (wrong 155, added 220, final 548). West doubts: r0_c3 Alma St east side through the crease
  nosnap add, 638 jog kept; r1_c1 dead-end closure for 10' alley; r1_c3 611 (orange) kept. apply.py: the 400-px ink
  join bridges alley/street mouths when the next block's ink continues or text sits in the mouth ("Z" r3_c2, sewer T
  r1_c2, "33" r2_c2); the checker replaced ~35 correct found lines with adds to split them (9 nosnap, 6 tilted <=1.2 px).
- 54A review+fix launched (wf_c7656554-087) ~20:00. Usage 82%. All review runs now launched; only waiting. Check usage every ~10 min.
- 10 REVIEW+FIX DONE: reviewer 12 problems (Holt Alley sides, Western Ave sides, ballpark block corner, lines across
  Naeher St and Garden St mouths, Rover Alley end), fixer fixed 10, removed 1 checker add; final 236 lines.
  Not fixed: line 130 r3_c5 past curved corner (corners() ignores crossings < 25 deg); ~20 street sides run across
  10-15 ft alley mouths (Kimpel, Bright, Gibson, Porter, Curry, Turner, Dupont, Kirby, Lubke, Kline, Wolf, Holt) - from
  found lines spanning mouths and apply.py joins. BRIEF says alleys are streets, so these should break; fix in
  apply.py after the run (split kept lines at blank-paper gaps; no join across blank mouths), test on Ben's 5/7/51.
- apply_dev.py (mouth split: never join across a blank mouth bounded by same-side strokes; split finished lines there;
  ends locked) + score.py --file. Check only (thresholds set before; _dev_test.sh), found lines alone, whole plate:
  5: 61 splits, R .684->.683, P .893->.896; 7: 56, .800->.798, .936->.941; 51: 55, .495->.494, .652->.656; plate 7
  blind tiles unchanged .953/.961. ~75% of removed px were off Ben's lines. PLAN: after all runs end, back up apply.py,
  swap in apply_dev.py, rerun apply on every checked plate (with --review), compare counts.
- 20:25 usage 85%.
- 68 REVIEW+FIX DONE: 18 problems, 14 fixed (6 street mouths, Van Antwerp Pl, 4 missing sides, spur 326); final 385.
  Not fixed: Louis/25' alley (letter W fills the mouth, ink 0.83 -> joined); Highland bends, Glenwood, double line on
  the curved street (corners() carries ends past bends: pieces < 25 deg ignored). The fixer split mouths by re-adding
  pieces close to the join limits (fragile; the mouth split in apply_dev makes that unneeded).
- apply_dev.py now also: an end with another line starting within CONT=12 px at 1-25 deg (a bend) is not carried.
  Re-check: 5 split P .897, 7 .941, 51 .657 (base with bend fix: 51 .653); recall unchanged; 7 blind .953/.961.
- Lettering-aware mouth test (v3: thin-ink, THICK 7 px) FAILED the one check (1400-2350 splits per plate, recall -0.08
  to -0.11): reverted to v2 (blank mouth + bend fix), kept as _apply_dev_v3_lettering_FAILED.py. Lettering in mouths
  (pipe labels, street names) stays a known gap: Wetsel/Providence/Pleasant on 8A, Louis on 68.
- 8A REVIEW+FIX DONE: 35 problems, all fixed (pipes in Central Parkway, overruns, Smith alley re-drawn, Wise Alley,
  Pleasant St / Providence / Laurel mouths); 4 checker adds removed; final 376.
- 54A REVIEW+FIX DONE: 12 problems, all fixed (Morris block east side, block 280-287 bottom, 10' alley in block 43,
  block 50 top, Slack St gap, pipe pieces in alleys); 1 checker add removed; final 548.
- 58 REVIEW+FIX DONE: 11 problems, 10 fixed (block 49 alley opened at both ends, block 58 south side onto heavy line,
  lot-8 west side, Smith's Subd'n north side, gaps); final 479. Not fixed: Post Alley east mouth (lettering ink join).
- 66 REVIEW+FIX DONE: ~18 problems, 16 fixed (mouths of Vauhn/ST/Burnet/Gerard/Oak/June etc.); final 610. Not fixed:
  Hinman/Tuxedo corner (fixer disagreed: only a pink band); 6 narrow mouths still crossed (400 px ink join, lettering);
  line 96 ends ~29 px above the viaduct deck.
- Running: workflow 1 (79, 89 check+review+fix; 3 and 4 reviews done per files) and 76 review.
- 76 REVIEW+FIX DONE: 28 problems, all fixed (Catharine Ave east side ~975 px, Mills Ave side, creek blocks 85/86/87
  moved to outer lines, ~15 street-mouth crossings, strip-lot sides stopped at the first track); 3 checker adds
  removed; final 505.
- ~21:00 usage 87%. Extra plates (old found lines, area_ng1): rendered 2 (5x6), 6 (4x6), 9 (4x6). Workflow check+review+fix on 6 and 9 launched; 2 only if usage allows (stop at 93%).
- 21:10 usage 88%: plate 2 NOT started (6, 9, 79, 89 still to finish should take it to ~92%).
- Workflow 1 DONE. 3: 17 problems, 16 fixed (+ I added found 157/211/298 to wrong as the fixer advised: rail-lot rear
  line r1_c4) -> final 184. 4: 17 problems, all fixed, final 228. 79: checkers 62/90 + 44/117; 31 problems, 30 fixed,
  4 checker adds removed, final 630 (left: Roe mouth with hydrant circle). 89: checkers 18/42 + 47/91; 19 problems, 18
  fixed, final 367. Doubts 89: city-limits lines used as block sides (blocks 9-11 N, 41 E/S, 44 S) - Ben's convention?;
  inset above the frame (Alexander Clark lot / Kennedy Av) left as found; [12]/[3] strips. Doubts 79: edge-street
  outer sides added (Madison N, Deerfield W, Dunbar W ...) - Ben draws edge streets himself, delete if unwanted.
- Only workflow wj1dcyl34 (6, 9) still running. Then: swap apply_dev -> apply.py and rerun all checked plates.
- 21:40 usage 89%: plate 2 check+review+fix launched (last one; expected ~91-92%).
- 21:50 usage 90%.
- 6 DONE: checkers 80/73 + 122/123; review 9 problems, all fixed, 3 checker adds removed; final 205. Doubts: W. Court St
  north side has no printed line at r2_c1 (left open); railroad block Hopkins-Clark given sides; two 40' strips east of
  McLean (one is Oehler) treated as streets; J. Garrard lots top line = lot line inside block 5; W. Eighth viaduct: no
  sides on the deck; coloured bands between lot backs not alleys; r2_c4 E-W street read as dead end at the grey band.
- 9 DONE: checkers 33/73 + 37/48; review 5 problems, all fixed; final 165. Doubts: Curran St west side only dashed along
  the C.N.O.&T.P. ground; Sedgewick St (50 ft) through railroad ground, thin lines; dead-end court in block 26 (Orr's
  Subdivision) both sides added.
- Running: plate 2 only.

## Final state 12 Dec ~22:15 (usage 94% at 22:05: over the 93% limit; plate 2 workflow STOPPED; no more agents)
- All agents ran on claude-opus-5-5 (checked in transcripts); the Fable jump 93->100% was not this work.
- Checked + reviewed + fixed: 3 (184 lines), 4 (228), 6 (205), 8A (376), 9 (165), 10 (236), 54A (548), 58 (479),
  66 (610), 68 (385), 76 (505), 79 (630), 89 (367). Plate 2: both halves checked, review NOT run (stopped); apply.py 2
  --review run by me.
- Each plate: N/edges_claude.json (reviewed, apply.py) and N/edges_claude_split.json (apply_dev.py: mouths split, bend
  ends kept; NOT reviewed by eye; splits per plate 9-87). apply.py itself unchanged.
- Open for Ben: how to show Claude's checks in the editor; whether to swap apply_dev into apply.py; conventions
  (city limits as sides, edge streets, rail ground, coloured bands, dead-end closures, thin-line alleys); commit.
- 22:20 Ben: "Finish 2 now" (overrides the 93% stop for plate 2). Resumed wf_f7c10c5d-343 (task wgl3sqtgb): checks cached, review+fix live.
- 22:45 Ben on how to see Claude's checks: "Just a starting point for me". edit_server.py: a plate with no edges_ben.json
  opens from claude_check/N/edges_claude.json (lines claude:true; not if N_edges.json is newer than lines.json);
  edit_page.html: Claude's lines yellow until Ben moves/marks/deletes them (mark/del clear the flag, undo restores it),
  info shows "Claude's, not yet looked at: X lines, Y deleted"; saves keep claude:true on untouched lines. New
  `--dry-run` switch (launch entry line-editor-test, port 8779) for tests: saves answered, never written. Tested on 3
  in the dry-run copy; no edges_ben.json written. Ben's own server (8770) needs a restart to pick this up.
  Backups: _backup_code_2026-12-12/claude_start/ (+ second copy).
- 2 REVIEW+FIX DONE (Ben: "Finish 2 now"): checkers 85/112 + 57/64; review 17 problems, all fixed, 2 checker adds
  removed; final 267. Split version written; second copy updated. Ben's restarted editor serves 2 from Claude's check.
  Doubts 2: river-bank sides for blocks 35-37 (unsnapped); rail-yard blocks 32-34, 38-40 given their thin outlines
  (38-40 open on the river side); Cincinnati Southern freight depot outline kept (may be shed lines); PLAY GROUNDS and
  PUBLIC ground got no sides; block 17 + Burrows' subdivision as one block (blue band = subdivision line); alley mouths
  still joined where lettering or pipes fill them (Halpin, Corrigan, 10' alley east of Plum, Benham).
- ~23:30 Ben: "You can continue past 95% if you need". Rendered 11, 12; check+review+fix workflow launched for both. Stop at ~98% (100% would block everything until the 08:00 UTC reset). Commit question still open.
  Workflow for 11+12: wf_e1dc5297-463 (task wkii6sxcp). When done: python apply_dev.py N --out edges_claude_split.json for 11 and 12; copy verdicts/edges to ../_second_copy_claude_check_2026-12-12/N/; report; if usage >= 98% TaskStop wkii6sxcp.
- 23:40 usage 96% (11+12 running).
- 23:50 usage 97% (11+12 running; stop wkii6sxcp at 98%).
- 23:57 usage 97% (11+12 running).
- 00:03 Ben: "Keep going to 100% if it isn't by 2am" = keep going until usage hits 100% or 02:00, whichever first. Rendered 13, 14; launching their check+review+fix.
  Workflow 13+14: wf_7527120a-fc8 (task wxq1a5i66). 11+12: wf_e1dc5297-463 (task wkii6sxcp).
  At 02:00 local: TaskStop both if still running. If 100% stops them first: after the 03:00 reset, resume with
  Workflow({scriptPath, resumeFromRunId}) and the same args (finished agents come from cache).
  When a plate finishes: python apply_dev.py N --out edges_claude_split.json; copy verdicts/edges to the second copy.
- 00:18 usage 99%. 11 and 12 checkers done (both halves); apply.py run so edges_claude.json has both halves; review/fix still running. If 100% cuts them off, 11/12 open in the editor from the CHECKERS ONLY (not reviewed). 13/14 checkers running.
- 00:29 usage 99%. 13 and 14 east halves done; west halves and 11/12 review still running.
- 00:39 usage 99%. 11 and 12 fixers writing verdicts_fix.json; 13 both halves checked; 14 west still running.
- 03:05 Usage hit 100% about 00:45 and everything stopped until the 03:00 reset; it is now a new week (0%). Ben's limit
  (2am / 100%) has passed, so I stopped the 13+14 workflow (wxq1a5i66) and started nothing new.
  11 DONE: checkers 45/76 + 69/90; review 9 problems, all fixed (1 checker add removed); final 272 (split 300, 29 mouths).
  12 DONE: checkers 69/150 + 22/85; review 13 problems, 12 fixed (1 add removed); final 403 (split 464, 69 mouths).
     Not fixed on 12: street sides drawn straight across 20-40 px alley mouths (~90 places: Keywitt, Bard, Brent...).
  13 PARTIAL: east checker finished (36 wrong / 63 added); west wrote 81/83 but never returned (cut off by the limit).
  14 PARTIAL: both checkers cut off (east covers only rows 0-2; west patchy). No review on 13 or 14.
  13 and 14 edges_claude.json renamed edges_claude.partial.json so the editor does not open half-checked plates as
  Claude's check. To finish: Workflow resume wf_7527120a-fc8 with args [{13,5,7},{14,5,7}] (13 east from cache), then
  rename back / apply.py. Second copy updated.
- 09:20 Ben: "Finish 13 and 14". Resumed wf_7527120a-fc8 (task w807l7d1i), same args; 13 east from cache. Partial files are in the second copy. When done: apply.py + apply_dev split for 13 and 14; rename nothing back (apply.py writes a fresh edges_claude.json); second copy.
- 10:43 13 DONE: west 92/91, east 36/63 (cached); review 16 problems, 14 fixed; final 216 (split 237, 16 mouths).
     Not fixed: r2_c4 108 spur at the rounded Harrison/Patterson corner (corners() <25 deg); r1_c3 195 lot-line piece
     (join bridges it); r4_c2 88 across Dolph's mouth (building wall on the Bank line).
  14 DONE: west 45/121, east 24/69 (rows 0-2 kept from the cut-off run, only skimmed); review 24 problems over 34 tiles,
     23 fixed, 8 checker adds removed; final 376 (split 436, 62 mouths); weak adds add56, add155.
     Not fixed: r1_c0 Inclined Plane strip (166/151) - Ben to decide way or rail ground.
  Both open from Claude's check in Ben's editor (8770). edges_claude.partial.json kept in 13/ and 14/ (old cut-off
  state, harmless; the editor reads edges_claude.json). Second copy updated.
