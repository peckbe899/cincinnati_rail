// The options table as plain data: what each cell says, made from the rows (state.ts) and the figures
// (core/figures.ts). One row per scenario and one column per figure; or, by station, one row per station and one
// column per scenario. grid.ts draws it and csv.ts writes it, so the screen, the clipboard and the file agree.

import {
  compare,
  type Figure,
  fromOptions,
  type LineFacts,
  stationChange,
  stationDepth,
  thresholdText,
  valueText,
} from "../../core/figures.ts";
import { clockText } from "../../core/live.ts";
import type { Units } from "../../core/units.ts";
import { fmtCh } from "../line-sheet/drawing.ts";
import { type Row, sameDesign } from "./state.ts";

export interface GridCol {
  id: string;
  label: string;
  sub: string;
  /** "less is better", "more is better", or nothing. */
  hint: string;
  /** What the figure is, where it comes from and from where on a difference is marked. */
  about: string[];
  /** Stays in place while the rest scrolls (the base, by station). */
  pinned: boolean;
}

export interface GridCell {
  /** Its column (the first one, when it spans several). */
  col: string;
  span: number;
  cls: string;
  main: string;
  tail: string;
  /** The part that moves the sheet's cursor when it is clicked. */
  act: "main" | "tail" | null;
  /** The chainage it moves it to. */
  at: number | null;
  /** The line under the value: the difference, or "updating". */
  second: string;
  mark: "better" | "worse" | null;
  title: string;
  retry: boolean;
}

export interface GridRow {
  id: string;
  name: string;
  /** The base row: it stays under the header. */
  pinned: boolean;
  /** The scenario the line sheet shows. */
  current: boolean;
  /** Click or Enter opens it on the sheet. */
  opens: boolean;
  removable: boolean;
  notes: string[];
  title: string;
  cells: GridCell[];
}

export interface GridModel {
  /** What a row is. */
  by: "scenario" | "station";
  corner: string;
  base: string;
  cols: GridCol[];
  rows: GridRow[];
  /** Said under the table. */
  below: string[];
}

export interface Shown {
  row: Row;
  onSheet: boolean;
  /** Unsaved edits of this line wait on it in this tab. */
  draft: boolean;
  archived: boolean;
}

const factsOf = (r: Row): LineFacts => fromOptions(r.times.data, r.design.data);
export const WORKING = "working out";
export const UPDATING = "updating";

const cell = (col: string, x: Partial<GridCell>): GridCell => ({
  col,
  span: 1,
  cls: "",
  main: "",
  tail: "",
  act: null,
  at: null,
  second: "",
  mark: null,
  title: "",
  retry: false,
  ...x,
});

const isStall = (error: string | null): boolean => !!error?.includes("the train stalls");

/** The cells of a half that failed: its sentence across the columns that stand together, once per row; any others of
 * the half say in short that they have nothing. */
function failedCell(col: string, span: number, r: Row, half: Figure["half"], first: boolean): GridCell {
  const error = r[half].error ?? "";
  return cell(col, {
    span,
    cls: "failed",
    main: first ? error : half === "times" ? "no run time" : "no design figures",
    title: error,
    // a train that stalls is an answer about the design: asking again would say the same
    retry: first && !isStall(error),
  });
}

interface Side {
  x: Shown;
  facts: LineFacts;
}
/** Whether a half shows its last known value while a newer one may be on its way. No difference is claimed then. */
const isOld = (x: Shown, half: Figure["half"]): boolean => x.row[half].state === "updating";
const LAST = ", the last known value; a new one is on its way";
const baseMoves = (base: Shown): string => `; ${base.row.layer} is being worked out again, the difference follows`;

function figureCell(fig: Figure, { x, facts }: Side, base: Side, same: boolean, u: Units): GridCell {
  const r = x.row;
  const half = r[fig.half];
  if (!half.data)
    return cell(fig.id, { cls: "waiting", main: WORKING, title: `${fig.label}: the hub is working it out` });
  const old = isOld(x, fig.half);
  const t = valueText(fig, facts, u);
  const note = fig.half === "design" ? r.design.data?.stations_note : null;
  if (!t)
    return cell(fig.id, {
      cls: `nothing${old ? " old" : ""}`,
      main: note ? "not known" : "none",
      second: old ? UPDATING : "",
      title: note ?? `${fig.label}: none`,
    });
  const d = x === base.x || same ? null : compare(fig, facts, base.facts, u, base.x.row.layer);
  const baseOld = x !== base.x && isOld(base.x, fig.half);
  const at = fig.place?.(facts) ?? null;
  return cell(fig.id, {
    cls: old ? "old" : baseOld ? "old-base" : "",
    main: t.main,
    tail: t.tail,
    act: at === null ? null : "tail",
    at,
    second: old || baseOld ? UPDATING : (d?.text ?? ""),
    mark: old || baseOld ? null : (d?.mark ?? null),
    title: `${fig.label}: ${t.text}${old ? LAST : baseOld ? baseMoves(base.x) : d ? `, ${d.words}` : ""}`,
  });
}

function rowNotes(x: Shown, base: Row, facts: LineFacts, baseFacts: LineFacts): string[] {
  const r = x.row;
  const notes: string[] = [];
  if (r === base) notes.push("base");
  if (x.onSheet) notes.push("on the sheet");
  if (x.draft) notes.push("unsaved edits, not counted here");
  if (x.archived) notes.push("archived");
  if (sameDesign(r, base)) notes.push(`no difference from ${base.layer} on this line`);
  else {
    const set = r === base ? null : stationChange(facts, baseFacts, base.layer);
    if (set) notes.push(set);
  }
  return notes;
}

/** "Marked from 5 s" and the rest of a header's words. */
function about(fig: Figure, u: Units): string[] {
  const from = thresholdText(fig, u);
  return [
    fig.what,
    `From ${fig.from}.`,
    fig.better === null
      ? "Neither way is better, so differences are not marked."
      : `${fig.better === "less" ? "Less" : "More"} is better. ${from ? `A difference is marked from ${from} on.` : "Any difference is marked."}`,
  ];
}

/** One row per scenario, the base first; a structure type that no row has is left out and named below. */
export function scenarioGrid(figures: readonly Figure[], rows: readonly Shown[], u: Units): GridModel {
  const first = rows[0] as Shown;
  const base = first.row;
  const facts = new Map(rows.map((x) => [x.row, factsOf(x.row)]));
  const all = [...facts.values()];
  const known = all.some((f) => f.summary);
  const nil = (f: Figure) =>
    f.structure !== undefined && known && all.every((x) => f.text(x, u)?.[0] === "0.00 km" || f.value(x) === null);
  const cols = figures.filter((f) => !nil(f));
  const left = figures.filter(nil).map((f) => f.label);
  const baseFacts = facts.get(base) as LineFacts;
  const below: string[] = [];
  if (left.length) below.push(`None on these options: ${left.join(", ")}.`);
  const why = rows.find((x) => x.row.design.data?.stations_note)?.row.design.data?.stations_note;
  if (why) below.push(`No station figures: ${why}`);
  return {
    by: "scenario",
    corner: "Scenario",
    base: base.layer,
    cols: cols.map((f) => ({
      id: f.id,
      label: f.label,
      sub: f.sub ?? "",
      hint: f.better === null ? "" : `${f.better} is better`,
      about: about(f, u),
      pinned: false,
    })),
    rows: rows.map((x) => {
      const r = x.row;
      const mine = facts.get(r) as LineFacts;
      const same = sameDesign(r, base);
      const cells: GridCell[] = [];
      const said = new Set<Figure["half"]>();
      for (let i = 0; i < cols.length; i++) {
        const f = cols[i] as Figure;
        if (r[f.half].state !== "error") {
          cells.push(figureCell(f, { x, facts: mine }, { x: first, facts: baseFacts }, same, u));
          continue;
        }
        let j = i + 1;
        while (cols[j]?.half === f.half) j++;
        cells.push(failedCell(f.id, j - i, r, f.half, !said.has(f.half)));
        said.add(f.half);
        i = j - 1;
      }
      return {
        id: r.layer,
        name: r.layer,
        pinned: r === base,
        current: x.onSheet,
        opens: true,
        removable: r !== base,
        notes: rowNotes(x, base, mine, baseFacts),
        title: x.onSheet ? "The line sheet shows this one" : "Click, or press Enter, to open it on the line sheet",
        cells,
      };
    }),
    below,
  };
}

/** The station depths: one row per station in the order of the line, one column per scenario, the base first. A
 * station is the same one by its platform, whatever it is called. With differ, only the stations that some
 * scenario has at another depth, has not or has more. */
export function stationGrid(rows: readonly Shown[], u: Units, differ = false): GridModel {
  const first = rows[0] as Shown;
  const base = first.row;
  const facts = new Map(rows.map((x) => [x.row, factsOf(x.row)]));
  const baseFacts = facts.get(base) as LineFacts;
  // the base's name and place of a station go before another scenario's
  const known = new Map<string, { name: string; c: number }>();
  for (const { row } of rows)
    for (const s of facts.get(row)?.stations ?? [])
      if (!known.has(s.platform_id)) known.set(s.platform_id, { name: s.name, c: s.c_m });
  const stationOf = (f: LineFacts, id: string) => f.stations?.find((s) => s.platform_id === id) ?? null;
  const why = rows.find((x) => x.row.design.data?.stations_note)?.row.design.data?.stations_note;
  const differs = (id: string): boolean =>
    rows.some(({ row }) => {
      const f = facts.get(row) as LineFacts;
      if (row === base || !f.stations || !baseFacts.stations) return false;
      const d = compare(stationDepth(id), f, baseFacts, u, base.layer);
      const there = (g: LineFacts) => stationOf(g, id)?.deleted === false;
      return there(f) !== there(baseFacts) || (d?.value ?? 0) !== 0;
    });
  const listed = [...known].filter(([id]) => !differ || differs(id));
  const out = known.size - listed.length;
  const below = why ? [`No station figures: ${why}`] : [];
  if (out)
    below.push(
      !listed.length
        ? `No station differs from ${base.layer}.`
        : out === 1
          ? "1 station does not differ, so it is not listed."
          : `${out} stations do not differ, so they are not listed.`,
    );
  return {
    by: "station",
    corner: "Station",
    base: base.layer,
    cols: rows.map(({ row, onSheet }) => ({
      id: row.layer,
      label: row.layer,
      sub: row === base ? "base" : onSheet ? "on the sheet" : "",
      hint: "",
      about: [
        "The depth of the rail under the ground at each station's platform centre.",
        ...about(stationDepth(""), u).slice(1),
      ],
      pinned: row === base,
    })),
    rows: listed
      .sort((a, b) => a[1].c - b[1].c)
      .map(([id, s]) => {
        const fig = stationDepth(id);
        return {
          id,
          name: s.name,
          pinned: false,
          current: false,
          opens: false,
          removable: false,
          notes: [fmtCh(s.c)],
          title: `${s.name}, at ${fmtCh(s.c)}`,
          cells: rows.map((x): GridCell => {
            const { row } = x;
            const col = row.layer;
            const f = facts.get(row) as LineFacts;
            if (row.design.state === "error")
              return cell(col, { cls: "failed", main: "no design figures", title: row.design.error ?? "" });
            if (!row.design.data) return cell(col, { cls: "waiting", main: WORKING });
            const old = isOld(x, "design");
            const baseOld = row !== base && isOld(first, "design");
            const here = stationOf(f, id);
            const t = valueText(fig, f, u);
            if (!t || !here || here.deleted)
              return cell(col, {
                cls: `nothing${old ? " old" : ""}`,
                main: !f.stations || (here && !here.deleted) ? "not known" : here ? "removed" : "not there",
                second: old ? UPDATING : "",
              });
            const was = stationOf(baseFacts, id);
            const d = row === base ? null : compare(fig, f, baseFacts, u, base.layer);
            const added = row !== base && !!baseFacts.stations && (!was || was.deleted);
            return cell(col, {
              cls: old ? "old" : baseOld ? "old-base" : "",
              main: t.main,
              act: "main",
              at: here.c_m,
              second: old || baseOld ? UPDATING : added ? "added" : (d?.text ?? ""),
              title: `${here.name} on ${row.layer}: ${t.text}${old ? LAST : baseOld ? baseMoves(first) : d ? `, ${d.words}` : ""}.`,
            });
          }),
        };
      }),
    below,
  };
}

/** "main changed at 14:02; differences updated", once the base's values have moved while it was the base. */
export function baseNote(base: Row, since: Date): string | null {
  return base.changedAt && base.changedAt > since
    ? `${base.layer} changed at ${clockText(base.changedAt.toISOString())}; differences updated.`
    : null;
}
