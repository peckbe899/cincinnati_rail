// What the options table holds: which line, which base and which scenarios (kept in the URL as opt=<section>,<base>,
// <scenario>...), and each row's two results, the run times and the design.
//
// The table asks once when it opens (POST /x/options/routes/{id}/rows). The hub answers from what it holds and works
// the rest out behind; from then on the rows follow the result and job events of their own two goals. The moment a
// save may move a row, the hub says its result is stale and the row is marked. A result event with the key a row
// already holds clears the mark and reads nothing; a new key is read once. Nothing polls: an idle table makes no
// request but the ask that renews its watch every five minutes. Closed, it tells the hub to let its rows go.

import { ApiError } from "../../api/client.ts";
import type { OptionsReleaseIn, OptionsRow, OptionsRows, OptionsRowsIn } from "../../api/gen/index.ts";
import type { HubEvent, LayerMeta, Rec, ResultMeta } from "../../api/types.ts";
import type { OptionsDesign, OptionsTimes } from "../../core/figures.ts";
import type { Host, Selection } from "../../core/plugin.ts";
import { isRecordRef } from "../../core/plugin.ts";
import { LAYER_RE, type View, viewToken } from "../../core/view.ts";
import { runFailure } from "../line-sheet/runs.ts";

export const TIMES_JOB = "options.times";
export const DESIGN_JOB = "options.design";
/** How long the hub keeps the rows fresh after an ask, and how often an open table asks again. */
export const WATCH_S = 600;
export const RENEW_MS = 300_000;
/** When an ask failed, it is made again after this long, then after twice as long each time, up to the most. */
const AGAIN_MS = 2_000;
const AGAIN_MOST_MS = 60_000;
/** The most rows a table shows, the base among them, and how many scenarios a first opening shows. */
export const MAX_ROWS = 12;
const FIRST_ROWS = 8;

// ------------------------------------------------------------------------------------------- the contract
// options_rows/0 (region/ext/options/contract.py)

export type { OptionsRow, OptionsRows };
export type HalfName = "times" | "design";
/** ok: current; updating: the last known value, a new one on its way; pending: none yet; error: see error. */
export type HalfState = OptionsRow["times"]["state"];
export interface Half<T> {
  state: HalfState;
  key: string | null;
  error: string | null;
  data: T | null;
}
export type RowsAsk = Required<OptionsRowsIn>;
export type RowsRelease = Required<OptionsReleaseIn>;

/** The parts of the Api the rows use (a fake in the tests). */
export interface RowsApi {
  optionRows(routeId: string, body: RowsAsk): Promise<OptionsRows>;
  result(key: string): Promise<ResultMeta>;
  releaseRows(routeId: string, body: RowsRelease): Promise<void>;
}

// ------------------------------------------------------------------------------------------------- the rows

export type When = Pick<View, "year" | "month" | "timeline">;

export interface Row {
  layer: string;
  view: string;
  times: Half<OptionsTimes>;
  design: Half<OptionsDesign>;
  /** When a value it showed was last replaced by another; null while none has been. */
  changedAt: Date | null;
}

const JOB_OF: Record<HalfName, string> = { times: TIMES_JOB, design: DESIGN_JOB };
const HALVES: readonly HalfName[] = ["times", "design"];
const halfOf = (type: string): HalfName | null => HALVES.find((h) => JOB_OF[h] === type) ?? null;

/** The hub's error in the words the cells show. A run says it as the line sheet does. */
function failure(half: HalfName, error: string | null): string {
  if (half === "times") return runFailure(error);
  const last = (error ?? "").trim().split("\n").pop() ?? "";
  return `the design could not be worked out: ${last.replace(/^[A-Za-z_][\w.]*: /, "") || "see the job log"}`;
}

/** A row's half with what it takes to keep the newest: rev counts what has been heard of it, reading is the key on
 * its way. */
interface Kept extends Row {
  rev: Record<HalfName, number>;
  reading: Record<HalfName, string | null>;
}

const empty = <T>(): Half<T> => ({ state: "pending", key: null, error: null, data: null });
/** Set a half, whichever it is: the job type its data came with says which. */
const put = (r: Row, h: HalfName, x: Half<unknown>): void => {
  r[h] = x as Half<OptionsTimes> & Half<OptionsDesign>;
};

export interface RowsOptions {
  api: RowsApi;
  onChange(): void;
  /** Layers the hub no longer has: their rows are gone. */
  onLost?(layers: string[]): void;
  soonMs?: number;
  againMs?: number;
}

export class Rows {
  /** Why the last ask failed, in a sentence; null while asks succeed. */
  trouble: string | null = null;
  /** This table, to the hub: two tables of one tab hold their rows apart. */
  private readonly pane = Math.random().toString(36).slice(2, 10);
  private readonly rows = new Map<string, Kept>();
  private target: { routeId: string; when: When } | null = null;
  private gen = 0;
  private readonly failed = new Set<string>();
  private failTimer: ReturnType<typeof setTimeout> | null = null;
  private reloadTimer: ReturnType<typeof setTimeout> | null = null;
  private againTimer: ReturnType<typeof setTimeout> | null = null;
  private wait: number;
  private readonly o: RowsOptions;

  constructor(o: RowsOptions) {
    this.wait = o.againMs ?? AGAIN_MS;
    this.o = o;
  }

  get(layer: string): Row | null {
    return this.rows.get(layer) ?? null;
  }

  /** Show a line's rows: one ask for all of them. */
  open(target: { routeId: string; when: When }, layers: readonly string[]): void {
    this.close();
    this.target = target;
    this.setLayers(layers);
  }

  /** The rows shown from now on. New ones are asked for; the hub is told of those that go. */
  setLayers(layers: readonly string[]): void {
    const t = this.target;
    if (!t) return;
    const out = [...this.rows.keys()].filter((l) => !layers.includes(l));
    this.release(out);
    for (const l of out) this.rows.delete(l);
    const fresh = layers.filter((l) => !this.rows.has(l));
    for (const l of fresh)
      this.rows.set(l, {
        layer: l,
        view: viewToken({ layer: l, ...t.when }),
        times: empty(),
        design: empty(),
        changedAt: null,
        rev: { times: 0, design: 0 },
        reading: { times: null, design: null },
      });
    if (fresh.length) void this.ask(fresh, true);
    this.o.onChange();
  }

  /** Ask for a row's failed half again. */
  retry(layer: string): void {
    const r = this.rows.get(layer);
    if (!r) return;
    for (const h of HALVES) if (r[h].state === "error") r[h] = empty();
    this.o.onChange();
    void this.ask([layer], true);
  }

  /** Ask for every row again: to renew the watch, or because events may have been missed. */
  renew(): void {
    if (this.rows.size) void this.ask([...this.rows.keys()], true);
  }

  /** The event stream came back: what it sent meanwhile is gone. One ask, however many things say so. */
  reload(): void {
    if (this.reloadTimer || !this.target) return;
    this.reloadTimer = setTimeout(() => {
      this.reloadTimer = null;
      this.renew();
    }, this.o.soonMs ?? 50);
  }

  close(): void {
    this.leave();
    this.gen++;
    this.target = null;
    this.rows.clear();
    this.failed.clear();
    if (this.failTimer) clearTimeout(this.failTimer);
    if (this.reloadTimer) clearTimeout(this.reloadTimer);
    this.failTimer = this.reloadTimer = null;
    this.answered();
  }

  /** The page is going away: the hub need not keep the rows fresh. They stay here, in case it comes back. */
  leave(): void {
    this.release([...this.rows.keys()]);
  }

  private release(layers: string[]): void {
    const t = this.target;
    if (!t || !layers.length) return;
    const { year, month, timeline } = t.when;
    void this.o.api.releaseRows(t.routeId, { layers, year, month, tl: timeline, pane: this.pane });
  }

  /** The hub answers: nothing is said, and the next failure waits the shortest time again. */
  private answered(): void {
    this.trouble = null;
    this.wait = this.o.againMs ?? AGAIN_MS;
    if (this.againTimer) clearTimeout(this.againTimer);
    this.againTimer = null;
  }

  event(ev: HubEvent): void {
    if (ev.type === "resync") {
      this.reload();
      return;
    }
    if ((ev.type !== "result" && ev.type !== "job") || ev.data.scope !== this.target?.routeId) return;
    const h = halfOf(ev.data.type);
    const r = h && [...this.rows.values()].find((x) => x.view === ev.data.view);
    if (!h || !r) return;
    if (ev.type === "result") {
      if (ev.data.status === "error") this.failedSoon(r.layer);
      else if (ev.data.status === "stale") this.doubt(r, h);
      else void this.take(r, h, ev.data.key);
      return;
    }
    const { state } = ev.data;
    if (state === "queued" || state === "running") this.doubt(r, h);
    else if (state === "failed" || state === "cancelled") this.failedSoon(r.layer);
    // done: its result event follows, with the key
  }

  /** The value a half holds may move, or its first one is on its way. */
  private doubt(r: Kept, h: HalfName): void {
    const cur = r[h];
    const next = cur.data ? "updating" : "pending";
    r.rev[h]++;
    if (cur.state === next) return;
    put(r, h, { ...cur, state: next, error: null });
    this.o.onChange();
  }

  /** A result of a row's half: the one it holds, or a new one to read. */
  private async take(r: Kept, h: HalfName, key: string): Promise<void> {
    const cur = r[h];
    if (r.reading[h] === key) return;
    r.rev[h]++;
    if (cur.data && cur.key === key) {
      r.reading[h] = null;
      if (cur.state === "ok") return;
      put(r, h, { ...cur, state: "ok", error: null });
      this.o.onChange();
      return;
    }
    const rev = r.rev[h];
    r.reading[h] = key;
    try {
      const m = await this.o.api.result(key);
      // a later result, or a row that is gone
      if (r.reading[h] !== key || this.rows.get(r.layer) !== r) return;
      if (cur.data) r.changedAt = new Date();
      // a job queued since the read began: this value is already an older one
      const state: HalfState = r.rev[h] === rev ? "ok" : "updating";
      put(r, h, { state, key, error: null, data: m.meta });
    } catch (e) {
      if (r.reading[h] !== key || this.rows.get(r.layer) !== r) return;
      r[h] = { state: "error", key: null, error: messageOf(e), data: null };
    }
    r.reading[h] = null;
    this.o.onChange();
  }

  /** Read why a row's work failed, without starting it again: one ask for a burst of events. */
  private failedSoon(layer: string): void {
    this.failed.add(layer);
    this.failTimer ??= setTimeout(() => {
      this.failTimer = null;
      const layers = [...this.failed].filter((l) => this.rows.has(l));
      this.failed.clear();
      if (layers.length) void this.ask(layers, false);
    }, this.o.soonMs ?? 50);
  }

  private async ask(layers: string[], ask: boolean): Promise<void> {
    const t = this.target;
    if (!t) return;
    const gen = this.gen;
    const asked = layers.flatMap((l) => {
      const r = this.rows.get(l);
      return r ? [{ r, rev: { ...r.rev } }] : [];
    });
    const { year, month, timeline } = t.when;
    let answer: OptionsRows | null = null;
    let why = "";
    let failed: unknown = null;
    try {
      const body = { layers, year, month, tl: timeline, pane: this.pane, ask, watch_s: WATCH_S };
      answer = await this.o.api.optionRows(t.routeId, body);
    } catch (e) {
      failed = e;
      why = messageOf(e);
    }
    if (gen !== this.gen) return;
    const lost = lostLayers(failed, layers);
    if (lost.length) {
      for (const l of lost) this.rows.delete(l);
      this.o.onLost?.(lost);
      const rest = layers.filter((l) => this.rows.has(l));
      if (rest.length) void this.ask(rest, ask);
      this.o.onChange();
      return;
    }
    if (answer) this.answered();
    else this.again(why, failed);
    for (const { r, rev } of asked) {
      if (this.rows.get(r.layer) !== r) continue;
      const a = answer?.rows.find((x) => x.layer === r.layer);
      for (const h of HALVES) {
        if (a) this.lay(r, h, a[h], r.rev[h] === rev[h]);
        // no answer: nobody says that a value is still the current one
        else if (r[h].data) put(r, h, { ...r[h], state: "updating" });
        else if (r[h].state === "pending") r[h] = { state: "error", key: null, error: why, data: null };
      }
    }
    this.o.onChange();
  }

  /** An ask failed: say why, and make it again later, unless the hub refused it for good. */
  private again(why: string, e: unknown): void {
    this.trouble = why;
    if (this.againTimer || (e instanceof ApiError && e.status >= 400 && e.status < 500)) return;
    this.againTimer = setTimeout(() => {
      this.againTimer = null;
      this.renew();
    }, this.wait);
    this.wait = Math.min(2 * this.wait, AGAIN_MOST_MS);
  }

  /** Lay an answer into a row's half. Where something was heard since it was asked (not current), only a value that
   * is missing is taken from it. */
  private lay(r: Kept, h: HalfName, a: Half<unknown>, current: boolean): void {
    const cur = r[h];
    const set = (x: Half<unknown>) => put(r, h, x);
    if (!current) {
      if (!cur.data && a.data && cur.state === "pending") set({ ...a, state: "updating", error: null });
      return;
    }
    if (a.state === "error") set({ ...a, error: failure(h, a.error), data: null });
    else if (a.data) {
      if (cur.data && cur.key !== a.key) r.changedAt = new Date();
      set({ ...a, error: null });
    } else set({ ...cur, state: cur.data ? "updating" : "pending", error: null });
  }
}

const messageOf = (e: unknown): string => String((e as Error)?.message ?? e);

/** The layers of an ask that the hub refused because it does not have them. */
function lostLayers(e: unknown, layers: readonly string[]): string[] {
  if (!(e instanceof ApiError) || e.status !== 422) return [];
  return (e.problem.errors ?? []).flatMap(({ path }) => {
    const i = /^\/layers\/(\d+)$/.exec(path)?.[1];
    const l = i === undefined ? undefined : layers[Number(i)];
    return l === undefined ? [] : [l];
  });
}

/** Whether a row is the same design on this line as the base: the same results, not only the same figures. */
export function sameDesign(r: Row, base: Row): boolean {
  if (r === base || r.design.state !== "ok" || base.design.state !== "ok" || r.design.key !== base.design.key)
    return false;
  if (r.times.state === "error" && base.times.state === "error") return r.times.error === base.times.error;
  return r.times.state === "ok" && base.times.state === "ok" && r.times.key === base.times.key;
}

// -------------------------------------------------------------------------------------------------- the URL

export interface Opt {
  section: string;
  base: string;
  /** The scenarios in the order shown, the base not among them; null while the table is to pick them. */
  layers: string[] | null;
}

export function parseOpt(text: string | undefined): Opt | null {
  const [section, base, ...rest] = (text ?? "").split(",");
  if (!section) return null;
  const b = base && LAYER_RE.test(base) ? base : "main";
  const layers = [...new Set(rest)].filter((l) => l !== b && LAYER_RE.test(l)).slice(0, MAX_ROWS - 1);
  return { section, base: b, layers: base === undefined ? null : layers };
}

export const formatOpt = (o: Opt): string => [o.section, ...(o.layers ? [o.base, ...o.layers] : [])].join(",");

/** Write the table's choices to the URL, in place: they are not a step back. */
export function writeOpt(host: Host, o: Opt | null): void {
  const { opt: was, ...extra } = host.store.getState().extra;
  const now = o ? formatOpt(o) : undefined;
  if (now === was) return;
  host.store.getState().update({ extra: now === undefined ? extra : { ...extra, opt: now } }, "replace");
}

// ------------------------------------------------------------------------------------------ lines and scenarios

/** Whether a layer is a design Ben can compare: main, a scenario or a proposal. */
const isDesign = (l: LayerMeta): boolean => l.tier === "main" || l.tier === "scenario" || l.tier === "proposal";
const createdOf = (l: LayerMeta): string => (l as LayerMeta & { created?: string | null }).created ?? "";

/** The designs to pick from, the newest first, main before them. */
export function designs(layers: readonly LayerMeta[]): LayerMeta[] {
  const main = (l: LayerMeta) => Number(l.tier === "main");
  return layers.filter(isDesign).sort((a, b) => main(b) - main(a) || createdOf(b).localeCompare(createdOf(a)));
}

/** The scenarios a first opening shows: every open one, newest first, up to 8, the one on the sheet among them. */
export function startingLayers(layers: readonly LayerMeta[], base: string, onSheet: string): string[] {
  const open = designs(layers)
    .filter((l) => l.slug !== base && l.tier !== "main" && l.state !== "archived")
    .map((l) => l.slug);
  const first = open.slice(0, FIRST_ROWS);
  if (open.includes(onSheet) && !first.includes(onSheet)) first[first.length - 1] = onSheet;
  return first;
}

export interface Line {
  /** Its section, and the route its results are kept under. */
  id: string;
  route: string;
  name: string;
  length: number;
}

/** The Metro lines, in the order of the sheet's picker. */
export async function metroLines(host: Host, view: View): Promise<Line[]> {
  const out: Line[] = [];
  let after: string | undefined;
  do {
    const page = await host.records.list("section", view, { limit: 500, ...(after ? { after } : {}) });
    for (const r of page.items) {
      const d = r.data as Record<string, unknown>;
      if (d.system !== "metro" || typeof d.route !== "string") continue;
      const length = typeof d.length_m === "number" ? d.length_m : 0;
      out.push({ id: r.id, route: d.route, name: typeof d.name === "string" ? d.name : r.id, length });
    }
    after = page.next ?? undefined;
  } while (after);
  const num = (n: string) => Number(/(\d+)/.exec(n)?.[1] ?? 999);
  return out.sort((a, b) => num(a.name) - num(b.name) || a.name.localeCompare(b.name));
}

/** The section a selection is on: the one the line sheet shows for it. Null when it names none, or several. */
export async function sectionOfSel(host: Host, view: View, sel: Selection): Promise<string | null> {
  if (!isRecordRef(sel)) return null;
  if (sel.kind === "section") return sel.id;
  if (sel.kind !== "profile" && sel.kind !== "platform" && sel.kind !== "stop") return null;
  try {
    const of = (r: Rec) => (r.data as { section?: unknown; stop?: unknown }) ?? {};
    let d = of(await host.records.get(sel.kind, sel.id, view));
    if (typeof d.section !== "string" && typeof d.stop === "string")
      d = of(await host.records.get("stop", d.stop, view));
    return typeof d.section === "string" ? d.section : null;
  } catch {
    return null;
  }
}

/** Ben opened the table himself: its pane takes the focus once it has drawn, unless he has gone on to something else
 * (a click, a key) by then. */
let wished = false;
const wishers = new Set<() => void>();
const drop = (): void => {
  wished = false;
  for (const type of ["pointerdown", "keydown"]) document.removeEventListener(type, drop, true);
};
export const focusWish = {
  make(): void {
    wished = true;
    for (const type of ["pointerdown", "keydown"]) document.addEventListener(type, drop, true);
    for (const fn of [...wishers]) fn();
  },
  /** Whether the focus is still wished for; it is given once. */
  take(): boolean {
    const was = wished;
    drop();
    return was;
  },
  on(fn: () => void): () => void {
    wishers.add(fn);
    return () => wishers.delete(fn);
  },
};

/** Open the table on a line (the sheet's button), or on the line selected (Ctrl+K). A table already open moves to
 * the line and keeps its base and scenarios. */
export async function openOptions(host: Host, section: string | null): Promise<void> {
  const cur = parseOpt(host.store.getState().extra.opt);
  const id = section ?? (await sectionOfSel(host, host.view(), host.store.getState().sel)) ?? cur?.section ?? null;
  if (id) writeOpt(host, { base: "main", layers: null, ...cur, section: id });
  host.openPane("options");
  focusWish.make();
}
