# Checking a plate's found lines by eye (brief for a checking agent)

Ben checks the street lines of 1922 Sanborn plates in a line editor. Your job is to do that check for one plate (or some
tiles of it) by eye, so he only has to review it. Work from `data/sanborn/claude_check/` (run every command from that
folder with the system `python`).

## What a correct result looks like

- Every **block** (the ground inside the heavy black printed line that runs round a city block) gets its outline drawn
  as one straight line per side, with the corners closed. Lot lines, building outlines, dashed property lines,
  dimension lines (the thin line under frontage figures such as `30'` or `22.5`), house numbers, pipe and sewer lines
  in the street (labelled `4" W. PIPE`, `12" SEWER`), street names and lettering are **not** sides.
- A side is the **outer** heavy line of the block. A line a few px inside it (a dimension or building line) is wrong.
- **Alleys** (narrow streets, often labelled ALLEY or with a width such as `10'`) are streets: both blocks either side
  get their side along it.
- The **sheet outline** (cyan) is kept as it is; never mark it.
- **Rail** ground, rivers, creeks, open land: no sides there unless a printed block line is there. Bridges and viaducts:
  leave them alone (do not add sides along a deck).
- When unsure whether a line is a real side, keep it (Ben can delete it in one click); when unsure whether a missing side
  exists, add it only if you can see the heavy line on the scan.

## Steps

1. Render the tiles (skip this if they are already in `N/tiles/`): `python render.py N` (or `python render.py N --tiles r,c r,c ...` for some tiles). Tiles are
   `N/tiles/rR_cC.png`: 1600 px of the scan shown at 1100 px. Found lines: green = on a printed line, orange = not
   settled, cyan = sheet outline. Each line has its number (magenta) beside its middle. `N/lines.json` lists them.
2. Look at each tile (Read the PNG). For each numbered line decide: keep (default), **wrong** (not a block side), or
   **none** (a street side with no printed line under it; rare). Pieces of the same side are fine: the next step joins
   them. A line slightly off the heavy line is fine too (it is moved onto the ink) as long as it is meant for that side
   and not for a thin line beside it.
3. Note every **missing** side: a heavy block line with no found line on it (or only a short piece). Give its two ends
   in that tile image's own pixels (0-1100), e.g. `{"tile": "r0_c0", "p": [215, 363], "q": [1100, 363]}`. It is snapped
   onto the dark ink within about 14 px, so put it on the line, not beside it. A side that runs on into the next tile
   can end at the tile edge; the next tile's part is joined to it.
4. Write `N/verdicts.json` (or `N/verdicts_PART.json` when you were given a part name: several checkers then share the
   plate, each with its own file, and apply.py reads them all): `{"wrong": [ids], "none": [ids], "add": [ ... ]}`.
   Only judge lines whose number sits in your own tiles, so two checkers never judge the same line differently.
5. `python apply.py N --review` (add `--tiles r,c ...` to draw only some) joins pieces, snaps to ink and closes corners,
   writes `N/edges_claude.json` and review tiles `N/review/rR_cC.png` (green kept, pink added, numbered by final index).
   Look at the review tiles. Fix what is wrong by editing verdicts.json (more wrong ids, more or better adds) and run
   apply.py again. Two review rounds at most.
6. Report back briefly: the counts apply.py printed, anything you were unsure of (with tile and line number), and
   anything systematic (a kind of line the found lines keep getting wrong).

## Rules

- Never read or write any `edges_ben.json` or `rail_ben.json`, never run `score.py` or `diff.py`, never write outside
  `data/sanborn/claude_check/N/`. Do not use the GPU. Do not edit the scripts; if one fails, report the error.
- Keep your report short; the files hold the detail.
