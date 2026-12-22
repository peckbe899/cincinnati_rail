// The rows of the options table (plugins/options/state.ts): one ask when it opens, then only what its events say.
// The answers are the real ones of Line 6 (tests/options/fixtures/rows_line6.json): main, a moved bend point, one
// station less, one equal to main, and one the train cannot climb.

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ApiError } from "../../src/api/client.ts";
import type { HubEvent, JobEvent, ResultEvent, ResultMeta } from "../../src/api/types.ts";
import { FIGURES, fromOptions, valueText } from "../../src/core/figures.ts";
import { Units } from "../../src/core/units.ts";
import {
  DESIGN_JOB,
  formatOpt,
  type OptionsRow,
  type OptionsRows,
  parseOpt,
  Rows,
  type RowsApi,
  sameDesign,
  startingLayers,
  TIMES_JOB,
} from "../../src/plugins/options/state.ts";

const FIX = JSON.parse(
  readFileSync(new URL("../../../tests/options/fixtures/rows_line6.json", import.meta.url), "utf-8"),
) as OptionsRows;
const R = FIX.route_id;
const WHEN = { year: null, month: null, timeline: "canon" as const };
const rowOf = (layer: string): OptionsRow => structuredClone(FIX.rows.find((r) => r.layer === layer) as OptionsRow);

interface Ask {
  layers: string[];
  ask: boolean;
}
function fake(answer: (layer: string, ask: boolean) => OptionsRow = rowOf) {
  const asks: Ask[] = [];
  const gets: string[] = [];
  const released: { layers: string[]; pane: string }[] = [];
  const panes = new Set<string>();
  const lost: string[][] = [];
  const results = new Map<string, unknown>();
  /** Answers wait while it is held. */
  let gate: Promise<void> = Promise.resolve();
  const api: RowsApi = {
    async optionRows(_route, b) {
      asks.push({ layers: b.layers, ask: b.ask });
      panes.add(b.pane);
      const rows = b.layers.map((l) => answer(l, b.ask));
      await gate;
      return { ...FIX, rows };
    },
    async result(key) {
      gets.push(key);
      await gate;
      if (!results.has(key)) throw new Error(`no result ${key}`);
      return { key, status: "ok", meta: results.get(key) } as unknown as ResultMeta;
    },
    async releaseRows(_route, b) {
      released.push({ layers: b.layers, pane: b.pane });
    },
  };
  let changes = 0;
  const rows = new Rows({
    api,
    onChange: () => changes++,
    onLost: (l) => lost.push(l),
    soonMs: 5,
    againMs: 20,
  });
  return {
    rows,
    asks,
    gets,
    released,
    panes,
    lost,
    results,
    changes: () => changes,
    hold() {
      let go: () => void = () => {};
      gate = new Promise((r) => {
        go = r;
      });
      return go;
    },
  };
}
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms));
async function until(pred: () => boolean, ms = 3000): Promise<void> {
  const t0 = Date.now();
  while (!pred()) {
    if (Date.now() - t0 > ms) throw new Error("timed out waiting");
    await tick(2);
  }
}
const result = (layer: string, key: string, over: Partial<ResultEvent> = {}): HubEvent => ({
  type: "result",
  seq: null,
  data: { key, type: DESIGN_JOB, scope: R, view: `${layer}|-|canon`, status: "ok", changed: [], ...over },
});
const job = (layer: string, state: JobEvent["state"], over: Partial<JobEvent> = {}): HubEvent => ({
  type: "job",
  seq: null,
  data: { id: "j", type: DESIGN_JOB, scope: R, view: `${layer}|-|canon`, state, progress: 0, msg: "", ...over },
});
const LAYERS = ["main", "bend-moved", "one-station-less", "same-as-main"];

describe("Rows", () => {
  it("asks once for every row and has every value when all is warm", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, LAYERS);
    expect(f.rows.get("main")?.design.state).toBe("pending");
    await tick();
    expect(f.asks).toEqual([{ layers: LAYERS, ask: true }]);
    expect(f.gets).toEqual([]);
    for (const l of LAYERS) {
      expect(f.rows.get(l)?.times).toMatchObject({ state: "ok" });
      expect(f.rows.get(l)?.design).toMatchObject({ state: "ok" });
    }
    const main = f.rows.get("main");
    const facts = fromOptions(main?.times.data ?? null, main?.design.data ?? null);
    const text = (id: string) => valueText(FIGURES.find((x) => x.id === id) as never, facts, new Units("m"))?.text;
    expect(text("trip_fwd")).toBe("50:35");
    expect(text("curve")).toBe("38 m at 4+513");
    expect(text("stations")).toMatch(/^3\d, \d removed$/);
  });

  it("an event with the key it holds clears the mark and reads nothing; a new key is read once", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, LAYERS);
    await tick();
    const key = f.rows.get("bend-moved")?.design.key as string;
    f.rows.event(job("bend-moved", "queued"));
    expect(f.rows.get("bend-moved")?.design).toMatchObject({ state: "updating", key });
    expect(f.rows.get("bend-moved")?.design.data).not.toBeNull();
    expect(f.rows.get("bend-moved")?.times.state).toBe("ok");
    expect(f.rows.get("main")?.design.state).toBe("ok");
    f.rows.event(result("bend-moved", key));
    await tick();
    expect(f.rows.get("bend-moved")?.design.state).toBe("ok");
    expect(f.gets).toEqual([]);

    const next = { ...(rowOf("main").design.data as object), length_m: 1 };
    f.results.set("k2", next);
    f.rows.event(result("bend-moved", "k2"));
    f.rows.event(result("bend-moved", "k2"));
    // the old value stays until the new one is here
    expect(f.rows.get("bend-moved")?.design.data?.length_m).toBe(FIX.length_m);
    await tick();
    expect(f.gets).toEqual(["k2"]);
    expect(f.rows.get("bend-moved")?.design).toMatchObject({ state: "ok", key: "k2", data: { length_m: 1 } });
    expect(f.rows.get("bend-moved")?.changedAt).toBeInstanceOf(Date);
    expect(f.rows.get("main")?.changedAt).toBeNull();
    expect(f.asks).toHaveLength(1);
  });

  it("a save that may move a row marks it at once, before any work on it starts; a key that stayed clears it", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, LAYERS);
    await tick();
    const key = f.rows.get("bend-moved")?.design.key as string;
    const run = f.rows.get("bend-moved")?.times.key as string;
    f.rows.event(result("bend-moved", key, { status: "stale" }));
    f.rows.event(result("bend-moved", run, { status: "stale", type: TIMES_JOB }));
    expect(f.rows.get("bend-moved")?.design).toMatchObject({ state: "updating", key });
    expect(f.rows.get("bend-moved")?.times).toMatchObject({ state: "updating", key: run });
    expect(f.rows.get("bend-moved")?.design.data).not.toBeNull();
    expect(f.rows.get("main")?.design.state).toBe("ok");
    f.rows.event(result("bend-moved", key));
    expect(f.rows.get("bend-moved")?.design.state).toBe("ok");
    // the run is still in doubt
    expect(f.rows.get("bend-moved")?.times.state).toBe("updating");
    f.rows.event(result("bend-moved", run, { type: TIMES_JOB }));
    expect(f.rows.get("bend-moved")?.times.state).toBe("ok");
    await tick(10);
    expect(f.gets).toEqual([]);
    expect(f.asks).toHaveLength(1);
  });

  it("a value read while a newer save has put it in doubt stays marked", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, ["main"]);
    await tick();
    f.results.set("k1", { ...(rowOf("main").design.data as object), length_m: 1 });
    const go = f.hold();
    f.rows.event(result("main", "k1"));
    f.rows.event(result("main", "k1", { status: "stale" }));
    go();
    await tick();
    expect(f.rows.get("main")?.design).toMatchObject({ state: "updating", key: "k1", data: { length_m: 1 } });
  });

  it("an event for another line, view or job changes nothing", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, LAYERS);
    await tick();
    const n = f.changes();
    f.rows.event(result("main", "x", { scope: "another" }));
    f.rows.event(result("not-shown", "x"));
    f.rows.event(result("main", "x", { view: "main|1985|canon" }));
    f.rows.event(result("main", "x", { type: "railsim.run" }));
    f.rows.event(job("main", "running", { scope: "another" }));
    await tick(10);
    expect(f.changes()).toBe(n);
    expect(f.gets).toEqual([]);
    expect(f.asks).toHaveLength(1);
  });

  it("an answer that is late never puts an older value over a newer one", async () => {
    const f = fake((l) => ({ ...rowOf(l), design: { state: "pending", key: null, error: null, data: null } }));
    const go = f.hold();
    f.rows.open({ routeId: R, when: WHEN }, ["main"]);
    f.results.set("k1", { ...(rowOf("main").design.data as object), length_m: 7 });
    f.rows.event(result("main", "k1"));
    go();
    await tick();
    await tick();
    expect(f.rows.get("main")?.design).toMatchObject({ state: "ok", key: "k1", data: { length_m: 7 } });
  });

  it("two results in a row: the later one stays, whichever read ends first", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, ["main"]);
    await tick();
    f.results.set("k1", { ...(rowOf("main").design.data as object), length_m: 1 });
    f.results.set("k2", { ...(rowOf("main").design.data as object), length_m: 2 });
    const go = f.hold();
    f.rows.event(result("main", "k1"));
    f.rows.event(result("main", "k2"));
    go();
    await tick();
    expect(f.rows.get("main")?.design).toMatchObject({ key: "k2", data: { length_m: 2 } });
  });

  it("a failure is read once, without starting the work again; the design figures stay", async () => {
    const f = fake((l, ask) => (ask ? rowOf(l) : { ...rowOf("too-steep"), layer: l, view: `${l}|-|canon` }));
    f.rows.open({ routeId: R, when: WHEN }, LAYERS);
    await tick();
    f.rows.event(job("bend-moved", "queued", { type: TIMES_JOB }));
    // the hub says it twice: the job failed, and the result is an error
    f.rows.event(job("bend-moved", "failed", { type: TIMES_JOB, error: "x" }));
    f.rows.event(result("bend-moved", "bad", { type: TIMES_JOB, status: "error" }));
    await tick(20);
    expect(f.asks.slice(1)).toEqual([{ layers: ["bend-moved"], ask: false }]);
    expect(f.rows.get("bend-moved")?.times).toMatchObject({
      state: "error",
      error:
        "no run time: the train stalls at 26+227 on 316 per mille toward Beechgrove (it can start on at most 157 there)",
    });
    expect(f.rows.get("bend-moved")?.design.state).toBe("ok");
    expect(f.gets).toEqual([]);
    // Try again asks for the work, for that row alone
    f.rows.retry("bend-moved");
    await tick();
    expect(f.asks.at(-1)).toEqual({ layers: ["bend-moved"], ask: true });
    expect(f.rows.get("bend-moved")?.times.state).toBe("ok");
  });

  it("a run that is worked out again after a failure shows no old value", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, ["too-steep"]);
    await tick();
    expect(f.rows.get("too-steep")?.times.state).toBe("error");
    f.rows.event(job("too-steep", "running", { type: TIMES_JOB }));
    expect(f.rows.get("too-steep")?.times).toMatchObject({ state: "pending", error: null });
  });

  it("adding a row asks for that row alone; taking one away asks nothing and lets it go", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, ["main", "bend-moved"]);
    await tick();
    f.rows.setLayers(["main", "bend-moved", "same-as-main"]);
    await tick();
    expect(f.asks.slice(1)).toEqual([{ layers: ["same-as-main"], ask: true }]);
    f.rows.setLayers(["same-as-main", "main"]);
    await tick();
    expect(f.asks).toHaveLength(2);
    expect(f.rows.get("bend-moved")).toBeNull();
    expect(f.released).toEqual([{ layers: ["bend-moved"], pane: [...f.panes][0] }]);
  });

  it("the stream back after a break asks once, whatever says so, and keeps the values", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, LAYERS);
    await tick();
    f.rows.reload();
    f.rows.event({ type: "resync", seq: null, data: { reason: "epoch", seq: 0 } });
    expect(f.rows.get("main")?.design.data).not.toBeNull();
    await tick(20);
    expect(f.asks).toHaveLength(2);
    expect(f.asks[1]).toEqual({ layers: LAYERS, ask: true });
  });

  it("closed, it lets every row go in one request and hears nothing more", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, ["main", "bend-moved"]);
    await tick();
    f.rows.close();
    expect(f.panes.size).toBe(1);
    expect([...f.panes][0]).not.toBe("");
    expect(f.released).toEqual([{ layers: ["main", "bend-moved"], pane: [...f.panes][0] }]);
    const n = f.changes();
    f.rows.event(result("main", "k9"));
    await tick(10);
    expect(f.changes()).toBe(n);
    expect(f.gets).toEqual([]);
  });

  it("a hub that does not answer leaves a sentence in every cell, never a cell that waits for ever", async () => {
    const f = fake(() => {
      throw new Error("The hub is not answering.");
    });
    f.rows.open({ routeId: R, when: WHEN }, ["main"]);
    await tick();
    expect(f.rows.get("main")?.design).toMatchObject({ state: "error", error: "The hub is not answering." });
  });

  it("when asking again fails, the values are marked as maybe old, it says so, and it tries until the hub answers", async () => {
    let down = false;
    const f = fake((l) => {
      if (down) throw new Error("The hub is not answering.");
      return rowOf(l);
    });
    f.rows.open({ routeId: R, when: WHEN }, ["main", "bend-moved"]);
    await tick();
    expect(f.rows.trouble).toBeNull();
    down = true;
    f.rows.renew();
    await tick();
    for (const l of ["main", "bend-moved"]) {
      expect(f.rows.get(l)?.design).toMatchObject({ state: "updating", key: rowOf(l).design.key });
      expect(f.rows.get(l)?.design.data).not.toBeNull();
    }
    expect(f.rows.trouble).toBe("The hub is not answering.");
    await until(() => f.asks.length >= 4);
    // each wait is longer than the one before
    expect(f.asks.every((a) => a.layers.length === 2 && a.ask)).toBe(true);
    down = false;
    await until(() => f.rows.trouble === null);
    expect(f.rows.get("main")?.design.state).toBe("ok");
    const n = f.asks.length;
    await tick(150);
    expect(f.asks).toHaveLength(n);
    f.rows.close();
  });

  it("a closed table does not go on trying", async () => {
    const f = fake(() => {
      throw new Error("The hub is not answering.");
    });
    f.rows.open({ routeId: R, when: WHEN }, ["main"]);
    await tick();
    f.rows.close();
    const n = f.asks.length;
    await tick(60);
    expect(f.asks).toHaveLength(n);
    expect(f.rows.trouble).toBeNull();
  });

  it("a layer the hub no longer has is let out, and the others are kept fresh", async () => {
    let gone = "";
    const f = fake((l) => {
      if (l === gone)
        throw new ApiError({
          status: 422,
          detail: "a layer the hub does not have",
          errors: [{ path: "/layers/1", message: "no layer 'bend-moved'" }],
        });
      return rowOf(l);
    });
    f.rows.open({ routeId: R, when: WHEN }, ["main", "bend-moved", "one-station-less"]);
    await tick();
    gone = "bend-moved";
    f.rows.renew();
    await until(() => f.asks.length === 3);
    await tick();
    expect(f.asks[2]).toEqual({ layers: ["main", "one-station-less"], ask: true });
    expect(f.lost).toEqual([["bend-moved"]]);
    expect(f.rows.get("bend-moved")).toBeNull();
    expect(f.rows.get("main")?.design.state).toBe("ok");
    expect(f.rows.trouble).toBeNull();
  });

  it("knows the row that is the base's equal by its keys", async () => {
    const f = fake();
    f.rows.open({ routeId: R, when: WHEN }, [...LAYERS, "too-steep"]);
    await tick();
    const g = (l: string) => f.rows.get(l) as NonNullable<ReturnType<Rows["get"]>>;
    expect(sameDesign(g("same-as-main"), g("main"))).toBe(true);
    expect(sameDesign(g("bend-moved"), g("main"))).toBe(false);
    expect(sameDesign(g("too-steep"), g("main"))).toBe(false);
  });
});

describe("the table in the URL (opt)", () => {
  it("reads and writes a line, a base and the scenarios", () => {
    const o = { section: "01K", base: "main", layers: ["try-a", "proposal:x"] };
    expect(formatOpt(o)).toBe("01K,main,try-a,proposal:x");
    expect(parseOpt("01K,main,try-a,proposal:x")).toEqual(o);
  });
  it("a line alone leaves the scenarios to the table; nonsense and repeats are dropped", () => {
    expect(parseOpt("01K")).toEqual({ section: "01K", base: "main", layers: null });
    expect(parseOpt("01K,main")).toEqual({ section: "01K", base: "main", layers: [] });
    expect(parseOpt("01K,main,main,a,a,B AD")).toEqual({ section: "01K", base: "main", layers: ["a"] });
    expect(parseOpt("")).toBeNull();
    expect(parseOpt(undefined)).toBeNull();
  });
  it("never holds more than 12 rows", () => {
    const many = Array.from({ length: 20 }, (_, i) => `s${i}`);
    expect(parseOpt(`01K,main,${many.join(",")}`)?.layers).toHaveLength(11);
  });
});

describe("the scenarios a first opening shows", () => {
  const lay = (slug: string, created: string, state = "open", tier = "scenario") => ({ slug, tier, state, created });
  it("every open one, newest first, up to 8, with the one on the sheet always among them", () => {
    const all = [
      lay("main", "2026-01-01", "open", "main"),
      lay("import:profiles", "2026-01-01", "open", "import"),
      ...Array.from({ length: 10 }, (_, i) => lay(`s${i}`, `2026-02-${10 + i}`)),
      lay("old", "2026-12-01", "archived"),
    ];
    expect(startingLayers(all, "main", "main")).toEqual(["s9", "s8", "s7", "s6", "s5", "s4", "s3", "s2"]);
    expect(startingLayers(all, "main", "s0")).toEqual(["s9", "s8", "s7", "s6", "s5", "s4", "s3", "s0"]);
    expect(startingLayers(all.slice(0, 2), "main", "main")).toEqual([]);
  });
});
