// The figures of a line: what each one is, where it comes from, how it is written, and when a difference between two
// designs is worth a mark. One definition each, for the options table (plugins/options) and for the line sheet's
// summary (plugins/line-sheet/linepanel.ts), so the two cannot disagree (claude/hub_maps/i21b_plan.md, section 2).
//
// A figure reads LineFacts: the saved run's directions and curves, the whole solve's summary, the stations and a
// tally of the findings. fromSheet() makes them from what the sheet holds, fromOptions() from the two small results
// the hub keeps for the table. The hub only copies; every rule is here.
//
// A difference is the one between the two values as they are shown, so it never contradicts the numbers beside it.
// Lengths are metres inside and follow the display unit at the edge; whether a difference is marked is settled on the
// values as shown in metres, so a mark never depends on the unit.

import type { SolvedSection, StationFact } from "@cr/engine/contract";
import type { OptionsDesign, OptionsTimes } from "../api/gen/index.ts";
import { fmtCh, fmtG, fmtLen, TYPES } from "../plugins/line-sheet/drawing.ts";
import { formatChange, formatDuration, formatSpeed, KMH_PER_MPH, speedLabel, Units } from "./units.ts";

/** The two results the hub keeps for the options table (region/ext/options/contract.py). */
export type { OptionsDesign, OptionsTimes };

type Hubs = OptionsDesign["summary"];
/** The whole solve's summary. The browser's own solve leaves out what the line has none of; the hub writes null. */
export type LineSummary = Pick<Hubs, "len" | "maxG" | "sumps"> & Partial<Pick<Hubs, "maxGc" | "deepest" | "highest">>;
export type FigureStation = OptionsDesign["stations"][number];
/** So many findings of one origin, kind and severity. */
export type FlagTally = OptionsDesign["flags"][number];

// ------------------------------------------------------------------------------------------- what a figure reads

/** What the figures of one design are read from; null for what is not worked out (yet). */
export interface LineFacts {
  directions: readonly { dir: number; running_s: number; trip_s: number; average_kmh: number }[] | null;
  curves: readonly (readonly [c0_m: number, c1_m: number, radius_m: number])[] | null;
  summary: LineSummary | null;
  stations: readonly FigureStation[] | null;
  flags: readonly FlagTally[] | null;
}

export function fromOptions(times: OptionsTimes | null, design: OptionsDesign | null): LineFacts {
  return {
    directions: times?.directions ?? null,
    curves: times?.curves ?? null,
    summary: design?.summary ?? null,
    stations: design && design.stations_note === null ? design.stations : null,
    flags: design?.flags ?? null,
  };
}

/** The members of a run the figures read (run_result/0). */
export interface RunFacts {
  directions: readonly { dir: number; running_s: number; trip_s: number; average_kmh: number }[];
  curves: readonly { c0_m: number; c1_m: number; radius_m: number }[];
}

export function fromSheet(x: {
  solved: SolvedSection | null;
  facts: readonly StationFact[] | null;
  run: RunFacts | null;
}): LineFacts {
  const flags: FlagTally[] = [];
  for (const f of x.solved?.flags ?? [])
    flags.push({ from: "solve", kind: f.kind, sev: f.sev, pending: !!f.pending, deleted: false, n: 1 });
  for (const s of x.facts ?? [])
    for (const f of s.flags)
      flags.push({ from: "station", kind: f.kind, sev: f.sev, pending: false, deleted: s.deleted, n: 1 });
  return {
    directions: x.run?.directions ?? null,
    curves: x.run ? x.run.curves.map((c) => [c.c0_m, c.c1_m, c.radius_m] as const) : null,
    summary: (x.solved?.summary as LineSummary | undefined) ?? null,
    stations: x.facts,
    flags: x.solved || x.facts ? flags : null,
  };
}

// ------------------------------------------------------------------------------------------------- the findings

/** The station flags the whole solve lists itself (its Tunnel method and Unbuildable findings, as the old page did):
 * from station.facts@1 they are left out once the whole solve is in, so no finding is listed twice. */
const SOLVE_LISTS: ReadonlySet<string> = new Set([
  "station_tbm_before_phase_3",
  "station_box_past_cc_max",
  "station_mined_in_box_stretch",
  "station_box_roof_out_of_ground",
]);

/** Whether a station's flag is left out of the issue list because the whole solve lists it. */
export const listedBySolve = (kind: string, solveIn: boolean): boolean => solveIn && SOLVE_LISTS.has(kind);

export type IssueSeverity = "error" | "warn" | "note";
/** A flag's severity as the issue list names it. */
export const severityOf = (sev: string): IssueSeverity => (sev === "error" || sev === "warn" ? sev : "note");

export interface IssueCounts {
  error: number;
  warn: number;
  note: number;
  /** Crossings with lines not set yet, listed apart. */
  pending: number;
}

/** How many findings the sheet's issue list holds, by severity. */
export function issueCounts(flags: readonly FlagTally[], solveIn: boolean): IssueCounts {
  const out: IssueCounts = { error: 0, warn: 0, note: 0, pending: 0 };
  for (const f of flags) {
    if (f.deleted || (f.from === "station" && listedBySolve(f.kind, solveIn))) continue;
    out[f.pending ? "pending" : severityOf(f.sev)] += f.n;
  }
  return out;
}

export const issueCountsText = (n: IssueCounts): string =>
  `${n.error} errors · ${n.warn} warnings · ${n.note} notes${n.pending ? ` · ${n.pending} crossings with lines not set yet` : ""}`;

// -------------------------------------------------------------------------------------------------- quantities

type Quantity = "count" | "duration" | "speed" | "grade" | "radius" | "depth" | "km";

/** How a quantity is shown: the number in the display unit, its decimals, its unit, and the words of a difference
 * (more, less). */
const QUANTITY: Record<
  Quantity,
  { shown(v: number, u: Units): number; digits: number; unit(u: Units): string; words: [more: string, less: string] }
> = {
  count: { shown: (v) => v, digits: 0, unit: () => "", words: ["more", "fewer"] },
  duration: { shown: (v) => v, digits: 0, unit: () => "s", words: ["longer", "shorter"] },
  speed: {
    shown: (v, u) => (u.length === "ft" ? v / KMH_PER_MPH : v),
    digits: 1,
    unit: speedLabel,
    words: ["faster", "slower"],
  },
  grade: { shown: (v) => v, digits: 1, unit: () => "‰", words: ["steeper", "gentler"] },
  radius: { shown: (v, u) => u.toDisplay(v, "m"), digits: 0, unit: (u) => u.length, words: ["wider", "tighter"] },
  depth: { shown: (v, u) => u.toDisplay(v, "m"), digits: 1, unit: (u) => u.length, words: ["deeper", "shallower"] },
  km: { shown: (v) => v / 1000, digits: 2, unit: () => "km", words: ["more", "less"] },
};

const withUnit = (text: string, unit: string): string =>
  unit === "" || unit === "‰" ? text + unit : `${text} ${unit}`;

// ------------------------------------------------------------------------------------------------- the figures

export interface Figure {
  id: string;
  label: string;
  /** A second line under the label. */
  sub?: string;
  /** Which of the row's two results it is read from. */
  half: "times" | "design";
  quantity: Quantity;
  /** What it is, and where it comes from. */
  what: string;
  from: string;
  /** Which way is better; null when neither is (its differences are never marked). */
  better: "less" | "more" | null;
  /** A smaller difference is shown plain (seconds, km/h, per mille, metres); null when any change counts. */
  threshold: number | null;
  /** Not among the usual columns. */
  hidden?: boolean;
  /** A structure type's length: left out when it is nil on every row. */
  structure?: string;
  /** Whether fewer or more stations alone can move it. */
  byStations?: boolean;
  value(f: LineFacts): number | null;
  /** The value as the sheet writes it, and what follows it (its place). */
  text(f: LineFacts, u: Units): [main: string, tail: string] | null;
  /** The chainage it is at. */
  place?(f: LineFacts): number | null;
  /** What else the text says, as a column of its own in a file. */
  also?: { label: string; of(f: LineFacts): string | number | null };
}

type Of = Pick<Figure, "value" | "text" | "place">;

/** A figure whose text is its value alone. */
const plain = (value: (f: LineFacts) => number | null, write: (v: number, u: Units) => string): Of => ({
  value,
  text: (f, u) => {
    const v = value(f);
    return v === null ? null : [write(v, u), ""];
  },
});

/** A figure of one thing among several: its value, its place and its text all come from the one picked. */
const picked = <T>(
  pick: (f: LineFacts) => T | null,
  value: (x: T) => number,
  place: (x: T) => number | null,
  text: (x: T, u: Units) => [string, string],
): Of => ({
  value: (f) => {
    const x = pick(f);
    return x === null ? null : value(x);
  },
  place: (f) => {
    const x = pick(f);
    return x === null ? null : place(x);
  },
  text: (f, u) => {
    const x = pick(f);
    return x === null ? null : text(x, u);
  },
});

const dirOf = (f: LineFacts, dir: 1 | -1) => f.directions?.find((d) => d.dir === dir) ?? null;
const live = (f: LineFacts) => f.stations?.filter((s) => !s.deleted) ?? null;

const deepestStation = (f: LineFacts) =>
  live(f)?.reduce<(FigureStation & { depth_m: number }) | null>(
    (a, s) => (s.depth_m === null || (a && a.depth_m >= s.depth_m) ? a : { ...s, depth_m: s.depth_m }),
    null,
  ) ?? null;

export const liveStationsText = (n: number, removed: number): string => `${n}${removed ? `, ${removed} removed` : ""}`;

const RUN_FROM = "the saved run (Run times on the line sheet)";
const SOLVE_FROM = "the solve of the whole line (the line summary on the line sheet)";
const FACTS_FROM = "the station facts (the Stations table on the line sheet)";

function count(id: string, label: string, k: keyof IssueCounts, what: string, x: Partial<Figure> = {}): Figure {
  return {
    id,
    label,
    half: "design",
    quantity: "count",
    what,
    from: "the issues of the line, as the line sheet lists them",
    better: null,
    threshold: null,
    ...x,
    ...plain(
      // a severity needs the stations' findings too; the crossings come from the whole solve alone
      (f) => (f.flags && f.summary && (k === "pending" || f.stations) ? issueCounts(f.flags, true)[k] : null),
      String,
    ),
  };
}

function perDirection(
  id: string,
  label: string,
  k: "trip_s" | "running_s" | "average_kmh",
  x: Pick<Figure, "quantity" | "what" | "better" | "threshold"> & Partial<Figure>,
): Figure[] {
  return ([1, -1] as const).map((dir) => ({
    id: `${id}_${dir === 1 ? "fwd" : "back"}`,
    label: `${label}, ${dir === 1 ? "forward" : "back"}`,
    half: "times",
    from: RUN_FROM,
    byStations: true,
    ...x,
    ...plain(
      (f) => dirOf(f, dir)?.[k] ?? null,
      (v, u) => (k === "average_kmh" ? `${formatSpeed(v, u, 1)} ${speedLabel(u)}` : formatDuration(v)),
    ),
  }));
}

/** Every figure, in the usual order of the columns. */
export const FIGURES: readonly Figure[] = [
  {
    id: "stations",
    label: "Stations served",
    half: "design",
    quantity: "count",
    what: "The stations the line serves; removed ones after them.",
    from: FACTS_FROM,
    better: null,
    threshold: null,
    value: (f) => live(f)?.length ?? null,
    text: (f) => {
      const n = live(f)?.length;
      return n === undefined ? null : [liveStationsText(n, (f.stations?.length ?? 0) - n), ""];
    },
    also: { label: "Stations removed", of: (f) => f.stations?.filter((s) => s.deleted).length ?? null },
  },
  ...perDirection("trip", "Trip", "trip_s", {
    quantity: "duration",
    what: "From leaving the first station to reaching the last, stops included.",
    better: "less",
    threshold: 5,
  }),
  ...perDirection("running", "Running", "running_s", {
    quantity: "duration",
    what: "The trip without the time standing in stations.",
    better: "less",
    threshold: 5,
    hidden: true,
  }),
  ...perDirection("speed", "Average speed", "average_kmh", {
    quantity: "speed",
    what: "The distance over the trip time, stops included.",
    better: "more",
    threshold: 0.2,
  }),
  {
    id: "grade",
    label: "Steepest grade",
    half: "design",
    quantity: "grade",
    what: "The steepest straight between bends. The sign says which way it climbs (+ with rising chainage); two are compared by size.",
    from: SOLVE_FROM,
    better: "less",
    threshold: 0.5,
    value: (f) => f.summary?.maxG ?? null,
    place: (f) => f.summary?.maxGc ?? null,
    text: ({ summary: s }) => (s ? [fmtG(s.maxG), s.maxGc != null ? ` at ${fmtCh(s.maxGc)}` : ""] : null),
  },
  {
    id: "curve",
    label: "Tightest curve",
    sub: "fitted to the drawn line",
    half: "times",
    quantity: "radius",
    what: "The smallest radius of the curves the run uses. They are fitted to the line as drawn, not designed curves, so it is the same in every scenario that keeps the line's path.",
    from: "the saved run",
    better: "more",
    threshold: 5,
    ...picked(
      (f) => f.curves?.reduce<LineFactsCurve | null>((a, c) => (a && a[2] <= c[2] ? a : c), null) ?? null,
      (c) => c[2],
      (c) => c[0],
      (c, u) => [`${Math.round(u.toDisplay(c[2], "m"))} ${u.length}`, ` at ${fmtCh(c[0])}`],
    ),
  },
  {
    id: "deepest_station",
    label: "Deepest station",
    half: "design",
    quantity: "depth",
    what: "The most ground over the rail at a platform's centre, among the stations served.",
    from: FACTS_FROM,
    better: null,
    threshold: 0.5,
    byStations: true,
    also: { label: "Deepest station, name", of: (f) => deepestStation(f)?.name ?? null },
    ...picked(
      deepestStation,
      (s) => s.depth_m,
      (s) => s.c_m,
      (s, u) => [s.depth_m >= 0 ? fmtLen(s.depth_m, u) : `${fmtLen(-s.depth_m, u)} above ground`, `, ${s.name}`],
    ),
  },
  {
    id: "mean_depth",
    label: "Mean station depth",
    half: "design",
    quantity: "depth",
    what: "The mean depth of the rail over the stations served; one at or above the ground counts as 0.",
    from: FACTS_FROM,
    better: null,
    threshold: 0.5,
    byStations: true,
    ...plain(
      (f) => {
        const d = (live(f) ?? []).flatMap((s) => (s.depth_m === null ? [] : [Math.max(0, s.depth_m)]));
        return d.length ? d.reduce((a, b) => a + b, 0) / d.length : null;
      },
      (v, u) => fmtLen(v, u),
    ),
  },
  {
    id: "deepest_rail",
    label: "Deepest rail",
    half: "design",
    quantity: "depth",
    what: "The deepest point of the whole line below the ground, not only at stations.",
    from: SOLVE_FROM,
    better: null,
    threshold: 0.5,
    hidden: true,
    ...picked(
      (f) => f.summary?.deepest ?? null,
      (x) => x.d,
      (x) => x.c,
      (x, u) => [`${u.format(x.d, "m", 1)} ${u.label("m")} below`, `, ${fmtCh(x.c)}`],
    ),
  },
  ...Object.entries(TYPES).map(
    ([t, { label }]): Figure => ({
      id: `len_${t}`,
      label,
      half: "design",
      quantity: "km",
      what: `The length of the line drawn as ${label.toLowerCase().replace("tbm", "TBM")}.`,
      from: "the solve of the whole line (the structure table on the line sheet)",
      better: null,
      threshold: 50,
      structure: t,
      ...plain(
        (f) => (f.summary ? (f.summary.len[t] ?? 0) : null),
        (v) => `${(v / 1000).toFixed(2)} km`,
      ),
    }),
  ),
  count(
    "errors",
    "Errors",
    "error",
    "The errors the design has now: all that the sheet's Issues list holds, with those at crossings with lines that are set. The sheet's top bar counts the errors at stations alone.",
    {
      better: "less",
    },
  ),
  count("warnings", "Warnings", "warn", "The warnings the design has now, counted the same way.", { better: "less" }),
  count("notes", "Notes", "note", "The notes the design has now: things to know, not faults.", { hidden: true }),
  count(
    "pending",
    "Crossings not set yet",
    "pending",
    "Findings at crossings with lines whose profile is not set yet, counted apart as on the sheet.",
    { hidden: true },
  ),
];

type LineFactsCurve = readonly [number, number, number];

/** The depth of the rail at one station, by its platform id, as a figure of its own (the table's view by station). */
export function stationDepth(platformId: string): Figure {
  const at = (f: LineFacts) => {
    const s = live(f)?.find((x) => x.platform_id === platformId);
    return s && s.depth_m !== null ? { c: s.c_m, d: s.depth_m } : null;
  };
  return {
    id: platformId,
    label: "Station depth",
    half: "design",
    quantity: "depth",
    what: "The ground over the rail at the platform's centre.",
    from: FACTS_FROM,
    better: null,
    threshold: 0.5,
    ...picked(
      at,
      (x) => x.d,
      (x) => x.c,
      (x, u) => [x.d >= 0 ? fmtLen(x.d, u) : `${fmtLen(-x.d, u)} above`, ""],
    ),
  };
}

const BY_ID = new Map(FIGURES.map((f) => [f.id, f]));
export const figure = (id: string): Figure | undefined => BY_ID.get(id);

/** A figure's value as the sheet writes it: all of it, and its two parts. */
export function valueText(fig: Figure, f: LineFacts, u: Units): { text: string; main: string; tail: string } | null {
  const t = fig.text(f, u);
  return t && { text: t[0] + t[1], main: t[0], tail: t[1] };
}

/** A figure's value as a plain number in the display unit, to the decimals shown (for a file). */
export function shownNumber(fig: Figure, v: number, u: Units): number {
  const q = QUANTITY[fig.quantity];
  const n = Number(q.shown(v, u).toFixed(q.digits));
  return n === 0 ? 0 : n;
}

/** The unit of shownNumber, in letters: "s", "mph", "per mille", "" for a count. */
export function unitName(fig: Figure, u: Units): string {
  const unit = QUANTITY[fig.quantity].unit(u);
  return unit === "‰" ? "per mille" : unit;
}

// ------------------------------------------------------------------------------------------------- differences

export interface Difference {
  /** Value less base value, each as it is shown, in the display unit (of two grades: of their sizes). */
  value: number;
  /** "-0:41", "+0.6 m", "same". */
  text: string;
  /** Past the threshold, and which way; null when neither is better, or the change is small. */
  mark: "better" | "worse" | null;
  /** The same in words: "41 s shorter than main: better". */
  words: string;
}

/** The unit in which it is settled whether a difference is marked. */
const METRIC = new Units("m");

/** The difference between two values as they are shown. */
function gap(fig: Figure, a: number, b: number, u: Units): number {
  const size = (v: number) => shownNumber(fig, fig.quantity === "grade" ? Math.abs(v) : v, u);
  return Number((size(a) - size(b)).toFixed(QUANTITY[fig.quantity].digits));
}

/** "41 s", "1 min 12 s". */
function secondsInWords(s: number): string {
  const t = Math.round(Math.abs(s));
  const min = Math.floor(t / 60);
  const rest = t - min * 60;
  return min ? `${min} min${rest ? ` ${rest} s` : ""}` : `${rest} s`;
}

/** A difference (gap) as its number alone, no sign: "1.0‰", "33 ft"; null when it is nil. */
function amount(fig: Figure, d: number, u: Units): string | null {
  const q = QUANTITY[fig.quantity];
  if (d === 0) return null;
  return fig.quantity === "duration" ? secondsInWords(d) : withUnit(Math.abs(d).toFixed(q.digits), q.unit(u));
}

/** A signed difference as the table writes it: "-0:41", "+0.6 m"; "same" when it is nil. */
function differenceText(fig: Figure, d: number, u: Units): string {
  const a = amount(fig, d, u);
  if (a === null) return "same";
  return fig.quantity === "duration" ? formatChange(d) : `${d > 0 ? "+" : "-"}${a}`;
}

/** How a design's figure differs from the base's; null when either has no value. base is named in the words. */
export function compare(fig: Figure, f: LineFacts, base: LineFacts, u: Units, baseName: string): Difference | null {
  const a = fig.value(f);
  const b = fig.value(base);
  if (a === null || b === null) return null;
  const value = gap(fig, a, b, u);
  const q = QUANTITY[fig.quantity];
  const far = Math.abs(gap(fig, a, b, METRIC)) >= q.shown(fig.threshold ?? 0, METRIC) - 1e-9;
  const more = value > 0;
  const mark =
    fig.better === null || value === 0 || !far ? null : more === (fig.better === "more") ? "better" : "worse";
  const n = amount(fig, value, u);
  const set = fig.byStations ? stationChange(f, base, baseName) : null;
  const words = [
    n === null ? `the same as ${baseName}` : `${n} ${q.words[more ? 0 : 1]} than ${baseName}`,
    mark ? `: ${mark}` : "",
    n !== null && fig.better !== null && !mark ? `, under ${thresholdText(fig, u)} so not marked` : "",
    set ? ` (${set})` : "",
  ].join("");
  return { value, text: differenceText(fig, value, u), mark, words };
}

/** The threshold in the display unit: "5 s", "16 ft"; null when any change counts. */
export function thresholdText(fig: Figure, u: Units): string | null {
  if (fig.threshold === null) return null;
  const q = QUANTITY[fig.quantity];
  return withUnit(String(Number(q.shown(fig.threshold, u).toFixed(q.digits))), q.unit(u));
}

const stationWord = (n: number) => (n === 1 ? "station" : "stations");

/** How the stations served differ from the base's, by platform id: "2 fewer stations than main"; null when they are
 * the same ones, or either side's are not known. */
export function stationChange(f: LineFacts, base: LineFacts, baseName: string): string | null {
  const a = live(f);
  const b = live(base);
  if (!a || !b) return null;
  const A = new Set(a.map((s) => s.platform_id));
  const B = new Set(b.map((s) => s.platform_id));
  const added = [...A].filter((x) => !B.has(x)).length;
  const removed = [...B].filter((x) => !A.has(x)).length;
  if (!added && !removed) return null;
  if (added && removed) return `${added} ${stationWord(added)} added and ${removed} removed against ${baseName}`;
  return added
    ? `${added} more ${stationWord(added)} than ${baseName}`
    : `${removed} fewer ${stationWord(removed)} than ${baseName}`;
}
