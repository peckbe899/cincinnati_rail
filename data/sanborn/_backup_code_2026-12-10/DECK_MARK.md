# Deck mark for bridges and viaducts (10 December 2026)

Ben, on plate 51: "there are bridges (Newport & Cincinnati Central and Roebling) in it, which is a dilemma, as it's not
technically part of the blocks and it isn't a part of the streets either. 44 also had it with the Ludlow Viaduct".
Asked "Add a 'deck' mark to the line editor for bridge and viaduct edges?", he said "Yes, add it".

## The rule

A bridge or viaduct is a **deck**: a street or track on a level above the ground.

- Its edge lines are neither block sides nor street sides. They never close a block and never cut a street.
- The streets and blocks under a deck keep their own lines, carrying on under it as the ground is.
- The networks are not taught along a deck edge (area label and line target both 255 there).

## In the line editor (`tools/sanborn/unet/edit_page.html`)

- Select the edge lines of the bridge or viaduct and press **D** (or the "D Bridge / viaduct deck" button).
  D again takes the mark off. 0 ("put back as it was") also takes it off. Ctrl+Z undoes it.
- A deck edge is drawn violet on a dark casing. The info line counts "N deck edges", and the selected line says "deck edge".
- "only unmarked" hides deck lines too (they count as marked).
- A deleted line cannot be a deck edge (D skips lines marked wrong).
- Saved in `picks22_guided/22-N/edges_ben.json` as `"deck": true` on that line. A line with only a deck mark is
  saved too. Lines without the mark are written exactly as before (no `deck` key).
- The server needed no code change: it already writes what the page sends. Its docstring now describes the mark.
  The server reads the page fresh on every load, so **a reload of the editor tab picks it up**; no restart needed.

## In the tools that read his lines

| tool | what a deck line does now |
|---|---|
| `street_map.editor_lines(..., deck=False)` | left out (the default), so every caller that does not ask gets street sides only. `deck=True` returns them with kind `deck` |
| `street_map.py` (main) | kept apart in a new `decks` list in `streetmap/22-N.json` and counted as `deck_edges`; not in `lines`, so not used for closing blocks or open ends. Drawn violet in the picture |
| `make_labels_v2.py` (map labels) | same `decks` list; not in the closing or the street rays; the area label is 255 (not taught) in a band along each deck edge, and the line target is 255 along it (as sheet-edge sides) |
| `make_labels.py` (old labels) | removed from the verified edges; a band along its old and new position is not taught |
| `ink_bins.py` | counted as a printed line in the ink truth (a bridge edge is ink): from the street map's `decks`, or `editor_lines(deck=True)` |
| `bench_plate.py` | calls `editor_lines` without `deck`, so deck lines are left out of its street map |
| `bench_2026-11-25/.../benlines.py` | left as is (a frozen bench copy). Once Ben marks decks, it will no longer count them as printed lines when checking cuts. If that matters, pass `deck=True` there and add `'deck'` to `KINDS` |

## Tests (on copies only)

- **No change without the mark.** Ben's own files carry no deck marks yet. `editor_lines` old vs new on 44, 51, 1A and 5
  gives the same lines (359, 638, 151, 724). `make_labels_v2.map_labels('44')` old vs new: label, edge and line target
  0 px different.
- **Decks in memory.** 4 of 51's lines marked as decks in memory: street sides 638 → 635 (3 of his lines + 1 added
  line), `deck=True` gives 639 with 4 of kind `deck`. 6 of 44's correct lines marked as decks in memory: the map
  labels change (1.17 M area px, 4.16 M line-target px), so the mark is used.
- **Editor, in the browser.** A test copy of the server (`test/test_server.py`, port 8773) reads and writes
  `picks22_guided` only in a scratch folder and has `/runbins` switched off. Plate 51 was copied there.
  - D on two selected lines marked both; the save went to the scratch copy (321 → 323 lines, two with `deck: true`).
  - D again took both off (back to 321). Ctrl+Z brought them back. 0 cleared one. A full reload kept the other.
  - The violet line, the info count, the selected-line text and the help entry all show.
- **Street map on the test save** (run in a scratch folder): 637 street sides (638 less the deck line), 31 blocks,
  `decks` holds the one line, `deck_edges: 1`.
- Ben's `edges_ben.json` and `rail_ben.json` for 44 and 51: same sha256 before and after every test.

## Files here

- `before/`: the six tool files as they were before this change. `after/`: as they are now.
- `deck_mark.diff`: the change (git diff of `tools/sanborn/unet/`).
- `test/`: the test server copy, the old-vs-new check (`noop.py`), and the labels check (`lab.py`).
