// @vitest-environment happy-dom
// @vitest-environment-options {"url": "http://hub.test/w/design"}
// What the options table needs of the line sheet: its line summary shows every figure the table does (I2.1b, 2.3),
// the Options button opens the table on the sheet's line, and the whole solve's input is read again when the hub's
// own solve has landed and a crossing line's rail was missing from it.

import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import type { SolvedSection, StationFact } from "@cr/engine/contract";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { Api } from "../../src/api/client.ts";
import type { EventFeed, FeedMessage } from "../../src/api/events.ts";
import { figure, fromSheet, valueText } from "../../src/core/figures.ts";
import { AppHost } from "../../src/core/host.ts";
import { discover } from "../../src/core/registry.ts";
import { createAppStore } from "../../src/core/store.ts";
import { Units } from "../../src/core/units.ts";
import { parseUrl } from "../../src/core/url.ts";
import { createEngine } from "../../src/engine/client.ts";
import { buildLinePanel, type LineCtx } from "../../src/plugins/line-sheet/linepanel.ts";
import { mountSheet } from "../../src/plugins/line-sheet/pane.ts";
import { BASE, FakeHub } from "./fake_hub.ts";

/** The whole solve's worker (the pane makes it itself, with no options): what it was sent, and how long that takes. */
const worker = vi.hoisted(() => ({ on: false, sent: [] as { neighbours: object }[], solves: [] as number[], ms: 0 }));
vi.mock("../../src/engine/client.ts", async (original) => {
  const real = await original<typeof import("../../src/engine/client.ts")>();
  return {
    ...real,
    createEngine: (o?: Parameters<typeof real.createEngine>[0]) =>
      o || !worker.on
        ? real.createEngine(o)
        : {
            stash: async (_key: string, x: { neighbours: object }) => {
              await new Promise((ok) => setTimeout(ok, worker.ms));
              worker.sent.push(x);
            },
            solve: async () => {
              worker.solves.push(Object.keys(worker.sent.at(-1)?.neighbours ?? {}).length);
              return { result: solved, ms: 0 };
            },
            dispose: () => {},
          },
  };
});

const RUN = JSON.parse(readFileSync(new NodeURL("./fixtures/run_result_line6.json", import.meta.url), "utf-8"));
const solved = {
  stations: [],
  flags: [],
  over: [],
  summary: {
    len: { elevated: 0, atgrade: 0, trough: 0, cutcover: 11000, shield: 18539.6, deep: 0, sunk: 0 },
    maxG: -44.96,
    maxGc: 12340.2,
    deepest: { d: 26.04, c: 5120.4 },
    highest: { h: 0, c: 0 },
    sumps: 4,
  },
} as unknown as SolvedSection;
const facts = [
  { platform_id: "PA", name: "Towne", c_m: 60, depth_m: 8, type: "cutcover", deleted: false, flags: [] },
  { platform_id: "PB", name: "Bond Hill", c_m: 5000, depth_m: 21.4, type: "shield", deleted: false, flags: [] },
] as unknown as StationFact[];

describe("the line summary", () => {
  const ctx = (over: Partial<LineCtx>): LineCtx => ({
    units: new Units("m"),
    line: "Line 6",
    length: 29539.6,
    liveStations: 2,
    removed: 0,
    solved,
    ssi: null,
    facts,
    name: (p) => p,
    ready: false,
    canEdit: true,
    busy: null,
    paints: null,
    check: null,
    checkNote: null,
    act: new Proxy({}, { get: () => () => undefined }) as never,
    ...over,
  });
  const summary = (c: LineCtx) => {
    const dl = buildLinePanel(c).querySelector("[data-testid=line-summary]") as HTMLElement;
    return new Map([...dl.querySelectorAll("dt")].map((dt) => [dt.textContent, dt.nextElementSibling?.textContent]));
  };
  it("shows the tightest curve, the deepest station and the mean depth, as the table writes them", () => {
    for (const u of [new Units("m"), new Units("ft")]) {
      const s = summary(ctx({ units: u, run: RUN.meta }));
      const f = fromSheet({ solved, facts, run: RUN.meta });
      const want = (id: string) => valueText(figure(id) as never, f, u)?.text;
      expect(s.get("Tightest curvefitted to the drawn line")).toBe(want("curve"));
      expect(s.get("Deepest station")).toBe(want("deepest_station"));
      expect(s.get("Mean station depth")).toBe(want("mean_depth"));
      expect(s.get("Steepest grade")).toBe(want("grade"));
    }
    expect(summary(ctx({ run: RUN.meta })).get("Deepest station")).toBe("21.4 m, Bond Hill");
  });
  it("says the curve is being worked out while the run is, and leaves it out on a line with no run", () => {
    const k = "Tightest curvefitted to the drawn line";
    expect(summary(ctx({ run: null, runWaits: true })).get(k)).toBe("working out");
    expect(summary(ctx({ run: null })).has(k)).toBe(false);
  });
});

describe("the mounted sheet", () => {
  const hub = new FakeHub();
  let reads = 0;
  /** The rails the hub has, and what holds its answer to a read back: the answer is made when the read comes. */
  let rails: string[] = [];
  let held: Promise<void> | null = null;
  const resized: (() => void)[] = [];
  /** A solve input with two crossings: a line that has a rail, and one whose rail comes with the second read. */
  const wire = (rails: string[]) => ({
    contract: "section_solve_input/0",
    section_id: "SEC6",
    platforms: [],
    crossings: [
      { c: 100, other: "SEC3", wid: "W3", oc: 5, kind: "metro", with: "Line 3" },
      { c: 200, other: "SEC10", wid: "W10", oc: 5, kind: "metro", with: "Line 10" },
      // a crossing with something that is no line has no rail to wait for
      { c: 300, other: null, wid: "road", oc: 0, kind: "road", with: "a road" },
    ],
    neighbours: Object.fromEntries(rails.map((w) => [w, {}])),
  });
  const server = setupServer(
    ...hub.handlers(),
    http.get(`${BASE}/x/profiles/sections/:id/input`, () =>
      HttpResponse.json({
        contract: "section_input/0",
        section_id: "SEC6",
        length_m: 29539.6,
        chainage_basis: "grid:26916",
        scale: 1,
        step_m: 2,
        params: { platform_m: 120, vc_radius_m: 1500, vc_min_len_m: 30 },
        stations: [],
        pvi: [{ c_m: 5000, z_m: 160 }],
      }),
    ),
    http.get(`${BASE}/x/profiles/sections/:id/stations`, () => HttpResponse.json({}, { status: 404 })),
    http.get(`${BASE}/x/profiles/sections/:id/solve`, async () => {
      reads++;
      const answer = wire(rails);
      await held;
      return HttpResponse.json(answer);
    }),
    http.get(`${BASE}/results`, () => HttpResponse.json({ key: null })),
    http.get(`${BASE}/k/:kind`, () => HttpResponse.json({ items: [], next: null })),
    http.post(`${BASE}/compute`, () => HttpResponse.json({ key: "k1", state: "queued", job: "j1" })),
    http.post(`${BASE}/live/focus`, () => HttpResponse.json({})),
  );
  beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
  afterAll(async () => {
    await new Promise((r) => setTimeout(r, 300));
    server.close();
  });

  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
  const until = async (pred: () => boolean) => {
    const t0 = Date.now();
    while (!pred()) {
      if (Date.now() - t0 > 3000) throw new Error("timed out waiting");
      await wait(5);
    }
  };
  /** The sheet on Line 6 in main, and a way to say that a job of the hub's has landed. */
  async function open() {
    reads = 0;
    hub.seed({ kind: "section", id: "SEC6", data: { system: "metro", route: "R6", length_m: 29539.6, step_m: 2 } });
    hub.seed({ kind: "profile", id: "PR6", data: { section: "SEC6", pvi: [[5000, 160]] } });
    const subs = new Set<(m: FeedMessage) => void>();
    const events: EventFeed = {
      shared: false,
      subscribe: (fn) => {
        subs.add(fn);
        return () => subs.delete(fn);
      },
      status: () => ({ type: "status", state: "open", reconnected: false, epoch: "e", seq: 0, engine_build: null }),
      reconnect: () => {},
      close: () => {},
    };
    const host = new AppHost({
      registry: discover(),
      api: new Api({ base: BASE, clientId: "tab-sheet" }),
      store: createAppStore(parseUrl("/w/design?layer=main&sel=profile:PR6")),
      events,
      engine: createEngine({
        makeWorker: () => null,
        inline: async () => ({
          hello: async () => ({ engine_version: "0", methods: ["vertical.rail@1"], contracts: {} }),
          solve: async () => ({ result: { rail_m: [], grade_permille: [], grid: { c0: 0, step_m: 2, n: 0 } }, ms: 0 }),
        }),
      }),
    });
    const ran: unknown[][] = [];
    host.runCommand = async (...a) => void ran.push(a);
    const el = document.createElement("div");
    document.body.append(el);
    const mounted = await mountSheet(el, {
      host,
      params: {},
      state: undefined,
      setTitle: () => {},
      onResize: (fn) => {
        resized.push(fn);
        return { dispose: () => {} };
      },
    });
    const land = (type: string, scope: string, view = "main|-|canon", status = "ok") => {
      const data = { key: `k${reads}`, type, scope, view, status, changed: [] };
      for (const fn of subs) fn({ type: "event", event: { type: "result", seq: null, data } } as FeedMessage);
    };
    const close = () => {
      mounted.dispose();
      host.dispose();
      el.remove();
    };
    return { el, host, ran, land, close };
  }
  const STRUCTURE = "profiles.solve_structure";
  const RAIL = "profiles.neighbour";

  it("has an Options button for its line, and reads the solve input again only while a rail is missing", async () => {
    rails = ["W3"];
    const { el, ran, land, close } = await open();
    try {
      const btn = () => el.querySelector("[data-testid=sheet-options]") as HTMLButtonElement;
      await until(() => reads === 1 && !btn().disabled);
      btn().click();
      expect(ran).toEqual([["options.open", "SEC6"]]);
      await wait(50);
      rails = ["W3", "W10"];
      land(STRUCTURE, "SEC9");
      land(STRUCTURE, "SEC6", "try|-|canon");
      land(STRUCTURE, "SEC6", "main|-|canon", "error");
      await wait(200);
      expect(reads).toBe(1);
      land(STRUCTURE, "SEC6");
      await until(() => reads === 2);
      await wait(50);
      // every rail is here now: another solve of the hub's is not a reason to read
      land(STRUCTURE, "SEC6");
      land(RAIL, "SEC10");
      await wait(200);
      expect(reads).toBe(2);
    } finally {
      close();
    }
  });

  it("the rail of a crossing line lands by itself: one read for it, none for a line that does not cross", async () => {
    rails = ["W3"];
    const { land, close } = await open();
    try {
      await until(() => reads === 1);
      await wait(50);
      rails = ["W3", "W10"];
      land(RAIL, "SEC77");
      land(RAIL, "SEC3");
      land(RAIL, "SEC10", "try|-|canon");
      await wait(200);
      expect(reads).toBe(1);
      land(RAIL, "SEC10");
      land(RAIL, "SEC10");
      await until(() => reads === 2);
      await wait(200);
      expect(reads).toBe(2);
    } finally {
      close();
    }
  });

  it("a rail that lands while the input is being read is not lost: the input is read once more", async () => {
    rails = ["W3"];
    let go = () => {};
    held = new Promise((r) => {
      go = r;
    });
    const { land, close } = await open();
    try {
      await until(() => reads === 1);
      // the answer on its way was made without the rail
      rails = ["W3", "W10"];
      land(RAIL, "SEC10");
      land(STRUCTURE, "SEC6");
      await wait(200);
      expect(reads).toBe(1);
      held = null;
      go();
      await until(() => reads === 2);
      await wait(200);
      expect(reads).toBe(2);
    } finally {
      close();
    }
  });

  it("an input that comes while the last one is on its way to the worker is sent too, and solved on", async () => {
    rails = ["W3"];
    Object.assign(worker, { on: true, ms: 400, sent: [], solves: [] });
    const { land, close } = await open();
    try {
      await until(() => reads === 1);
      await wait(350); // the first input is on its way now
      expect(worker.sent).toHaveLength(0);
      rails = ["W3", "W10"];
      land(RAIL, "SEC10");
      await until(() => reads === 2);
      await until(() => worker.solves.at(-1) === 2);
      expect(worker.sent).toHaveLength(2);
      await wait(600);
      // on the newest one, and then no more
      expect(worker.solves).toEqual([1, 2]);
    } finally {
      close();
      worker.on = false;
    }
  });

  it("folds its tables away when the pane is short, so the plot keeps the room, until Ben asks for them", async () => {
    sessionStorage.clear();
    const { el, close } = await open();
    try {
      const root = el.querySelector(".sheet") as HTMLElement;
      const btn = el.querySelector("[data-testid=sheet-tables]") as HTMLButtonElement;
      const tall = (h: number) => {
        Object.defineProperty(root, "clientHeight", { configurable: true, value: h });
        resized.forEach((fn) => {
          fn();
        });
        return btn.getAttribute("aria-pressed");
      };
      expect(tall(900)).toBe("true");
      // the options table opened under it
      expect(tall(560)).toBe("false");
      btn.click();
      expect(btn.getAttribute("aria-pressed")).toBe("true");
      // each height keeps its own choice
      expect(tall(900)).toBe("true");
      expect(tall(560)).toBe("true");
      btn.click();
      expect(tall(900)).toBe("true");
    } finally {
      close();
      sessionStorage.clear();
    }
  });
});
