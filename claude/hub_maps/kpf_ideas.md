# Ideas from KPF Urban Interface for the hub

Status: proposal for the plan, 22 December 2026. Only feature 1 is built, for Metro. Ruled so far: feature 1 (Metro only) moves up to follow I2.1, as checklist item I2.1b (Ben, 22 December). The rest is not ruled. Ben said to wait on the city, so this lists what to plan, not what to start. KPF Urban Interface (KPFui) is the research and computational design group of the architects Kohn Pedersen Fox.

How to read it:
- **Saw** means read on a saved ui.kpf.com page or seen in a picture on it. **Inferred** means a conclusion from those. **Second-hand** means a search summary only.
- No live tool, video or paper was opened. Most tools are known from one or two still pictures.
- We take ideas only: no KPF code, artwork or branding. No open licence was confirmed for any KPF tool.
- Item numbers are from `claude/Hub_Region_Checklist.md`. "3D spec" is `claude/Hub_3D_View_Spec.md`.

**In short.** KPF's most useful habits for the hub are comparing options in one table, showing one measure at a time on a quiet model, and telling a place's history in fixed-camera steps. The last is the Grand Central page Ben named on 18 December as "the kind of thing that the hub should be going for". Most of this needs no buildings, so the same steps can show the network over time first and take the city's boxes later. The main difference is scale: KPF generates thousands of options and searches them; Ben designs a few by hand and checks them against rules and history. Its option generators do not carry over.

## 1. What KPF's tools are

| Tool | What it does | We take | We leave |
|---|---|---|---|
| Scout | Sliders pick one of many generated district plans; scores and model change together | One pattern for every measure: switch, name, value with unit, colour ramp, one-line definition | Random button, score dots, option generator |
| London block and street study | 155 street layouts in one table, better cells coloured | The options table | "Above average" shading |
| One Vanderbilt | Tower shapes compared with a base case and with what stood there | Three named states; the difference beside each figure | Weighted total score, radar chart |
| Crystal Plaza, Shanghai | Tests tower positions against city rules, then draws the range that passes | "Room to move" drawing; pass or fail shown on the object | Optimiser |
| 10 Minute Trip | Buildings reachable in 10 minutes by foot and subway | Reach from a station, with a few figures | Straight-line walking (inferred from the circles in its diagram) |
| City Mile | Floor area around a point by use, in ten one-minute rings | Ring chart per station and year | Nothing, but it needs building data |
| Grand Central history | Seven dates, one camera, mostly box buildings, two numbers; one change marked in red in five of the seven | The frame recipe for telling change over time | Figures whose definition changes between frames |
| Grand Central pedestrian studies | Station floors without walls, darker with depth; changes shown step by step | Floors-only station view; labelled steps | Moving dots with no stated count |
| Sidewalk tools (two) | Pavement area per person by time of day; the user types a minimum and places below it turn red | A limit you can type, with everything past it marked | Business and population estimates |
| NYC Decade in Review | A chart by year that also filters the map; Story and Explore states | Year chart joined to the slider; Resume Story | An axis flattened by extreme values |
| Haystack | A small chart for each chosen field, with a count of matching lots | Filter cards for tables and issues | Labels printed over bars |
| Hive (Open Businesses) | One measure as height, another as colour, by hour and day | Separate choosers, with the source in each legend | Google Places data (ruled out) |
| Spotless | One divided bar turns parking into parks, homes or offices, with live totals | The bar, the totals, stated assumptions | Random choice of sites |
| Urbane (with New York University) | Grey 3D city, a few buildings in several colours, beside a chart and a table | Quiet grey city; chart, table and map together | Many highlight colours; crime, price and taxi measures |
| Urban Pulse (with New York University) | Finds and compares activity patterns by hour, day and month | Small per-place charts on one scale | The mathematics; social media data |

## 2. Features to integrate, ranked by value to transit design

Sizes: **small** adds to a pane or record that exists or is planned; **medium** is a new pane or analysis job; **large** needs new data as well as new code. Sizes are estimates. Features 1 to 9 need no buildings, except the last stage of 4.

### 1. Options table with a pinned base (no buildings)
- **Built for Metro** on 22 December 2026 as checklist item I2.1b: the Options button on the line sheet. How to use it is in `region/README.md`.
- **Ben sees and does:** picks a base (main) and two or more scenarios. Each is a row: run time each way, average speed, steepest grade, tightest curve, station depths, length by structure type, open issues. Each cell shows the value and its difference from the base. A click opens that scenario on the line sheet.
- **From:** the London table and One Vanderbilt's base case (saw).
- **Change from KPF:** shade by difference from the base, not from the average. In the London table compactness is 50, 51 or 52 % on the rows checked, yet more than half those cells are shaded. Its key says "above average", but compactness and visibility shade the lower values. So ignore differences below a stated threshold, and say for each column which direction is better.
- **Data:** nearly all of it exists for Metro, one line at a time. The run result holds times, average speed and curve radii. The line solve holds steepest grade, deepest rail, length by type and the issues. New work: gathering them across scenarios. The record difference (`GET /layers/{slug}/diff`) exists, but no screen uses it.
- **Extends:** 2.6.2 (compare pane). Compare is so far defined as two views side by side; a table of several is new. The plan puts compare in slice 6, but slice 5 already has to compare three Fountain Square layouts "on one screen with every score", so part of it is needed earlier anyway.
- **Size:** medium. **Waits for:** the I2.1 gate, for run times Ben accepts. Quantities join with 2.1.16.

### 2. The network by year, with a year chart (no buildings)
- **Ben sees and does:** drags a year slider and lines and stations appear as they open, coloured by opening year if he wants. A small chart above the slider shows miles opened per year. Dragging a span on it picks out what opened then and totals it.
- **From:** Decade in Review (saw).
- **Data:** 556 segments, all with an opening year and 424 with a month. The gaps:
  - No segment has a closing date, so the chart can show only openings until closings are recorded.
  - 54 TRI segments carry a 1900 placeholder and must be marked.
  - 136 segments are TRI, whose lines are not in the new hub yet. The first version covers the 420 Metro and CVG segments.
  - Seven station pairs are listed under two Metro lines. The total must say whether it counts line miles or route miles.
  - On the map today sections and stations have no dates, so the year box does not change them.
- **Extends:** I2.4 (import) and 2.3.3 (slider). The chart and span are new.
- **Size:** small beyond those items. **Waits for:** I2.4, then 2.3.3; TRI waits for slice 2.

### 3. Colour by one measure, with one legend (no buildings)
- **Ben sees and does:** picks "Colour = grade", or speed, structure type, depth, opening year, later load. One layer takes colour and the rest stays quiet. The legend gives unit, ramp, a one-line definition and the source. A second chooser sets line width, for example trains per hour.
- **From:** Scout's measure rows and Hive's two choosers (saw).
- **Data:** structure types, depths and speeds exist for Metro, one line at a time on the line sheet. The map needs them for the whole network.
- **Extends:** 2.3.12 (layer rendering) and the plan's "layers by system, structure, era and result" (Plan section 7). The same choice should serve 3D in 2.5.5.
- **Size:** medium. **Waits for:** 2.3.12; opening year also needs I2.4; loads wait for 2.6.1.

### 4. Reach from a station (no buildings for the first two stages)
- **Ben sees and does:** clicks a station, chooses a budget such as 30 minutes, and sees what can be reached and when. Clicking a destination shows the sum: walk, wait, ride, transfer, walk. He repeats it for another year or scenario and sees what was gained or lost.
- **From:** 10 Minute Trip (saw). Its example: 1 minute walk, 3 wait and 2 ride leave a 4 minute walking circle.
- **Stages:** (a) station to station times on the map; (b) walking along streets, colouring blocks; (c) buildings and floor area reached.
- **Change from KPF:** walk along streets and bridges. Circles would cross the river, the Mill Creek valley and the hillsides. KPF names transfers but publishes no transfer time.
- **Data:** Metro ride times exist. A headway setting exists for one service only (CVG Express, 5 minutes). Transfer walking times do not exist. Streets are in the old Deck, not the new hub. An early-year run today uses that year's train and signalling on the whole current line, so it must first drop what was not open.
- **Extends:** new. It uses 2.4.1 (headways), 2.5.1 (station walking), 2.2.4 (TRI run times), and 2.3.6 to 2.3.9 (streets).
- **Size:** (a) medium, (b) and (c) large. **Waits for:** (a) I2.4 and 2.4.1, or one assumed headway per line shown on screen; (b) streets in the hub; (c) buildings.

### 5. Room to move (no buildings)
- **Ben sees and does:** selects a platform or bend point and sees a shaded band: every level that still passes the grade, cover and clearance rules with its neighbours held. The band's ends are labelled with the value and the rule that stops it.
- **From:** Crystal Plaza's overlay of the passing tower positions, with height ranges written on them (saw).
- **Data:** profiles, rules and ground exist for Metro. The method is new: a coarse sweep through the engine's checks. One level solve takes about 7 ms in the page. The full set of checks takes longer and has not been timed for a sweep. No train run is needed.
- **Extends:** new; belongs beside 2.1.15 (profile proposer). It shows limits and never moves anything.
- **Size:** medium for one point on one line, large for stacked stations. **Waits for:** I2.2 (engine ports, flags with rule ids).

### 6. Frames and chapters (no buildings to start)
- **Ben sees and does:** saves what is on screen as a frame: camera, year, scenario, layers, one highlighted subject, two or three figures and a source note. Frames in order make a chapter to step through, such as Fountain Square from first line to today. He can leave to explore and press Resume.
- **From:** the Grand Central history and Decade in Review's Resume Story button (saw).
- **Rules worth keeping:** the camera stays fixed within a chapter; at most one subject, in one accent; figures are computed from records; "no data", "estimated" and "baseline" are printed beside them.
- **Data:** the `view` record kind holds a name, a 3D camera and a note. It needs a map position, year, timeline, scenario, visible layers and subject. The web address already carries most of a map view.
- **Extends:** the `view` kind and 3D spec 1.7. Chapters are new.
- **Size:** small on the map, medium in 3D. **Waits for:** 2.3.3 on the map; 2.5.4 and 2.5.5 in 3D.

### 7. Floors-only station view with labelled steps (no buildings)
- **Ben sees and does:** one preset hides walls and roofs and leaves platforms, halls, passages, stairs and tracks, darker with depth, with a depth legend. He steps through existing, new line, new passage; the added part takes the accent and the camera stays still. Later he types a minimum floor area per person, and floors below it are marked.
- **From:** the Grand Central pedestrian studies and the sidewalk tools (saw).
- **Data:** platform levels exist. Halls, stairs and lifts are not records yet; for Fountain Square they exist as Python (`stations/fountain_square/fs_model.py`), so start there. Crowding needs flows.
- **Extends:** 2.5.1, 2.5.3 and 2.5.4, as a Diagram mode preset. The Model look stays the default.
- **Size:** small once the station workspace exists. **Waits for:** 2.5.1 and 2.5.4; crowding waits for 2.5.2 and 2.6.1.

### 8. Filter cards on tables and issues (no buildings)
- **Ben sees and does:** adds a card for a field (line, rule, severity, structure, year, source), each with a small chart. Clicking a bar filters table and map together, with one count at the top.
- **From:** Haystack (saw; that clicking a bar filters is inferred).
- **Data:** issues and station facts exist per line; a network-wide table does not. The cards could also show Sanborn plates by state (placed, traced, checked) once that state is a record.
- **Extends:** 2.3.5. **Size:** small to medium. **Waits for:** 2.3.5 itself.

### 9. Service through the day (no buildings)
- **Ben sees and does:** picks morning, midday, evening or night. Line width shows trains per hour, later riders. Each station has a small hour-by-hour chart, all on one scale.
- **From:** Hive, the 24-hour neighbourhood study, the sidewalk tools and Urban Pulse (saw).
- **Data:** none yet beyond the single headway above.
- **Extends:** 2.4.1, 2.4.3 (service view) and 2.6.2 (loads). **Size:** small as a display. **Waits for:** 2.4.1; riders wait for 2.6.1.

### 10. Quiet city with one accent (needs buildings)
- **Ben sees and does:** plain boxes in one grey. Only what is selected, added, removed or proposed takes colour. For a chosen district and year he sees building count, average floor area ratio and share of blocks traced. The year chart from feature 2 gains buildings built above the line and demolished below it.
- **From:** the grey city in Urbane and the single accent in the Grand Central history (saw). No KPF picture seen charts demolition. The hub should, because on the real timeline clearance is the main event in the West End.
- **Data:** none yet. No outline, storey count or material has been read off any Sanborn sheet (3D spec 7.2). The present tracing gives streets, blocks and rail, so buildings need a separate pass. The generated lots were rejected in October, so floor area ratio is by block until lots are read off the maps.
- **Sanborn:** 1904 and 1922 are labelled "Sanborn baseline, not canon". Untraced blocks read "not traced", never empty. Change between the surveys is shown as "between 1904 and 1922", not as exact years. In the West End only 1904 is placed, so that comparison cannot run there yet. The later clearances are on neither survey and need dates from Ben.
- **Extends:** 2.3.11 and 3D spec 7.4, 7.8 and 7.11. The B steps there predate the "plain boxes first" ruling and need reordering when the hold ends. How a baseline building enters canon is still open there.
- **Size:** large, nearly all of it data. **Waits for:** the finished Sanborn maps, the 3D view and the end of Ben's hold.

### 11. What stands around a station (needs buildings)
- **Ben sees and does:** a ring chart in the station panel: ten one-minute rings coloured by use, wider where there is more floor area, with the totals below. The 1904, 1922, today and scenario charts sit side by side at one scale.
- **From:** City Mile (saw).
- **Extends:** new; uses feature 10's records. **Size:** small once they exist. **Waits for:** Sanborn footprints, storeys and uses for 1904 and 1922; a separate footprint source for today (3D spec 7.3).

### 12. A viaduct in its street, and sites that open up (needs buildings)
- **Ben sees and does:** (a) for a viaduct option, how much sky it blocks from the street and which streets see it, against the base. (b) For parking lots or yards near a station, one divided bar (park, homes, work, unchanged) with totals and the assumptions beside them.
- **From:** One Vanderbilt's sky measure and Street Experience for (a); Spotless for (b) (saw).
- **Change from KPF:** Ben chooses the sites, or a fixed order does, so a scenario always gives the same answer. KPF's areas per home (1,000 sq ft) and per worker (200 sq ft) are its own assumptions for New York.
- **Extends:** (a) new, after 2.3.4; (b) 3D spec 7.7 and step B3. **Size:** medium each. **Waits for:** the 3D view and buildings; (b) also needs parcels.

## 3. What not to take, and why

- **Generating thousands of options, optimisers and machine learning.** They search a space Ben does not have. The profile proposer (2.1.15) is enough.
- **One total score, radar charts and score dots.** One Vanderbilt's top-scoring shape (Taper, 71.93) was weighted differently from the other five, so the totals cannot be compared. Scout gives 60.7 % two dots of five without saying why. Show real numbers.
- **Moving dots for people.** KPF does not say what a dot stands for, and the checklist already leaves animated walkers out.
- **Google or Apple data, and hosted map services.** Google and Apple data are ruled out, and the hub works offline.
- **Midtown zoning tests and New York dates.** They are not Cincinnati's.
- **Shadow and view studies for their own sake.** Only the effect of Ben's own viaducts is worth measuring, and later.
- **KPF's loose figures.** The hub should store unit, period and basis with every figure. Three cases show why:
  - The pedestrian page gives 69,700 riders per hour in the text and a 4-hour peak in the picture.
  - It reports a 193 % rise where the new total is 193 % of the old, a rise of about 93 %.
  - The history's 2013 frame says 750,000 people per day, but the parts printed under it add to 650,000.
- **Code.** The nearest open project is Autark (second-hand: its paper shows a remake of Urbane, and its group says its projects are MIT licensed). Read its licence file before any use.

## 4. Order

**The current order stays:** the I2.1 gate, I2.2, I2.3, I2.4, then the slices. Nothing below should block it. I2.1 is built, but its gate still waits on four rulings from Ben (listed in the checklist), so those come before anything here.

| When | What can join | Note |
|---|---|---|
| Now, in the plan text only | Unit, period and basis on every figure; one legend pattern; "baseline, not canon" wording | Rules for later work, no code |
| After I2.1 | Feature 1, Metro only | Agreed by Ben, 22 December (I2.1b) |
| I2.4 | Opening dates on sections and stations; placeholders marked | Needed by every feature over time |
| After I2.2, beside 2.1.15 | Feature 5, one point on one line | Try it on Line 6 or Line 1 and measure the speed first |
| Slice 3 | Features 2, 3 and 8; map frames from 6 | Extends 2.3.3, 2.3.5 and 2.3.12 |
| Slice 4 | Feature 4 stage (a); feature 9 without riders | Metro first |
| Slice 5 | Feature 7; feature 6 in 3D | Needs the station workspace |

**What waits, and for what:**
- **RER / TRI lines (2.2.x):** network-wide reach and any regional comparison. The new hub imports only the Metro and CVG lines.
- **Ridership model (2.6.1):** loads, riders by hour and crowding. The v17 model is not in the repository.
- **3D view (Step 0, then 2.5.x):** features 7, 10 and 12, and 3D chapters.
- **Streets in the hub (2.3.6 to 2.3.9):** walking in feature 4.
- **Sanborn, including a building pass, and the end of the hold:** features 10 to 12.

## 5. Questions only Ben can answer

1. City building work is on hold until the rest of the hub is complete (24 November) and the Sanborn maps are finished (22 December). Does "wait" now also cover the features here that need no buildings?
2. Which five or six figures decide between two designs for you, and is the base always main?
3. Does "finishing the Sanborn maps" include outlining each building and reading its storeys, material and use? The present tracing covers streets, blocks and rail.
4. For reach: which time budgets matter, and what should the hub assume for waiting and transfers until headways exist?
5. Which place should be the first chapter, and which years should it show?

## 6. Sources

**KPF pages** (under `https://ui.kpf.com/`, read from saved copies)
- Tools: `tools`, `scout`, `haystack`, `open-businesses`, `smarter-city`, `simaud-2019`
- Case studies: `projects`, `one-vanderbilt`, `crystal-plaza`, `london-block`
- History and pedestrians: `blog/2016/2/2/history-of-grand-central-terminal-development`, `blog/2016/5/20/grand-central-terminal-pedestrian-studies`
- Place and travel: `blog/2017/12/13/ten-minute-trip`, `blog/2017/12/12/city-mile`, `blog/2017/12/20/xim-street-experience`, `blog/2017/12/13/measuring-the-24-hour-neighborhood-ideal`, and the parking post on Spotless (6 May 2019)
- Research with New York University: `ieeevast-urbane`, `ieeevast-urbanpulse`

**Pictures** used for interface details are on those pages, served from `images.squarespace-cdn.com`. Decade in Review and the two sidewalk tools are known only from the `tools` page.

**Second-hand only:** Autark, `github.com/urban-toolkit/autark` and arXiv 2604.20759.

**Repository** (at b631d00): `claude/Hub_Region_Checklist.md`; `claude/Hub_Region_Plan.md` sections 7 and 12; `claude/Hub_Region_Architecture.md`; `claude/Hub_3D_View_Spec.md` sections 1.7, 4.5, 6 and 7; `claude/hub_maps/railsim.md`; `hub/seed/chronology/segments.json`; `region/ext/legacy/kinds/view.yaml`; `region/ext/railsim/contract.py`, `jobs.py` and `legacy.py`; `region/ext/network/lines.py`; `region/api/layers.py`; `app/src/plugins/map/layers.ts`; `app/src/plugins/line-sheet/linepanel.ts`; `stations/fountain_square/fs_model.py`.

**Worth reading if Ben downloads them:** the Urbane paper (linked from `ieeevast-urbane`) and the Performance Based Zoning paper (linked from `simaud-2018`). They may hold the measuring methods the pages leave out.
