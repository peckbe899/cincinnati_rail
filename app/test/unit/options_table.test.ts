// @vitest-environment happy-dom
// The options table: what its cells say (plugins/options/model.ts), how it is drawn and kept (grid.ts), its columns
// (columns.ts), and Copy and CSV (csv.ts), on the real answers of Line 6 (tests/options/fixtures/rows_line6.json).

import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import { afterEach, describe, expect, it } from "vitest";
import { FIGURES, type OptionsDesign } from "../../src/core/figures.ts";
import { Units } from "../../src/core/units.ts";
import {
  keepColumns,
  moved,
  readColumns,
  shownFigures,
  toggled,
  usualColumns,
} from "../../src/plugins/options/columns.ts";
import { fileName, scenariosCsv, stationsCsv, tableText } from "../../src/plugins/options/csv.ts";
import { Grid, type GridHandlers } from "../../src/plugins/options/grid.ts";
import { type GridModel, type Shown, scenarioGrid, stationGrid } from "../../src/plugins/options/model.ts";
import type { OptionsRows, Row } from "../../src/plugins/options/state.ts";

const FIX = JSON.parse(
  readFileSync(new NodeURL("../../../tests/options/fixtures/rows_line6.json", import.meta.url), "utf-8"),
) as OptionsRows;
const m = new Units("m");
const ft = new Units("ft");
const row = (layer: string, over: Partial<Row> = {}): Row => ({
  ...(structuredClone(FIX.rows.find((r) => r.layer === layer)) as Row),
  changedAt: null,
  ...over,
});
const shown = (r: Row, over: Partial<Shown> = {}): Shown => ({
  row: r,
  onSheet: false,
  draft: false,
  archived: false,
  ...over,
});
const ALL = ["main", "bend-moved", "one-station-less", "same-as-main", "too-steep"];
const rows = () => ALL.map((l) => shown(row(l)));
const usual = shownFigures(usualColumns());
const cellOf = (g: GridModel, r: string, c: string) => g.rows.find((x) => x.id === r)?.cells.find((x) => x.col === c);
const design = (r: Row): OptionsDesign => r.design.data as OptionsDesign;

describe("what the cells say", () => {
  const g = scenarioGrid(usual, rows(), m);

  it("the base is first, pinned and marked, and shows values only", () => {
    expect(g.rows.map((r) => [r.id, r.pinned])).toEqual(ALL.map((l) => [l, l === "main"]));
    expect(g.rows[0]?.notes).toEqual(["base"]);
    expect(g.rows[0]?.removable).toBe(false);
    expect(g.rows[0]?.cells.every((c) => c.second === "" && c.mark === null)).toBe(true);
    expect(cellOf(g, "main", "trip_fwd")?.main).toBe("50:35");
    expect(cellOf(g, "main", "curve")).toMatchObject({ main: "38 m", tail: " at 4+513", act: "tail" });
  });

  it("another row has its value and the signed difference; words in the title", () => {
    const c = cellOf(g, "one-station-less", "trip_fwd");
    expect(c?.second).toMatch(/^-\d+:\d\d$/);
    expect(c?.mark).toBe("better");
    expect(c?.title).toMatch(/shorter than main: better \(1 fewer station than main\)$/);
    expect(g.rows.find((r) => r.id === "one-station-less")?.notes).toEqual(["1 fewer station than main"]);
    // depths are never marked
    for (const id of ["deepest_station", "mean_depth"])
      for (const l of ALL) expect(cellOf(g, l, id)?.mark ?? null, `${l} ${id}`).toBeNull();
  });

  it("a scenario that is the base on this line says so once, not a row of the same", () => {
    const r = g.rows.find((x) => x.id === "same-as-main");
    expect(r?.notes).toEqual(["no difference from main on this line"]);
    expect(r?.cells.every((c) => c.second === "")).toBe(true);
    expect(cellOf(g, "same-as-main", "trip_fwd")?.main).toBe("50:35");
  });

  it("a stalled run shows its sentence once across its columns, and the design figures stay", () => {
    const cells = g.rows.find((x) => x.id === "too-steep")?.cells ?? [];
    const failed = cells.filter((c) => c.cls === "failed");
    expect(failed.filter((c) => /the train stalls at 26\+227 on 316 per mille/.test(c.main))).toHaveLength(1);
    expect(failed[0]).toMatchObject({ col: "trip_fwd", span: 4, retry: false });
    expect(failed.slice(1).every((c) => c.main === "no run time")).toBe(true);
    // every column is covered
    expect(cells.reduce((n, c) => n + c.span, 0)).toBe(g.cols.length);
    expect(cellOf(g, "too-steep", "grade")?.main).toMatch(/‰$/);
  });

  it("another failure can be tried again", () => {
    const bad = row("bend-moved");
    bad.times = { state: "error", key: null, error: "no run time: the worker stopped", data: null };
    const c = cellOf(scenarioGrid(usual, [shown(row("main")), shown(bad)], m), "bend-moved", "trip_fwd");
    expect(c).toMatchObject({ retry: true, main: "no run time: the worker stopped" });
  });

  it("a structure type no row has is left out and named; one row with it brings it back", () => {
    const none = FIGURES.filter((f) => f.structure && !g.cols.some((c) => c.id === f.id)).map((f) => f.label);
    if (none.length) expect(g.below).toContain(`None on these options: ${none.join(", ")}.`);
    const all = rows();
    for (const x of all) for (const k of Object.keys(design(x.row).summary.len)) design(x.row).summary.len[k] = 0;
    design(all[1]?.row as Row).summary.len.sunk = 500;
    const g2 = scenarioGrid(usual, all, m);
    expect(g2.cols.filter((c) => c.id.startsWith("len_")).map((c) => c.id)).toEqual(["len_sunk"]);
    expect(g2.below[0]).toBe(
      "None on these options: Elevated, At grade, Open trough, Cut & cover, Shield tunnel, Deep bore (TBM).",
    );
  });

  it("never a blank cell: no value yet, an old value", () => {
    const wait = row("bend-moved");
    wait.times = { state: "pending", key: null, error: null, data: null };
    wait.design.state = "updating";
    const main = row("main");
    const g3 = scenarioGrid(usual, [shown(main), shown(wait)], m);
    expect(cellOf(g3, "bend-moved", "trip_fwd")).toMatchObject({ main: "working out", cls: "waiting" });
    expect(cellOf(g3, "bend-moved", "grade")).toMatchObject({ cls: "old", second: "updating", mark: null });
    for (const r of g3.rows) for (const c of r.cells) expect(c.main, `${r.id} ${c.col}`).not.toBe("");
  });

  it("while the base is worked out again no difference from it is claimed, and a row's own values stay as they are", () => {
    const main = row("main");
    main.times.state = "updating";
    const all = [shown(main), shown(row("one-station-less")), shown(row("same-as-main"))];
    const g4 = scenarioGrid(usual, all, m);
    expect(cellOf(g4, "one-station-less", "trip_fwd")).toMatchObject({
      cls: "old-base",
      second: "updating",
      mark: null,
      title: expect.stringMatching(/^Trip, forward: \d+:\d\d; main is being worked out again, the difference follows$/),
    });
    // its design is current, and so is the difference
    expect(cellOf(g4, "one-station-less", "mean_depth")).toMatchObject({ cls: "" });
    expect(cellOf(g4, "one-station-less", "mean_depth")?.second).not.toBe("updating");
    expect(g4.rows.find((r) => r.id === "same-as-main")?.notes).toEqual([]);
    const byStation = row("main");
    byStation.design.state = "updating";
    const g7 = stationGrid([shown(byStation), shown(row("bend-moved"))], m);
    const depths = g7.rows.map((r) => r.cells[1]).filter((c) => c?.act);
    expect(depths.length).toBeGreaterThan(20);
    expect(depths.every((c) => c?.second === "updating" && c.cls === "old-base")).toBe(true);
  });

  it("a draft marks its row and changes no value", () => {
    const g5 = scenarioGrid(usual, [shown(row("main")), shown(row("bend-moved"), { draft: true, onSheet: true })], m);
    expect(g5.rows[1]?.notes).toEqual(["on the sheet", "unsaved edits, not counted here"]);
    expect(g5.rows[1]?.current).toBe(true);
    expect(g5.rows[1]?.cells).toEqual(
      scenarioGrid(usual, [shown(row("main")), shown(row("bend-moved"))], m).rows[1]?.cells,
    );
  });

  it("feet where the figure is a length, everywhere at once", () => {
    const f = scenarioGrid(usual, rows(), ft);
    expect(cellOf(f, "main", "curve")?.main).toBe("123 ft");
    expect(cellOf(f, "main", "speed_fwd")?.main).toBe("21.7 mph");
    expect(cellOf(f, "main", "trip_fwd")?.main).toBe("50:35");
    expect(f.cols.find((c) => c.id === "curve")?.about.at(-1)).toBe(
      "More is better. A difference is marked from 16 ft on.",
    );
  });

  it("station figures that cannot be trusted say why, under the table and in the cell", () => {
    const main = row("main");
    design(main).stations = [];
    design(main).stations_note = "the hub reads the saved profile here.";
    const g6 = scenarioGrid(usual, [shown(main)], m);
    expect(cellOf(g6, "main", "deepest_station")).toMatchObject({
      main: "not known",
      title: "the hub reads the saved profile here.",
    });
    expect(g6.below).toContain("No station figures: the hub reads the saved profile here.");
  });
});

describe("by station", () => {
  const g = stationGrid(rows(), m);
  it("one row per station in the order of the line, one column per scenario, the base pinned", () => {
    expect(g.cols.map((c) => [c.id, c.pinned])).toEqual(ALL.map((l) => [l, l === "main"]));
    const all = design(row("main")).stations;
    expect(g.rows.map((r) => r.name)).toEqual([...all].sort((a, b) => a.c_m - b.c_m).map((s) => s.name));
    expect(g.rows).toHaveLength(all.length);
  });
  it("only the stations that differ, when asked, and it says how many are left out", () => {
    const g2 = stationGrid(rows(), m, true);
    const same = (r: GridModel["rows"][number]) =>
      r.cells.slice(1).every((c) => c.second === "same" || (!c.act && c.main === r.cells[0]?.main));
    expect(g.rows.some(same)).toBe(true);
    expect(g2.rows).toEqual(g.rows.filter((r) => !same(r)));
    expect(g2.rows.map((r) => r.name)).toContain("Forest");
    const n = g.rows.length - g2.rows.length;
    expect(g2.below.at(-1)).toBe(`${n} stations do not differ, so they are not listed.`);
    // work under way does not take a station out or bring one in
    const old = rows();
    for (const x of old) x.row.design.state = "updating";
    expect(stationGrid(old, m, true).rows.map((r) => r.id)).toEqual(g2.rows.map((r) => r.id));
    const none = stationGrid([shown(row("main")), shown(row("same-as-main"))], m, true);
    expect(none.rows).toEqual([]);
    expect(none.below.at(-1)).toBe("No station differs from main.");
  });
  it("a station the scenario took away reads removed; matched by platform, not by name", () => {
    const forest = g.rows.find((r) => r.name === "Forest");
    expect(forest?.cells.find((c) => c.col === "one-station-less")).toMatchObject({ main: "removed", act: null });
    expect(forest?.cells.find((c) => c.col === "main")).toMatchObject({ act: "main" });
    const renamed = row("bend-moved");
    const s = design(renamed).stations[0] as OptionsDesign["stations"][number];
    s.name = "Another name";
    const g2 = stationGrid([shown(row("main")), shown(renamed)], m);
    expect(g2.rows).toHaveLength(g.rows.length);
    // and a new platform is a row of its own
    s.platform_id = "NEW";
    const g3 = stationGrid([shown(row("main")), shown(renamed)], m);
    expect(g3.rows).toHaveLength(g.rows.length + 1);
    const added = g3.rows.find((r) => r.id === "NEW");
    expect(added?.cells.map((c) => c.main || c.second)[0]).toBe("not there");
    expect(added?.cells[1]?.second).toBe("added");
  });
});

describe("the table as drawn", () => {
  const calls: unknown[][] = [];
  const h: GridHandlers = {
    open: (...a) => calls.push(["open", ...a]),
    remove: (...a) => calls.push(["remove", ...a]),
    retry: (...a) => calls.push(["retry", ...a]),
  };
  const mount = () => {
    const grid = new Grid(h);
    document.body.append(grid.root, grid.tooltip);
    return grid;
  };
  afterEach(() => {
    document.body.replaceChildren();
    calls.length = 0;
  });
  const q = (g: Grid, s: string) => g.root.querySelector(s) as HTMLElement;

  it("the header and the base row are the head that stays, the rest the body", () => {
    const g = mount();
    g.render(scenarioGrid(usual, rows(), m));
    expect([...g.root.querySelectorAll("thead tr")].map((r) => (r as HTMLElement).dataset.row)).toEqual([
      undefined,
      "main",
    ]);
    expect([...g.root.querySelectorAll("tbody tr")].map((r) => (r as HTMLElement).dataset.row)).toEqual(ALL.slice(1));
    // another base: its row goes up, main's comes down
    const other = [rows()[1], rows()[0], ...rows().slice(2)] as Shown[];
    g.render(scenarioGrid(usual, other, m));
    expect(q(g, "thead tr[data-row]").dataset.row).toBe("bend-moved");
    expect(q(g, "tbody tr").dataset.row).toBe("main");
  });

  it("a row keeps its height when it goes on the sheet: its notes are one line, there from the start", () => {
    const g = mount();
    const r = rows();
    g.render(scenarioGrid(usual, r, m));
    const notes = () => q(g, 'tr[data-row="one-station-less"] .opt-notes');
    expect(notes().childElementCount).toBe(0);
    expect(notes().textContent).toBe("1 fewer station than main");
    expect(q(g, 'tr[data-row="bend-moved"] .opt-notes').textContent).toBe("");
    (r[2] as Shown).onSheet = true;
    g.render(scenarioGrid(usual, r, m));
    expect(notes().childElementCount).toBe(0);
    expect(notes().textContent).toBe("on the sheet · 1 fewer station than main");
    expect(notes().title).toBe(notes().textContent);
  });

  it("the headers are one Tab stop: Left and Right go along them, Down goes to the first scenario", () => {
    const g = mount();
    g.render(scenarioGrid(usual, rows(), m));
    const stops = () => [...g.root.querySelectorAll<HTMLElement>("th[data-col]")].filter((h) => h.tabIndex === 0);
    expect(stops().map((h) => h.dataset.col)).toEqual(["stations"]);
    const press = (key: string) =>
      document.activeElement?.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    const at = () => (document.activeElement as HTMLElement).dataset.col;
    stops()[0]?.focus();
    press("ArrowRight");
    expect(at()).toBe("trip_fwd");
    expect(stops().map((h) => h.dataset.col)).toEqual(["trip_fwd"]);
    press("ArrowLeft");
    press("ArrowLeft");
    expect(at()).toBe("stations");
    press("End");
    expect(at()).toBe([...g.root.querySelectorAll<HTMLElement>("th[data-col]")].at(-1)?.dataset.col);
    press("ArrowDown");
    expect(document.activeElement?.closest<HTMLElement>("tr")?.dataset.row).toBe("main");
  });

  it("a changed cell is the only one written again, and the focus stays", () => {
    const g = mount();
    const r = rows();
    g.render(scenarioGrid(usual, r, m));
    const name = q(g, 'tr[data-row="bend-moved"] .opt-open');
    name.focus();
    const watch = new MutationObserver(() => {});
    watch.observe(g.root, { subtree: true, childList: true, characterData: true, attributes: true });
    const t = (r[1] as Shown).row.times.data;
    if (t?.directions[0]) t.directions[0].trip_s += 60;
    g.render(scenarioGrid(usual, r, m));
    const written = watch.takeRecords().flatMap(({ target: x }) => {
      const td = (x instanceof Element ? x : x.parentElement)?.closest<HTMLElement>("td");
      return td ? [`${td.closest("tr")?.dataset.row} ${td.dataset.col}`] : [];
    });
    watch.disconnect();
    expect([...new Set(written)]).toEqual(["bend-moved trip_fwd"]);
    expect(document.activeElement).toBe(name);
  });

  it("a new value in a cell changes its words and keeps its parts", () => {
    const g = mount();
    const r = rows();
    g.render(scenarioGrid(usual, r, m));
    const place = q(g, 'tr[data-row="bend-moved"] td[data-col="grade"] .opt-place');
    design((r[1] as Shown).row).summary.maxG += 1;
    design((r[1] as Shown).row).summary.maxGc = 1234;
    g.render(scenarioGrid(usual, r, m));
    expect(q(g, 'tr[data-row="bend-moved"] td[data-col="grade"] .opt-place')).toBe(place);
    expect(place.textContent).toBe(" at 1+234");
    expect(place.title).toContain("1+234");
    place.click();
    expect(calls).toEqual([["open", "bend-moved", 1234]]);
    // and one that loses its value loses them
    (r[1] as Shown).row.design = { state: "pending", key: null, error: null, data: null };
    g.render(scenarioGrid(usual, r, m));
    expect(q(g, 'tr[data-row="bend-moved"] td[data-col="grade"]').innerHTML).toBe(
      '<div class="opt-v">working out</div>',
    );
  });

  it("the focus stays on a cell that is written again", () => {
    const g = mount();
    const r = rows();
    g.render(scenarioGrid(usual, r, m));
    q(g, 'tr[data-row="bend-moved"] td[data-col="grade"] button').focus();
    design((r[1] as Shown).row).summary.maxG += 1;
    g.render(scenarioGrid(usual, r, m));
    expect((document.activeElement as HTMLElement).closest("td")?.dataset.col).toBe("grade");
  });

  it("a click opens the scenario; on a place it goes there too; the cross and Try again do only their own thing", () => {
    const g = mount();
    const r = rows();
    (r[4] as Shown).row.times.error = "no run time: x";
    g.render(scenarioGrid(usual, r, m));
    q(g, 'tr[data-row="bend-moved"] td[data-col="trip_fwd"]').click();
    q(g, 'tr[data-row="main"] td[data-col="curve"] .opt-place').click();
    q(g, 'tr[data-row="bend-moved"] .opt-remove').click();
    q(g, 'tr[data-row="too-steep"] [data-act="retry"]').click();
    expect(calls).toEqual([
      ["open", "bend-moved", null],
      ["open", "main", expect.closeTo(4513.41, 1)],
      ["remove", "bend-moved"],
      ["retry", "too-steep"],
    ]);
  });

  it("by station a click on a depth opens that scenario there", () => {
    const g = mount();
    g.render(stationGrid(rows(), m));
    const cell = q(g, 'tbody tr td[data-col="bend-moved"] .opt-place');
    cell.click();
    expect(calls).toEqual([["open", "bend-moved", 60.5]]);
  });

  it("Up and Down go from row to row", () => {
    const g = mount();
    g.render(scenarioGrid(usual, rows(), m));
    const press = (key: string) =>
      document.activeElement?.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    const at = () => document.activeElement?.closest<HTMLElement>("tr")?.dataset.row;
    q(g, 'tr[data-row="main"] .opt-open').focus();
    press("ArrowDown");
    expect(at()).toBe("bend-moved");
    press("ArrowUp");
    press("ArrowUp");
    expect(at()).toBe("main");
  });

  it("a header says what its figure is, from the keyboard too", () => {
    const g = mount();
    g.render(scenarioGrid(usual, rows(), m));
    expect(g.tooltip.hidden).toBe(true);
    q(g, 'th[data-col="trip_fwd"]').dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    expect(g.tooltip.hidden).toBe(false);
    expect(g.tooltip.textContent).toContain("From leaving the first station to reaching the last, stops included.");
    expect(g.tooltip.textContent).toContain("A difference is marked from 5 s on.");
    expect(q(g, 'th[data-col="trip_fwd"] .opt-hint').textContent).toBe("less is better");
  });
});

describe("columns", () => {
  const store = () => {
    const kept = new Map<string, string>();
    return {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
      removeItem: (k: string) => void kept.delete(k),
    };
  };
  it("a tick and an order are kept, and go back to the usual ones", () => {
    const s = store();
    expect(readColumns(s)).toEqual(usualColumns());
    let c = toggled(readColumns(s), "trip_back");
    c = moved(c, "grade", -1);
    keepColumns(c, s);
    const back = readColumns(s);
    expect(back.order).toEqual(c.order);
    expect(back.shown.has("trip_back")).toBe(false);
    expect(back.order.indexOf("grade")).toBe(usualColumns().order.indexOf("grade") - 1);
    keepColumns(null, s);
    expect(readColumns(s)).toEqual(usualColumns());
  });
  it("a figure added to the hub later joins where it usually is; one that is gone is left out", () => {
    const s = store();
    const u = usualColumns();
    s.setItem(
      "cr.options.columns",
      JSON.stringify({ order: ["gone", ...u.order.filter((x) => x !== "grade")], shown: ["gone", "stations"] }),
    );
    const c = readColumns(s);
    expect(c.order).toEqual(u.order);
    expect([...c.shown].sort()).toEqual(["grade", "stations"]);
    s.setItem("cr.options.columns", "not json");
    expect(readColumns(s)).toEqual(u);
  });
  it("the first and the last column stop at the ends", () => {
    const c = usualColumns();
    expect(moved(c, c.order[0] as string, -1)).toBe(c);
    expect(moved(c, c.order.at(-1) as string, 1)).toBe(c);
  });
});

describe("Copy and CSV", () => {
  const WHEN = { year: 1985, month: 6, timeline: "canon" as const };
  /** Read a CSV back (RFC 4180). */
  const read = (text: string): string[][] => {
    const out: string[][] = [[]];
    let cell = "";
    let quoted = false;
    for (let i = text.startsWith("\ufeff") ? 1 : 0; i < text.length; i++) {
      const ch = text[i];
      if (quoted) {
        if (ch !== '"') cell += ch;
        else if (text[i + 1] === '"') {
          cell += '"';
          i++;
        } else quoted = false;
      } else if (ch === '"') quoted = true;
      else if (ch === "," || ch === "\n") {
        out.at(-1)?.push(cell);
        cell = "";
        if (ch === "\n") out.push([]);
      } else if (ch !== "\r") cell += ch;
    }
    out.pop();
    return out;
  };

  it("a row per scenario, plain numbers to the decimals shown, units in the header", () => {
    const r = rows();
    (r[1] as Shown).row.times.state = "updating";
    const t = read(scenariosCsv('Line 6, "Blue"', WHEN, usual, r, m));
    const [head, ...body] = t as [string[], ...string[][]];
    expect(head.slice(0, 6)).toEqual(["Line", "Scenario", "Base", "Year", "Timeline", "State"]);
    expect(head).toContain("Trip, forward (s)");
    expect(head).toContain("Trip, forward, difference from main (s)");
    expect(head).toContain("Steepest grade (per mille)");
    expect(head).toContain("Steepest grade, difference in size from main (per mille)");
    expect(head).toContain("Tightest curve, fitted to the drawn line (m)");
    expect(body.map((x) => x[1])).toEqual(ALL);
    expect(body.every((x) => x.length === head.length)).toBe(true);
    expect(body[0]?.slice(0, 6)).toEqual(['Line 6, "Blue"', "main", "main", "1985-06", "canon", "current"]);
    expect(body[1]?.[5]).toBe("run times updating");
    expect(body[4]?.[5]).toContain("run times failed");
    const at = (l: string, h: string) => {
      expect(head).toContain(h);
      return body.find((x) => x[1] === l)?.[head.indexOf(h)];
    };
    // what a cell says beside its number has a column of its own
    expect(at("one-station-less", "Stations removed")).toBe(
      /(\d+) removed/.exec(cellOf(scenarioGrid(usual, r, m), "one-station-less", "stations")?.main ?? "")?.[1],
    );
    expect(at("main", "Tightest curve, fitted to the drawn line, chainage")).toBe("4+513");
    expect(at("main", "Steepest grade, chainage")).toMatch(/^\d+\+\d\d\d$/);
    expect(at("main", "Deepest station, name")).toBe(
      cellOf(scenarioGrid(usual, r, m), "main", "deepest_station")?.tail.slice(2),
    );
    // no difference while one side of it is being worked out again
    expect(at("bend-moved", "Trip, forward (s)")).not.toBe("");
    expect(at("bend-moved", "Trip, forward, difference from main (s)")).toBe("");
    expect(at("bend-moved", "Mean station depth, difference from main (m)")).not.toBe("");
    expect(at("main", "Trip, forward (s)")).toBe("3035");
    expect(at("main", "Average speed, forward (km/h)")).toBe("34.9");
    expect(at("main", "Trip, forward, difference from main (s)")).toBe("");
    expect(at("same-as-main", "Trip, forward, difference from main (s)")).toBe("0");
    expect(at("too-steep", "Trip, forward (s)")).toBe("");
    // the numbers are the ones on the screen
    const g = scenarioGrid(usual, rows(), m);
    for (const l of ALL)
      for (const [id, h] of [
        ["mean_depth", "Mean station depth (m)"],
        ["curve", "Tightest curve, fitted to the drawn line (m)"],
        ["errors", "Errors"],
      ] as const) {
        const c = cellOf(g, l, id);
        if (c && !c.cls) expect(`${at(l, h)}`, `${l} ${id}`).toBe(String(Number.parseFloat(c.main)));
      }
    const inFt = read(scenariosCsv("Line 6", WHEN, usual, rows(), ft))[0] as string[];
    expect(inFt).toContain("Mean station depth (ft)");
    expect(inFt).toContain("Average speed, back (mph)");
  });

  it("with the base being worked out again, no row has a difference from it and the base says so", () => {
    const r = rows();
    (r[0] as Shown).row.times.state = "updating";
    (r[0] as Shown).row.design.state = "updating";
    const [head, ...body] = read(scenariosCsv("Line 6", WHEN, usual, r, m)) as [string[], ...string[][]];
    expect(body[0]?.[5]).toBe("run times updating; design updating");
    expect(body[2]?.[5]).toBe("current");
    for (const x of body)
      for (const [i, h] of head.entries()) if (h.includes("difference")) expect(x[i], `${x[1]} ${h}`).toBe("");
    const t = read(stationsCsv("Line 6", WHEN, stationGrid(r, m), r, m)) as string[][];
    for (const x of t.slice(1))
      for (const [i, h] of (t[0] as string[]).entries()) if (h.includes("difference")) expect(x[i]).toBe("");
  });

  it("with the hub away a file and a copy call no value current", () => {
    const OLD = "last known, hub not connected";
    const r = rows();
    (r[1] as Shown).row.times.state = "updating";
    const states = (t: string[][], i: number) => t.slice(1).map((x) => x[i]);
    const s = states(read(scenariosCsv("Line 6", WHEN, usual, r, m, OLD)), 5);
    expect(s.slice(0, 4)).toEqual([OLD, OLD, OLD, OLD]);
    expect(s[4]).toMatch(/^last known, hub not connected; run times failed: /);
    const t = read(stationsCsv("Line 6", WHEN, stationGrid(r, m), r, m, OLD));
    const at = (t[0] as string[]).indexOf("main, state");
    expect(new Set(states(t, at))).toEqual(new Set([OLD, "removed"]));
    const copied = tableText(scenarioGrid(usual, r, m), OLD)
      .split("\n")
      .map((l) => l.split("\t")[1]);
    expect(copied[1]).toBe(`base; ${OLD}`);
    expect(copied.slice(1).every((x) => x?.endsWith(OLD))).toBe(true);
  });

  it("the differences in a file are those on the screen", () => {
    const g = scenarioGrid(usual, rows(), ft);
    const [head, ...body] = read(scenariosCsv("Line 6", WHEN, usual, rows(), ft)) as [string[], ...string[][]];
    let n = 0;
    for (const x of body)
      for (const f of usual) {
        const c = cellOf(g, x[1] as string, f.id);
        const h = head.findIndex((y) => y.startsWith(`${f.sub ? `${f.label}, ${f.sub}` : f.label}, difference`));
        if (!c?.second || c.second === "same" || c.second.includes(":")) continue;
        n++;
        expect(Number(x[h]), `${x[1]} ${f.id}`).toBe(Number.parseFloat(c.second));
      }
    expect(n).toBeGreaterThan(5);
  });

  it("a station name with a comma or a quote stays one cell", () => {
    const main = row("main");
    (design(main).stations[0] as { name: string }).name = 'Towne, "north"';
    const all = [shown(main), shown(row("one-station-less"))];
    const t = read(stationsCsv("Line 6", WHEN, stationGrid(all, m), all, m));
    expect(t[0]?.slice(0, 6)).toEqual(["Line", "Station", "Chainage", "Year", "Timeline", "main, depth (m)"]);
    expect(t[1]?.[1]).toBe('Towne, "north"');
    const forest = t.find((r) => r[1] === "Forest");
    expect(forest?.at(-1)).toBe("removed");
    expect(t.every((r) => r.length === t[0]?.length)).toBe(true);
  });

  it("Copy is the table as shown, tab separated", () => {
    const g = scenarioGrid(usual, rows(), m);
    const lines = tableText(g)
      .split("\n")
      .map((l) => l.split("\t"));
    expect(lines).toHaveLength(ALL.length + 1);
    expect(lines.every((l) => l.length === g.cols.length + 2)).toBe(true);
    expect(lines[0]?.slice(0, 4)).toEqual(["Scenario", "", "Stations served", "Trip, forward"]);
    expect(lines[1]?.slice(0, 2)).toEqual(["main", "base"]);
    expect(lines[1]?.[3]).toBe("50:35");
    expect(lines[3]?.[3]).toMatch(/^\d\d:\d\d \(-\d+:\d\d\)$/);
  });

  it("names the file by line, base and day", () => {
    expect(fileName("Line 6", "main", "options", new Date(2026, 11, 22))).toBe("Line_6_options_vs_main_2026-12-22.csv");
    expect(fileName("Line 2b", "proposal:x", "stations", new Date(2026, 0, 2))).toBe(
      "Line_2b_stations_vs_proposal_x_2026-01-02.csv",
    );
  });
});
