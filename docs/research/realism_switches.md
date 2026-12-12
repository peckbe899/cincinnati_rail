# Realism switches added in December 2026

Scope: the fixes beyond the review's top three (dwell and load, regenerative braking limits, other trains), which
are untouched. Date: 2026-12-12. Branch: `claude/railsim-realism-fixes`, off `hub_region`.

Every switch is off unless a config turns it on, so a run without them gives the numbers it gave before. The one
exception is the cant cap in the `intercity` preset, which no config uses. Each figure below names the document it
was read in; a figure whose source could not be opened was left out, and the gap is listed at the end.

## 1. Downhill brake cap

`driver: {downgrade_brake_cap: true}`

**What was wrong.** In `dynamics.Simulator.run()` the floor on the brake command was
`-max_service_brake + g * grade` with the grade clipped to downhill only. On a downgrade that makes the floor
*more* negative, so the train could be given more deceleration than its brakes have left once gravity has taken
its share. The braking plan (`b_plan`) already clips correctly, so the slip shows only where the plan sits at the
brakes' limit: steep downgrades, and stock whose `max_service_brake` equals its `service_brake`.

**What the switch does.** The floor becomes what the brakes can hold on that grade,
`max_service_brake + g * min(grade, 0)`. Where the stock holds too little braking in hand to win back a late
start, braking starts a touch earlier, by an amount that fades to nothing as the reserve grows.

**Also new.** `RunResult.arrival_speeds` records the speed left when the run reaches each stop. The loop snaps the
train to a stop on arrival, so a run that reaches the stopping point still moving was invisible before. Legacy
runs do this by up to 0.7 m/s on Line 6 and the Orange Line.

**Left as it is.** With a brake delay on a steep downgrade the cruise control overshoots the limit slightly, and
a capped run can still reach a stop with about 1 to 2 m/s left in a made-up worst case. That is the old cruise
behaviour, not the brake floor.

## 2. ETCS braking curves

`signalling: {system: etcs2_curves}`, or `driver: {etcs: true}` / `driver: {etcs: {t_be: 3.5, ...}}`

The existing `etcs2` preset (a fixed 6 s of anticipation) is unchanged. The new preset drops the 6 s and builds the
curves instead (`dynamics.EtcsCurves`): an emergency brake deceleration curve run back from each target at
`k_safe * A_emergency(v) + g * grade`, and ahead of it the permitted speed, by the brake build-up time at the
possibly under-read speed plus the driver's 4 s. The driver holds the permitted curve (`follow: indication` adds
the 9 s to the indication), wherever that asks for more room than the planned service braking does. So the
lead now depends on speed, grade and the train's emergency brake rather than being 6 s everywhere.

**Source.** ERA, "Introduction to ETCS braking curves": the 4 s and 9 s, the build of the curves, and two worked
examples on a 10 per mille downgrade. The defaults are its 300 km/h example (T_be 2.5 s, speed inaccuracy 2.58 %);
its 160 km/h trainset has T_be 3.5 s and 2.98 %. `k_safe` (0.64 and 0.66) is my own reading of those examples'
distances: metres of plain emergency braking over metres after the dry and wet rail factors. It therefore carries
those examples' national values.

**Check.** Distance from first braking to the target, model against the examples' totals: 7447 m against 7513 m
(-0.9 %) and 2108 m against 2107 m (+0.04 %).

**Needs.** A stated `emergency_brake` on the stock. Without one the library falls back to 1.3 times the service
brake, which is a placeholder, and the run warns. `etcs: {emergency_brake: 1.2}` overrides it per line.

**Left out.** The service-brake branch (SBD and SBI), traction still pulling during cut-off, the guidance curve,
release-speed supervision, and the allowance above the ceiling speed.

## 3. Tunnel drag by bore

`tunnels: {bore_m2: 72}` or by structure kind, `tunnels: {bore_m2: {tunnel: 72, shield: 35, default: 60}}`,
with the stock's `cross_section_m2` (11 when not given)

Before, a tunnel multiplied the air term by the stock's one `tunnel_factor`. With a bore given, the factor comes
from the blockage ratio (train cross-section over free tunnel cross-section) and is averaged over the train's
length, so drag builds as the train enters and fades as it leaves. A tunnel with no bore keeps the stock's factor.

**Source.** Factor about 1.5 at blockage 0.12 and about 2 at 0.22: Sockel (1996) as reported in A. Scheuch,
"Tunnelwiderstand von Hochgeschwindigkeitszuegen", TU Wien 2023, p. 45. Straight lines between the points;
beyond 0.22 the last slope carries on, capped at 4, which is an extrapolation (metro bores sit there). The 11 m2
default cross-section is the TSI reference figure quoted in FRA report DOT/FRA/ORD-22/28, section 2.3.1.

**Left out.** Tunnel length. No formula for it could be read at its source (see the end).

## 4. Vertical curves sized by speed

`profile: {vertical_radius_factor: 0.35}`; optional `min_vertical_radius_m`, `vertical_design_speed_kmh`

The designed profile smoothed grade changes over a fixed length (800 m in the `hsr` preset), whatever the speed,
and clipped back to the platform grade afterwards. On rolling ground at 300 km/h that left grade breaks as tight
as about 1,300 m of radius at platform ends. With the switch, the grade may change no faster than `1 / Rv`,
`Rv = factor * V^2` (V in km/h, the line speed unless given). The limiter keeps the height gained end to end, so
the track only moves locally.

**Source.** Rail Baltica design guideline RBDG-MAN-013: 0.6 V^2 recommended, 0.35 V^2 minimum, 0.25 V^2
exceptional, and 10,000 m the least on main tracks. The extract read does not spell out the units; km/h and metres
are assumed.

**Check.** On a 60 km test line at 300 km/h the tightest radius comes out at exactly the asked value for each of
the three factors, platform grades hold, and the fit to the ground is no worse than before.

## 5. Cant on track shared with freight

`geometry: {shared_with_freight: true}`; optional `freight_max_cant_in` / `_mm`

Caps installed cant at 5 in. The `intercity` preset now sets it, so its 6 in (a passenger-only figure) becomes
5 in; `shared_with_freight: false` in a line config gives the 6 in back for a dedicated line.

**Source.** FRA report DOT/FRA/ORD-19/42 (Dick and Ruppert, 2019): the US freight railways all allow up to 5 in,
BNSF and UP call 4 in desirable, and Amtrak advises against more than 4 in where freight runs.

## 6. Headwind allowance

`headwind_kmh: 15` (or `headwind_mph`), at the top level of a line config

Adds the allowance to the speed in the air term only, `C * (v + w)^2`. Zero by default. The 15 km/h in the example
is the figure the earlier survey (`simulators.md`, rank 12) records from TrainRuns.jl; it was not re-read for this
note.

## 7. Timetable checks

`tests/test_timetables.py` reads `tests/timetable_cases.yaml`: one entry per direction of a real service, with the
published time, its source, the model figure to hold against it and a tolerance. It runs with `--no-plots`, so it
needs no plotting library. Today's cases are the two MBTA services, with figures copied from the calibration
baseline. The `intercity` and `hsr` classes have no case and show as two skipped tests that say so: every config
under `configs/train` runs the `hsr` preset on an invented line, and nothing uses `intercity`. Covering either
needs one real line of that kind in the repo (a KMZ, a config with real stock, speeds and stops) and its timetable.

## What moves

Measured on 12 December 2026 with `--no-plots`.

- **Switches off:** all 73 metro and commuter configs (146 directions), old code against new: no running time,
  trip time, padded time, energy figure or station arrival changed. Against `tests/baseline` the same small
  differences as before the change remain (worst 0.19 % of trip time), inside the 1 % gate.
- **Hub:** `region/ext/railsim` hashes the railsim source, so the hash changes with this branch even though no
  number does.
- **Downhill cap on:** Line 6 trip time -0.04 % and +0.08 % by direction (largest station shift 3 s); Orange Line
  unchanged to two decimals of a minute; Needham within 0.2 s.

Each switch alone on the two `hsr` configs run for this note (running time by direction, minutes; traction energy
in kWh for the long one). `example_hsr_needham_alignment` is the preset demo on the Needham alignment;
`apex_gateway_express` is a 667 km line with one intermediate stop, run at up to about 400 km/h.

| Switch | Needham demo | Gateway Express | Gateway Express energy |
|---|---|---|---|
| none (preset as it is, `etcs2`) | 14.79 / 14.75 | 119.46 / 119.40 | 21,089 / 20,877 |
| `etcs2_curves` in place of `etcs2` | 15.06 / 14.95 | 119.44 / 119.38 | 21,106 / 20,850 |
| downhill cap | same | same | same |
| vertical curves, factor 0.35 | 14.80 / 14.74 | 119.46 / 119.41 | 21,097 / 20,863 |
| tunnel bore 72 m2 | same | same | same |
| headwind 15 km/h | 14.80 / 14.75 | 119.59 / 119.53 | 21,986 / 21,773 |

- The curves cost the Needham demo 1.4 to 1.8 % because it is all braking between close restrictions, and its stock
  (Velaro D type) states no emergency brake, so the placeholder applies and the run warns. On the long line the
  curves and the fixed 6 s come out within 0.02 %.
- Neither `hsr` line has a tunnel, so the bore changes nothing there. On Line 6 an example bore of 40 m2 (not a
  sourced figure) moves trip time by 0.02 to 0.06 % and traction energy by 0.3 to 0.5 %.
- A 15 km/h headwind allowance adds 0.1 % to the long line's time and 4.3 % to its traction energy.
- The `intercity` preset's cant cap moves nothing today: no config uses that preset.

## Not done, and why

- **Tunnel length term.** The Open Rails manual section that holds its tunnel formula sits past the length the page
  reader returns, and the formula recorded in `simulators.md` carries that note's own doubt about a factor of g.
- **SUBSET-026 section 3.13, the ERA braking-curve tool handbook, EN 13803's vertical limits.** Not opened; nothing
  from them is used.
- **A timetable case for HSR and for intercity.** No real line of either kind is in the repo.
- **Tests that could not run on the build machine.** `tests/test_calibration.py` needs matplotlib, one test in
  `tests/test_core.py` needs pyproj, and `tests/railsim` (the Hub parity gate) needs the engine sidecar. The
  switches-off comparison above stands in for them.
