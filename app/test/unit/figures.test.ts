// The figures of a line (core/figures.ts): one definition each, used by the options table and by the line sheet's
// summary. The run times are the real Line 6 run (fixtures/run_result_line6.json); the design here is small, so that
// each number can be checked by hand. The table's own fixture (tests/options/fixtures/rows_line6.json) is read in
// options_rows.test.ts.

import { readFileSync } from "node:fs";
import type { SolvedSection, StationFact } from "@cr/engine/contract";
import { describe, expect, it } from "vitest";
import { solveSection } from "../../../engine/src/port/model.ts";
import { inputJson, solvedJson } from "../../../engine/src/port/wire.ts";
import { METRO_LINES } from "../../../engine/test/port/from_golden.ts";
import { integrationInput } from "../../../engine/test/port/integration_input.ts";
import {
  compare,
  FIGURES,
  type Figure,
  figure,
  fromOptions,
  fromSheet,
  issueCounts,
  issueCountsText,
  type LineFacts,
  type OptionsDesign,
  type OptionsTimes,
  stationChange,
  thresholdText,
  valueText,
} from "../../src/core/figures.ts";
import { Units } from "../../src/core/units.ts";
import { issueRows } from "../../src/plugins/line-sheet/linepanel.ts";

const RUN = JSON.parse(readFileSync(new URL("./fixtures/run_result_line6.json", import.meta.url), "utf-8")).meta;
const TIMES: OptionsTimes = {
  contract: "options_times/0",
  year: RUN.year,
  era: RUN.era.name,
  train: RUN.train.name,
  directions: RUN.directions,
  round_trip_s: RUN.round_trip_s,
  curves: RUN.curves.map((c: { c0_m: number; c1_m: number; radius_m: number }) => [c.c0_m, c.c1_m, c.radius_m]),
};
const DESIGN: OptionsDesign = {
  contract: "options_design/0",
  section_id: "SEC6",
  length_m: 29539.6,
  summary: {
    len: { elevated: 0, atgrade: 0, trough: 120, cutcover: 11234.6, shield: 18000, deep: 185, sunk: 0 },
    maxG: -44.96,
    maxGc: 12340.2,
    deepest: { d: 26.04, c: 5120.4 },
    highest: { h: 0, c: 0 },
    sumps: 4,
  },
  stations: [
    { platform_id: "PA", name: "Towne", c_m: 60, depth_m: 8, type: "cutcover", deleted: false },
    { platform_id: "PB", name: "Bond Hill", c_m: 5000, depth_m: 21.37, type: "shield", deleted: false },
    { platform_id: "PC", name: "Gone", c_m: 9000, depth_m: 40, type: null, deleted: true },
    { platform_id: "PD", name: "Viaduct", c_m: 12000, depth_m: -6, type: "elevated", deleted: false },
  ],
  flags: [
    { from: "solve", kind: "grade_over", sev: "error", pending: false, deleted: false, n: 2 },
    { from: "solve", kind: "crossing_short", sev: "warn", pending: false, deleted: false, n: 1 },
    { from: "solve", kind: "crossing_short", sev: "warn", pending: true, deleted: false, n: 3 },
    { from: "solve", kind: "paint_same", sev: "info", pending: false, deleted: false, n: 5 },
    // the whole solve lists this one itself, and a removed station's findings are not listed
    { from: "station", kind: "station_box_past_cc_max", sev: "error", pending: false, deleted: false, n: 4 },
    { from: "station", kind: "platform_curve", sev: "warn", pending: false, deleted: false, n: 2 },
    { from: "station", kind: "platform_curve", sev: "error", pending: false, deleted: true, n: 1 },
  ],
  design: { source: "saved", note: "", reframed: false },
  ground_source: "line_file",
  stations_note: null,
};
const F = fromOptions(TIMES, DESIGN);
const m = new Units("m");
const ft = new Units("ft");
const fig = (id: string): Figure => figure(id) as Figure;
const text = (id: string, u = m, f: LineFacts = F) => valueText(fig(id), f, u)?.text ?? null;
const change = (over: { times?: Partial<OptionsTimes>; design?: Partial<OptionsDesign> }): LineFacts =>
  fromOptions({ ...TIMES, ...over.times }, { ...DESIGN, ...over.design });

describe("each figure's value and text, as the line sheet writes it", () => {
  it.each([
    ["stations", "3, 1 removed", "3, 1 removed"],
    ["trip_fwd", "50:35", "50:35"],
    ["running_fwd", "36:41", "36:41"],
    ["speed_fwd", "34.9 km/h", "21.7 mph"],
    ["grade", "−45.0‰ at 12+340", "−45.0‰ at 12+340"],
    ["curve", "38 m at 4+513", "123 ft at 4+513"],
    ["deepest_station", "21.4 m, Bond Hill", "70.1 ft, Bond Hill"],
    ["mean_depth", "9.8 m", "32.1 ft"],
    ["deepest_rail", "26 m below, 5+120", "85.4 ft below, 5+120"],
    ["len_trough", "0.12 km", "0.12 km"],
    ["len_cutcover", "11.23 km", "11.23 km"],
    ["errors", "2", "2"],
    ["warnings", "3", "3"],
    ["notes", "5", "5"],
    ["pending", "3", "3"],
  ])("%s", (id, inM, inFt) => {
    expect(text(id)).toBe(inM);
    expect(text(id, ft)).toBe(inFt);
  });

  it("gives the place of a figure that has one, for the sheet's cursor", () => {
    expect(fig("grade").place?.(F)).toBeCloseTo(12340.2);
    expect(fig("curve").place?.(F)).toBeCloseTo(4513.4109);
    expect(fig("deepest_station").place?.(F)).toBe(5000);
    expect(fig("trip_fwd").place).toBeUndefined();
  });

  it("has no value where the hub gave none, and says nothing it does not know", () => {
    const none = fromOptions(null, null);
    for (const f of FIGURES) {
      expect(f.value(none), f.id).toBeNull();
      expect(valueText(f, none, m), f.id).toBeNull();
    }
    // the station figures of a line whose station facts are not of the design the sheet draws
    const noted = change({ design: { stations: [], stations_note: "not here for this line" } });
    for (const id of ["stations", "deepest_station", "mean_depth", "errors", "warnings", "notes"])
      expect(fig(id).value(noted), id).toBeNull();
    expect(fig("grade").value(noted)).toBeCloseTo(-44.96);
    expect(fig("pending").value(noted)).toBe(3);
  });

  it("the deepest station above the ground says so", () => {
    const f = change({ design: { stations: [DESIGN.stations[3] as OptionsDesign["stations"][number]] } });
    expect(text("deepest_station", m, f)).toBe("6.0 m above ground, Viaduct");
    expect(fig("mean_depth").value(f)).toBe(0);
  });
});

describe("differences from the base", () => {
  const trip = (s: number) =>
    change({ times: { directions: TIMES.directions.map((d) => (d.dir === 1 ? { ...d, trip_s: d.trip_s + s } : d)) } });
  const diff = (id: string, f: LineFacts, u = m, base = F) => compare(fig(id), f, base, u, "main");

  it("are signed, between the two values as they are shown, with better and worse past the threshold", () => {
    expect(diff("trip_fwd", trip(-41))).toMatchObject({
      text: "-0:41",
      mark: "better",
      words: "41 s shorter than main: better",
    });
    expect(diff("trip_fwd", trip(72))).toMatchObject({
      text: "+1:12",
      mark: "worse",
      words: "1 min 12 s longer than main: worse",
    });
    // 3035.1985 is shown 50:35 and 3035.5985 is shown 50:36: "same" beside two different numbers reads as a mistake,
    // and so does "-0:01" beside two equal ones
    expect(diff("trip_fwd", trip(0.4))).toMatchObject({ text: "+0:01", value: 1, mark: null });
    expect(diff("trip_fwd", trip(-0.6))).toMatchObject({ text: "same", value: 0, mark: null });
    expect(diff("trip_fwd", F)).toMatchObject({ text: "same", mark: null, words: "the same as main" });
  });

  const speed = (d: number) =>
    change({
      times: {
        directions: TIMES.directions.map((x) => (x.dir === 1 ? { ...x, average_kmh: x.average_kmh + d } : x)),
      },
    });
  const curve = (d: number) =>
    change({ times: { curves: TIMES.curves.map(([a, b, r]) => [a, b, r + d] as [number, number, number]) } });
  const grade = (g: number) => change({ design: { summary: { ...DESIGN.summary, maxG: g } } });
  const len = (t: string, d: number) =>
    change({
      design: { summary: { ...DESIGN.summary, len: { ...DESIGN.summary.len, [t]: (DESIGN.summary.len[t] ?? 0) + d } } },
    });
  it.each<[string, LineFacts, LineFacts, "better" | "worse"]>([
    ["trip_fwd", trip(4), trip(5), "worse"],
    ["trip_fwd", trip(-4), trip(-5), "better"],
    ["speed_fwd", speed(0.1), speed(0.2), "better"],
    ["speed_fwd", speed(-0.1), speed(-0.2), "worse"],
    ["curve", curve(4), curve(5), "better"],
    ["curve", curve(-4), curve(-5), "worse"],
    ["grade", grade(-45.4), grade(-45.5), "worse"],
    ["grade", grade(-44.6), grade(-44.5), "better"],
  ])("%s: plain just under its threshold, marked at it, as the numbers shown say", (id, under, over, mark) => {
    expect(diff(id, under)?.mark).toBeNull();
    expect(diff(id, over)?.mark).toBe(mark);
    // the display unit never moves a mark
    expect(diff(id, under, ft)?.mark).toBeNull();
    expect(diff(id, over, ft)?.mark).toBe(mark);
  });

  it("a difference is always the one between the two numbers shown, in m and in ft, and never marked against its words", () => {
    let k = 7;
    const rand = () => {
      k = (k * 48271) % 2147483647;
      return k / 2147483647;
    };
    // two grades are compared by their size
    const num = (t: string | null) => {
      const x = (t ?? "").replace(/^[+−]/, "");
      return x.includes(":") ? x.split(":").reduce((a, y) => a * 60 + Number(y), 0) : Number.parseFloat(x);
    };
    for (let i = 0; i < 300; i++) {
      const a = [trip(rand() * 12), speed(rand()), curve(rand() * 12), grade(-44 - rand() * 2)];
      const b = [trip(rand() * 12), speed(rand()), curve(rand() * 12), grade(-44 - rand() * 2)];
      for (const [n, id] of ["trip_fwd", "speed_fwd", "curve", "grade"].entries())
        for (const u of [m, ft]) {
          const [x, y] = [a[n] as LineFacts, b[n] as LineFacts];
          const d = diff(id, x, u, y);
          const want = num(text(id, u, x)) - num(text(id, u, y));
          expect(d?.value, `${id} ${text(id, u, x)} ${text(id, u, y)}`).toBeCloseTo(want, 6);
          expect(d?.text === "same").toBe(Math.abs(want) < 1e-6);
          if (u === m)
            expect(!!d?.mark, `${id} ${d?.words}`).toBe(Math.abs(want) >= (fig(id).threshold as number) - 1e-6);
        }
    }
  });

  it("compares two grades of opposite sign by their size", () => {
    expect(diff("grade", grade(45.96))).toMatchObject({ text: "+1.0‰", mark: "worse" });
    expect(diff("grade", grade(43.96))).toMatchObject({ text: "-1.0‰", mark: "better" });
    expect(diff("grade", grade(44.96))).toMatchObject({ text: "same", mark: null });
  });

  it("never marks a figure that is neither better nor worse: depths, structures, stations, notes", () => {
    const deeper = change({
      design: {
        summary: { ...DESIGN.summary, deepest: { d: 60, c: 1 } },
        stations: DESIGN.stations.map((s) => ({ ...s, depth_m: (s.depth_m ?? 0) + 30 })),
      },
    });
    expect(diff("deepest_station", deeper)).toMatchObject({
      text: "+30.0 m",
      mark: null,
      words: "30.0 m deeper than main",
    });
    expect(diff("mean_depth", deeper)?.mark).toBeNull();
    expect(diff("deepest_rail", deeper)?.mark).toBeNull();
    expect(diff("len_trough", len("trough", 900))).toMatchObject({ text: "+0.90 km", mark: null });
    for (const f of FIGURES) if (f.better === null) expect(compare(f, deeper, F, m, "main")?.mark ?? null).toBeNull();
    for (const id of ["deepest_station", "mean_depth", "deepest_rail", "stations", "notes", "pending"])
      expect(fig(id).better, id).toBeNull();
  });

  it("shows any change of a count", () => {
    const one = change({
      design: { flags: [...DESIGN.flags, { ...(DESIGN.flags[0] as OptionsDesign["flags"][number]), n: 1 }] },
    });
    expect(diff("errors", one)).toMatchObject({ text: "+1", mark: "worse", words: "1 more than main: worse" });
  });

  it("is written in feet where the figure is", () => {
    expect(diff("curve", curve(10), ft)?.text).toBe("+33 ft");
    expect(diff("speed_fwd", speed(1.609344), ft)?.text).toBe("+1.0 mph");
    expect(diff("speed_fwd", speed(1.609344), m)?.text).toBe("+1.6 km/h");
    expect(diff("trip_fwd", trip(-41), ft)?.text).toBe("-0:41");
  });

  it("is absent when either side has no value", () => {
    expect(diff("trip_fwd", fromOptions(null, DESIGN))).toBeNull();
    expect(diff("trip_fwd", F, m, fromOptions(null, DESIGN))).toBeNull();
  });

  it("says each threshold in the display unit", () => {
    expect(thresholdText(fig("trip_fwd"), m)).toBe("5 s");
    expect(thresholdText(fig("curve"), ft)).toBe("16 ft");
    expect(thresholdText(fig("speed_fwd"), m)).toBe("0.2 km/h");
    expect(thresholdText(fig("errors"), m)).toBeNull();
  });
});

describe("station sets", () => {
  const without = (id: string) =>
    change({ design: { stations: DESIGN.stations.map((s) => (s.platform_id === id ? { ...s, deleted: true } : s)) } });
  it("a removed and an added station are told by platform id, never by name", () => {
    expect(stationChange(F, F, "main")).toBeNull();
    expect(stationChange(without("PB"), F, "main")).toBe("1 fewer station than main");
    expect(stationChange(F, without("PB"), "try")).toBe("1 more station than try");
    const swap = change({
      design: {
        stations: [
          ...DESIGN.stations.filter((s) => s.platform_id !== "PB"),
          { platform_id: "PX", name: "Bond Hill", c_m: 5000, depth_m: 21.37, type: "shield", deleted: false },
        ],
      },
    });
    expect(stationChange(swap, F, "main")).toBe("1 station added and 1 removed against main");
  });
  it("the words of trip, speed and depth differences repeat it", () => {
    const f = without("PB");
    for (const id of ["trip_fwd", "speed_fwd", "deepest_station", "mean_depth"])
      expect(compare(fig(id), f, F, m, "main")?.words, id).toContain("(1 fewer station than main)");
    expect(compare(fig("grade"), f, F, m, "main")?.words).toBe("the same as main");
  });
});

describe("the issue counts", () => {
  it("leave out what the whole solve lists itself, removed stations, and lines not set yet", () => {
    expect(issueCounts(F.flags ?? [], true)).toEqual({ error: 2, warn: 3, note: 5, pending: 3 });
    expect(issueCountsText({ error: 2, warn: 3, note: 5, pending: 3 })).toBe(
      "2 errors · 3 warnings · 5 notes · 3 crossings with lines not set yet",
    );
    expect(issueCountsText({ error: 2, warn: 3, note: 5, pending: 0 })).toBe("2 errors · 3 warnings · 5 notes");
  });

  interface FixtureStation {
    name: string;
    c: number;
    flags: { kind: string; sev: string; rule: string; data: Record<string, unknown> }[];
  }
  const FACTS = JSON.parse(readFileSync(new URL("./fixtures/station_flags.json", import.meta.url), "utf8")) as Record<
    string,
    FixtureStation[]
  >;
  it("equal the rows of the sheet's issue list on every Metro line, with the solve and before it", () => {
    for (const line of METRO_LINES) {
      const inp = integrationInput(line);
      const solved = solvedJson(inp, solveSection(inp)) as unknown as SolvedSection;
      const facts = (FACTS[line] ?? []).map(
        (s, i) =>
          ({
            platform_id: `P${i}`,
            name: s.name,
            deleted: i === 3,
            c_m: s.c,
            flags: s.flags,
          }) as unknown as StationFact,
      );
      for (const sv of [solved, null]) {
        const rows = issueRows(sv, facts, m, (p) => p, sv ? inputJson(inp) : null);
        const want = { error: 0, warn: 0, note: 0, pending: 0 };
        for (const r of rows) want[r.grp === "pending" ? "pending" : r.sev]++;
        expect(issueCounts(fromSheet({ solved: sv, facts, run: null }).flags ?? [], sv !== null), line).toEqual(want);
      }
    }
  });
});

describe("the sheet's own data gives the same figures as the table's", () => {
  it("run, solve and facts read as LineFacts", () => {
    const solved = {
      summary: DESIGN.summary,
      flags: DESIGN.flags
        .filter((f) => f.from === "solve")
        .flatMap((f) => Array.from({ length: f.n }, () => ({ kind: f.kind, sev: f.sev, pending: f.pending }))),
    } as unknown as SolvedSection;
    const facts = DESIGN.stations.map((s, i) => ({
      ...s,
      flags: DESIGN.flags
        .filter((f) => f.from === "station" && f.deleted === s.deleted && (s.deleted || i === 0))
        .flatMap((f) => Array.from({ length: f.n }, () => ({ kind: f.kind, sev: f.sev }))),
    })) as unknown as StationFact[];
    const sheet = fromSheet({ solved, facts, run: RUN });
    for (const f of FIGURES) for (const u of [m, ft]) expect(valueText(f, sheet, u), f.id).toEqual(valueText(f, F, u));
  });
});
