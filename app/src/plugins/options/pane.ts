// The options pane: the bar (line, base, scenarios, columns, export), the table under it (model.ts makes it, grid.ts
// draws it) and what is said below. What it shows is in the URL (opt, state.ts); its values come from Rows, which
// asks once and then follows the hub's events.

import type { LayerMeta } from "../../api/types.ts";
import type { Figure } from "../../core/figures.ts";
import { isRecordRef, type MountedPane, type PaneContext } from "../../core/plugin.ts";
import { newScenario, onLayers } from "../../core/scenario.ts";
import type { View } from "../../core/view.ts";
import { MAXIMISE_REQUEST, MAXIMISED_EVENT } from "../../shell/maximise.ts";
import { download } from "../line-sheet/exports.ts";
import { type Columns, keepColumns, moved, readColumns, shownFigures, toggled, usualColumns } from "./columns.ts";
import { fileName, scenariosCsv, stationsCsv, tableText } from "./csv.ts";
import { button, el, Grid } from "./grid.ts";
import { baseNote, type GridModel, type Shown, scenarioGrid, stationGrid } from "./model.ts";
import {
  designs,
  focusWish,
  formatOpt,
  type Line,
  MAX_ROWS,
  metroLines,
  type Opt,
  parseOpt,
  RENEW_MS,
  Rows,
  sectionOfSel,
  startingLayers,
  type When,
  writeOpt,
} from "./state.ts";

const NEW = "+new";
/** The event stream may be away for a moment and be back before anyone needs to know. */
const AWAY_MS = 1_000;
/** What an export says of its values then. */
const LAST_KNOWN = "last known, hub not connected";
const AWAY =
  "The hub is not connected: these are the last values it gave. The table brings them up to date when it is back.";

const select = (label: string, title: string, testid: string): HTMLSelectElement => {
  const s = el("select", { title, testid });
  s.setAttribute("aria-label", label);
  return s;
};
const option = (value: string, text: string): HTMLOptionElement => {
  const o = el("option", { text });
  o.value = value;
  return o;
};
/** Rewrite a list only when it differs: a list Ben has open stays open. */
function fill(s: HTMLSelectElement, sig: string, kids: () => HTMLElement[], value: string): void {
  if (s.dataset.sig !== sig) {
    s.dataset.sig = sig;
    s.replaceChildren(...kids());
  }
  if (s.value !== value) s.value = value;
}

export async function mountOptions(root: HTMLElement, ctx: PaneContext): Promise<MountedPane> {
  const { host } = ctx;
  let gone = false;
  let lines: Line[] = [];
  let layers: LayerMeta[] = [];
  let opt: Opt | null = null;
  /** The base's changes before this moment were made while it was not the base. */
  let baseSince = new Date();
  let columns: Columns = readColumns();
  let by: "scenario" | "station" = "scenario";
  let sheetSection: string | null = null;
  let drafts: ReadonlySet<string> = new Set();
  let differ = false;
  let away = false;
  /** The scenario just made, until it is opened: the line under the table says how to start on it. */
  let made: string | null = null;
  let model: GridModel | null = null;

  // ------------------------------------------------------------------------------------------------ the parts
  const lineSel = select("Line", "The Metro line the table compares", "options-line");
  const baseSel = select("Compare with", "The design the others are compared with", "options-base");
  const addSel = select("Add a scenario", "Add a scenario to the table", "options-add");
  const more = el("span", { cls: "muted", testid: "options-more" });
  const context = el("span", { cls: "muted opt-context", testid: "options-context" });
  const byBtns = (
    [
      ["scenario", "By scenario", "A row per scenario, a column per figure"],
      ["station", "By station", "The depth of every station, a column per scenario"],
    ] as const
  ).map(([k, text, title]) => {
    const b = button(
      text,
      title,
      () => {
        by = k;
        render();
      },
      `options-by-${k}`,
    );
    b.dataset.by = k;
    return b;
  });
  const byGroup = el("span", { cls: "sheet-show" }, ...byBtns);
  byGroup.setAttribute("role", "group");
  byGroup.setAttribute("aria-label", "Rows");
  const differBox = el("input");
  differBox.type = "checkbox";
  differBox.onchange = () => {
    differ = differBox.checked;
    render();
  };
  const differLabel = el(
    "label",
    { title: "Leave out the stations every scenario has at the same depth", testid: "options-differ" },
    differBox,
    " Only what differs",
  );
  const colsBtn = button(
    "Columns",
    "Which figures to show, and their order",
    () => showColumns(!!colsBox.hidden),
    "options-columns",
  );
  colsBtn.setAttribute("aria-expanded", "false");
  const copyBtn = button(
    "Copy",
    "Copy the table as shown, to paste in a spreadsheet",
    () => void copy(),
    "options-copy",
  );
  const csvBtn = button("Export CSV", "The table as a CSV file with plain numbers", () => exportCsv(), "options-csv");
  const maxBtn = button(
    "Maximise",
    "Fill the window with the table (Shift+F, or double-click its tab); again to put it back",
    () => maxBtn.dispatchEvent(new CustomEvent(MAXIMISE_REQUEST, { bubbles: true })),
    "options-maximise",
  );
  const onMaximised = () => {
    const on = !!root.dataset.maximised;
    maxBtn.textContent = on ? "Restore" : "Maximise";
    maxBtn.setAttribute("aria-pressed", String(on));
  };
  onMaximised();
  root.addEventListener(MAXIMISED_EVENT, onMaximised);
  const bar = el(
    "div",
    { cls: "opt-bar", testid: "options-bar" },
    el("label", {}, el("span", { cls: "opt-word", text: "Line" }), lineSel),
    el(
      "label",
      {},
      el("span", { cls: "opt-with" }, el("span", { cls: "opt-word", text: "Compare " }), "with"),
      baseSel,
    ),
    addSel,
    more,
    byGroup,
    differLabel,
    colsBtn,
    copyBtn,
    csvBtn,
    context,
    maxBtn,
  );
  const empty = el("div", { cls: "opt-empty", testid: "options-empty" });
  empty.hidden = true;
  const note = el("div", { cls: "muted opt-foot" });
  const baseLine = el("span", { testid: "options-note" });
  baseLine.setAttribute("aria-live", "polite");
  const troubleLine = el("span", { cls: "opt-trouble", testid: "options-trouble" });
  troubleLine.setAttribute("aria-live", "polite");
  const hint = el("span", { testid: "options-hint" });
  const below = el("span", { testid: "options-below" });
  note.append(troubleLine, hint, baseLine, below);
  const colsBox = el("div", { cls: "sheet-popover opt-columns", testid: "options-columns-list" });
  colsBox.hidden = true;
  const grid = new Grid({
    open: (layer, c) => openOnSheet(layer, c),
    remove: (layer) => remove(layer),
    retry: (layer) => rows.retry(layer),
  });
  const pane = el("div", { cls: "opt" }, bar, grid.root, empty, note, grid.tooltip, colsBox);
  root.replaceChildren(pane);

  // -------------------------------------------------------------------------------------------- the rows' values
  const rows = new Rows({ api: host.api, onChange: () => soon(), onLost: (gone) => letOut(gone) });
  let queued = false;
  /** Draw once for all that changed in this turn. */
  const soon = () => {
    if (queued || gone) return;
    queued = true;
    queueMicrotask(() => {
      queued = false;
      if (!gone) render();
    });
  };

  const lineOf = (o: Opt | null): Line | null => lines.find((l) => l.id === o?.section) ?? null;
  const when = (): When => {
    const { year, month, timeline } = host.view();
    return { year, month, timeline };
  };
  /** The line and the time the rows are open for. */
  let openFor = "";

  /** Show these choices: the URL says them, and only rows that are new are asked for. */
  function show(next: Opt): void {
    if (opt?.base !== next.base || opt?.section !== next.section) baseSince = new Date();
    opt = next;
    writeOpt(host, next);
    const line = lineOf(next);
    const w = when();
    const target = line ? JSON.stringify([line.route, w]) : "";
    const list = [next.base, ...(next.layers ?? [])];
    if (target !== openFor) {
      openFor = target;
      if (line) rows.open({ routeId: line.route, when: w }, list);
      else rows.close();
    } else if (line) rows.setLayers(list);
    draftsNow();
    soon();
  }

  /** The choices as they can be shown: the scenarios picked when none were named, and only layers the hub has. */
  function settle(o: Opt): Opt {
    if (!layers.length) return { ...o, layers: o.layers ?? [] };
    const known = new Set(layers.map((l) => l.slug));
    const lost = [o.base, ...(o.layers ?? [])].filter((l) => !known.has(l));
    if (lost.length) sayLost(lost);
    const base = known.has(o.base) ? o.base : "main";
    const given = o.layers?.filter((l) => known.has(l) && l !== base);
    return { section: o.section, base, layers: given ?? startingLayers(layers, base, host.view().layer) };
  }

  const sayLost = (lost: string[]) =>
    host.toast({ text: `Not in this hub, so left out of the table: ${lost.join(", ")}.`, level: "warn" });

  /** The hub refused these layers: it no longer has them. */
  function letOut(lost: string[]): void {
    if (!opt) return;
    sayLost(lost);
    void readLayers(true);
    const base = lost.includes(opt.base) ? "main" : opt.base;
    show({ ...opt, base, layers: (opt.layers ?? []).filter((l) => !lost.includes(l) && l !== base) });
  }

  const add = (layer: string) => {
    if (!opt || opt.base === layer || opt.layers?.includes(layer)) return;
    if ((opt.layers?.length ?? 0) + 1 >= MAX_ROWS) {
      host.toast({ text: `The table holds ${MAX_ROWS} rows: take one out first.`, level: "warn" });
      return;
    }
    show({ ...opt, layers: [...(opt.layers ?? []), layer] });
  };
  const remove = (layer: string) => {
    if (!opt) return;
    const at = opt.layers?.indexOf(layer) ?? 0;
    show({ ...opt, layers: (opt.layers ?? []).filter((l) => l !== layer) });
    render();
    // the focus goes to the row that took its place
    const names = [...grid.root.querySelectorAll<HTMLElement>("tbody .opt-open")];
    (names[Math.min(at, names.length - 1)] ?? grid.root.querySelector<HTMLElement>(".opt-open"))?.focus();
  };
  const addNew = async () => {
    const slug = await newScenario(host, opt?.base ?? "main");
    if (!slug || gone) return;
    await readLayers();
    if (gone) return;
    add(slug);
    if (!opt?.layers?.includes(slug)) return;
    made = slug;
    render();
    grid.root.querySelector<HTMLElement>(`tr[data-row="${CSS.escape(slug)}"] .opt-open`)?.focus();
  };
  async function readLayers(quiet = false): Promise<void> {
    try {
      layers = await host.api.layers();
    } catch (e) {
      if (!quiet) host.problem(e);
    }
    soon();
  }
  // a scenario made in another window sends no event: the list is read again when Ben comes to it
  const freshen = () => void readLayers(true);
  bar.addEventListener("pointerenter", freshen);
  addSel.addEventListener("focus", freshen);
  /** A layer an event named that the list did not have, read for once. */
  const strange = new Set<string>();
  function hearLayer(slug: string): void {
    if (strange.has(slug) || layers.some((l) => l.slug === slug)) return;
    strange.add(slug);
    void readLayers(true);
  }

  lineSel.onchange = () => {
    if (lineSel.value) show(settle({ base: "main", layers: null, ...opt, section: lineSel.value }));
  };
  baseSel.onchange = () => {
    if (!opt) return;
    const base = baseSel.value;
    // the old base becomes a row, so the comparison only turns round
    const list = (opt.layers ?? []).filter((l) => l !== base);
    show({ ...opt, base, layers: [opt.base, ...list].slice(0, MAX_ROWS - 1) });
  };
  addSel.onchange = () => {
    const v = addSel.value;
    addSel.value = "";
    if (v === NEW) void addNew();
    else if (v) add(v);
  };

  // ------------------------------------------------------------------------------------------ the sheet and drafts
  /** Show a scenario on the line sheet: one step in the browser's history. The focus stays in the table. */
  function openOnSheet(layer: string, c: number | null): void {
    if (!opt) return;
    if (layer === made) made = null;
    if (root.dataset.maximised) root.dispatchEvent(new CustomEvent(MAXIMISE_REQUEST, { bubbles: true }));
    host.store.getState().update(
      {
        layer,
        ...(sheetSection === opt.section ? {} : { sel: { kind: "section", id: opt.section } }),
        ...(c === null ? {} : { c: Math.round(c * 10) / 10 }),
      },
      "push",
    );
    if (!document.querySelector('[data-pane="line-sheet"]')) host.openPane("line-sheet");
  }

  let selRead = 0;
  async function followSel(): Promise<void> {
    const { sel } = host.store.getState();
    const n = ++selRead;
    const id = isRecordRef(sel) ? await sectionOfSel(host, host.view(), sel) : null;
    // a selection that names no line leaves the sheet where it is
    if (n !== selRead || gone || (sel && !id)) return;
    sheetSection = id;
    soon();
  }

  /** The scenarios with unsaved edits, in this tab, of something this line's figures come from. */
  function draftsNow(): void {
    const line = lineOf(opt);
    const platforms = new Set<string>();
    for (const l of opt ? [opt.base, ...(opt.layers ?? [])] : [])
      for (const s of rows.get(l)?.design.data?.stations ?? []) platforms.add(s.platform_id);
    const touches = (d: { kind: string; id: string; body: { data: unknown } }) => {
      const data = (d.body.data ?? {}) as { section?: unknown };
      return d.kind === "param" || d.id === line?.id || data.section === line?.id || platforms.has(d.id);
    };
    const now = new Set(
      host.drafts
        .all()
        .filter((d) => line && touches(d) && host.drafts.dirty(d.key))
        .map((d) => d.view.layer),
    );
    if (now.size === drafts.size && [...now].every((l) => drafts.has(l))) return;
    drafts = now;
    soon();
  }

  // ------------------------------------------------------------------------------------------------------- draw
  function shown(): Shown[] {
    const { layer } = host.store.getState();
    return (opt ? [opt.base, ...(opt.layers ?? [])] : []).flatMap((l) => {
      const row = rows.get(l);
      if (!row) return [];
      return [
        {
          row,
          onSheet: layer === l && sheetSection === opt?.section,
          draft: drafts.has(l),
          archived: layers.find((x) => x.slug === l)?.state === "archived",
        },
      ];
    });
  }

  function renderBar(line: Line | null): void {
    const km = (l: Line) => (l.length > 0 ? ` · ${(l.length / 1000).toFixed(1)} km` : "");
    fill(
      lineSel,
      JSON.stringify([lines, !line]),
      () => [...(line ? [] : [option("", "Pick a line")]), ...lines.map((l) => option(l.id, `${l.name}${km(l)}`))],
      line?.id ?? "",
    );
    const all = designs(layers);
    const archived = (l: LayerMeta) => l.state === "archived";
    const base = opt?.base ?? "main";
    const names = [...all.filter((l) => !archived(l) || l.slug === base).map((l) => l.slug)];
    if (!names.includes(base)) names.unshift(base);
    fill(baseSel, JSON.stringify(names), () => names.map((n) => option(n, n)), base);
    const out = all.filter((l) => l.slug !== base && !opt?.layers?.includes(l.slug));
    const groups = [
      ["Open", out.filter((l) => !archived(l))],
      ["Archived", out.filter(archived)],
    ] as const;
    fill(
      addSel,
      JSON.stringify(groups.map(([, g]) => g.map((l) => l.slug))),
      () => [
        option("", "Add a scenario"),
        ...groups.flatMap(([label, g]) => {
          if (!g.length) return [];
          const og = el("optgroup", {}, ...g.map((l) => option(l.slug, l.slug)));
          og.label = label;
          return [og];
        }),
        option(NEW, "New scenario…"),
      ],
      "",
    );
    const n = groups[0][1].filter((l) => l.tier !== "main").length;
    more.textContent = line && n ? `${n} more open scenario${n === 1 ? "" : "s"}` : "";
    for (const x of [baseSel, addSel, copyBtn, csvBtn, colsBtn, ...byBtns]) x.disabled = !line;
    colsBtn.hidden = by === "station";
    for (const b of byBtns) b.setAttribute("aria-pressed", String(b.dataset.by === by));
    differLabel.hidden = by !== "station";
    const w = when();
    context.textContent = [
      w.year === null ? "present" : w.month === null ? String(w.year) : `${w.year}-${String(w.month).padStart(2, "0")}`,
      w.timeline,
    ].join(" · ");
    context.title = `${context.textContent}: the year and the timeline of the top bar`;
    lineSel.title = `The Metro line the table compares (${context.textContent})`;
  }

  let emptySig = "";
  function renderEmpty(line: Line | null): void {
    const what = !line ? "line" : !opt?.layers?.length && !designs(layers).some(isOther) ? "scenario" : "";
    empty.hidden = !what;
    if (what === emptySig) return;
    emptySig = what;
    if (what === "line") empty.replaceChildren(el("p", { text: "Pick a Metro line to compare its scenarios." }));
    else if (what === "scenario")
      empty.replaceChildren(
        el("p", {
          text: "No other scenario to compare with yet. A scenario is a copy of the design to try things in; main stays as it is.",
        }),
        button("New scenario", "Make a scenario and add it to the table", () => void addNew(), "options-new"),
      );
  }
  const isOther = (l: LayerMeta) => l.slug !== opt?.base && l.state !== "archived";

  /** The lines and the scenarios are read, and the first choice of them made. */
  let started = false;
  function render(): void {
    draw();
    if (started && focusWish.take())
      (grid.root.hidden ? lineSel : grid.root.querySelector<HTMLElement>(".opt-open"))?.focus({
        preventScroll: true,
      });
  }
  function draw(): void {
    const line = lineOf(opt);
    renderBar(line);
    renderEmpty(line);
    const list = shown();
    grid.root.hidden = !line || !list.length;
    if (!line || !list.length) {
      model = null;
      for (const s of [troubleLine, hint, baseLine, below]) say(s, "");
      return;
    }
    model =
      by === "station" ? stationGrid(list, host.units, differ) : scenarioGrid(shownFigures(columns), list, host.units);
    grid.render(model);
    say(
      troubleLine,
      rows.trouble ? `${rows.trouble} The table keeps the last values and asks again.` : away ? AWAY : "",
    );
    if (!list.some((x) => x.row.layer === made)) made = null;
    say(hint, made ? `Click ${made} to open it on the line sheet and change it there.` : "");
    say(baseLine, baseNote((list[0] as Shown).row, baseSince) ?? "");
    const t = list.find((x) => x.row.times.data)?.row.times.data;
    const train = by === "scenario" && t ? [`Train: ${t.train}${t.era ? `, ${t.era}` : ""}.`] : [];
    say(below, [...train, ...model.below].join(" "));
  }
  /** Written only when it differs, so it is read out once. */
  const say = (s: HTMLElement, text: string) => {
    if (s.textContent !== text) s.textContent = text;
  };

  // ---------------------------------------------------------------------------------------------------- columns
  function showColumns(on: boolean): void {
    colsBox.hidden = !on;
    colsBtn.setAttribute("aria-expanded", String(on));
    if (!on) return;
    renderColumns();
    colsBox.querySelector("input")?.focus();
  }
  function setColumns(c: Columns | null): void {
    columns = c ?? usualColumns();
    keepColumns(c);
    renderColumns();
    render();
  }
  function renderColumns(): void {
    const at = document.activeElement as HTMLElement | null;
    const was = colsBox.contains(at)
      ? [at?.closest<HTMLElement>("[data-figure]")?.dataset.figure, at?.dataset.act]
      : null;
    const all = columns.order.flatMap((id) => shownFigures({ order: [id], shown: new Set([id]) }));
    const line = (f: Figure, i: number) => {
      const tick = el("input");
      tick.type = "checkbox";
      tick.checked = columns.shown.has(f.id);
      tick.dataset.act = "tick";
      tick.onchange = () => setColumns(toggled(columns, f.id));
      const move = (act: string, text: string, by: -1 | 1, off: boolean) => {
        const b = button(text, `Move ${f.label} ${act}`, () => setColumns(moved(columns, f.id, by)));
        b.setAttribute("aria-label", b.title);
        b.className = "opt-move";
        b.dataset.act = act;
        b.disabled = off;
        return b;
      };
      const li = el(
        "li",
        {},
        el("label", { cls: "opt-col", title: f.what }, tick, ` ${f.label}`),
        move("up", "▴", -1, i === 0),
        move("down", "▾", 1, i === all.length - 1),
      );
      li.dataset.figure = f.id;
      return li;
    };
    const usual = button(
      "Back to the usual columns",
      "Show the usual figures in their usual order",
      () => setColumns(null),
      "options-usual",
    );
    usual.className = "opt-usual";
    colsBox.replaceChildren(el("h3", { text: "Columns" }), usual, el("ol", {}, ...all.map(line)));
    if (was?.[0]) colsBox.querySelector<HTMLElement>(`[data-figure="${was[0]}"] [data-act="${was[1]}"]`)?.focus();
  }

  // ----------------------------------------------------------------------------------------------------- export
  /** Why the values are only the last ones known, or null: known the moment the stream is gone, before it is said. */
  const lastKnown = (): string | null =>
    rows.trouble || away || host.events.status().state !== "open" ? LAST_KNOWN : null;
  async function copy(): Promise<void> {
    if (!model) return;
    try {
      await navigator.clipboard.writeText(tableText(model, lastKnown()));
      host.toast({ text: "The table is on the clipboard.", level: "info", ttl: 3000 });
    } catch {
      host.toast({
        text: "The browser did not let the table be copied. Export CSV gives it as a file.",
        level: "warn",
      });
    }
  }
  function exportCsv(): void {
    const line = lineOf(opt);
    const list = shown();
    if (!line || !model || !opt || !list.length) return;
    const name = fileName(line.name, opt.base, by === "station" ? "stations" : "options", new Date());
    const shownFigs = shownFigures(columns).filter((f) => model?.cols.some((c) => c.id === f.id));
    const text =
      by === "station"
        ? stationsCsv(line.name, when(), model, list, host.units, lastKnown())
        : scenariosCsv(line.name, when(), shownFigs, list, host.units, lastKnown());
    download(name, new Blob([text], { type: "text/csv;charset=utf-8" }));
  }

  // ------------------------------------------------------------------------------------------------- what it hears
  const onKey = (e: KeyboardEvent) => {
    if (e.key !== "Escape" || colsBox.hidden) return;
    e.stopPropagation();
    showColumns(false);
    colsBtn.focus();
  };
  root.addEventListener("keydown", onKey);
  const onDown = (e: Event) => {
    const t = e.target as Node;
    if (!colsBox.hidden && !colsBox.contains(t) && !colsBtn.contains(t)) showColumns(false);
  };
  document.addEventListener("pointerdown", onDown);

  // the page may come back from the browser's memory, with its rows as they were
  const onHide = () => rows.leave();
  const onShow = (e: PageTransitionEvent) => {
    if (e.persisted) rows.reload();
  };
  window.addEventListener("pagehide", onHide);
  window.addEventListener("pageshow", onShow);

  let wasOpen = host.events.status().state === "open";
  let awayTimer: ReturnType<typeof setTimeout> | null = null;
  function followStream(open: boolean): void {
    if (open) {
      wasOpen = true;
      if (awayTimer) clearTimeout(awayTimer);
      awayTimer = null;
      if (away) soon();
      away = false;
    } else if (wasOpen && !away)
      awayTimer ??= setTimeout(() => {
        away = true;
        soon();
      }, AWAY_MS);
  }

  const offs = [
    host.events.subscribe((m) => {
      if (m.type === "event") {
        rows.event(m.event);
        if (m.event.type === "record" || m.event.type === "changeset") hearLayer(m.event.data.layer);
        return;
      }
      followStream(m.state === "open");
      if (m.reconnected && m.state === "open") {
        rows.reload();
        void readLayers(true);
      }
    }),
    host.units.onChange(() => soon()),
    focusWish.on(() => soon()),
    host.drafts.subscribe(() => draftsNow()),
    onLayers(() => void readLayers()),
    host.store.subscribe((s, p) => {
      const viewOf = (x: { year: View["year"]; month: View["month"]; tl: string }) => `${x.year} ${x.month} ${x.tl}`;
      const next = s.extra.opt !== p.extra.opt ? parseOpt(s.extra.opt) : null;
      if (next && (!opt || formatOpt(next) !== formatOpt(opt))) show(settle(next));
      else if (opt && (viewOf(s) !== viewOf(p) || !s.extra.opt)) show(opt);
      if (s.sel !== p.sel) void followSel();
      else if (s.layer !== p.layer) soon();
    }),
  ];
  const renew = setInterval(() => rows.renew(), RENEW_MS);

  // -------------------------------------------------------------------------------------------------- the start
  const view = host.view();
  await Promise.all([
    readLayers(),
    followSel(),
    // every line, whatever the year: undated ones are listed only at the present, and the sheet shows them all
    metroLines(host, { ...view, year: null, month: null }).then(
      (l) => {
        lines = l;
      },
      (e) => host.problem(e),
    ),
  ]);
  const kept = parseOpt((ctx.state as { opt?: string } | undefined)?.opt);
  const first = parseOpt(host.store.getState().extra.opt) ?? kept;
  if (first) show(settle(first));
  else if (sheetSection && lines.some((l) => l.id === sheetSection))
    show(settle({ section: sheetSection, base: "main", layers: null }));
  started = true;
  render();

  return {
    serialize: () => (opt ? { opt: formatOpt(opt) } : undefined),
    dispose() {
      gone = true;
      clearInterval(renew);
      if (awayTimer) clearTimeout(awayTimer);
      for (const off of offs) off();
      root.removeEventListener("keydown", onKey);
      root.removeEventListener(MAXIMISED_EVENT, onMaximised);
      document.removeEventListener("pointerdown", onDown);
      window.removeEventListener("pagehide", onHide);
      window.removeEventListener("pageshow", onShow);
      rows.close();
      if (opt) writeOpt(host, null);
      root.replaceChildren();
    },
  };
}
