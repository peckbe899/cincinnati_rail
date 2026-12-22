// @vitest-environment happy-dom
// @vitest-environment-options {"url": "http://hub.test/w/design"}
// The options pane mounted on a host over the fake hub: what it asks and when, the URL's opt, the base, adding and
// removing scenarios, drafts, opening a scenario on the sheet, and the two ways in (the sheet's button, Ctrl+K).

import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { Api } from "../../src/api/client.ts";
import type { EventFeed, FeedMessage } from "../../src/api/events.ts";
import { AppHost } from "../../src/core/host.ts";
import type { MountedPane, PaneContext } from "../../src/core/plugin.ts";
import { discover } from "../../src/core/registry.ts";
import { createAppStore, urlState } from "../../src/core/store.ts";
import { formatUrl, parseUrl } from "../../src/core/url.ts";
import { createEngine } from "../../src/engine/client.ts";
import { mountOptions } from "../../src/plugins/options/pane.ts";
import type { OptionsRow, OptionsRows } from "../../src/plugins/options/state.ts";
import { MAXIMISE_REQUEST, MAXIMISED_EVENT } from "../../src/shell/maximise.ts";
import { BASE, FakeHub } from "./fake_hub.ts";

const FIX = JSON.parse(
  readFileSync(new NodeURL("../../../tests/options/fixtures/rows_line6.json", import.meta.url), "utf-8"),
) as OptionsRows;
const SEC = FIX.section_id;
const ROUTE = FIX.route_id;
const rowOf = (layer: string, as = layer): OptionsRow => ({
  ...structuredClone(FIX.rows.find((r) => r.layer === as) ?? (FIX.rows[0] as OptionsRow)),
  layer,
  view: `${layer}|-|canon`,
});

const hub = new FakeHub();
interface Body {
  layers: string[];
  ask: boolean;
  watch_s: number;
  year: number | null;
}
const posts: { route: string; body: Body }[] = [];
const gets: string[] = [];
const released: { layers: string[]; pane: string; year: number | null }[] = [];
let down = false;
let lost = "";
const results = new Map<string, unknown>();
let layers: Record<string, unknown>[] = [];
const LAYERS = [
  { slug: "main", tier: "main", state: "open", created: "2026-01-01" },
  { slug: "import:profiles", tier: "import", state: "open", created: "2026-01-02" },
  { slug: "bend-moved", tier: "scenario", parent: "main", state: "open", created: "2026-12-01" },
  { slug: "one-station-less", tier: "scenario", parent: "main", state: "open", created: "2026-12-02" },
  { slug: "older", tier: "scenario", parent: "main", state: "archived", created: "2026-11-02" },
];
const server = setupServer(
  ...hub.handlers(),
  http.get(`${BASE}/layers`, () => HttpResponse.json(layers)),
  http.post(`${BASE}/layers`, async ({ request }) => {
    const b = (await request.json()) as Record<string, unknown>;
    layers = [...layers, { ...b, state: "open", created: "2026-12-22" }];
    return HttpResponse.json(b);
  }),
  http.get(`${BASE}/k/:kind`, ({ params, request }) => {
    // as the hub: records with no dates are not listed at a year
    if (new URL(request.url).searchParams.has("year")) return HttpResponse.json({ items: [], next: null });
    const items = [...hub.recs.values()].filter((r) => r.kind === params.kind && r.layer === "main");
    return HttpResponse.json({ items, next: null });
  }),
  http.post(`${BASE}/x/options/routes/:id/rows`, async ({ request, params }) => {
    const body = (await request.json()) as Body;
    posts.push({ route: String(params.id), body });
    if (down) return HttpResponse.error();
    const at = body.layers.indexOf(lost);
    if (at >= 0)
      return HttpResponse.json(
        { status: 422, detail: "unknown layer", errors: [{ path: `/layers/${at}`, message: "no such layer" }] },
        { status: 422 },
      );
    return HttpResponse.json({ ...FIX, route_id: params.id, rows: body.layers.map((l) => rowOf(l)) });
  }),
  http.get(`${BASE}/results/:key`, ({ params }) => {
    gets.push(String(params.key));
    return HttpResponse.json({ key: params.key, status: "ok", meta: results.get(String(params.key)) });
  }),
  http.post(`${BASE}/x/options/routes/:id/release`, async ({ request }) => {
    released.push((await request.json()) as (typeof released)[number]);
    return new HttpResponse(null, { status: 204 });
  }),
);
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterAll(async () => {
  await new Promise((r) => setTimeout(r, 100));
  server.close();
});

const subs = new Set<(m: FeedMessage) => void>();
let stream: "open" | "closed" = "open";
const feed = (): EventFeed => ({
  shared: false,
  subscribe: (fn) => {
    subs.add(fn);
    return () => subs.delete(fn);
  },
  status: () => ({ type: "status", state: stream, reconnected: false, epoch: "e", seq: 0, engine_build: null }),
  reconnect: () => {},
  close: () => {},
});
const send = (m: FeedMessage) => {
  for (const fn of [...subs]) fn(m);
};

let host: AppHost;
let el: HTMLElement;
let mounted: MountedPane | null = null;
const opened: string[] = [];
const toasts: string[] = [];
const ctx = (state?: unknown): PaneContext => ({
  host,
  params: {},
  state,
  setTitle: () => {},
  onResize: () => ({ dispose: () => {} }),
});
async function until(pred: () => boolean, ms = 3000): Promise<void> {
  const t0 = Date.now();
  while (!pred()) {
    if (Date.now() - t0 > ms) throw new Error("timed out waiting");
    await new Promise((r) => setTimeout(r, 5));
  }
}
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms));
const q = (s: string) => el.querySelector(s) as HTMLElement;
const by = (id: string) => q(`[data-testid="${id}"]`);
const rowIds = () => [...el.querySelectorAll<HTMLElement>("tr[data-row]")].map((r) => r.dataset.row);
const cell = (r: string, c: string) => q(`tr[data-row="${r}"] td[data-col="${c}"]`);
/** Every cell has its value. */
const filled = () => until(() => !!q("td[data-col]") && !q("td.waiting"));
const pick = (s: HTMLElement, value: string) => {
  (s as HTMLSelectElement).value = value;
  s.dispatchEvent(new Event("change", { bubbles: true }));
};

async function mount(url: string, state?: unknown): Promise<void> {
  host = new AppHost({
    registry: discover(),
    api: new Api({ base: BASE, clientId: "tab-options" }),
    store: createAppStore(parseUrl(url)),
    events: feed(),
    engine: createEngine({ makeWorker: () => null }),
  });
  host.ui.on((m) => {
    if (m.type === "open") opened.push(m.pane);
    if (m.type === "toast") toasts.push(m.toast.text);
  });
  el = document.createElement("div");
  el.dataset.pane = "options";
  document.body.append(el);
  mounted = await mountOptions(el, ctx(state));
}
beforeEach(() => {
  layers = LAYERS;
  localStorage.clear();
  hub.recs.clear();
  hub.seed({ kind: "section", id: SEC, data: { route: ROUTE, name: "Line 6", system: "metro", length_m: 29539.6 } });
  hub.seed({ kind: "section", id: "SEC2", data: { route: "R2", name: "Line 2", system: "metro", length_m: 20000 } });
  hub.seed({ kind: "section", id: "RR", data: { route: "RR1", name: "Oasis", system: "regional", length_m: 9 } });
});
afterEach(async () => {
  mounted?.dispose();
  mounted = null;
  await tick(20);
  host?.dispose();
  subs.clear();
  document.body.replaceChildren();
  for (const a of [posts, gets, released, opened, toasts]) a.length = 0;
  down = false;
  stream = "open";
  lost = "";
  vi.restoreAllMocks();
});

describe("the options pane", () => {
  it("opens on the line of the sheet with every open scenario, newest first, in one ask; the URL says so", async () => {
    await mount(`/w/design?sel=section:${SEC}`);
    await until(() => rowIds().length === 3);
    expect(rowIds()).toEqual(["main", "one-station-less", "bend-moved"]);
    await until(() => cell("main", "trip_fwd")?.textContent === "50:35");
    expect(posts).toEqual([
      { route: ROUTE, body: expect.objectContaining({ layers: rowIds(), ask: true, watch_s: 600, year: null }) },
    ]);
    expect(gets).toEqual([]);
    expect(host.store.getState().extra.opt).toBe(`${SEC},main,one-station-less,bend-moved`);
    expect(parseUrl(formatUrl(urlState(host.store.getState()))).extra?.opt).toBe(host.store.getState().extra.opt);
    // the Metro lines only, by number
    expect([...by("options-line").querySelectorAll("option")].map((o) => o.textContent)).toEqual([
      "Line 2 · 20.0 km",
      "Line 6 · 29.5 km",
    ]);
    // short, so the bar keeps to one line; the train the times are for is said under the table
    expect(by("options-context").textContent).toBe("present · canon");
    expect(by("options-below").textContent).toContain("CMCC Type 2005");
  });

  it("another base makes no request, and main becomes a row", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved,one-station-less`);
    await until(() => !!cell("one-station-less", "trip_fwd")?.querySelector(".better"));
    pick(by("options-base"), "one-station-less");
    await until(() => rowIds()[0] === "one-station-less");
    expect(rowIds()).toEqual(["one-station-less", "main", "bend-moved"]);
    expect(cell("main", "trip_fwd").querySelector(".worse")?.textContent).toMatch(/^\+/);
    await tick(20);
    expect(posts).toHaveLength(1);
    expect(host.store.getState().extra.opt).toBe(`${SEC},one-station-less,main,bend-moved`);
  });

  it("a scenario taken out asks nothing; one put back asks for itself alone; archived ones are apart", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved,one-station-less`);
    await filled();
    q('tr[data-row="bend-moved"] .opt-remove').click();
    await until(() => rowIds().length === 2);
    expect(posts).toHaveLength(1);
    expect(by("options-more").textContent).toBe("1 more open scenario");
    const add = by("options-add");
    expect([...add.querySelectorAll("optgroup")].map((g) => [g.label, g.textContent])).toEqual([
      ["Open", "bend-moved"],
      ["Archived", "older"],
    ]);
    pick(add, "bend-moved");
    await until(() => rowIds().length === 3);
    await until(() => posts.length === 2);
    expect(posts[1]?.body.layers).toEqual(["bend-moved"]);
    expect((add as HTMLSelectElement).value).toBe("");
  });

  it("a layer the hub does not have is said and left out", async () => {
    await mount(`/w/design?opt=${SEC},main,gone,bend-moved`);
    await until(() => rowIds().length === 2);
    expect(toasts.join()).toContain("gone");
    expect(host.store.getState().extra.opt).toBe(`${SEC},main,bend-moved`);
  });

  it("follows the URL when it changes under it (Back, a link), and the year of the top bar", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await until(() => rowIds().length === 2);
    host.store.getState().update({ extra: { opt: `${SEC},main,one-station-less` } });
    await until(() => rowIds()[1] === "one-station-less");
    expect(posts.at(-1)?.body.layers).toEqual(["one-station-less"]);
    host.store.getState().update({ year: 1985 });
    await until(() => posts.at(-1)?.body.year === 1985);
    expect(posts.at(-1)?.body.layers).toEqual(["main", "one-station-less"]);
    // the hub's own Layer choice does not change the table
    const n = posts.length;
    host.store.getState().update({ layer: "bend-moved" });
    await tick(30);
    expect(posts).toHaveLength(n);
  });

  it("no scenario yet: the base, what a scenario is, and New scenario, which adds a row and leaves the sheet", async () => {
    layers = LAYERS.slice(0, 2);
    await mount(`/w/design?sel=section:${SEC}`);
    await until(() => !!by("options-empty") && !by("options-empty").hidden);
    expect(rowIds()).toEqual(["main"]);
    expect(by("options-empty").textContent).toContain(
      "No other scenario to compare with yet. A scenario is a copy of the design to try things in; main stays as it is.",
    );
    window.prompt = () => "try-one";
    (by("options-empty").querySelector("button") as HTMLElement).click();
    await until(() => rowIds().length === 2);
    expect(rowIds()).toEqual(["main", "try-one"]);
    expect(by("options-empty").hidden).toBe(true);
    expect(host.store.getState().layer).toBe("main");
    await until(() => posts.length === 2);
    expect(posts[1]?.body.layers).toEqual(["try-one"]);
    // where to go from here: the new row's name has the focus, and a line says how to change it
    const name = () => q('tr[data-row="try-one"] .opt-open');
    await until(() => document.activeElement === name());
    expect(by("options-hint").textContent).toBe("Click try-one to open it on the line sheet and change it there.");
    name().click();
    await until(() => by("options-hint").textContent === "");
  });

  it("a click opens the scenario on the sheet in one step, at the place clicked; the sheet is opened if it is away", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved&sel=section:SEC2`);
    await filled();
    const seen: string[] = [];
    host.store.subscribe((s) => seen.push(`${s.layer} ${JSON.stringify(s.sel)} ${s.c}`));
    (cell("bend-moved", "curve").querySelector(".opt-place") as HTMLElement).click();
    expect(seen).toEqual([`bend-moved {"kind":"section","id":"${SEC}"} 4513.4`]);
    expect(host.store.lastNav).toBe("push");
    expect(opened).toEqual(["line-sheet"]);
    await until(() => q('tr[data-row="bend-moved"]').getAttribute("aria-current") === "true");
    expect(q('tr[data-row="bend-moved"]').textContent).toContain("on the sheet");
    // the sheet is there now: opening another row leaves the focus in the table
    document.body.append(Object.assign(document.createElement("div"), { id: "s" }));
    (document.getElementById("s") as HTMLElement).dataset.pane = "line-sheet";
    cell("main", "trip_fwd").click();
    expect(opened).toEqual(["line-sheet"]);
    expect(host.store.getState()).toMatchObject({ layer: "main", sel: { kind: "section", id: SEC } });
  });

  it("a draft marks the row of its scenario, changes no value and asks nothing", async () => {
    const prof = hub.seed({ kind: "profile", id: "PR6", data: { section: SEC, pvi: [[1, 2]] } });
    await mount(`/w/design?opt=${SEC},main,bend-moved,one-station-less`);
    await filled();
    const before = cell("bend-moved", "trip_fwd").textContent;
    const view = { layer: "bend-moved", year: null, month: null, timeline: "canon" as const };
    host.drafts.edit(prof, view, [{ op: "replace", path: "/data/pvi/0/1", value: 9 }]);
    await until(() => !!q('tr[data-row="bend-moved"]').textContent?.includes("unsaved edits, not counted here"));
    expect(q('tr[data-row="main"]').textContent).not.toContain("unsaved");
    expect(cell("bend-moved", "trip_fwd").textContent).toBe(before);
    expect(posts).toHaveLength(1);
    host.drafts.drop(host.drafts.key("profile", "PR6", view));
    await until(() => !q('tr[data-row="bend-moved"]').textContent?.includes("unsaved edits"));
    // another line's draft is not this table's
    const other = hub.seed({ kind: "profile", id: "PR2", data: { section: "SEC2", pvi: [[1, 2]] } });
    host.drafts.edit(other, view, [{ op: "replace", path: "/data/pvi/0/1", value: 9 }]);
    await tick(20);
    expect(q('tr[data-row="bend-moved"]').textContent).not.toContain("unsaved edits");
  });

  it("the base changes by itself: one read, every difference follows, and a line says when", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    const next = structuredClone(rowOf("main").times.data);
    if (next?.directions[0]) next.directions[0].trip_s += 600;
    results.set("new1", next);
    const data = { key: "new1", type: "options.times", scope: ROUTE, view: "main|-|canon", status: "ok", changed: [] };
    send({ type: "event", event: { type: "result", seq: null, data } } as unknown as FeedMessage);
    await until(
      () => cell("main", "trip_fwd").textContent === "60:35" || cell("main", "trip_fwd").textContent === "1:00:35",
    );
    expect(cell("bend-moved", "trip_fwd").querySelector(".better")).not.toBeNull();
    expect(gets).toEqual(["new1"]);
    expect(by("options-note").textContent).toMatch(/^main changed at \d\d:\d\d; differences updated\.$/);
    expect(posts).toHaveLength(1);
  });

  it("a save to main: no difference from it is shown until it is settled, and a scenario that stayed asks nothing", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved,one-station-less`);
    await filled();
    const result = (layer: string, h: "times" | "design", status: string, key = rowOf(layer)[h].key) =>
      send({
        type: "event",
        event: {
          type: "result",
          seq: null,
          data: { key, type: `options.${h}`, scope: ROUTE, view: `${layer}|-|canon`, status, changed: [] },
        },
      } as unknown as FeedMessage);
    const second = (l: string, c = "trip_fwd") => cell(l, c).querySelector(".opt-d")?.textContent;
    const was = second("one-station-less");
    const value = cell("one-station-less", "trip_fwd").querySelector(".opt-v")?.textContent;
    result("main", "times", "stale");
    result("bend-moved", "times", "stale");
    await until(() => cell("main", "trip_fwd").classList.contains("old"));
    expect(cell("bend-moved", "trip_fwd").classList.contains("old")).toBe(true);
    // its own value is current, only what it differs by is not
    expect(cell("one-station-less", "trip_fwd").classList.contains("old")).toBe(false);
    expect(cell("one-station-less", "trip_fwd").querySelector(".opt-v")?.textContent).toBe(value);
    expect([second("main"), second("bend-moved"), second("one-station-less")]).toEqual(Array(3).fill("updating"));
    expect(cell("main", "grade").classList.contains("old")).toBe(false);
    result("main", "times", "ok");
    result("bend-moved", "times", "ok");
    await until(() => !el.querySelector(".old, .old-base"));
    expect(second("one-station-less")).toBe(was);
    expect(gets).toEqual([]);
    expect(posts).toHaveLength(1);
  });

  it("the hub does not answer: the values are marked, one line says so, and it goes when the hub is back", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    const status = { type: "status", epoch: "e", seq: 0, engine_build: null } as const;
    send({ ...status, state: "connecting", reconnected: false });
    await until(() => by("options-trouble").textContent !== "");
    expect(by("options-trouble").textContent).toBe(
      "The hub is not connected: these are the last values it gave. The table brings them up to date when it is back.",
    );
    down = true;
    send({ ...status, state: "open", reconnected: true });
    await until(() => cell("main", "trip_fwd").classList.contains("old"));
    expect(by("options-trouble").textContent).toContain("The hub is not answering");
    down = false;
    send({ ...status, state: "open", reconnected: true });
    await until(() => by("options-trouble").textContent === "" && !el.querySelector(".old"));
  });

  it("with the stream gone, what is copied and exported is called the last known, at once", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    const texts: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (t: string) => void texts.push(t) },
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const files: Blob[] = [];
    vi.spyOn(URL, "createObjectURL").mockImplementation((b) => {
      files.push(b as Blob);
      return "blob:x";
    });
    stream = "closed";
    by("options-copy").click();
    by("options-csv").click();
    await until(() => texts.length === 1 && files.length === 1);
    const file = await (files[0] as Blob).text();
    for (const text of [texts[0], file]) {
      expect(text).not.toContain("current");
      expect(text?.match(/last known, hub not connected/g)).toHaveLength(2);
    }
  });

  it("opened by Ben it takes the focus on the base's name; opened by a link, or once he has gone on, it does not", async () => {
    const url = `/w/design?opt=${SEC},main,bend-moved`;
    const name = () => q('tr[data-row="main"] .opt-open');
    await mount(url);
    await filled();
    expect(document.activeElement).toBe(document.body);
    // already open: the button and Ctrl+K go to it all the same
    await host.runCommand("options.open", SEC);
    await until(() => document.activeElement === name());
    // it is given once: a new value does not take it back
    by("options-line").focus();
    host.units.set("ft");
    await tick(20);
    expect(document.activeElement).toBe(by("options-line"));
    mounted?.dispose();
    await host.runCommand("options.open", SEC);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "m", bubbles: true }));
    await mount(url);
    await filled();
    expect(document.activeElement).toBe(document.body);
    // with no line there is no row: the line picker
    mounted?.dispose();
    await mount("/w/design");
    await host.runCommand("options.open");
    await until(() => document.activeElement === by("options-line"));
  });

  it("a scenario the hub no longer has goes out of the table and the URL, and the others stay fresh", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved,one-station-less`);
    await filled();
    lost = "bend-moved";
    layers = LAYERS.filter((l) => l.slug !== lost);
    send({
      type: "event",
      event: { type: "resync", seq: 1, data: { reason: "epoch", seq: 1 } },
    } as unknown as FeedMessage);
    await until(() => rowIds().length === 2);
    await until(() => host.store.getState().extra.opt === `${SEC},main,one-station-less`);
    expect(toasts.join()).toContain("bend-moved");
    await tick(100);
    expect(posts.map((p) => p.body.layers)).toEqual([
      ["main", "bend-moved", "one-station-less"],
      ["main", "bend-moved", "one-station-less"],
      ["main", "one-station-less"],
    ]);
    expect(el.querySelector(".old")).toBeNull();
  });

  it("a scenario made in another window is in the Add list when Ben comes to it, or when its first edit is heard", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    const offered = () => [...by("options-add").querySelectorAll("option")].map((o) => o.getAttribute("value"));
    layers = [...LAYERS, { slug: "from-elsewhere", tier: "scenario", state: "open", created: "2026-12-20" }];
    expect(offered()).not.toContain("from-elsewhere");
    by("options-bar").dispatchEvent(new Event("pointerenter"));
    await until(() => offered().includes("from-elsewhere"));
    layers = [...layers, { slug: "another", tier: "scenario", state: "open", created: "2026-12-21" }];
    const data = { seq: 9, id: "c", layer: "another", by: "Ben", count: 1, kinds: {}, bbox: null, summary: false };
    send({ type: "event", event: { type: "changeset", seq: 9, data } } as unknown as FeedMessage);
    await until(() => offered().includes("another"));
  });

  it("has its own Maximise button, which says which way it goes", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    let asked = 0;
    el.addEventListener(MAXIMISE_REQUEST, () => asked++);
    by("options-maximise").click();
    expect(asked).toBe(1);
    el.dataset.maximised = "1";
    el.dispatchEvent(new CustomEvent(MAXIMISED_EVENT, { detail: true }));
    expect(by("options-maximise").textContent).toBe("Restore");
    expect(by("options-maximise").getAttribute("aria-pressed")).toBe("true");
  });

  it("the stream back asks once for all rows; a first connection asks nothing", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    const status = { type: "status", state: "open", epoch: "e", seq: 0, engine_build: null } as const;
    send({ ...status, reconnected: false });
    await tick(80);
    expect(posts).toHaveLength(1);
    send({ ...status, reconnected: true });
    await until(() => posts.length === 2);
    await tick(80);
    expect(posts).toHaveLength(2);
  });

  it("columns: a tick hides one, kept for the next opening; no request", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    by("options-columns").click();
    const box = q('[data-figure="trip_back"] input') as HTMLInputElement;
    box.click();
    await until(() => !cell("main", "trip_back"));
    mounted?.dispose();
    el.remove();
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    expect(cell("main", "trip_back")).toBeNull();
    by("options-columns").click();
    by("options-usual").click();
    await filled();
    el.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  });

  it("by station, units, and Copy that says so when it cannot", async () => {
    await mount(`/w/design?opt=${SEC},main,one-station-less`);
    await filled();
    const inM = cell("main", "mean_depth").textContent;
    host.units.set("ft");
    await until(() => cell("main", "mean_depth").textContent !== inM);
    expect(cell("main", "mean_depth").textContent).toMatch(/ ft$/);
    host.units.set("m");
    by("options-by-station").click();
    await until(() => q("table.opt-table").dataset.by === "station");
    expect(q("tbody").textContent).toContain("removed");
    const all = rowIds().length;
    const differ = by("options-differ").querySelector("input") as HTMLInputElement;
    differ.click();
    await until(() => rowIds().length < all);
    expect(by("options-below").textContent).toMatch(/\d+ stations do not differ, so they are not listed\./);
    differ.click();
    await until(() => rowIds().length === all);
    const texts: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (t: string) => void texts.push(t) },
    });
    by("options-copy").click();
    await until(() => texts.length === 1);
    expect(texts[0]?.split("\n")[0]).toBe("Station\t\tmain (base)\tone-station-less");
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async () => Promise.reject(new Error("denied")) },
    });
    toasts.length = 0;
    by("options-copy").click();
    await until(() => toasts.length === 1);
    expect(toasts[0]).toContain("Export CSV");
  });

  it("at a year too it opens on the line, though undated lines are not listed there", async () => {
    await mount(`/w/design?year=1985&sel=section:${SEC}`);
    await filled();
    expect(posts[0]?.body.year).toBe(1985);
    expect((by("options-line") as HTMLSelectElement).value).toBe(SEC);
  });

  it("no line chosen: it asks for one, and takes no ask to the hub before", async () => {
    await mount("/w/design");
    expect(by("options-empty").textContent).toContain("Pick a Metro line");
    expect(posts).toEqual([]);
    pick(by("options-line"), SEC);
    await until(() => rowIds().length === 3);
  });

  it("closed, or with the page going away, it tells the hub to let its rows go, in one request", async () => {
    await mount(`/w/design?opt=${SEC},main,bend-moved`);
    await filled();
    window.dispatchEvent(new Event("pagehide"));
    await until(() => released.length === 1);
    expect(released[0]).toMatchObject({ layers: ["main", "bend-moved"], year: null });
    expect(rowIds()).toHaveLength(2);
    mounted?.dispose();
    mounted = null;
    await until(() => released.length === 2);
    expect(released[1]).toEqual(released[0]);
    expect(host.store.getState().extra.opt).toBeUndefined();
  });
});

describe("the ways in", () => {
  it("options.open moves an open table to the line and keeps its scenarios; without a line it takes the selected one", async () => {
    await mount(`/w/design?opt=SEC2,bend-moved,main`);
    await until(() => posts.length === 1);
    await host.runCommand("options.open", SEC);
    expect(host.store.getState().extra.opt).toBe(`${SEC},bend-moved,main`);
    expect(opened.at(-1)).toBe("options");
    await until(() => posts.at(-1)?.route === ROUTE);
    host.store.getState().update({ sel: { kind: "section", id: "SEC2" } });
    await host.runCommand("options.open");
    expect(host.store.getState().extra.opt).toBe("SEC2,bend-moved,main");
  });
  it("the pane is loaded when opened, sits under the sheet, and the URL opens it", () => {
    const def = discover().pane("options");
    expect(def).toMatchObject({
      title: "Options",
      urlParam: "opt",
      place: { beside: "line-sheet", direction: "below" },
    });
    const src = readFileSync(new NodeURL("../../src/plugins/options/index.ts", import.meta.url), "utf-8");
    expect([...src.matchAll(/^import (?!type)/gm)]).toHaveLength(0);
  });
});
