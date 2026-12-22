// The options table as text: tab separated for the clipboard, as it is shown; and CSV files with plain numbers to
// the decimals shown, their unit in the header.

import { compare, type Figure, fromOptions, shownNumber, stationDepth, unitName } from "../../core/figures.ts";
import type { Units } from "../../core/units.ts";
import { fmtCh } from "../line-sheet/drawing.ts";
import type { GridModel, Shown } from "./model.ts";
import type { Row, When } from "./state.ts";

/** The table as shown: a value with its difference in brackets, the marks of a row in the second column. */
export function tableText(m: GridModel): string {
  const clean = (s: string) => s.replace(/\s+/g, " ").trim();
  const head = [m.corner, "", ...m.cols.map((c) => clean(`${c.label}${c.sub ? ` (${c.sub})` : ""}`))];
  const rows = m.rows.map((r) => [
    r.name,
    r.notes.join("; "),
    ...r.cells.flatMap((c) => [
      `${c.main}${c.tail}${c.second ? ` (${c.second})` : ""}`,
      ...Array.from({ length: c.span - 1 }, () => ""),
    ]),
  ]);
  return [head, ...rows].map((r) => r.map(clean).join("\t")).join("\n");
}

type Value = string | number | null;
const quote = (v: Value): string => {
  const s = v === null ? "" : String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
/** The mark at the start tells a spreadsheet the file is UTF-8. */
const file = (rows: Value[][]): string => `\ufeff${rows.map((r) => r.map(quote).join(",")).join("\r\n")}\r\n`;

const STATE = { ok: "current", updating: "updating", pending: "working out", error: "failed" } as const;
/** "current", or what is not: "run times updating; design failed: ...". */
function stateText(r: Row): string {
  const say = (what: string, h: Row["times"] | Row["design"]) =>
    h.state === "ok" ? [] : [`${what} ${STATE[h.state]}${h.error ? `: ${h.error}` : ""}`];
  return [...say("run times", r.times), ...say("design", r.design)].join("; ") || STATE.ok;
}

const withUnit = (label: string, unit: string) => (unit ? `${label} (${unit})` : label);
const yearText = (w: When): string =>
  w.year === null ? "present" : w.month === null ? String(w.year) : `${w.year}-${String(w.month).padStart(2, "0")}`;

/** Whether both values of a difference are current ones: while one is being worked out again there is none. */
const settled = (f: Figure, row: Row, base: Row): boolean => row[f.half].state === "ok" && base[f.half].state === "ok";

/** A row per scenario: for each column its value and its difference from the base as numbers, then what else the
 * cell says: where on the line, how many stations are removed, which one is the deepest. */
export function scenariosCsv(line: string, when: When, figures: readonly Figure[], rows: readonly Shown[], u: Units) {
  const base = (rows[0] as Shown).row;
  const baseFacts = fromOptions(base.times.data, base.design.data);
  const label = (f: Figure) => (f.sub ? `${f.label}, ${f.sub}` : f.label);
  const head = [
    ...["Line", "Scenario", "Base", "Year", "Timeline", "State"],
    ...figures.flatMap((f) => {
      const what = f.quantity === "grade" ? "difference in size" : "difference";
      return [
        withUnit(label(f), unitName(f, u)),
        withUnit(`${label(f)}, ${what} from ${base.layer}`, unitName(f, u)),
        ...(f.also ? [f.also.label] : []),
        ...(f.place ? [`${label(f)}, chainage`] : []),
      ];
    }),
  ];
  const lines = rows.map(({ row }): Value[] => {
    const facts = fromOptions(row.times.data, row.design.data);
    return [
      ...[line, row.layer, base.layer, yearText(when), when.timeline, stateText(row)],
      ...figures.flatMap((f): Value[] => {
        const v = f.value(facts);
        const d = row === base || !settled(f, row, base) ? null : compare(f, facts, baseFacts, u, base.layer);
        const at = f.place?.(facts) ?? null;
        return [
          v === null ? null : shownNumber(f, v, u),
          d?.value ?? null,
          ...(f.also ? [f.also.of(facts)] : []),
          ...(f.place ? [at === null ? null : fmtCh(at)] : []),
        ];
      }),
    ];
  });
  return file([head, ...lines]);
}

/** A row per station: its depth in each scenario, and the difference from the base. */
export function stationsCsv(line: string, when: When, m: GridModel, rows: readonly Shown[], u: Units): string {
  const base = (rows[0] as Shown).row;
  const facts = new Map(rows.map(({ row }) => [row, fromOptions(row.times.data, row.design.data)]));
  const head = [
    ...["Line", "Station", "Chainage", "Year", "Timeline"],
    ...rows.flatMap(({ row }) => [
      withUnit(`${row.layer}, depth`, u.length),
      ...(row === base ? [] : [withUnit(`${row.layer}, difference from ${base.layer}`, u.length)]),
      `${row.layer}, state`,
    ]),
  ];
  const lines = m.rows.map((r): Value[] => {
    const fig = stationDepth(r.id);
    const at = [...facts.values()].flatMap((f) => f.stations?.filter((s) => s.platform_id === r.id) ?? [])[0];
    return [
      ...[line, r.name, at ? fmtCh(at.c_m) : null, yearText(when), when.timeline],
      ...rows.flatMap(({ row }, i): Value[] => {
        const f = facts.get(row) as NonNullable<ReturnType<typeof facts.get>>;
        const v = fig.value(f);
        const d = settled(fig, row, base) ? compare(fig, f, facts.get(base) as typeof f, u, base.layer) : null;
        const cell = r.cells[i];
        const state = v === null && row.design.state === "ok" ? (cell?.main ?? "") : STATE[row.design.state];
        return [v === null ? null : shownNumber(fig, v, u), ...(row === base ? [] : [d?.value ?? null]), state];
      }),
    ];
  });
  return file([head, ...lines]);
}

/** "Line_6_options_vs_main_2026-12-22.csv", by Ben's calendar. */
export function fileName(line: string, base: string, what: "options" | "stations", day: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  const safe = (s: string) => s.trim().replace(/[^A-Za-z0-9_-]+/g, "_");
  return `${safe(line)}_${what}_vs_${safe(base)}_${day.getFullYear()}-${p(day.getMonth() + 1)}-${p(day.getDate())}.csv`;
}
