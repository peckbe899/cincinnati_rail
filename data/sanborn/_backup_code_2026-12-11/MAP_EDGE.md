# Edge-of-the-map mark (11 December 2026)

Ben, on the south edge of plate 51: "the southern edge of 51 is cut off, so I need to be able to mark the edge of the
map ... I think we need another category of the lines to mark the edge of the plate, which does not correspond to the
edge of a road or block".

Until now the trimmed sheet edge had one meaning: a street side with no printed line ("the edges of the sheets themselves
are almost always streets", 15 November 2026). Where the plate cuts the map off, as at the bottom of 51 (through blocks
53, 54 and 55 and the Roebling approach), that is wrong. The edge there is only where the paper stops.

## The rule

A line marked **edge of the map** (key 4):

- **Closes** the block the edge cuts through, so the part of the block on this plate is still a block. That block is
  marked `cut: true` in the street map, so joining the plates later knows it carries on.
- Is **not a printed line**: the line network is not taught along it (255, like sheet-edge sides).
- Is **not a street side**: no street ground is looked for beside it, and it is never the far side of a street when
  pairing street sides. Rays from other lines still stop at it.
- Is **not ink** in `ink_bins.py`.

A trimmed sheet edge that really is a street side stays as it was (sheet edge). Use 4 only where the plate cuts through.

## In the line editor (`tools/sanborn/unet/edit_page.html`)

- Select the lines and press **4** (or the "4 Edge of the map" button). 0 takes the mark off; Ctrl+Z undoes it.
- Drawn as a black dash-dot line on white. The info line counts "N map edges". The selected line says "edge of the map".
- Saved in `edges_ben.json` as `"verdict": "mapedge"`. The server needed no code change (docstring only).
- 4 on a deck line makes it a map-edge line (the deck mark comes off). D skips map-edge lines.

## In the tools

| tool | what a map-edge line does |
|---|---|
| `street_map.editor_lines` | kind `map_edge` |
| `street_map.py` | in `lines` (used for closing), counted in `by_kind` and `blocks_cut`; blocks get `cut: true` via `cut_faces` (at least 20 px of the block's outline along a map-edge line). Drawn black in the picture |
| `make_labels_v2.py` | same closing and `cut` flag; no street rays from it; not in the side-pairing map (`sid`); line target 255 along it |
| `make_labels.py` | removed from the verified edges, like "none" |
| `ink_bins.py` | left out of the ink truth (both the street-map and the networks paths) |
| `bench_plate.py` | `map_edge` added to its kind counts |

## Tests (on copies only)

- **No change without the mark.** No plate has map-edge marks yet. `make_labels_v2.map_labels` old (HEAD 0377c15) vs new
  on 44 and 51: area label, edge and line target 0 px different. Faces and kind counts are the same; the only change is
  the new count fields (`map_edge: [0, 0]`, `blocks_cut: 0`).
- **51's bottom edge marked in memory** (the three sheet pieces along y ≈ 7170): 2 blocks marked cut (57, 58). 461 px of
  street next to the edge become untaught. The line target is unchanged, because sheet-edge sides were already 255.
- **Editor, in the browser.** The test copy of the server (`test/test_server.py`, port 8773, reads and writes
  `picks22_guided` only in a scratch folder) was run on a fresh copy of Ben's 51, saved 2026-12-11 15:19Z.
  - 4 on the three bottom pieces marked them all (716 → 719 lines saved). The black dash-dot line showed along the
    bottom.
  - Ctrl+Z put them back (716). 4 again marked them, and 0 cleared one.
  - 4 on a deck line took its deck mark off. D on it was refused. Ctrl+Z restored it.
  - A full reload kept the 2 map edges and the 36 deck edges.
- **Street map on the test save** (run in a scratch folder): `map_edge: [2, 2172]`, `blocks_cut: 2`. Blocks 53 and 54,
  which Ben joined under the Roebling deck, close as one cut block (57). Block 55 closes as block 58.
- Ben's `edges_ben.json` and `rail_ben.json` for 44 and 51: same sha256 before and after.

## Files here

- `before/`: the seven tool files at commit 0377c15. `after/`: as changed.
- `map_edge.diff`: the change.
- `test/`: the labels check (`lab2.py`) and the test server copy.
